# -*- coding: utf-8 -*-
"""
Vercel 통합 Python 엔트리포인트 (api/index.py — Mobile v3 / Core v5)
- /api/ping, /api/state, /api/stock, /api/resolve, /api/csv
- /api/scan_batch: Vercel 무료 서버리스 환경에서 타임아웃 없이 S&P 100 + 국내 50(총 150종목)을
  10종목 단위 고속 병렬 배치로 스캔하는 전용 엔드포인트
"""
import concurrent.futures
import os
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler

_API_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.dirname(_API_DIR)
_PUBLIC_DIR = os.path.join(_ROOT_DIR, "public")

if _API_DIR not in sys.path:
    sys.path.insert(0, _API_DIR)

from _lib.common import (
    APP_VERSION,
    CATALOG_BY_TICKER,
    DEFAULT_WATCHLIST,
    KR50_STOCKS,
    SP100_STOCKS,
    analyze_bars,
    analyze_one_item,
    get_effective_fx,
    get_universe_stocks,
    merge_settings,
    parse_csv_bars,
    read_json_body,
    resolve_user_ticker,
    search_stocks_live,
    send_json,
    send_options,
)


def _extract_route(raw_path):
    parsed = urllib.parse.urlparse(raw_path)
    qs = urllib.parse.parse_qs(parsed.query)
    if "__route" in qs and qs["__route"]:
        sub = qs["__route"][0].strip().lstrip("/")
        route = "/api/" + sub
    else:
        route = parsed.path
    return route, qs



def _has_hangul_str(s):
    return any((0xAC00 <= ord(c) <= 0xD7A3) or (0x3131 <= ord(c) <= 0x3163) for c in (s or ""))


def heal_watchlist(items):
    """
    이전 버전에서 한글 종목명('컴캐스트', '효성중공업' 등)이나 모호한 티커('LG')가
    그대로 저장된 경우 공식 티커로 자동 복구하고 중복을 제거합니다.
    """
    healed = []
    seen = set()
    changed = False
    repaired_names = []

    for raw in (items or []):
        it = dict(raw)
        tk = str(it.get("ticker") or "").strip()
        nm = str(it.get("name") or tk).strip()
        needs_heal = _has_hangul_str(tk) or tk.upper() == "LG" or (tk.isdigit() and len(tk) == 6)

        if needs_heal and tk:
            try:
                fixed = resolve_user_ticker(tk, "" if _has_hangul_str(tk) else nm)
                if fixed and fixed.get("ticker"):
                    if fixed["ticker"].upper() != tk.upper():
                        changed = True
                        repaired_names.append(f"{tk}→{fixed['ticker']}")
                    it["ticker"] = fixed["ticker"]
                    it["name"] = fixed.get("name") or nm
                    it["market"] = fixed.get("market") or it.get("market") or ""
            except Exception:
                pass

        key = str(it.get("ticker") or "").upper()
        if not key:
            changed = True
            continue
        if key in seen:
            changed = True
            continue
        seen.add(key)
        healed.append(it)

    return healed, changed, repaired_names


def _handle_state(tf, force, watchlist, raw_settings):
    settings = merge_settings(raw_settings)
    raw_wl = watchlist if (isinstance(watchlist, list) and len(watchlist) > 0) else list(DEFAULT_WATCHLIST)
    wl, wl_changed, repaired_names = heal_watchlist(raw_wl[:25])
    fx_rate, fx_source = get_effective_fx(settings, force=force)

    ordered = [None] * len(wl)
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(wl)))) as pool:
        fut_map = {
            pool.submit(analyze_one_item, item, tf, settings, fx_rate, force, False): idx
            for idx, item in enumerate(wl)
        }
        for fut in concurrent.futures.as_completed(fut_map):
            idx = fut_map[fut]
            try:
                ordered[idx] = fut.result()
            except Exception as e:
                ordered[idx] = {
                    "ticker": wl[idx].get("ticker", "?"),
                    "name": wl[idx].get("name", "?"),
                    "error": str(e),
                }

    return {
        "ok": True,
        "version": APP_VERSION,
        "fx_rate": fx_rate,
        "fx_source": fx_source,
        "timeframe": tf,
        "settings": settings,
        "counts": {"sp100": len(SP100_STOCKS), "kr50": len(KR50_STOCKS)},
        "repaired": repaired_names,
        "repaired_watchlist": wl if wl_changed else None,
        "items": [x for x in ordered if x is not None],
    }


