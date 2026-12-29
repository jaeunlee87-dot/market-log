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
}


def fetch_text(url: str, timeout: int = 15) -> str | None:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return None


def fetch_json(url: str, timeout: int = 15) -> dict | None:
    raw = fetch_text(url, timeout=timeout)
    if not raw:
        return None
    try:
        return json.loads(raw)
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


def fetch_naver_fx_usd_krw() -> float | None:
    """서울외환시장/국내 포털 고시 환율 보조 파서(실패 시 None 반환)."""
    urls = [
        "https://m.stock.naver.com/marketindex/FX_USDKRW",
        "https://finance.naver.com/marketindex/exchangeDetail.naver?marketindexCd=FX_USDKRW",
    ]
    for url in urls:
        html = fetch_text(url)
        if not html:
            continue
        patterns = [
            r'"closePrice"\s*:\s*"([0-9,]+(?:\.[0-9]+)?)"',
            r'class="no_today"[^>]*>.*?<span class="blind">([0-9,]+(?:\.[0-9]+)?)</span>',
        ]
        for pat in patterns:
            m = re.search(pat, html, flags=re.S)
            if m:
                try:
                    return round(float(m.group(1).replace(",", "")), 2)
                except ValueError:
                    pass
    return None


def is_kr_market_open_window(now_kst: datetime) -> bool:
    if now_kst.weekday() >= 5:
        return False
    minutes = now_kst.hour * 60 + now_kst.minute
    return minutes >= 9 * 60


def is_after_kr_fx_close(now_kst: datetime) -> bool:
    if now_kst.weekday() >= 5:
        return False
    minutes = now_kst.hour * 60 + now_kst.minute
    return minutes >= 15 * 60 + 30


def fetch_krw_usd_330(
    now_kst: datetime,
    prev_val: float | None,
    fx_meta: dict,
) -> float | None:
    today_str = now_kst.strftime("%Y-%m-%d")

    # 이미 당일 15:30 이후 확정값이 기록되어 있으면 야간/재실행으로 덮어쓰지 않음
    if (
        prev_val is not None
        and fx_meta.get("fixed_date") == today_str
        and fx_meta.get("fixed_after_1530") is True
    ):
        return prev_val

    after_close = is_after_kr_fx_close(now_kst)

    # 15:30 이후에는 국내 환율 피드를 먼저 시도하고, 안 되면 야후 KRW=X로 보완
    if after_close:
        val = fetch_naver_fx_usd_krw()
        if val is None:
            val = fetch_yahoo_close("KRW=X")
        if val is not None:
            fx_meta["fixed_date"] = today_str
            fx_meta["fixed_after_1530"] = True
            fx_meta["fixed_at_kst"] = now_kst.strftime("%Y-%m-%d %H:%M:%S")
            return val
        return prev_val

    # 15:30 이전에는 장중 참고값만 갱신 (확정 플래그는 False 유지)
    if is_kr_market_open_window(now_kst):
        val = fetch_yahoo_close("KRW=X")
        if val is not None:
            return val
    return prev_val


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
    fx_meta = payload.setdefault("fx_usd_krw_meta", {})

    now_kst = datetime.now(KST)
    today_kst = now_kst.strftime("%Y-%m-%d")
    prev_indicators = records.get(today_kst, {}).get("indicators", {})

    kr_open = is_kr_market_open_window(now_kst)
    fetched = {
        "KOSPI": fetch_yahoo_close("^KS11") if kr_open else None,
        "KRW_USD": fetch_krw_usd_330(now_kst, prev_indicators.get("KRW_USD"), fx_meta),
        "SP500": fetch_yahoo_close("^GSPC"),
        "NASDAQ": fetch_yahoo_close("^IXIC"),
        "VIX": fetch_yahoo_close("^VIX"),
    }

    indicators = {}
    for k, val in fetched.items():
        if k == "KRW_USD":
            indicators[k] = val
        elif val is not None:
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
    OUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
