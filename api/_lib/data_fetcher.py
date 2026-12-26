# -*- coding: utf-8 -*-
"""
야후 파이낸스(Yahoo Finance) 무료 일봉/주봉/월봉 시세 + 실시간 USD/KRW 환율 수집기 (v5)
- 대량 스캔(S&P 100 / 국내 50) 대응 스레드 안전 10분 캐시
- 외부 패키지 없이 Python 표준 라이브러리만 사용
"""
import csv
import datetime
import io
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
}

DEFAULT_WATCHLIST = [
    {"ticker": "005930.KS", "name": "삼성전자", "market": "KR"},
    {"ticker": "000660.KS", "name": "SK하이닉스", "market": "KR"},
    {"ticker": "NVDA", "name": "엔비디아", "market": "US"},
    {"ticker": "AMD", "name": "AMD", "market": "US"},
    {"ticker": "AVGO", "name": "브로드컴", "market": "US"},
    {"ticker": "MU", "name": "마이크론", "market": "US"},
    {"ticker": "AAPL", "name": "애플", "market": "US"},
    {"ticker": "SPY", "name": "S&P 500 (SPY)", "market": "US"},
    {"ticker": "QQQ", "name": "나스닥 100 (QQQ)", "market": "US"},
    {"ticker": "BTC-USD", "name": "비트코인", "market": "CRYPTO"},
]

KOREAN_NAME_MAP = {
    "삼성전자": ("005930.KS", "삼성전자", "KR"),
    "하이닉스": ("000660.KS", "SK하이닉스", "KR"),
    "sk하이닉스": ("000660.KS", "SK하이닉스", "KR"),
    "네이버": ("035420.KS", "NAVER", "KR"),
    "naver": ("035420.KS", "NAVER", "KR"),
    "카카오": ("035720.KS", "카카오", "KR"),
    "현대차": ("005380.KS", "현대차", "KR"),
    "기아": ("000270.KS", "기아", "KR"),
    "셀트리온": ("068270.KS", "셀트리온", "KR"),
    "lg에너지솔루션": ("373220.KS", "LG에너지솔루션", "KR"),
    "에코프로": ("086520.KQ", "에코프로", "KR"),
    "에코프로비엠": ("247540.KQ", "에코프로비엠", "KR"),
    "알테오젠": ("196170.KQ", "알테오젠", "KR"),
    "한미반도체": ("042700.KS", "한미반도체", "KR"),
    "두산에너빌리티": ("034020.KS", "두산에너빌리티", "KR"),
    "한화에어로스페이스": ("012450.KS", "한화에어로스페이스", "KR"),
    "현대로템": ("064350.KS", "현대로템", "KR"),
    "삼양식품": ("003230.KS", "삼양식품", "KR"),
    "엔비디아": ("NVDA", "엔비디아", "US"),
    "애플": ("AAPL", "애플", "US"),
    "테슬라": ("TSLA", "테슬라", "US"),
    "마이크로소프트": ("MSFT", "마이크로소프트", "US"),
    "구글": ("GOOGL", "알파벳(구글)", "US"),
    "아마존": ("AMZN", "아마존", "US"),
    "메타": ("META", "메타", "US"),
    "브로드컴": ("AVGO", "브로드컴", "US"),
    "마이크론": ("MU", "마이크론", "US"),
    "오라클": ("ORCL", "오라클", "US"),
    "팔란티어": ("PLTR", "팔란티어", "US"),
    "코히런트": ("COHR", "코히런트", "US"),
    "폼팩터": ("FORM", "폼팩터", "US"),
    "amd": ("AMD", "AMD", "US"),
    "비트코인": ("BTC-USD", "비트코인", "CRYPTO"),
    "이더리움": ("ETH-USD", "이더리움", "CRYPTO"),
    "솔라나": ("SOL-USD", "솔라나", "CRYPTO"),
}

