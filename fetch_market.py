import json
from datetime import datetime, timezone
from pathlib import Path
import urllib.request

OUT_PATH = Path("data/market_data.json")


def fetch_json(url: str, timeout: int = 15) -> dict | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def fetch_cnn_fg() -> int | None:
    data = fetch_json("https://production.dataviz.cnn.io/index/fearandgreed/graphdata")
    score = data.get("fear_and_greed", {}).get("score") if data else None
    return round(float(score)) if score is not None else None


def fetch_yahoo_close(symbol: str) -> float | None:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
    data = fetch_json(url)
    try:
        closes = data["chart"]["result"][0]["indicators"]["quote"][0]["close"]
        vals = [float(x) for x in closes if x is not None]
        return round(vals[-1], 2) if vals else None
    except Exception:
        return None


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    if OUT_PATH.exists():
        payload = json.loads(OUT_PATH.read_text(encoding="utf-8"))
    else:
        payload = {"records": {}}

    today_kst = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    indicators = {
        "KOSPI": fetch_yahoo_close("^KS11"),
        "KRW_USD": fetch_yahoo_close("KRW=X"),
        "KRX_GOLD": None,
        "SP500": fetch_yahoo_close("^GSPC"),
        "NASDAQ": fetch_yahoo_close("^IXIC"),
        "VIX": fetch_yahoo_close("^VIX"),
        "FG": fetch_cnn_fg(),
    }

    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    payload["records"].setdefault(today_kst, {"indicators": {}})
    payload["records"][today_kst]["indicators"] = indicators
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
