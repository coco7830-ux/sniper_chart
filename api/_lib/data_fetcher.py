# -*- coding: utf-8 -*-
"""
실제 시세 전용 데이터 수집기 & 실시간 자동완성 검색 엔진 (v6)
- 환각/가짜(샘플) 데이터 반환을 원천 삭제했습니다. 실제 시세를 못 받으면 명확히 오류를 알립니다.
- 한국 주식(.KS/.KQ): 네이버 금융 실제 일/주/월봉(fchart) 1차 + 야후 파이낸스 2차 자동 백업
- 미국 주식/코인: 야후 파이낸스 v8 (429 재시도 포함)
- 자동완성 검색: 내장 277종목 사전 + 네이버 금융 실시간 자동완성 + 야후 검색 통합
"""
import csv
import datetime
import io
import json
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from stock_catalog import CATALOG_BY_TICKER, STOCK_CATALOG, search_local_catalog


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,text/xml,*/*",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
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

_CACHE_LOCK = threading.Lock()
_FX_CACHE = {"rate": 1450.0, "ts": 0.0, "source": "fallback"}
_CHART_CACHE = {}   # (ticker, timeframe) -> {"data": ..., "ts": ...}
_SEARCH_CACHE = {}  # query_lower -> {"items": ..., "ts": ...}


def _http_get_text(url, timeout=6, encoding="utf-8"):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        try:
            return raw.decode(encoding)
        except Exception:
            return raw.decode("utf-8", errors="replace")


def _http_get_json(url, timeout=6):
    txt = _http_get_text(url, timeout=timeout, encoding="utf-8")
    return json.loads(txt)


def _has_hangul(text):
    return any((0xAC00 <= ord(c) <= 0xD7A3) or (0x3131 <= ord(c) <= 0x3163) for c in text)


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


def _search_naver_autocomplete(query, limit=10):
    """네이버 증권 실시간 자동완성 API (코스피·코스닥 전 종목 + 해외주식 지원)"""
    enc = urllib.parse.quote(query)
    url = f"https://ac.stock.naver.com/ac?q={enc}&target=stock"
    try:
        data = _http_get_json(url, timeout=3.5)
        raw_items = data.get("items") or []
        out = []
        for it in raw_items:
            code = str(it.get("code") or "").strip()
            name = str(it.get("name") or "").strip()
            type_code = str(it.get("typeCode") or "").upper()
            nation = str(it.get("nationCode") or "").upper()
            reuters = str(it.get("reutersCode") or "").strip()
            if not code or not name:
                continue

            if nation == "KOR" or (code.isdigit() and len(code) == 6):
                if "KOSDAQ" in type_code:
                    ticker = f"{code}.KQ"
                    exch = "코스닥"
                else:
                    ticker = f"{code}.KS"
                    exch = "코스피"
                out.append({
                    "ticker": ticker,
                    "name": name,
                    "market": "KR",
                    "exchange": exch,
                    "sector": it.get("typeName") or exch,
                })
            elif nation == "USA" or type_code in ("NASDAQ", "NYSE", "AMEX", "NYSEARCA"):
                us_tk = reuters.split(".")[0] if reuters else code
                us_tk = us_tk.upper()
                if us_tk:
                    out.append({
                        "ticker": us_tk,
                        "name": name,
                        "market": "US",
                        "exchange": type_code or "미국",
                        "sector": "미국주식",
                    })
            if len(out) >= limit:
                break
        return out
    except Exception:
        return []


def _search_yahoo_autocomplete(query, limit=8):
    """야후 파이낸스 실시간 종목 검색 (영문 티커·해외주식·ETF·코인 보강)"""
    enc = urllib.parse.quote(query)
    url = f"https://query1.finance.yahoo.com/v1/finance/search?q={enc}&quotesCount={limit}&newsCount=0"
    try:
        data = _http_get_json(url, timeout=3.5)
        quotes = data.get("quotes") or []
        out = []
        for q in quotes:
            sym = str(q.get("symbol") or "").strip()
            qtype = str(q.get("quoteType") or "").upper()
            if not sym or qtype not in ("EQUITY", "ETF", "CRYPTOCURRENCY", "INDEX"):
                continue
            nm = str(q.get("shortname") or q.get("longname") or sym).strip()
            if sym.endswith(".KS"):
                mk, ex = "KR", "코스피"
            elif sym.endswith(".KQ"):
                mk, ex = "KR", "코스닥"
            elif qtype == "CRYPTOCURRENCY" or sym.endswith("-USD"):
                mk, ex = "CRYPTO", "코인"
            else:
                mk, ex = "US", str(q.get("exchDisp") or "미국")
            out.append({
                "ticker": sym,
                "name": nm,
                "market": mk,
                "exchange": ex,
                "sector": str(q.get("sectorDisp") or qtype),
            })
        return out
    except Exception:
        return []


def search_stocks_live(query, limit=12):
    """
    네이버 스타일 실시간 자동완성 검색:
    1) 내장 277종목 사전(초성·부분일치·정확일치 최우선)
    2) 네이버 증권 실시간 자동완성 (코스피·코스닥 전체 2,700+ 종목)
    3) 야후 파이낸스 검색 (영문/미국주식/ETF)
    """
    q_raw = (query or "").strip()
    if not q_raw:
        return []
    cache_key = q_raw.lower()
    now = time.time()
    with _CACHE_LOCK:
        cached = _SEARCH_CACHE.get(cache_key)
        if cached and (now - cached["ts"] < 300):
            return cached["items"][:limit]

    local_hits = search_local_catalog(q_raw, limit=limit)

    # 실시간 검색 보강 (로컬 결과가 충분하지 않거나 한글/영문 일반 검색일 때)
    naver_hits = _search_naver_autocomplete(q_raw, limit=10)
    yahoo_hits = []
    if not _has_hangul(q_raw):
        yahoo_hits = _search_yahoo_autocomplete(q_raw, limit=8)

    # 티커 기준 중복 제거 (로컬 검증 한글명 우선 -> 네이버 공식 한글명 -> 야후)
    merged = []
    seen = set()
    for src_list in (local_hits, naver_hits, yahoo_hits):
        for it in src_list:
            tk_key = it["ticker"].upper()
            if tk_key in seen:
                continue
            seen.add(tk_key)
            # 내장 사전에 검증된 한글 이름이 있으면 보정
            if tk_key in CATALOG_BY_TICKER:
                cat = CATALOG_BY_TICKER[tk_key]
                it = {
                    "ticker": cat["ticker"],
                    "name": cat["name"],
                    "market": cat["market"],
                    "exchange": cat["exchange"],
                    "sector": cat["sector"],
                }
            merged.append(it)
            if len(merged) >= limit:
                break
        if len(merged) >= limit:
            break

    with _CACHE_LOCK:
        if len(_SEARCH_CACHE) > 200:
            _SEARCH_CACHE.clear()
        _SEARCH_CACHE[cache_key] = {"items": merged, "ts": now}

    return merged[:limit]


def resolve_user_ticker(raw_input, custom_name=""):
    """
    사용자 입력을 실제 거래되는 공식 티커로 엄격히 변환합니다.
    - 'LG' -> 003550.KS (한국 LG 지주사 정확 매칭)
    - '효성중공' / '효성중공업' -> 298040.KS (효성중공업 정확 매칭)
    - '신세계' -> 004170.KS (신세계 정확 매칭)
    - 존재하지 않는 한글 문자열은 절대 가짜 미국 티커로 만들지 않고 오류를 발생시킵니다.
    """
    q = (raw_input or "").strip()
    if not q:
        raise ValueError("종목명 또는 티커를 입력해 주세요.")

    upper = q.upper()

    # 1) 이미 정확한 거래소 접미사 티커(.KS / .KQ / -USD) 또는 사전 정확 일치 티커
    if upper in CATALOG_BY_TICKER:
        cat = CATALOG_BY_TICKER[upper]
        return {
            "ticker": cat["ticker"],
            "name": custom_name.strip() or cat["name"],
            "market": cat["market"],
            "exchange": cat["exchange"],
        }

    if upper.endswith(".KS") or upper.endswith(".KQ"):
        return {
            "ticker": upper,
            "name": custom_name.strip() or upper,
            "market": "KR",
            "exchange": "코스닥" if upper.endswith(".KQ") else "코스피",
        }

    if upper.endswith("-USD"):
        return {
            "ticker": upper,
            "name": custom_name.strip() or upper,
            "market": "CRYPTO",
            "exchange": "코인",
        }

    # 2) 6자리 한국 종목코드 직접 입력 (예: 298040)
    if q.isdigit() and len(q) == 6:
        for suf, ex in ((".KS", "코스피"), (".KQ", "코스닥")):
            if f"{q}{suf}" in CATALOG_BY_TICKER:
                cat = CATALOG_BY_TICKER[f"{q}{suf}"]
                return {
                    "ticker": cat["ticker"],
                    "name": custom_name.strip() or cat["name"],
                    "market": "KR",
                    "exchange": cat["exchange"],
                }
        # 네이버 자동완성으로 코스피/코스닥 및 종목명 정확 조회
        live_hits = _search_naver_autocomplete(q, limit=3)
        for h in live_hits:
            if h["ticker"].startswith(q + "."):
                return {
                    "ticker": h["ticker"],
                    "name": custom_name.strip() or h["name"],
                    "market": "KR",
                    "exchange": h["exchange"],
                }
        return {"ticker": f"{q}.KS", "name": custom_name.strip() or q, "market": "KR", "exchange": "코스피"}

    # 3) 통합 검색(로컬 사전 + 네이버 실시간 + 야후 실시간)으로 정확 매칭
    hits = search_stocks_live(q, limit=8)
    if hits:
        best = hits[0]
        return {
            "ticker": best["ticker"],
            "name": custom_name.strip() or best["name"],
            "market": best["market"],
            "exchange": best.get("exchange", ""),
        }

    # 4) 한글이 섞여 있는데 검색 결과가 없으면 절대 가짜 티커로 넘기지 않음!
    if _has_hangul(q):
        raise ValueError(f"'{q}' 종목을 찾지 못했습니다. 검색창 아래 자동완성 목록에서 정확한 종목을 선택하거나 6자리 종목코드를 입력해 주세요.")

    # 5) 순수 영문/숫자 티커 형식(예: PLTR, BRK-B)이면 그대로 실제 야후 조회 시도 (없으면 fetch에서 명확히 오류)
    if re.match(r"^[A-Z0-9\.\-\^]{1,12}$", upper):
        return {"ticker": upper, "name": custom_name.strip() or upper, "market": "US", "exchange": "미국"}

    raise ValueError(f"'{q}'은(는) 올바른 종목명 또는 티커 형식이 아닙니다.")


def _fetch_naver_kr_ohlcv(ticker, timeframe="1d"):
    """
    한국 주식(.KS/.KQ) 전용 네이버 금융 실제 OHLCV 조회 (fchart XML API)
    - 야후 429 제한 없이 빠르고 정확한 한국 원화 시세 제공
    """
    code6 = ticker.split(".")[0].strip()
    if not (code6.isdigit() and len(code6) == 6):
        return None

    if timeframe == "1mo":
        tf_param, count, min_bars = "month", 120, 12
    elif timeframe == "1wk":
        tf_param, count, min_bars = "week", 260, 35
    else:
        tf_param, count, min_bars = "day", 500, 35

    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code6}&timeframe={tf_param}&count={count}&requestType=0"
    try:
        xml_txt = _http_get_text(url, timeout=6, encoding="euc-kr")
        items = re.findall(r'data="([^"]+)"', xml_txt)
        if not items:
            root = ET.fromstring(xml_txt)
            items = [el.attrib.get("data", "") for el in root.iter("item") if el.attrib.get("data")]

        bars = []
        for raw in items:
            parts = raw.split("|")
            if len(parts) < 6:
                continue
            d_raw = parts[0].strip()
            if len(d_raw) != 8 or not d_raw.isdigit():
                continue
            try:
                o = float(parts[1])
                h = float(parts[2])
                l = float(parts[3])
                c = float(parts[4])
                v = float(parts[5] or 0)
            except Exception:
                continue
            if c <= 0 or not math.isfinite(c):
                continue
            # 거래정지 등으로 시가/고가/저가가 0인 날은 종가로 보정
            if o <= 0:
                o = c
            if h <= 0:
                h = max(o, c)
            if l <= 0:
                l = min(o, c)
            bars.append({
                "date": f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}",
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": v if math.isfinite(v) else 0.0,
            })

        if len(bars) >= min_bars:
            return {
                "ticker": ticker,
                "currency": "KRW",
                "source": "naver",
                "bars": bars,
                "fetched_at": datetime.datetime.now().strftime("%H:%M:%S"),
            }
    except Exception:
        return None
    return None


def _aggregate_hourly_to_4h(hourly_rows, ticker, gmtoffset_sec=0, extended=False):
    """
    야후 1시간봉(60m) 실제 데이터를 240분봉(4시간봉)으로 정확히 집계합니다.
    - 미국주식 + 프리·애프터 포함(extended=True):
      현지 동부시각(EST/EDT) 4시간 블록(04~08 / 08~12 / 12~16 / 16~20시) 기준으로 하루 4봉 집계
      (= 한국시각 18:00 / 22:00 / 02:00 / 06:00 — 토스증권 240분봉과 동일한 4시간 리듬!)
    - 코인(-USD, 24시간): UTC 4시간 블록(00/04/08/12/16/20시)
    - 한국주식 / 정규장 전용: 거래소 현지 날짜별 장 시작부터 4시간씩 묶음 (국내 09:00 / 13:00)
    """
    if not hourly_rows:
        return []

    hourly_rows.sort(key=lambda r: r["ts"])
    kst_tz = datetime.timezone(datetime.timedelta(hours=9))
    is_crypto = ticker.upper().endswith("-USD")
    is_kr = ticker.upper().endswith((".KS", ".KQ"))

    buckets = []
    if is_crypto:
        grouped = {}
        order = []
        for r in hourly_rows:
            utc_dt = datetime.datetime.fromtimestamp(r["ts"], tz=datetime.timezone.utc)
            key = (utc_dt.year, utc_dt.month, utc_dt.day, utc_dt.hour // 4)
            if key not in grouped:
                grouped[key] = []
                order.append(key)
            grouped[key].append(r)
        buckets = [grouped[k] for k in order]
    elif extended and not is_kr:
        # 미국 프리·애프터 포함: 현지시각(EST/EDT) 4시간 블록 (04:00, 08:00, 12:00, 16:00) -> 하루 4봉!
        exch_tz = datetime.timezone(datetime.timedelta(seconds=int(gmtoffset_sec or -18000)))
        grouped = {}
        order = []
        for r in hourly_rows:
            local_dt = datetime.datetime.fromtimestamp(r["ts"], tz=exch_tz)
            slot = local_dt.hour // 4  # 04~07->1, 08~11->2, 12~15->3, 16~19->4
            key = (local_dt.year, local_dt.month, local_dt.day, slot)
            if key not in grouped:
                grouped[key] = []
                order.append(key)
            grouped[key].append(r)
        buckets = [grouped[k] for k in order]
    else:
        exch_tz = datetime.timezone(datetime.timedelta(seconds=int(gmtoffset_sec or 0)))
        by_day = {}
        day_order = []
        for r in hourly_rows:
            local_dt = datetime.datetime.fromtimestamp(r["ts"], tz=exch_tz)
            day_key = local_dt.strftime("%Y-%m-%d")
            if day_key not in by_day:
                by_day[day_key] = []
                day_order.append(day_key)
            by_day[day_key].append(r)

        for dk in day_order:
            day_rows = by_day[dk]
            for start_i in range(0, len(day_rows), 4):
                chunk = day_rows[start_i:start_i + 4]
                if chunk:
                    buckets.append(chunk)

    out_bars = []
    for chunk in buckets:
        first_ts = chunk[0]["ts"]
        kst_dt = datetime.datetime.fromtimestamp(first_ts, tz=kst_tz)
        out_bars.append({
            "date": kst_dt.strftime("%Y-%m-%d %H:%M"),
            "open": chunk[0]["open"],
            "high": max(x["high"] for x in chunk),
            "low": min(x["low"] for x in chunk),
            "close": chunk[-1]["close"],
            "volume": sum(x["volume"] for x in chunk),
        })
    return out_bars


def _fetch_yahoo_direct(ticker, timeframe="1d"):
    """야후 파이낸스 v8 실제 시세 조회 (미국 4h는 프리·애프터마켓 포함 최우선 조회!)"""
    is_4h = (timeframe == "4h")
    is_kr = ticker.upper().endswith((".KS", ".KQ"))
    is_crypto = ticker.upper().endswith("-USD")

    if is_4h:
        if not is_kr and not is_crypto:
            # 미국주식: 프리·애프터마켓 포함(includePrePost=true) 최우선 -> 하루 4봉으로 토스 240분봉에 밀착!
            range_plans = [
                ("1y", "60m", 60, True),
                ("6mo", "60m", 60, True),
                ("60d", "60m", 60, True),
                ("730d", "60m", 35, False),
                ("1y", "60m", 35, False),
            ]
        else:
            range_plans = [
                ("730d", "60m", 35, False),
                ("1y", "60m", 35, False),
                ("6mo", "60m", 35, False),
            ]
    elif timeframe == "1mo":
        range_plans = [("10y", "1mo", 12, False)]
    elif timeframe == "1wk":
        range_plans = [("5y", "1wk", 35, False)]
    else:
        range_plans = [("2y", "1d", 35, False)]

    candidates = [ticker]
    if ticker.endswith(".KS"):
        candidates.append(ticker[:-3] + ".KQ")

    last_err = ""
    for cand in candidates:
        enc_c = urllib.parse.quote(cand, safe="")
        for rng, interval, min_bars, use_prepost in range_plans:
            pre_param = "&includePrePost=true" if use_prepost else ""
            for attempt in range(2):
                host = "query1.finance.yahoo.com" if attempt == 0 else "query2.finance.yahoo.com"
                url = f"https://{host}/v8/finance/chart/{enc_c}?range={rng}&interval={interval}&includeAdjustedClose=true{pre_param}"
                try:
                    payload = _http_get_json(url, timeout=8 if is_4h else 6)
                    results = payload.get("chart", {}).get("result")
                    if not results:
                        err_obj = payload.get("chart", {}).get("error")
                        if err_obj:
                            last_err = str(err_obj.get("description") or err_obj)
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

                    session_mode = "regular"
                    if is_4h:
                        hourly_rows = []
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
                            hourly_rows.append({
                                "ts": int(ts_list[idx]),
                                "open": fo,
                                "high": fh,
                                "low": fl,
                                "close": fc,
                                "volume": fv if math.isfinite(fv) else 0.0,
                            })
                        default_off = 32400 if cand.endswith((".KS", ".KQ")) else (0 if cand.endswith("-USD") else -18000)
                        gmtoff = meta.get("gmtoffset", default_off)
                        bars = _aggregate_hourly_to_4h(hourly_rows, cand, gmtoffset_sec=gmtoff, extended=use_prepost)
                        # 실제로 프리·애프터 봉(하루 3봉 이상)이 들어왔는지 검증
                        if use_prepost and len(bars) >= min_bars:
                            unique_days = len({b["date"][:10] for b in bars[-40:]})
                            avg_bpd = len(bars[-40:]) / max(1, unique_days)
                            session_mode = "extended" if avg_bpd >= 2.8 else "regular"
                    else:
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
                        return {
                            "ticker": cand,
                            "currency": currency,
                            "source": "yahoo",
                            "session_mode": session_mode,
                            "bars": bars,
                            "fetched_at": datetime.datetime.now().strftime("%H:%M:%S"),
                        }, ""
                except urllib.error.HTTPError as he:
                    last_err = f"HTTP {he.code}"
                    if he.code == 429:
                        time.sleep(0.45)
                    continue
                except Exception as e:
                    last_err = str(e)
                    continue

    return None, last_err


def fetch_yahoo_ohlcv(ticker, timeframe="1d", force=False, cache_ttl=600):
    """
    실제 시세 조회 통합 함수 (환각/가짜 샘플 생성 절대 금지!)
    - 240분봉(4h): 미국주식은 프리·애프터 포함 60분봉(하루 4봉) 최우선 집계
    - 한국 주식(.KS/.KQ) 일/주/월봉: 네이버 금융(1차) -> 야후 파이낸스(2차)
    - 미국/해외/코인 일/주/월봉: 야후 파이낸스(1차)
    """
    eff_ttl = min(cache_ttl, 300) if timeframe == "4h" else cache_ttl
    cache_key = (ticker.upper(), timeframe)
    now = time.time()
    if not force:
        with _CACHE_LOCK:
            cached = _CHART_CACHE.get(cache_key)
            if cached and (now - cached["ts"] < eff_ttl):
                return cached["data"]

    is_kr = ticker.upper().endswith((".KS", ".KQ"))
    result_obj = None
    last_err = ""

    if timeframe == "4h":
        result_obj, last_err = _fetch_yahoo_direct(ticker, timeframe="4h")
    elif is_kr:
        result_obj = _fetch_naver_kr_ohlcv(ticker, timeframe=timeframe)
        if result_obj is None:
            result_obj, last_err = _fetch_yahoo_direct(ticker, timeframe=timeframe)
    else:
        result_obj, last_err = _fetch_yahoo_direct(ticker, timeframe=timeframe)

    if result_obj is not None:
        result_obj.setdefault("session_mode", "regular")
        with _CACHE_LOCK:
            _CHART_CACHE[cache_key] = {"data": result_obj, "ts": now}
        return result_obj

    tf_note = " 240분봉" if timeframe == "4h" else ""
    raise RuntimeError(
        f"'{ticker}'의{tf_note} 실제 시세를 불러오지 못했습니다. "
        f"자동완성 목록에서 정확한 종목을 선택했는지 또는 인터넷 연결을 확인해 주세요."
        + (f" ({last_err})" if last_err else "")
    )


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