def _handle_stock(ticker, name, market, tf, force, raw_settings):
    if not ticker:
        return {"ok": False, "error": "ticker가 필요합니다."}, 400
    settings = merge_settings(raw_settings)
    fx_rate, fx_source = get_effective_fx(settings, force=False)
    all_meta = DEFAULT_WATCHLIST + KR50_STOCKS + SP100_STOCKS
    fallback = next((x for x in all_meta if x["ticker"].upper() == ticker.upper()), None) or CATALOG_BY_TICKER.get(ticker.upper()) or {}
    item = {
        "ticker": ticker,
        "name": name or fallback.get("name") or ticker,
        "market": market or fallback.get("market") or "",
        "sector": fallback.get("sector", ""),
    }
    detail = analyze_one_item(item, tf, settings, fx_rate, force=force, include_chart=True)
    return {"ok": True, "fx_rate": fx_rate, "fx_source": fx_source, "data": detail}, 200


def _handle_scan_batch(body):
    market = body.get("market", "all")
    if market not in ("sp100", "kr50", "all"):
        market = "all"
    tf = body.get("tf", "1d")
    if tf not in ("4h", "1d", "1wk"):
        tf = "1d"
    offset = max(0, int(body.get("offset", 0)))
    limit = max(1, min(15, int(body.get("limit", 10))))
    force = bool(body.get("force", False))
    settings = merge_settings(body.get("settings"))

    # 이전 배치에서 받아둔 환율이 있으면 재사용해 속도 단축
    fx_in = body.get("fx_rate")
    if fx_in and 500 <= float(fx_in) <= 5000:
        fx_rate = float(fx_in)
        fx_source = body.get("fx_source", "live")
    else:
        fx_rate, fx_source = get_effective_fx(settings, force=False)

    stocks = get_universe_stocks(market)
    total = len(stocks)
    chunk = stocks[offset:offset + limit]

    results = []
    if chunk:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(10, len(chunk))) as pool:
            fut_map = {
                pool.submit(analyze_one_item, st, tf, settings, fx_rate, force, False, True): st
                for st in chunk
            }
            for fut in concurrent.futures.as_completed(fut_map):
                try:
                    results.append(fut.result())
                except Exception:
                    continue

    next_offset = offset + len(chunk)
    return {
        "ok": True,
        "market": market,
        "tf": tf,
        "total": total,
        "offset": offset,
        "next_offset": next_offset,
        "has_more": next_offset < total,
        "fx_rate": fx_rate,
        "fx_source": fx_source,
        "items": results,
    }


def _serve_static_fallback(req_handler, route):
    rel = "index.html" if route in ("", "/", "/index.html") else route.lstrip("/")
    rel = os.path.normpath(rel)
    if rel.startswith(".."):
        send_json(req_handler, {"ok": False, "error": "Forbidden"}, status=403)
        return
    fpath = os.path.join(_PUBLIC_DIR, rel)
    if not os.path.isfile(fpath):
        send_json(req_handler, {"ok": False, "error": f"Not Found: {route}"}, status=404)
        return
    with open(fpath, "rb") as f:
        data = f.read()
    ctype = (
        "text/html; charset=utf-8" if fpath.endswith(".html") else
        "application/json; charset=utf-8" if fpath.endswith(".json") else
        "image/png" if fpath.endswith(".png") else
        "image/x-icon" if fpath.endswith(".ico") else
        "application/octet-stream"
    )
    req_handler.send_response(200)
    req_handler.send_header("Content-Type", ctype)
    req_handler.send_header("Content-Length", str(len(data)))
    req_handler.end_headers()
    req_handler.wfile.write(data)


class handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        send_options(self)

    def do_GET(self):
        try:
            route, qs = _extract_route(self.path)

            if route in ("/api/ping", "/api", "/api/index", "/api/index.py"):
                send_json(self, {"ok": True, "version": APP_VERSION})
                return

            if route == "/api/search":
                q = qs.get("q", [""])[0].strip()
                items = search_stocks_live(q, limit=12) if q else []
                send_json(self, {"ok": True, "query": q, "items": items})
                return

            if route == "/api/state":
                tf = qs.get("tf", ["1d"])[0]
                force = qs.get("force", ["0"])[0] == "1"
                send_json(self, _handle_state(tf, force, None, None))
                return

            if route == "/api/stock":
                ticker = qs.get("ticker", [""])[0].strip()
                name = qs.get("name", [""])[0].strip()
                market = qs.get("market", [""])[0].strip()
                tf = qs.get("tf", ["1d"])[0]
                force = qs.get("force", ["0"])[0] == "1"
                res, code = _handle_stock(ticker, name, market, tf, force, None)
                send_json(self, res, status=code)
                return

            _serve_static_fallback(self, route)
        except Exception as e:
            send_json(self, {"ok": False, "error": str(e)}, status=500)

    def do_POST(self):
        try:
            route, _ = _extract_route(self.path)
            body = read_json_body(self)

            if route == "/api/state":
                tf = body.get("tf", "1d")
                force = bool(body.get("force", False))
                res = _handle_state(tf, force, body.get("watchlist"), body.get("settings"))
                send_json(self, res)
                return

            if route == "/api/stock":
                ticker = str(body.get("ticker", "")).strip()
                name = str(body.get("name", "")).strip()
                market = str(body.get("market", "")).strip()
                tf = body.get("tf", "1d")
                force = bool(body.get("force", False))
                res, code = _handle_stock(ticker, name, market, tf, force, body.get("settings"))
                send_json(self, res, status=code)
                return

            if route == "/api/scan_batch":
                send_json(self, _handle_scan_batch(body))
                return

            if route == "/api/resolve":
                try:
                    explicit_ticker = str(body.get("ticker", "")).strip()
                    raw_q = explicit_ticker or str(body.get("query", "")).strip()
                    custom_name = str(body.get("name", "")).strip()
                    tf = body.get("tf", "1d")
                    settings = merge_settings(body.get("settings"))
                    resolved = resolve_user_ticker(raw_q, custom_name)
                    if not custom_name:
                        m = CATALOG_BY_TICKER.get(resolved["ticker"].upper()) or next(
                            (x for x in (KR50_STOCKS + SP100_STOCKS) if x["ticker"].upper() == resolved["ticker"].upper()), None
                        )
                        if m:
                            resolved["name"] = m["name"]
                            resolved["market"] = m["market"]
                    fx_rate, fx_source = get_effective_fx(settings, force=False)
                    detail = analyze_one_item(resolved, tf, settings, fx_rate, force=False, include_chart=True)
                    resolved["ticker"] = detail["ticker"]
                    send_json(self, {"ok": True, "item": resolved, "fx_rate": fx_rate, "fx_source": fx_source, "data": detail})
                except Exception as e:
                    send_json(self, {"ok": False, "error": str(e)}, status=400)
                return

            if route == "/api/csv":
                csv_text = body.get("csv", "")
                name = str(body.get("name", "CSV 종목")).strip() or "CSV 종목"
                currency = body.get("currency", "KRW")
                settings = merge_settings(body.get("settings"))
                bars = parse_csv_bars(csv_text)
                fx_rate, _ = get_effective_fx(settings, force=False)
                res = analyze_bars(bars, settings=settings, fx_rate=fx_rate, currency=currency, timeframe="1d")
                detail = {
                    "ticker": "CSV",
                    "name": name,
                    "market": "KR" if currency == "KRW" else "US",
                    "source": "csv",
                    "fetched_at": time.strftime("%H:%M:%S"),
                    **res,
                }
                send_json(self, {"ok": True, "data": detail})
                return

            send_json(self, {"ok": False, "error": f"Unknown API route: {route}"}, status=404)
        except Exception as e:
            send_json(self, {"ok": False, "error": str(e)}, status=500)