_CACHE_LOCK = threading.Lock()
_FX_CACHE = {"rate": 1450.0, "ts": 0.0, "source": "fallback"}
_CHART_CACHE = {}  # key: (ticker, timeframe) -> {"data": ..., "ts": ...}


def _http_get_json(url, timeout=6):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def fetch_usd_krw_rate(force=False):
    """야후 파이낸스에서 최신 USD/KRW 환율 조회 (10분 캐시)"""
    now = time.time()
    with _CACHE_LOCK:
        if not force and (now - _FX_CACHE["ts"] < 600) and _FX_CACHE["source"] == "live":
            return _FX_CACHE["rate"], "live"

    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/KRW%3DX?range=5d&interval=1d"
        try:
            data = _http_get_json(url, timeout=5)
            res = data["chart"]["result"][0]
            price = res.get("meta", {}).get("regularMarketPrice")
            if not price:
                closes = [c for c in res["indicators"]["quote"][0].get("close", []) if c]
                if closes:
                    price = closes[-1]
            if price and 900 < float(price) < 2500:
                with _CACHE_LOCK:
                    _FX_CACHE["rate"] = round(float(price), 2)
                    _FX_CACHE["ts"] = now
                    _FX_CACHE["source"] = "live"
                    return _FX_CACHE["rate"], "live"
        except Exception:
            continue

    with _CACHE_LOCK:
        return _FX_CACHE["rate"], _FX_CACHE["source"]


def resolve_user_ticker(raw_input, custom_name=""):
    """사용자가 입력한 한글 종목명 또는 6자리 코드/영문 티커를 야후 티커로 변환"""
    q = raw_input.strip()
    if not q:
        return None
    key = q.lower().replace(" ", "")
    if key in KOREAN_NAME_MAP:
        t, nm, mk = KOREAN_NAME_MAP[key]
        return {"ticker": t, "name": custom_name.strip() or nm, "market": mk}

    if q.isdigit() and len(q) == 6:
        return {"ticker": f"{q}.KS", "name": custom_name.strip() or q, "market": "KR"}

    upper = q.upper()
    if upper.endswith(".KS") or upper.endswith(".KQ"):
        mk = "KR"
    elif upper.endswith("-USD"):
        mk = "CRYPTO"
    else:
        mk = "US"
    return {"ticker": upper, "name": custom_name.strip() or upper, "market": mk}


