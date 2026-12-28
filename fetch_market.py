import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
import urllib.request

OUT_PATH = Path("data/market_data.json")
KST = timezone(timedelta(hours=9))

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/html,*/*",
    "Referer": "https://finance.naver.com/",
}


def fetch_text(url: str, timeout: int = 15) -> str | None:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            for enc in ("utf-8", "euc-kr", "cp949"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="ignore")
    except Exception:
        return None


def fetch_json(url: str, timeout: int = 15) -> dict | None:
    text = fetch_text(url, timeout=timeout)
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def fetch_cnn_fg() -> int | None:
    data = fetch_json("https://production.dataviz.cnn.io/index/fearandgreed/graphdata")
    if not isinstance(data, dict):
        return None
    score = data.get("fear_and_greed", {}).get("score")
    if score is None:
        return None
    try:
        return round(float(score))
    except Exception:
        return None


def fetch_yahoo_close(symbol: str) -> float | None:
    encoded = urllib.parse.quote(symbol) if "urllib.parse" in globals() else symbol.replace("=", "%3D").replace("^", "%5E")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=5d&interval=1d"
    data = fetch_json(url)
    try:
        closes = data["chart"]["result"][0]["indicators"]["quote"][0]["close"]
        vals = [float(x) for x in closes if x is not None]
        return round(vals[-1], 2) if vals else None
    except Exception:
        return None


def fetch_krx_gold_krw() -> float | None:
    # 네이버 금융 금시세 페이지(1g 기준) 파싱 시도
    html = fetch_text("https://finance.naver.com/marketindex/goldDetail.nhn")
    if html:
        m = re.search(r'class="no_today"[^>]*>.*?<em[^>]*>(.*?)</em>', html, re.S)
        if m:
            digits = re.sub(r"[^0-9.]", "", re.sub(r"<[^>]+>", "", m.group(1)))
            if digits:
                try:
                    return round(float(digits), 2)
                except Exception:
                    pass
    # 폴백: 야후 금 선물(USD/oz)
    return fetch_yahoo_close("GC=F")


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    if OUT_PATH.exists():
        try:
            payload = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        except Exception:
            payload = {"records": {}}
    else:
        payload = {"records": {}}

    payload.setdefault("records", {})
    today_kst = datetime.now(KST).strftime("%Y-%m-%d")
    prev_indicators = payload["records"].get(today_kst, {}).get("indicators", {})

    fetched = {
        "KOSPI": fetch_yahoo_close("^KS11"),
        "KRW_USD": fetch_yahoo_close("KRW=X"),
        "KRX_GOLD": fetch_krx_gold_krw(),
        "SP500": fetch_yahoo_close("^GSPC"),
        "NASDAQ": fetch_yahoo_close("^IXIC"),
        "VIX": fetch_yahoo_close("^VIX"),
        "FG": fetch_cnn_fg(),
    }

    indicators = {}
    for k, val in fetched.items():
        indicators[k] = val if val is not None else prev_indicators.get(k)

    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    payload["records"][today_kst] = {"indicators": indicators}
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
