import json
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
}


def fetch_json(url: str, timeout: int = 15) -> dict | None:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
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
        "SP500": fetch_yahoo_close("^GSPC"),
        "NASDAQ": fetch_yahoo_close("^IXIC"),
        "VIX": fetch_yahoo_close("^VIX"),
    }

    indicators = {}
    for k, val in fetched.items():
        if val is not None:
            indicators[k] = val
        elif prev_indicators.get(k) is not None:
            indicators[k] = prev_indicators[k]
        else:
            indicators[k] = None

    # KRX_GOLD와 FG는 자동 수집하지 않고 수동 입력/기존 값만 보존
    for manual_key in ("KRX_GOLD", "FG"):
        indicators[manual_key] = prev_indicators.get(manual_key, None)

    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    records[today_kst] = {"indicators": indicators}
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