def fetch_yahoo_ohlcv(ticker, timeframe="1d", force=False, cache_ttl=600):
    """야후 파이낸스 v8 API에서 실제 일봉(2년)/주봉(5년)/월봉(10년) OHLCV 조회"""
    cache_key = (ticker, timeframe)
    now = time.time()
    if not force:
        with _CACHE_LOCK:
            cached = _CHART_CACHE.get(cache_key)
            if cached and (now - cached["ts"] < cache_ttl):
                return cached["data"]

    if timeframe == "1mo":
        rng, interval, min_bars = "10y", "1mo", 12
    elif timeframe == "1wk":
        rng, interval, min_bars = "5y", "1wk", 35
    else:
        rng, interval, min_bars = "2y", "1d", 35

    candidates = [ticker]
    if ticker.endswith(".KS"):
        candidates.append(ticker[:-3] + ".KQ")

    last_err = ""
    for cand in candidates:
        enc_c = urllib.parse.quote(cand, safe="")
        for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
            url = f"https://{host}/v8/finance/chart/{enc_c}?range={rng}&interval={interval}&includeAdjustedClose=true"
            try:
                payload = _http_get_json(url, timeout=6)
                results = payload.get("chart", {}).get("result")
                if not results:
                    continue
                res = results[0]
                meta = res.get("meta", {})
                ts_list = res.get("timestamp") or []
                quote = (res.get("indicators", {}).get("quote") or [{}])[0]
                opens = quote.get("open") or []
                highs = quote.get("high") or []
                lows = quote.get("low") or []
                closes = quote.get("close") or []
                vols = quote.get("volume") or []

                bars = []
                for idx in range(len(ts_list)):
                    o = opens[idx] if idx < len(opens) else None
                    h = highs[idx] if idx < len(highs) else None
                    l = lows[idx] if idx < len(lows) else None
                    c = closes[idx] if idx < len(closes) else None
                    v = vols[idx] if idx < len(vols) else 0
                    if None in (o, h, l, c):
                        continue
                    try:
                        fo, fh, fl, fc, fv = float(o), float(h), float(l), float(c), float(v or 0)
                    except Exception:
                        continue
                    if not (math.isfinite(fo) and math.isfinite(fh) and math.isfinite(fl) and math.isfinite(fc) and fc > 0):
                        continue
                    dt = datetime.datetime.fromtimestamp(ts_list[idx], tz=datetime.timezone.utc)
                    bars.append({
                        "date": dt.strftime("%Y-%m-%d"),
                        "open": fo,
                        "high": fh,
                        "low": fl,
                        "close": fc,
                        "volume": fv if math.isfinite(fv) else 0.0,
                    })

                if len(bars) >= min_bars:
                    currency = meta.get("currency", "KRW" if cand.endswith((".KS", ".KQ")) else "USD")
                    result_obj = {
                        "ticker": cand,
                        "currency": currency,
                        "source": "live",
                        "bars": bars,
                        "fetched_at": datetime.datetime.now().strftime("%H:%M:%S"),
                    }
                    with _CACHE_LOCK:
                        _CHART_CACHE[cache_key] = {"data": result_obj, "ts": now}
                    return result_obj
            except Exception as e:
                last_err = str(e)
                continue

    sample = generate_sample_ohlcv(ticker, timeframe)
    sample["error_note"] = last_err
    return sample


