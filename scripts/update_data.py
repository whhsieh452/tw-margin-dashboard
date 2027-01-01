#!/usr/bin/env python3
"""Fetch latest TWSE/TPEx post-market data (with 7-day catch-up backfill)
and update data/margin_data.json & index.html.
Uses only Python 3 standard library so no extra pip dependencies are needed.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import ssl
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
    "Referer": "https://www.twse.com.tw/",
}
SSL_CTX = ssl.create_default_context()
DATA_PATH = "data/margin_data.json"
HTML_PATH = "index.html"
MAX_DAYS = 90


def fetch_json(url: str, timeout: int = 25, retries: int = 3):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last_err = e
            print(f"[WARN] Attempt {attempt}/{retries} failed for {url}: {e}")
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def parse_num(s) -> float | None:
    if s is None:
        return None
    s = str(s).strip().replace(",", "").replace("%", "")
    if not s or s in ("-", "--", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def fetch_twse_month_fmtqik(yyyymmdd: str) -> dict[str, dict]:
    """Return { 'YYYY/MM/DD': {'taiex': float, 'turnover': float} } for the month."""
    url = f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={yyyymmdd}&response=json"
    out: dict[str, dict] = {}
    try:
        d = fetch_json(url)
        for r in d.get("data", []):
            roc = str(r[0]).strip().split("/")
            if len(roc) != 3:
                continue
            y = int(roc[0]) + 1911
            date_slash = f"{y:04d}/{int(roc[1]):02d}/{int(roc[2]):02d}"
            idx_val = parse_num(r[4])
            tv_val = parse_num(r[2])
            if idx_val is not None:
                out[date_slash] = {
                    "taiex": idx_val,
                    "turnover": round(tv_val / 1e8, 0) if tv_val is not None else None,
                }
    except Exception as e:
        print(f"[WARN] TWSE FMTQIK fetch failed for {yyyymmdd}: {e}")
    return out


def fetch_twse_inst(yyyymmdd: str) -> dict:
    url = f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={yyyymmdd}&response=json"
    out: dict = {}
    try:
        d = fetch_json(url)
        for r in d.get("data", []):
            name = str(r[0]).strip()
            net = parse_num(r[3])
            if net is None:
                continue
            net_yi = round(net / 1e8, 2)
            if "自營商(自行買賣)" in name:
                out["dealerProp"] = net_yi
            elif "自營商(避險)" in name:
                out["dealerHedge"] = net_yi
            elif "投信" in name:
                out["trust"] = net_yi
            elif "外資及陸資(不含外資自營商)" in name:
                out["foreign"] = net_yi
            elif "合計" in name:
                out["instTotal"] = net_yi
        if "dealerProp" in out and "dealerHedge" in out:
            out["dealer"] = round(out["dealerProp"] + out["dealerHedge"], 2)
    except Exception as e:
        print(f"[WARN] TWSE BFI82U fetch failed for {yyyymmdd}: {e}")
    return out


def fetch_twse_margin(yyyymmdd: str) -> dict:
    url = f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={yyyymmdd}&selectType=MS&response=json"
    out: dict = {}
    try:
        d = fetch_json(url)
        tables = d.get("tables", [])
        if not tables:
            return out
        rows = tables[0].get("data", [])
        for r in rows:
            label = str(r[0]).strip()
            if "融券" in label and "交易單位" in label:
                prev_s = parse_num(r[4])
                curr_s = parse_num(r[5])
                if curr_s is not None:
                    out["shortBal"] = int(curr_s)
                if curr_s is not None and prev_s is not None:
                    out["shortDiff"] = int(curr_s - prev_s)
            elif "融資金額" in label:
                prev_m = parse_num(r[4])
                curr_m = parse_num(r[5])
                if curr_m is not None:
                    out["marginBal"] = round(curr_m / 1e5, 2)  # 仟元 -> 億元
                if curr_m is not None and prev_m is not None:
                    out["marginDiff"] = round((curr_m - prev_m) / 1e5, 2)
    except Exception as e:
        print(f"[WARN] TWSE MI_MARGN fetch failed for {yyyymmdd}: {e}")
    return out


def fetch_tpex_index(date_slash: str) -> float | None:
    url = f"https://www.tpex.org.tw/www/zh-tw/afterTrading/indexSummary?date={date_slash}&response=json"
    try:
        d = fetch_json(url)
        row0 = d["tables"][0]["data"][0]
        return parse_num(row0[1])
    except Exception as e:
        print(f"[WARN] TPEx index fetch failed for {date_slash}: {e}")
    return None


def fetch_tpex_margin(date_slash: str) -> dict:
    url = f"https://www.tpex.org.tw/www/zh-tw/margin/balance?date={date_slash}&response=json"
    out: dict = {}
    try:
        d = fetch_json(url)
        summary = d["tables"][0]["summary"]
        r1 = summary[1]  # 融資金(仟元)
        prev_b = parse_num(r1[2])
        curr_b = parse_num(r1[6])
        if curr_b is not None:
            out["otcMarginBal"] = round(curr_b / 1e5, 2)
        if curr_b is not None and prev_b is not None:
            out["otcMarginDiff"] = round((curr_b - prev_b) / 1e5, 2)
    except Exception as e:
        print(f"[WARN] TPEx margin fetch failed for {date_slash}: {e}")
    return out


def main() -> None:
    now = dt.datetime.now(TZ)
    ts_str = now.strftime("%Y/%m/%d %H:%M")
    print(f"Running TWSE margin dashboard updater at {ts_str} Asia/Taipei")

    with open(DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Pull FMTQIK for current month (and previous month if near start of month)
    month_map = fetch_twse_month_fmtqik(now.strftime("%Y%m%d"))
    if now.day <= 7:
        prev_month = (now.replace(day=1) - dt.timedelta(days=1)).strftime("%Y%m%d")
        month_map.update(fetch_twse_month_fmtqik(prev_month))

    if not month_map:
        raise RuntimeError("TWSE FMTQIK returned no data at all (possible network/API block).")

    # Catch up any trading days in the last 10 calendar days missing or missing margin/inst
    existing_by_date = {r["date"]: r for r in data}
    cutoff = (now - dt.timedelta(days=10)).strftime("%Y/%m/%d")
    candidate_dates = sorted(d for d in month_map.keys() if d >= cutoff)
    updated_dates = []

    for date_slash in candidate_dates:
        yyyymmdd = date_slash.replace("/", "")
        ex = existing_by_date.get(date_slash)
        # Skip fully-populated official historical rows
        if ex and ex.get("isEst") is False and ex.get("marginDiff") not in (None, 0.0) and ex.get("instTotal") not in (None, 0.0):
            continue

        print(f"Fetching {date_slash} ...")
        inst = fetch_twse_inst(yyyymmdd)
        margin = fetch_twse_margin(yyyymmdd)
        otc_idx = fetch_tpex_index(date_slash)
        otc_m = fetch_tpex_margin(date_slash)
        taiex = month_map[date_slash]["taiex"]
        turnover = month_map[date_slash]["turnover"]

        # Find previous trading day before date_slash
        prior_rows = [r for r in data if r["date"] < date_slash]
        prev = prior_rows[-1] if prior_rows else data[-1]

        factor = (taiex / prev["taiex"]) if prev.get("taiex") else 1.0
        est_maint = round((prev.get("maintRatio") or 160.0) * factor, 2)
        est_exetf = round((prev.get("exEtfRatio") or 148.0) * factor, 2) if prev.get("exEtfRatio") else None
        otc_factor = (otc_idx / prev["otcIndex"]) if (otc_idx and prev.get("otcIndex")) else factor
        est_otc_ratio = round((prev.get("otcMaintRatio") or 155.0) * otc_factor, 2) if prev.get("otcMaintRatio") else None

        row = {
            "date": date_slash,
            "marginDiff": margin.get("marginDiff", 0.0),
            "marginBal": margin.get("marginBal", prev.get("marginBal")),
            "shortDiff": margin.get("shortDiff", 0),
            "shortBal": margin.get("shortBal", prev.get("shortBal")),
            "maintRatio": est_maint,
            "taiex": taiex,
            "foreign": inst.get("foreign", 0.0),
            "trust": inst.get("trust", 0.0),
            "dealer": inst.get("dealer", 0.0),
            "instTotal": inst.get("instTotal", 0.0),
            "exEtfBal": prev.get("exEtfBal"),
            "exEtfDiff": 0.0,
            "exEtfRatio": est_exetf,
            "otcIndex": otc_idx,
            "otcMarginBal": otc_m.get("otcMarginBal"),
            "otcMarginDiff": otc_m.get("otcMarginDiff"),
            "otcMaintRatio": est_otc_ratio,
            "otcShortBal": None,
            "foreignFutOI": None,
            "trustFutOI": None,
            "dealerFutOI": None,
            "instFutNetOI": None,
            "sblSellAmt": None,
            "basis": None,
            "isEst": True,
            "mtxRetail": None,
            "tmfRetail": None,
            "pcRatioVol": None,
            "pcRatioOI": None,
            "turnover": turnover,
            "usdTwd": None,
            "govBank": None,
            "dealerProp": inst.get("dealerProp"),
            "dealerHedge": inst.get("dealerHedge"),
            "upCnt": None,
            "dnCnt": None,
            "limitUp": None,
            "limitDown": None,
            "eventTag": None,
        }

        if ex:
            # Preserve verified manual/official ratio calibrations while filling missing margin/inst
            for k, v in row.items():
                if v is None:
                    continue
                if k in ("maintRatio", "exEtfRatio", "otcMaintRatio") and ex.get("isEst") is False:
                    continue
                if k in ("marginBal", "marginDiff", "shortBal", "shortDiff") and not margin:
                    continue
                if k in ("foreign", "trust", "dealer", "instTotal", "dealerProp", "dealerHedge") and not inst:
                    continue
                ex[k] = v
        else:
            data.append(row)
            existing_by_date[date_slash] = row
        updated_dates.append(date_slash)

    if not updated_dates:
        print("All recent trading days are already up to date.")
        return

    data.sort(key=lambda r: r["date"])
    data = data[-MAX_DAYS:]

    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    with open(HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()

    m = re.search(r"((?:let|const)\s+(?:rawData|RAW_DATA)\s*=\s*)(\[.*?\])(;)", html, re.S)
    if not m:
        raise RuntimeError("RAW_DATA marker not found in index.html")
    html = html[: m.start()] + m.group(1) + json.dumps(data, ensure_ascii=False) + m.group(3) + html[m.end() :]

    latest = data[-1]
    prev_last = data[-2] if len(data) >= 2 else latest
    chg = (latest["taiex"] - prev_last["taiex"]) if (latest.get("taiex") and prev_last.get("taiex")) else 0.0
    chg_pct = (chg / prev_last["taiex"] * 100) if prev_last.get("taiex") else 0.0

    html = re.sub(r"資料基準日 \d{4}/\d{2}/\d{2}", f"資料基準日 {latest['date']}", html)
    html = re.sub(
        r'(<strong id="last-updated-time"[^>]*>)[^<]*(</strong>)',
        rf"\g<1>{ts_str}\g<2>",
        html,
    )
    html = re.sub(
        r"\d{4}/\d{2}/\d{2} – \d{4}/\d{2}/\d{2}",
        f"{data[0]['date']} – {latest['date']}",
        html,
    )
    # Keep header banner badge synced with latest date
    html = re.sub(
        r'\d{2}/\d{2} 加權指數 [\d,]+\.\d{2} \([+-]?\d+\.\d+%\)',
        f"{latest['date'][5:]} 加權指數 {latest['taiex']:,.2f} ({chg_pct:+.2f}%)",
        html,
    )

    with open(HTML_PATH, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Updated {', '.join(updated_dates)} -> latest {latest['date']} ({len(data)} days) at {ts_str}")


if __name__ == "__main__":
    main()
