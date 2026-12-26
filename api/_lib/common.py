# -*- coding: utf-8 -*-
"""
Vercel Python Serverless Functions 공용 유틸리티 (Mobile v3 / Core v5)
"""
import concurrent.futures
import json
import os
import sys

_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)

from data_fetcher import (
    DEFAULT_WATCHLIST,
    fetch_usd_krw_rate,
    fetch_yahoo_ohlcv,
    parse_csv_bars,
    resolve_user_ticker,
)
from indicators import DEFAULT_SETTINGS, analyze_bars
from universes import KR50_STOCKS, SP100_STOCKS, get_universe_stocks

APP_VERSION = "5.0-mobile"


def merge_settings(user_cfg):
    cfg = dict(DEFAULT_SETTINGS)
    if isinstance(user_cfg, dict):
        for k in DEFAULT_SETTINGS:
            if k in user_cfg and user_cfg[k] is not None:
                cfg[k] = user_cfg[k]
    return cfg


def get_effective_fx(settings, force=False):
    if settings.get("fx_mode") == "manual":
        try:
            val = float(settings.get("fx_manual", 1450.0))
            if 500 <= val <= 5000:
                return val, "manual"
        except Exception:
            pass
    return fetch_usd_krw_rate(force=force)


def analyze_one_item(item, timeframe, settings, fx_rate, force=False, include_chart=False, fast_scan=False):
    ticker = item["ticker"]
    mtf_bars = {}

    if fast_scan:
        fetched = fetch_yahoo_ohlcv(ticker, timeframe=timeframe, force=force, cache_ttl=600)
    elif include_chart:
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f_d = pool.submit(fetch_yahoo_ohlcv, ticker, "1d", force)
            f_w = pool.submit(fetch_yahoo_ohlcv, ticker, "1wk", force)
            f_m = pool.submit(fetch_yahoo_ohlcv, ticker, "1mo", force)
            res_d = f_d.result()
            res_w = f_w.result()
            res_m = f_m.result()
        fetched_map = {"1d": res_d, "1wk": res_w, "1mo": res_m}
        fetched = fetched_map.get(timeframe, res_d)
        mtf_bars = {"1d": res_d["bars"], "1wk": res_w["bars"], "1mo": res_m["bars"]}
    else:
        if timeframe == "1wk":
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f_w = pool.submit(fetch_yahoo_ohlcv, ticker, "1wk", force)
                f_d = pool.submit(fetch_yahoo_ohlcv, ticker, "1d", force)
                fetched = f_w.result()
                res_d = f_d.result()
            mtf_bars = {"1d": res_d["bars"], "1wk": fetched["bars"]}
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f_cur = pool.submit(fetch_yahoo_ohlcv, ticker, timeframe, force)
                f_w = pool.submit(fetch_yahoo_ohlcv, ticker, "1wk", force)
                fetched = f_cur.result()
                res_w = f_w.result()
            mtf_bars = {timeframe: fetched["bars"], "1wk": res_w["bars"]}

    res = analyze_bars(
        fetched["bars"],
        settings=settings,
        fx_rate=fx_rate,
        currency=fetched["currency"],
        timeframe=timeframe,
        mtf_bars=mtf_bars or None,
    )

    if fast_scan:
        targets = (res.get("sell_targets") or {}).get("targets") or []
        t1 = targets[0] if targets else {}
        return {
            "ticker": fetched["ticker"],
            "name": item.get("name") or ticker,
            "sector": item.get("sector", ""),
            "market": item.get("market") or ("KR" if fetched["currency"] == "KRW" else "US"),
            "universe": item.get("universe", "KR50" if fetched["currency"] == "KRW" else "SP100"),
            "source": fetched["source"],
            "price": res["latest"]["price"],
            "change_pct": res["latest"]["change_pct"],
            "pdi": res["latest"]["pdi"],
            "mdi": res["latest"]["mdi"],
            "adx": res["latest"]["adx"],
            "rsi": res["latest"]["rsi"],
            "score": res["score"],
            "grade": res["grade"],
            "pre_signals": res["pre_signals"][:3],
            "keltner_fired": bool(res["keltner_status"]["fired_up"]),
            "keltner_imminent": bool(res["keltner_status"]["imminent_up"]),
            "mtf_double": bool(res["mtf_confluence"]["has_double"]),
            "rare_bottom": bool(res["rare_bottom"]["active"]),
            "target1_price": t1.get("price"),
            "target1_pct": t1.get("pct"),
            "max_upside_pct": (res.get("sell_targets") or {}).get("max_upside_pct", 0),
        }

    out = {
        "ticker": fetched["ticker"],
        "orig_ticker": ticker,
        "name": item.get("name") or ticker,
        "sector": item.get("sector", ""),
        "market": item.get("market") or ("KR" if fetched["currency"] == "KRW" else "US"),
        "source": fetched["source"],
        "fetched_at": fetched.get("fetched_at", ""),
        "calc_ms": res["calc_ms"],
        "timeframe": timeframe,
        "unit_label": res["unit_label"],
        "soon_window": res["soon_window"],
        "fx_rate": res["fx_rate"],
        "orig_currency": res["orig_currency"],
        "latest": res["latest"],
        "score": res["score"],
        "grade": res["grade"],
        "pre_signals": res["pre_signals"],
        "mtf_confluence": res["mtf_confluence"],
        "weekly_legend": res["weekly_legend"],
        "keltner_status": res["keltner_status"],
        "rare_bottom": res["rare_bottom"],
        "axes": res["axes"],
        "sell_targets": res["sell_targets"],
    }
    if include_chart:
        out["chart"] = res["chart"]
    return out


def read_json_body(req_handler):
    try:
        length = int(req_handler.headers.get("Content-Length", "0"))
    except Exception:
        length = 0
    if length <= 0:
        return {}
    raw = req_handler.rfile.read(length).decode("utf-8", errors="replace")
    if not raw.strip():
        return {}
    return json.loads(raw)


def send_json(req_handler, obj, status=200):
    try:
        body = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except ValueError:
        body = (
            json.dumps(obj, ensure_ascii=False)
            .replace("NaN", "null")
            .replace("Infinity", "null")
            .encode("utf-8")
        )
    req_handler.send_response(status)
    req_handler.send_header("Content-Type", "application/json; charset=utf-8")
    req_handler.send_header("Content-Length", str(len(body)))
    req_handler.send_header("Cache-Control", "no-store")
    req_handler.send_header("Access-Control-Allow-Origin", "*")
    req_handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    req_handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    req_handler.end_headers()
    req_handler.wfile.write(body)


def send_options(req_handler):
    req_handler.send_response(204)
    req_handler.send_header("Access-Control-Allow-Origin", "*")
    req_handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    req_handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    req_handler.end_headers()