def generate_sample_ohlcv(ticker, timeframe="1d"):
    """오프라인 상태에서도 바로 체험할 수 있는 결정론적 샘플 생성"""
    seed = sum(ord(ch) * (idx + 1) for idx, ch in enumerate(ticker))

    def pseudo_rand(i):
        x = math.sin(seed * 0.13 + i * 12.9898) * 43758.5453
        return x - math.floor(x)

    n = 120 if timeframe == "1mo" else 260
    is_kr = ticker.endswith((".KS", ".KQ"))
    currency = "KRW" if is_kr else "USD"

    profiles = {
        "NVDA": ("entry_keltner", 132.0),
        "005930.KS": ("coil", 184000.0),
        "000660.KS": ("imminent", 215000.0),
        "AMD": ("imminent", 142.0),
        "AVGO": ("entry_keltner", 218.0),
        "MU": ("coil", 104.0),
        "AAPL": ("wait", 224.0),
        "SPY": ("rare_bottom", 565.0),
        "QQQ": ("imminent", 488.0),
        "BTC-USD": ("entry_keltner", 96500.0),
    }
    if ticker in profiles:
        mode, target_price = profiles[ticker]
    else:
        # 150종목 대량 스캔 오프라인 테스트 시 다양한 점수 분포 생성 (~20% 70점+)
        bucket = seed % 10
        if bucket in (0, 1):
            mode = "entry_keltner"
        elif bucket in (2, 3):
            mode = "imminent"
        elif bucket in (4, 5):
            mode = "coil"
        elif bucket == 6:
            mode = "rare_bottom"
        else:
            mode = "wait"
        target_price = (45000.0 + (seed % 25) * 12000.0) if is_kr else (55.0 + (seed % 30) * 14.0)

    bars = []
    today = datetime.date.today()
    step_days = 30 if timeframe == "1mo" else (7 if timeframe == "1wk" else 1)
    p = target_price * 0.85

    for idx in range(n):
        r = (pseudo_rand(idx) - 0.5) * 2.0
        vol_base = 12_000_000 if is_kr else 28_000_000

        if mode == "entry_keltner":
            if idx < n - 26:
                drift = 0.0007 + 0.005 * math.sin(idx * 0.08) + r * 0.007
                vol = vol_base * (0.85 + pseudo_rand(idx + 9) * 0.35)
            elif idx < n - 5:
                drift = 0.0003 + r * 0.0022
                vol = vol_base * 0.65
            else:
                drift = 0.016 + r * 0.004
                vol = vol_base * (1.75 + pseudo_rand(idx + 9) * 0.6)
        elif mode == "imminent":
            if idx < n - 55:
                drift = 0.001 + r * 0.009
                vol = vol_base * 0.9
            elif idx < n - 9:
                drift = -0.006 + r * 0.005
                vol = vol_base * 0.85
            else:
                drift = 0.0075 + r * 0.0035
                vol = vol_base * 1.25
        elif mode == "coil":
            if idx < n - 90:
                drift = 0.0015 + r * 0.010
                vol = vol_base * 1.0
            elif idx < n - 25:
                drift = -0.006 + r * 0.008
                vol = vol_base * 1.1
            else:
                drift = 0.001 + r * 0.0022
                vol = vol_base * 0.65
        elif mode == "rare_bottom":
            if idx < n - 22:
                drift = 0.0018 + r * 0.005
                vol = vol_base * 0.9
            else:
                drift = -0.0082 + r * 0.004
                vol = vol_base * 1.5
        else:
            if idx < n - 40:
                drift = 0.0012 + r * 0.008
                vol = vol_base * 0.95
            else:
                drift = -0.0045 + r * 0.006
                vol = vol_base * 0.8

        o = p * (1.0 + r * 0.0025)
        c = max(1.0, p * (1.0 + drift))
        hi = max(o, c) * (1.0 + abs(r) * 0.007 + 0.0018)
        lo = min(o, c) * (1.0 - abs(r) * 0.007 - 0.0018)
        p = c

        d = today - datetime.timedelta(days=(n - 1 - idx) * step_days)
        bars.append({
            "date": d.strftime("%Y-%m-%d"),
            "open": round(o, 2),
            "high": round(hi, 2),
            "low": round(lo, 2),
            "close": round(c, 2),
            "volume": round(vol),
        })

    scale = target_price / bars[-1]["close"]
    for b in bars:
        b["open"] = round(b["open"] * scale, 2)
        b["high"] = round(b["high"] * scale, 2)
        b["low"] = round(b["low"] * scale, 2)
        b["close"] = round(b["close"] * scale, 2)

    return {
        "ticker": ticker,
        "currency": currency,
        "source": "sample",
        "bars": bars,
        "fetched_at": datetime.datetime.now().strftime("%H:%M:%S"),
    }


def parse_csv_bars(csv_text):
    """사용자가 업로드/붙여넣기한 CSV(Date,Open,High,Low,Close,Volume) 파싱"""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV 헤더(Date,Open,High,Low,Close,Volume)를 찾을 수 없습니다.")

    col_map = {h.strip().lower(): h for h in reader.fieldnames}

    def pick(row, keys, default=0.0):
        for k in keys:
            if k in col_map:
                raw = str(row[col_map[k]]).replace(",", "").strip()
                if raw != "":
                    return raw
        return default

    bars = []
    for row in reader:
        dt = str(pick(row, ["date", "날짜", "time", "datetime"], "")).strip()
        try:
            o = float(pick(row, ["open", "시가"]))
            h = float(pick(row, ["high", "고가"]))
            l = float(pick(row, ["low", "저가"]))
            c = float(pick(row, ["close", "종가", "adj close"]))
            v = float(pick(row, ["volume", "거래량"], 0))
            if c > 0:
                bars.append({"date": dt or f"Bar-{len(bars)+1}", "open": o, "high": h, "low": l, "close": c, "volume": v})
        except Exception:
            continue

    if len(bars) < 35:
        raise ValueError(f"유효한 데이터가 {len(bars)}줄뿐입니다. 최소 35줄 이상의 일봉/주봉 데이터가 필요합니다.")
    return bars
