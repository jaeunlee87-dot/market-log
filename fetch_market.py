import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def fetch_json(url: str, timeout: int = 15):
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
    encoded = urllib.parse.quote(symbol)
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=5d&interval=1d"
    data = fetch_json(url)
    try:
        closes = data["chart"]["result"][0]["indicators"]["quote"][0]["close"]
        vals = [float(x) for x in closes if x is not None]
        return round(vals[-1], 2) if vals else None
    except Exception:
        return None


def _extract_gold_from_naver_json(obj) -> float | None:
    if isinstance(obj, dict):
        name_blob = " ".join(
            str(obj.get(k, "")) for k in ("name", "title", "itemName", "symbolName", "code", "key")
        ).lower()
        if any(tok in name_blob for tok in ("gold", "금", "krx", "1g")):
            for k in ("closePrice", "currentPrice", "price", "value", "last", "tradePrice"):
                v = obj.get(k)
                if v is not None:
                    digits = re.sub(r"[^0-9.]", "", str(v))
                    if digits:
                        try:
                            num = float(digits)
                            if num > 10000:
                                return round(num, 2)
                        except Exception:
                            pass
        for v in obj.values():
            found = _extract_gold_from_naver_json(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _extract_gold_from_naver_json(item)
            if found is not None:
                return found
    return None


def fetch_krx_gold_krw() -> float | None:
    # 1) 네이버 증권 marketindex JSON 우선 시도
    for api_url in (
        "https://api.stock.naver.com/marketindex/metals",
        "https://api.stock.naver.com/marketindex",
    ):
        data = fetch_json(api_url)
        val = _extract_gold_from_naver_json(data)
        if val is not None:
            return val

    # 2) 기존 HTML 파싱 시도
    for url in (
        "https://finance.naver.com/marketindex/goldDetail.nhn",
        "https://finance.naver.com/marketindex/",
    ):
        html = fetch_text(url)
        if not html:
            continue
        m = re.search(r'class="no_today"[^>]*>.*?<em[^>]*>(.*?)</em>', html, re.S)
        if m:
            digits = re.sub(r"[^0-9.]", "", re.sub(r"<[^>]+>", "", m.group(1)))
            if digits:
                try:
                    return round(float(digits), 2)
                except Exception:
                    pass

    # 3) 최후 폴백: 야후 금 선물
    return fetch_yahoo_close("GC=F")


def find_last_valid_value(records: dict, key: str, before_date: str):
    for dt in sorted(records.keys(), reverse=True):
        if dt >= before_date:
            continue
        val = records.get(dt, {}).get("indicators", {}).get(key)
        if val is not None:
            return val
    return None


def is_kr_market_open_window(now_kst: datetime) -> bool:
    if now_kst.weekday() >= 5:
        return False
    minutes = now_kst.hour * 60 + now_kst.minute
    return minutes >= 9 * 60


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    if OUT_PATH.exists():
        try:
            payload = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        except Exception:
            payload = {"records": {}}
    else:
        payload = {"records": {}}

    records = payload.setdefault("records", {})
    now_kst = datetime.now(KST)
    today_kst = now_kst.strftime("%Y-%m-%d")
    prev_indicators = records.get(today_kst, {}).get("indicators", {})

    kr_open = is_kr_market_open_window(now_kst)
    fetched = {
        "KOSPI": fetch_yahoo_close("^KS11") if kr_open else None,
        "KRW_USD": fetch_yahoo_close("KRW=X") if kr_open else None,
        "KRX_GOLD": fetch_krx_gold_krw() if kr_open else None,
        "SP500": fetch_yahoo_close("^GSPC"),
        "NASDAQ": fetch_yahoo_close("^IXIC"),
        "VIX": fetch_yahoo_close("^VIX"),
        "FG": fetch_cnn_fg(),
    }

    indicators = {}
    for k, val in fetched.items():
        if val is not None:
            indicators[k] = val
        elif prev_indicators.get(k) is not None:
            indicators[k] = prev_indicators[k]
        elif k == "KRX_GOLD":
            indicators[k] = find_last_valid_value(records, k, today_kst)
        else:
            indicators[k] = None

    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    records[today_kst] = {"indicators": indicators}
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
