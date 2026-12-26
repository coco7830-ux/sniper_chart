# -*- coding: utf-8 -*-
"""
스나이퍼 차트 판독기 v4
- 기술적 지표 계산 (Wilder DMI/ADX, MACD, RSI, OBV, 볼린저, 켈트너 TTM 스퀴즈, 일목균형표, 매물대)
- 일봉·주봉·월봉 동시 골든크로스(공명) 자동 감지
- TTM 스퀴즈 압축 + 켈트너 채널 상단/하단 돌파 명시적 감지
- 주봉 RSI 30 이하 + 200주 이동평균선 터치 상시 자동 감시 (일봉 화면에서도 알림!)
- 매물대 + 일봉·주봉·월봉 이평선 기반 1차·2차·3차 목표 매도가격 산출
외부 패키지 없이 순수 Python 표준 라이브러리만 사용합니다.
"""
import datetime
import math
import time


DEFAULT_SETTINGS = {
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "dmi_period": 14,
    "adx_threshold": 20,
    "rsi_period": 14,
    "bb_period": 20,
    "bb_mult": 2.0,
    "kc_period": 20,
    "kc_mult": 1.5,
    "fx_mode": "auto",      # "auto" or "manual"
    "fx_manual": 1450.0,
}


def timeframe_unit(timeframe):
    if timeframe == "1wk":
        return "주"
    if timeframe == "1mo":
        return "개월"
    return "거래일"


def sma(values, period):
    n = len(values)
    out = [None] * n
    if period <= 0 or n < period:
        return out
    running = sum(values[:period])
    out[period - 1] = running / period
    for i in range(period, n):
        running += values[i] - values[i - period]
        out[i] = running / period
    return out


def ema(values, period):
    n = len(values)
    out = [None] * n
    if period <= 0 or n < period:
        return out
    k = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def ema_with_nones(values, period):
    n = len(values)
    out = [None] * n
    first_valid = None
    for i, v in enumerate(values):
        if v is not None:
            first_valid = i
            break
    if first_valid is None or n - first_valid < period:
        return out
    k = 2.0 / (period + 1.0)
    seed = sum(values[first_valid:first_valid + period]) / period
    idx = first_valid + period - 1
    out[idx] = seed
    prev = seed
    for i in range(idx + 1, n):
        v = values[i]
        if v is None:
            out[i] = prev
        else:
            prev = v * k + prev * (1.0 - k)
            out[i] = prev
    return out


def calc_bollinger(closes, period=20, mult=2.0):
    n = len(closes)
    mid = sma(closes, period)
    upper = [None] * n
    lower = [None] * n
    width_pct = [None] * n
    for i in range(period - 1, n):
        m = mid[i]
        window = closes[i - period + 1:i + 1]
        var = sum((x - m) ** 2 for x in window) / period
        sd = math.sqrt(var)
        upper[i] = m + mult * sd
        lower[i] = m - mult * sd
        width_pct[i] = ((upper[i] - lower[i]) / m * 100.0) if m else 0.0
    return upper, mid, lower, width_pct


def calc_atr_wilder(highs, lows, closes, period=14):
    n = len(closes)
    tr = [0.0] * n
    for i in range(n):
        if i == 0:
            tr[i] = highs[i] - lows[i]
        else:
            tr[i] = max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i - 1]),
                abs(lows[i] - closes[i - 1]),
            )
    atr = [None] * n
    if n < period:
        return tr, atr
    first_atr = sum(tr[1:period + 1]) / period if n > period else sum(tr[:period]) / period
    start_idx = period if n > period else period - 1
    atr[start_idx] = first_atr
    prev = first_atr
    for i in range(start_idx + 1, n):
        prev = (prev * (period - 1) + tr[i]) / period
        atr[i] = prev
    return tr, atr


def calc_keltner(highs, lows, closes, period=20, mult=1.5):
    n = len(closes)
    mid = ema(closes, period)
    _, atr = calc_atr_wilder(highs, lows, closes, period)
    upper = [None] * n
    lower = [None] * n
    for i in range(n):
        if mid[i] is not None and atr[i] is not None:
            upper[i] = mid[i] + mult * atr[i]
            lower[i] = mid[i] - mult * atr[i]
    return upper, mid, lower


def calc_dmi_adx(highs, lows, closes, period=14):
    """Wilder 평활법 기반 DMI(+DI, -DI) 및 ADX"""
    n = len(closes)
    pdi = [None] * n
    mdi = [None] * n
    adx = [None] * n
    if n < period * 2 + 1:
        return pdi, mdi, adx

    tr = [0.0] * n
    pdm = [0.0] * n
    mdm = [0.0] * n
    for i in range(1, n):
        up = highs[i] - highs[i - 1]
        down = lows[i - 1] - lows[i]
        pdm[i] = up if (up > down and up > 0) else 0.0
        mdm[i] = down if (down > up and down > 0) else 0.0
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )

    sm_tr = sum(tr[1:period + 1])
    sm_pdm = sum(pdm[1:period + 1])
    sm_mdm = sum(mdm[1:period + 1])

    dx = [None] * n
    for i in range(period, n):
        if i > period:
            sm_tr = sm_tr - (sm_tr / period) + tr[i]
            sm_pdm = sm_pdm - (sm_pdm / period) + pdm[i]
            sm_mdm = sm_mdm - (sm_mdm / period) + mdm[i]
        if sm_tr > 0:
            p_val = 100.0 * sm_pdm / sm_tr
            m_val = 100.0 * sm_mdm / sm_tr
        else:
            p_val = 0.0
            m_val = 0.0
        pdi[i] = p_val
        mdi[i] = m_val
        denom = p_val + m_val
        dx[i] = (100.0 * abs(p_val - m_val) / denom) if denom > 0 else 0.0

    start_adx = period * 2 - 1
    first_dx_slice = [x for x in dx[period:start_adx + 1] if x is not None]
    if len(first_dx_slice) == period:
        prev_adx = sum(first_dx_slice) / period
        adx[start_adx] = prev_adx
        for i in range(start_adx + 1, n):
            if dx[i] is not None:
                prev_adx = (prev_adx * (period - 1) + dx[i]) / period
                adx[i] = prev_adx

    return pdi, mdi, adx


def calc_macd(closes, fast=12, slow=26, signal_period=9):
    n = len(closes)
    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    macd_line = [None] * n
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            macd_line[i] = ema_fast[i] - ema_slow[i]
    sig_line = ema_with_nones(macd_line, signal_period)
    hist = [None] * n
    for i in range(n):
        if macd_line[i] is not None and sig_line[i] is not None:
            hist[i] = macd_line[i] - sig_line[i]
    return macd_line, sig_line, hist


def calc_rsi(closes, period=14):
    """Wilder 평활법 기반 RSI"""
    n = len(closes)
    rsi = [None] * n
    if n <= period:
        return rsi
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        if diff > 0:
            gains[i] = diff
        else:
            losses[i] = -diff
    avg_gain = sum(gains[1:period + 1]) / period
    avg_loss = sum(losses[1:period + 1]) / period
    rsi[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        if avg_loss == 0:
            rsi[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi[i] = 100.0 - (100.0 / (1.0 + rs))
    return rsi


def calc_obv(closes, volumes):
    n = len(closes)
    obv = [0.0] * n
    for i in range(1, n):
        if closes[i] > closes[i - 1]:
            obv[i] = obv[i - 1] + volumes[i]
        elif closes[i] < closes[i - 1]:
            obv[i] = obv[i - 1] - volumes[i]
        else:
            obv[i] = obv[i - 1]
    return obv


def calc_ichimoku(highs, lows, conv=9, base=26, span_b_period=52, displacement=26):
    n = len(highs)
    tenkan = [None] * n
    kijun = [None] * n
    raw_span_a = [None] * n
    raw_span_b = [None] * n

    for i in range(n):
        if i >= conv - 1:
            tenkan[i] = (max(highs[i - conv + 1:i + 1]) + min(lows[i - conv + 1:i + 1])) / 2.0
        if i >= base - 1:
            kijun[i] = (max(highs[i - base + 1:i + 1]) + min(lows[i - base + 1:i + 1])) / 2.0
        if tenkan[i] is not None and kijun[i] is not None:
            raw_span_a[i] = (tenkan[i] + kijun[i]) / 2.0
        if i >= span_b_period - 1:
            raw_span_b[i] = (max(highs[i - span_b_period + 1:i + 1]) + min(lows[i - span_b_period + 1:i + 1])) / 2.0

    span_a = [None] * n
    span_b = [None] * n
    for i in range(displacement, n):
        span_a[i] = raw_span_a[i - displacement]
        span_b[i] = raw_span_b[i - displacement]

    future_span_a = raw_span_a[max(0, n - displacement):]
    future_span_b = raw_span_b[max(0, n - displacement):]

    return tenkan, kijun, span_a, span_b, future_span_a, future_span_b


def calc_volume_profile(highs, lows, closes, volumes, lookback=160, bins=24):
    """최근 lookback 기간 기준 가격대별 거래량(매물분석도) 계산"""
    n = len(closes)
    start = max(0, n - lookback)
    h_slice = highs[start:]
    l_slice = lows[start:]
    c_slice = closes[start:]
    v_slice = volumes[start:]
    if not c_slice:
        return [], None, 0.0

    min_p = min(l_slice)
    max_p = max(h_slice)
    if max_p <= min_p:
        return [], min_p, 0.0

    step = (max_p - min_p) / bins
    buckets = [0.0] * bins
    for h, l, c, v in zip(h_slice, l_slice, c_slice, v_slice):
        tp = (h + l + c) / 3.0
        idx = int((tp - min_p) / step)
        idx = max(0, min(bins - 1, idx))
        buckets[idx] += v

    max_vol = max(buckets) if buckets else 1.0
    if max_vol <= 0:
        max_vol = 1.0

    profile = []
    poc_price = min_p
    poc_vol = -1.0
    for b in range(bins):
        price_mid = min_p + (b + 0.5) * step
        vol = buckets[b]
        if vol > poc_vol:
            poc_vol = vol
            poc_price = price_mid
        profile.append({
            "price_low": round(min_p + b * step, 2),
            "price_high": round(min_p + (b + 1) * step, 2),
            "price_mid": round(price_mid, 2),
            "volume": vol,
            "ratio": round(vol / max_vol, 3),
        })

    curr = closes[-1]
    above_ratios = [
        p["ratio"] for p in profile
        if curr * 1.01 <= p["price_mid"] <= curr * 1.09
    ]
    overhead_wall = max(above_ratios) if above_ratios else 0.0
    return profile, round(poc_price, 2), round(overhead_wall, 3)


def resample_bars(bars, mode="1wk"):
    """일봉 데이터를 주봉(1wk) 또는 월봉(1mo)으로 자동 집계"""
    groups = {}
    order = []
    for b in bars:
        ds = str(b.get("date", ""))[:10]
        try:
            dt = datetime.datetime.strptime(ds, "%Y-%m-%d").date()
            if mode == "1wk":
                iso = dt.isocalendar()
                key = f"{iso[0]}-W{iso[1]:02d}"
            else:
                key = f"{dt.year}-{dt.month:02d}"
        except Exception:
            key = ds[:7] if mode == "1mo" else ds
        if key not in groups:
            groups[key] = {
                "date": ds,
                "open": b["open"],
                "high": b["high"],
                "low": b["low"],
                "close": b["close"],
                "volume": float(b.get("volume", 0)),
            }
            order.append(key)
        else:
            g = groups[key]
            g["date"] = ds
            g["high"] = max(g["high"], b["high"])
            g["low"] = min(g["low"], b["low"])
            g["close"] = b["close"]
            g["volume"] += float(b.get("volume", 0))
    return [groups[k] for k in order]


def detect_bullish_divergence(closes, rsi, lookback=60):
    n = len(closes)
    start = max(5, n - lookback)
    pivots = []
    for i in range(start, n - 2):
        if rsi[i] is None:
            continue
        if closes[i] <= closes[i - 1] and closes[i] <= closes[i - 2] and closes[i] <= closes[i + 1] and closes[i] <= closes[i + 2]:
            pivots.append((i, closes[i], rsi[i]))

    filtered = []
    for p in pivots:
        if not filtered or p[0] - filtered[-1][0] >= 5:
            filtered.append(p)
        elif p[1] < filtered[-1][1]:
            filtered[-1] = p

    if len(filtered) >= 3:
        a, b, c = filtered[-3], filtered[-2], filtered[-1]
        if c[1] < b[1] < a[1] and c[2] > b[2] > a[2] and (n - 1 - c[0]) <= 15:
            return 3, "3중 상승 다이버전스 (초희귀 바닥 반전 신호!)"
    if len(filtered) >= 2:
        b, c = filtered[-2], filtered[-1]
        if c[1] < b[1] and c[2] > b[2] + 1.5 and (n - 1 - c[0]) <= 12:
            return 2, "상승 다이버전스 감지 (가격은 저점인데 매도 힘은 약해짐)"
    return 0, ""


def fmt_krw(val):
    if val is None:
        return "-"
    return f"{int(round(val)):,}원"


def _eval_single_tf_cross(bars, mult, cfg):
    """단일 타임프레임(일봉/주봉/월봉)의 MACD·DMI·이평선 골든크로스 상태 요약"""
    empty = {"code": "none", "label": "데이터 부족"}
    if not bars or len(bars) < 22:
        return {"macd": empty, "dmi": empty, "ma": empty}

    highs = [b["high"] * mult for b in bars]
    lows = [b["low"] * mult for b in bars]
    closes = [b["close"] * mult for b in bars]
    n = len(closes)
    i = n - 1
    p = closes[i]

    # 1) MACD
    macd_state = empty
    macd_l, macd_s, macd_h = calc_macd(closes, int(cfg["macd_fast"]), int(cfg["macd_slow"]), int(cfg["macd_signal"]))
    if macd_h[i] is not None:
        ch = macd_h[i]
        ph = macd_h[i - 1] if i >= 1 and macd_h[i - 1] is not None else ch
        p2h = macd_h[i - 2] if i >= 2 and macd_h[i - 2] is not None else ph
        recent_min = min([h for h in macd_h[max(0, n - 8):n] if h is not None] or [ch])
        rec_ratio = (1.0 - (ch / recent_min)) if recent_min < 0 else 0.0

        # 최근 2봉 이내 골든크로스 발생도 '방금 발생'으로 인정 (주봉/월봉 동시 확인에 유리)
        fresh_cross = (ch > 0 and ph <= 0) or (ch > 0 and ph > 0 and p2h <= 0)
        imminent = (ch < 0 and ch > ph and ph >= p2h * 0.95) and (rec_ratio >= 0.45 or abs(ch) <= p * 0.004)
        if fresh_cross:
            macd_state = {"code": "fresh", "label": "🔥 골든크로스"}
        elif imminent:
            macd_state = {"code": "imminent", "label": "⚡ 교차 임박"}
        elif ch > 0:
            macd_state = {"code": "bull", "label": "상승 유지"}
        else:
            macd_state = {"code": "bear", "label": "하락/대기"}

    # 2) DMI (+DI / -DI)
    dmi_state = empty
    pdi, mdi, _ = calc_dmi_adx(highs, lows, closes, int(cfg["dmi_period"]))
    if pdi[i] is not None and mdi[i] is not None:
        cp, cm = pdi[i], mdi[i]
        pp = pdi[i - 1] if i >= 1 and pdi[i - 1] is not None else cp
        pm = mdi[i - 1] if i >= 1 and mdi[i - 1] is not None else cm
        p2p = pdi[i - 2] if i >= 2 and pdi[i - 2] is not None else pp
        p2m = mdi[i - 2] if i >= 2 and mdi[i - 2] is not None else pm

        fresh_dmi = (cp > cm and pp <= pm) or (cp > cm and pp > pm and p2p <= p2m)
        gap = cm - cp
        imm_dmi = (0 < gap <= 6.5) and (cp > pp) and (cm <= pm or (cp - p2p) > 1.5)
        if fresh_dmi:
            dmi_state = {"code": "fresh", "label": "🔥 골든크로스"}
        elif imm_dmi:
            dmi_state = {"code": "imminent", "label": "⚡ 교차 임박"}
        elif cp > cm:
            dmi_state = {"code": "bull", "label": "사는힘 우위"}
        else:
            dmi_state = {"code": "bear", "label": "파는힘 우위"}

    # 3) 이평선 (5·20)
    ma_state = empty
    ma5 = sma(closes, 5)
    ma20 = sma(closes, 20)
    if ma5[i] is not None and ma20[i] is not None and ma5[i - 1] is not None and ma20[i - 1] is not None:
        fresh_ma = (ma5[i] > ma20[i] and ma5[i - 1] <= ma20[i - 1])
        gap_pct = (ma20[i] - ma5[i]) / ma20[i] * 100.0
        imm_ma = (0 < gap_pct <= 1.8) and (ma5[i] > ma5[i - 1])
        if fresh_ma:
            ma_state = {"code": "fresh", "label": "🔥 골든크로스"}
        elif imm_ma:
            ma_state = {"code": "imminent", "label": "⚡ 교차 임박"}
        elif ma5[i] > ma20[i]:
            ma_state = {"code": "bull", "label": "정배열 유지"}
        else:
            ma_state = {"code": "bear", "label": "역배열/대기"}

    return {"macd": macd_state, "dmi": dmi_state, "ma": ma_state}


def compute_mtf_confluence(daily_bars, weekly_bars, monthly_bars, mult, cfg):
    """일봉·주봉·월봉 동시 골든크로스 및 추세 공명 분석"""
    d_st = _eval_single_tf_cross(daily_bars, mult, cfg)
    w_st = _eval_single_tf_cross(weekly_bars, mult, cfg)
    m_st = _eval_single_tf_cross(monthly_bars, mult, cfg)

    matrix = {
        "macd": {"name": "MACD", "1d": d_st["macd"], "1wk": w_st["macd"], "1mo": m_st["macd"]},
        "dmi":  {"name": "DMI (사는 힘)", "1d": d_st["dmi"], "1wk": w_st["dmi"], "1mo": m_st["dmi"]},
        "ma":   {"name": "이평선 (5·20)", "1d": d_st["ma"], "1wk": w_st["ma"], "1mo": m_st["ma"]},
    }

    highlights = []
    sidebar_tags = []
    tf_names = {"1d": "일봉", "1wk": "주봉", "1mo": "월봉"}

    for key, short_nm in [("macd", "MACD"), ("dmi", "DMI"), ("ma", "이평선")]:
        row = matrix[key]
        active_cross = [tf_names[t] for t in ("1d", "1wk", "1mo") if row[t]["code"] in ("fresh", "imminent")]
        fresh_tfs = [tf_names[t] for t in ("1d", "1wk", "1mo") if row[t]["code"] == "fresh"]
        bull_tfs = [tf_names[t] for t in ("1d", "1wk", "1mo") if row[t]["code"] in ("fresh", "bull")]

        # 1) 2개 이상 타임프레임에서 동시에 골든크로스 발생/임박!
        if len(active_cross) >= 2:
            joined = "·".join(active_cross)
            if len(fresh_tfs) >= 2:
                title = f"🌟 {joined} 동시 {short_nm} 골든크로스!"
                detail = f"{joined}에서 동시에 {short_nm} 골든크로스가 겹쳤어요! 큰 추세와 단기 추세가 한 방향으로 맞물리는 강력한 자리입니다."
                tag = f"🌟 {joined} 동시 {short_nm}"
                level = "triple" if len(active_cross) == 3 else "double"
            else:
                title = f"🌟 {joined} 동시 {short_nm} 교차·임박!"
                detail = f"{joined}에서 나란히 {short_nm} 골든크로스(또는 임박)가 진행 중이에요. 단발성 반등보다 신뢰도가 훨씬 높습니다."
                tag = f"🌟 {joined} {short_nm} 공명"
                level = "double"
            highlights.append({"indicator": key, "level": level, "title": title, "detail": detail, "tag": tag})
            sidebar_tags.append(tag)
        # 2) 일·주·월봉 3개 모두 상승 정배열(트리플 상승 공명)
        elif len(bull_tfs) == 3:
            title = f"👑 일·주·월봉 트리플 {short_nm} 상승 공명!"
            detail = f"일봉·주봉·월봉 세 차트 모두 {short_nm} 상승 구간에 들어와 있어 대세 상승 힘이 아주 탄탄해요."
            highlights.append({"indicator": key, "level": "triple_bull", "title": title, "detail": detail, "tag": f"👑 트리플 {short_nm}"})
        # 3) 일봉에서 방금/임박인데 주봉이나 월봉도 이미 상승 유지 중
        elif row["1d"]["code"] in ("fresh", "imminent") and (row["1wk"]["code"] in ("fresh", "bull") or row["1mo"]["code"] in ("fresh", "bull")):
            higher = [tf_names[t] for t in ("1wk", "1mo") if row[t]["code"] in ("fresh", "bull")]
            h_str = "·".join(higher)
            act_str = "방금 발생" if row["1d"]["code"] == "fresh" else "임박"
            title = f"✨ 일봉 {short_nm} {act_str} + {h_str} 상승 동조"
            detail = f"큰 차트({h_str})가 이미 {short_nm} 상승 흐름을 타는 가운데 일봉 신호가 겹쳐 승률이 높아지는 구간이에요."
            highlights.append({"indicator": key, "level": "aligned", "title": title, "detail": detail, "tag": f"✨ 일+{h_str} {short_nm}"})

    return {
        "matrix": matrix,
        "highlights": highlights,
        "sidebar_tags": sidebar_tags[:2],
        "has_double": any(h["level"] in ("double", "triple") for h in highlights),
    }


def compute_weekly_legend(weekly_bars, mult, cfg, curr_price):
    """
    주봉 RSI 30 이하 + 200주 이동평균선 터치 (전설급 대바닥 지표) 상시 감시
    - 일봉/월봉 화면을 보고 있어도 항상 주봉 기준으로 검사합니다.
    """
    if not weekly_bars or len(weekly_bars) < 20:
        return {
            "available": False,
            "weekly_rsi": None,
            "weekly_ma200": None,
            "dist_200w_pct": None,
            "rsi_under_30": False,
            "touched_200w": False,
            "triple_div": False,
            "legend_triggered": False,
            "near_triggered": False,
            "status_badge": "주봉 데이터 부족",
            "status_text": "주봉 데이터가 부족해 200주선 대바닥을 계산할 수 없어요.",
            "reasons": [],
        }

    w_closes = [b["close"] * mult for b in weekly_bars]
    w_lows = [b["low"] * mult for b in weekly_bars]
    n = len(w_closes)
    i = n - 1

    w_rsi_arr = calc_rsi(w_closes, int(cfg["rsi_period"]))
    w_ma200_arr = sma(w_closes, 200)
    w_rsi = w_rsi_arr[i]
    w_ma200 = w_ma200_arr[i]
    div_lvl, div_txt = detect_bullish_divergence(w_closes, w_rsi_arr, lookback=min(80, n - 2))

    rsi_under_30 = (w_rsi is not None) and (w_rsi <= 30.0)
    rsi_near_35 = (w_rsi is not None) and (w_rsi <= 35.0)

    dist_200w_pct = None
    touched_200w = False
    near_200w = False
    if w_ma200 is not None and w_ma200 > 0:
        ref_p = curr_price if curr_price > 0 else w_closes[i]
        dist_200w_pct = (ref_p - w_ma200) / w_ma200 * 100.0
        # 최근 3주 내 저가가 200주선을 찍었거나, 현재가가 200주선 대비 -8% ~ +3.5% 이내면 '터치/근접'
        recent_low = min(w_lows[max(0, i - 2):i + 1])
        low_dist = (recent_low - w_ma200) / w_ma200 * 100.0
        touched_200w = (-15.0 <= dist_200w_pct <= 3.5) or (-15.0 <= low_dist <= 1.5 and dist_200w_pct <= 6.0)
        near_200w = (-12.0 <= dist_200w_pct <= 8.0)

    reasons = []
    if rsi_under_30:
        reasons.append(f"주봉 RSI가 {w_rsi:.1f}로 '30 이하 극단적 공포 과매도'에 진입했어요!")
    elif rsi_near_35:
        reasons.append(f"주봉 RSI가 {w_rsi:.1f}로 과매도 기준(30)에 바짝 다가왔어요.")

    if w_ma200 is not None:
        if touched_200w:
            reasons.append(f"주가가 200주 이동평균선({fmt_krw(w_ma200)}, 현재가 대비 {dist_200w_pct:+.1f}%)에 닿았어요!")
        elif near_200w:
            reasons.append(f"주가가 200주선({fmt_krw(w_ma200)})까지 {dist_200w_pct:+.1f}% 거리로 접근 중이에요.")
    if div_lvl >= 3:
        reasons.append(f"주봉 {div_txt}")

    legend_triggered = (rsi_under_30 and touched_200w) or (div_lvl >= 3 and rsi_near_35)
    near_triggered = (not legend_triggered) and (
        rsi_under_30
        or (rsi_near_35 and near_200w)
        or (touched_200w and w_rsi is not None and w_rsi <= 42.0)
    )

    if legend_triggered:
        badge = "👑 전설급 대바닥 경보! (주봉 RSI≤30 + 200주선 터치)"
        text = f"3~4년에 한 번 나올까 말까 한 전설급 자리! 주봉 RSI({w_rsi:.1f})가 30 이하로 내려오고 200주선({fmt_krw(w_ma200)})에 닿았어요."
    elif near_triggered:
        ma_part = f"200주선({fmt_krw(w_ma200)}, {dist_200w_pct:+.1f}%)" if w_ma200 else "200주선 미형성(상장 4년 미만)"
        badge = "💎 주봉 대바닥 근접 감시"
        text = f"주봉 RSI {w_rsi:.1f} · {ma_part} — 대바닥 조건 중 일부가 켜졌어요. 분할 매집 타이밍을 주시하세요."
    else:
        ma_part = f"200주선 {fmt_krw(w_ma200)} (현재가 {dist_200w_pct:+.1f}%)" if w_ma200 else "200주선 미형성(상장 4년 미만)"
        rsi_part = f"주봉 RSI {w_rsi:.1f}" if w_rsi is not None else "주봉 RSI 계산중"
        badge = "주봉 바닥 감시 정상"
        text = f"{rsi_part} · {ma_part} (기준: 주봉 RSI 30 이하 + 200주선 터치 시 자동 경보)"

    return {
        "available": True,
        "weekly_rsi": round(w_rsi, 1) if w_rsi is not None else None,
        "weekly_ma200": round(w_ma200) if w_ma200 is not None else None,
        "dist_200w_pct": round(dist_200w_pct, 1) if dist_200w_pct is not None else None,
        "rsi_under_30": rsi_under_30,
        "touched_200w": touched_200w,
        "triple_div": div_lvl >= 3,
        "legend_triggered": legend_triggered,
        "near_triggered": near_triggered,
        "status_badge": badge,
        "status_text": text,
        "reasons": reasons,
    }


def _last_sma(bars, mult, period):
    if not bars or len(bars) < period:
        return None
    closes = [b["close"] * mult for b in bars[-period:]]
    return sum(closes) / period


def compute_sell_targets(
    curr_price,
    daily_bars,
    weekly_bars,
    monthly_bars,
    mult,
    vol_profile_curr,
    cloud_top=None,
    bb_up=None,
    atr_val=None,
):
    """매물대 + 일봉·주봉·월봉 이평선 및 주요 고점 통합 1·2·3차 목표 매도가격 계산"""
    candidates = []
    supports = []

    def add_level(val, label, group, weight):
        if val is None or val <= 0 or curr_price <= 0:
            return
        pct = (val - curr_price) / curr_price * 100.0
        if 2.2 <= pct <= 95.0:
            candidates.append({"price": float(val), "label": label, "group": group, "weight": float(weight)})
        elif -18.0 <= pct <= -1.2:
            supports.append({"price": float(val), "label": label, "weight": float(weight)})

    d_ma = {}
    if daily_bars:
        for per, w in [(20, 1.5), (60, 2.3), (120, 2.6), (200, 3.0)]:
            v = _last_sma(daily_bars, mult, per)
            d_ma[f"{per}일선"] = round(v) if v else None
            add_level(v, f"일봉 {per}일선", "일봉", w)
        d_highs = [b["high"] * mult for b in daily_bars[-120:]]
        if d_highs:
            hi_120 = max(d_highs)
            d_ma["최근6개월 고점"] = round(hi_120)
            add_level(hi_120, "최근 6개월 고점", "일봉", 2.5)
        dh = [b["high"] * mult for b in daily_bars]
        dl = [b["low"] * mult for b in daily_bars]
        dc = [b["close"] * mult for b in daily_bars]
        dv = [float(b["volume"]) for b in daily_bars]
        vp_daily, _, _ = calc_volume_profile(dh, dl, dc, dv, lookback=min(len(daily_bars), 250), bins=24)
    else:
        vp_daily = vol_profile_curr

    if cloud_top:
        add_level(cloud_top, "일목 구름대 천장", "일봉", 2.2)
    if bb_up:
        add_level(bb_up, "볼린저밴드 상단", "일봉", 1.3)

    w_ma = {}
    vp_weekly = []
    if weekly_bars:
        for per, w in [(20, 2.5), (60, 3.0), (120, 3.1), (200, 3.2)]:
            v = _last_sma(weekly_bars, mult, per)
            w_ma[f"{per}주선"] = round(v) if v else None
            add_level(v, f"주봉 {per}주선", "주봉", w)
        w_highs = [b["high"] * mult for b in weekly_bars[-52:]]
        if w_highs:
            hi_52w = max(w_highs)
            w_ma["52주 최고가"] = round(hi_52w)
            add_level(hi_52w, "52주 최고가", "주봉", 3.1)
        if len(weekly_bars) >= 30:
            wh = [b["high"] * mult for b in weekly_bars]
            wl = [b["low"] * mult for b in weekly_bars]
            wc = [b["close"] * mult for b in weekly_bars]
            wv = [float(b["volume"]) for b in weekly_bars]
            vp_weekly, _, _ = calc_volume_profile(wh, wl, wc, wv, lookback=min(len(weekly_bars), 156), bins=24)

    m_ma = {}
    if monthly_bars:
        for per, w in [(5, 1.8), (12, 2.7), (20, 3.2), (60, 3.4)]:
            v = _last_sma(monthly_bars, mult, per)
            m_ma[f"{per}월선"] = round(v) if v else None
            add_level(v, f"월봉 {per}월선", "월봉", w)
        m_highs = [b["high"] * mult for b in monthly_bars[-60:]]
        if m_highs:
            hi_m = max(m_highs)
            m_ma["장기 전고점"] = round(hi_m)
            add_level(hi_m, "월봉 장기 전고점", "월봉", 3.3)

    top_vp_walls = []

    def extract_vp_nodes(vp, tag_prefix, base_weight):
        if not vp:
            return
        for idx, b in enumerate(vp):
            r = b["ratio"]
            if r < 0.38:
                continue
            left_r = vp[idx - 1]["ratio"] if idx > 0 else 0.0
            right_r = vp[idx + 1]["ratio"] if idx < len(vp) - 1 else 0.0
            is_peak = (r >= left_r and r >= right_r) or (r >= 0.72)
            if not is_peak:
                continue
            mid = b["price_mid"]
            pct = (mid - curr_price) / curr_price * 100.0
            strength_lbl = "두꺼운 매물벽" if r >= 0.68 else "매물 집중 구간"
            if 2.2 <= pct <= 95.0:
                add_level(mid, f"{tag_prefix} {strength_lbl}", "매물대", base_weight + r * 2.2)
                top_vp_walls.append({
                    "price": round(mid),
                    "pct": round(pct, 1),
                    "ratio": round(r * 100),
                    "label": f"{tag_prefix} {strength_lbl}",
                })
            elif -16.0 <= pct <= -1.2:
                supports.append({"price": mid, "label": f"{tag_prefix} 매물 지지대", "weight": 2.2 + r * 1.5})

    extract_vp_nodes(vp_daily, "일봉", 1.8)
    extract_vp_nodes(vp_weekly, "중장기", 2.0)

    top_vp_walls.sort(key=lambda x: x["ratio"], reverse=True)
    dedup_walls = []
    for w_item in top_vp_walls:
        if all(abs(w_item["price"] - d["price"]) / curr_price > 0.03 for d in dedup_walls):
            dedup_walls.append(w_item)
        if len(dedup_walls) >= 4:
            break
    dedup_walls.sort(key=lambda x: x["price"])

    candidates.sort(key=lambda x: x["price"])
    clusters = []
    for cand in candidates:
        if clusters and (cand["price"] - clusters[-1]["anchor"]) / clusters[-1]["anchor"] <= 0.026:
            cl = clusters[-1]
            cl["items"].append(cand)
            total_w = sum(x["weight"] for x in cl["items"])
            cl["price"] = sum(x["price"] * x["weight"] for x in cl["items"]) / total_w
            cl["weight"] = total_w + 0.6 * (len(cl["items"]) - 1)
        else:
            clusters.append({
                "anchor": cand["price"],
                "price": cand["price"],
                "weight": cand["weight"],
                "items": [cand],
            })

    for cl in clusters:
        seen = set()
        tags = []
        for it in sorted(cl["items"], key=lambda x: x["weight"], reverse=True):
            if it["label"] not in seen:
                seen.add(it["label"])
                tags.append(it["label"])
        cl["tags"] = tags[:3]
        cl["pct"] = (cl["price"] - curr_price) / curr_price * 100.0

    atr_pct = ((atr_val / curr_price) * 100.0) if (atr_val and curr_price > 0) else 2.5
    atr_pct = max(1.5, min(6.0, atr_pct))

    def pick_best(pool, min_price, ideal_min_pct, ideal_max_pct):
        eligible = [c for c in pool if c["price"] >= min_price]
        if not eligible:
            return None
        in_band = [c for c in eligible if ideal_min_pct <= c["pct"] <= ideal_max_pct]
        if in_band:
            return max(in_band, key=lambda c: (c["weight"], -abs(c["pct"] - (ideal_min_pct + ideal_max_pct) / 2.0)))
        return eligible[0]

    selected = []
    c1 = pick_best(clusters, curr_price * 1.028, 3.0, 12.5)
    if c1:
        selected.append((c1, False))
    else:
        ext1 = curr_price * (1.0 + max(0.06, atr_pct * 2.5 / 100.0))
        selected.append(({"price": ext1, "pct": (ext1 - curr_price) / curr_price * 100.0, "tags": ["신고가 구간 · 단기 추세 확장"], "weight": 2.0}, True))

    p1 = selected[0][0]["price"]
    c2 = pick_best(clusters, max(p1 * 1.045, curr_price * 1.08), 10.0, 28.0)
    if c2:
        selected.append((c2, False))
    else:
        ext2 = max(p1 * 1.08, curr_price * (1.0 + max(0.14, atr_pct * 5.0 / 100.0)))
        selected.append(({"price": ext2, "pct": (ext2 - curr_price) / curr_price * 100.0, "tags": ["위쪽 매물 없음 · 중기 추세 목표"], "weight": 2.0}, True))

    p2 = selected[1][0]["price"]
    c3 = pick_best(clusters, p2 * 1.06, 20.0, 75.0)
    if c3:
        selected.append((c3, False))
    else:
        ext3 = max(p2 * 1.10, curr_price * (1.0 + max(0.24, atr_pct * 8.0 / 100.0)))
        selected.append(({"price": ext3, "pct": (ext3 - curr_price) / curr_price * 100.0, "tags": ["장기 대세 확장 목표"], "weight": 2.0}, True))

    step_meta = [
        ("1차 매도가격", "단기 1차 익절선", "처음 부딪히는 가까운 저항선이라 일부 수익을 챙기거나 돌파 여부를 확인하기 좋아요."),
        ("2차 매도가격", "중기 핵심 목표가", "주봉·일봉의 주요 기준선이나 매물이 모인 핵심 목표 자리예요."),
        ("3차 매도가격", "최대 상승 여력", "추세가 강하게 이어질 때 장기적으로 노려볼 수 있는 상단 목표 구간이에요."),
    ]

    targets_out = []
    for idx, (cl, is_ext) in enumerate(selected):
        title, sub, default_desc = step_meta[idx]
        tags = cl["tags"]
        if is_ext:
            reason = f"현재가 위에 뚜렷한 과거 저항(매물벽)이 없는 강세 구간이에요. 최근 변동성(ATR)을 반영한 {title} 추정치입니다."
            strength = "추세 확장"
        elif len(tags) >= 2:
            reason = f"{' + '.join(tags[:2])} 등이 한 자리에 겹쳐 있어 강한 저항(매물 소화)이 예상되는 핵심 자리예요."
            strength = "강력 겹침 저항"
        else:
            reason = f"{tags[0]} 부근이라 {default_desc}"
            strength = "주요 저항"

        targets_out.append({
            "step": idx + 1,
            "label": title,
            "subtitle": sub,
            "price": round(cl["price"]),
            "pct": round(cl["pct"], 1),
            "tags": tags,
            "strength": strength,
            "reason": reason,
        })

    support_out = None
    if supports:
        near_sup = [s for s in supports if -9.5 <= ((s["price"] - curr_price) / curr_price * 100.0) <= -1.2]
        best_s = max(near_sup, key=lambda s: s["weight"]) if near_sup else max(supports, key=lambda s: s["price"])
        s_pct = (best_s["price"] - curr_price) / curr_price * 100.0
        support_out = {"price": round(best_s["price"]), "pct": round(s_pct, 1), "label": best_s["label"]}

    return {
        "targets": targets_out,
        "max_upside_pct": targets_out[-1]["pct"],
        "support": support_out,
        "mtf_summary": {"daily": d_ma, "weekly": w_ma, "monthly": m_ma, "walls": dedup_walls},
    }


def analyze_bars(bars, settings=None, fx_rate=1.0, currency="KRW", timeframe="1d", mtf_bars=None):
    """전체 지표 + 일·주·월봉 동시 골든크로스 + 켈트너 돌파 + 주봉 전설 바닥 + 목표 매도가격 계산"""
    t0 = time.perf_counter()
    cfg = dict(DEFAULT_SETTINGS)
    if settings:
        cfg.update(settings)

    unit = timeframe_unit(timeframe)
    soon_window = f"1~3{unit}"

    mult = fx_rate if currency != "KRW" else 1.0
    n = len(bars)
    min_needed = 12 if timeframe == "1mo" else 35
    if n < min_needed:
        raise ValueError(f"지표 계산을 위해 최소 {min_needed}개 이상의 데이터가 필요합니다.")

    dates = [b["date"] for b in bars]
    opens = [b["open"] * mult for b in bars]
    highs = [b["high"] * mult for b in bars]
    lows = [b["low"] * mult for b in bars]
    closes = [b["close"] * mult for b in bars]
    volumes = [float(b["volume"]) for b in bars]

    # 1) 상단 지표
    ma5 = sma(closes, 5)
    ma20 = sma(closes, 20)
    ma60 = sma(closes, 60)
    ma120 = sma(closes, 120)
    ma200 = sma(closes, 200)

    bb_up, bb_mid, bb_lo, bb_width = calc_bollinger(closes, int(cfg["bb_period"]), float(cfg["bb_mult"]))
    kc_up, kc_mid, kc_lo = calc_keltner(highs, lows, closes, int(cfg["kc_period"]), float(cfg["kc_mult"]))
    _, atr_series = calc_atr_wilder(highs, lows, closes, 14)

    squeeze_on = [False] * n
    kc_break_up_marks = [False] * n
    for idx_s in range(n):
        if bb_up[idx_s] is not None and kc_up[idx_s] is not None:
            squeeze_on[idx_s] = (bb_up[idx_s] < kc_up[idx_s]) and (bb_lo[idx_s] > kc_lo[idx_s])
        if idx_s >= 1 and kc_up[idx_s] is not None and kc_up[idx_s - 1] is not None:
            if closes[idx_s] > kc_up[idx_s] and closes[idx_s - 1] <= kc_up[idx_s - 1]:
                kc_break_up_marks[idx_s] = True

    tenkan, kijun, span_a, span_b, fut_a, fut_b = calc_ichimoku(highs, lows)
    vol_profile, poc_price, overhead_wall = calc_volume_profile(highs, lows, closes, volumes)

    # 2) 하단 지표
    macd_line, macd_sig, macd_hist = calc_macd(
        closes, int(cfg["macd_fast"]), int(cfg["macd_slow"]), int(cfg["macd_signal"])
    )
    pdi, mdi, adx = calc_dmi_adx(highs, lows, closes, int(cfg["dmi_period"]))
    rsi = calc_rsi(closes, int(cfg["rsi_period"]))
    obv = calc_obv(closes, volumes)
    obv_ma20 = sma(obv, 20)
    vol_ma20 = sma(volumes, 20)

    i = n - 1
    p = closes[i]
    prev_p = closes[i - 1]
    change_krw = p - prev_p
    change_pct = (change_krw / prev_p * 100.0) if prev_p else 0.0

    cur_pdi = pdi[i] or 0.0
    cur_mdi = mdi[i] or 0.0
    prev_pdi = pdi[i - 1] if i >= 1 and pdi[i - 1] is not None else cur_pdi
    prev_mdi = mdi[i - 1] if i >= 1 and mdi[i - 1] is not None else cur_mdi
    prev2_pdi = pdi[i - 2] if i >= 2 and pdi[i - 2] is not None else prev_pdi

    cur_adx = adx[i] or 0.0
    prev_adx = adx[i - 1] if i >= 1 and adx[i - 1] is not None else cur_adx
    prev2_adx = adx[i - 2] if i >= 2 and adx[i - 2] is not None else prev_adx
    adx_rising = cur_adx > prev_adx
    adx_threshold = float(cfg["adx_threshold"])

    cur_macd = macd_line[i] or 0.0
    cur_sig = macd_sig[i] or 0.0
    cur_hist = macd_hist[i] or 0.0
    prev_hist = macd_hist[i - 1] if i >= 1 and macd_hist[i - 1] is not None else cur_hist
    prev2_hist = macd_hist[i - 2] if i >= 2 and macd_hist[i - 2] is not None else prev_hist

    cur_rsi = rsi[i] if rsi[i] is not None else 50.0
    cur_vol_ratio = (volumes[i] / vol_ma20[i]) if (vol_ma20[i] and vol_ma20[i] > 0) else 1.0
    obv_above_ma = (obv_ma20[i] is not None) and (obv[i] > obv_ma20[i])
    obv_rising_5 = (i >= 5) and (obv[i] > obv[i - 5])

    cloud_top = max(span_a[i], span_b[i]) if (span_a[i] is not None and span_b[i] is not None) else None
    cloud_bot = min(span_a[i], span_b[i]) if (span_a[i] is not None and span_b[i] is not None) else None
    above_cloud = (cloud_top is not None) and (p > cloud_top)
    in_cloud = (cloud_top is not None) and (cloud_bot <= p <= cloud_top)
    above_ma20 = (ma20[i] is not None) and (p >= ma20[i])
    above_ma60 = (ma60[i] is not None) and (p >= ma60[i])
    above_ma200 = (ma200[i] is not None) and (p >= ma200[i])

    # 3) TTM 스퀴즈 + 켈트너 채널 상단/하단 돌파 정밀 판정
    recent_sq_window = squeeze_on[max(0, n - 8):n]
    recent_sq_count = sum(1 for x in recent_sq_window if x)
    sq_now = squeeze_on[i]
    had_recent_sq = any(squeeze_on[max(0, n - 7):i]) or sq_now

    cur_kc_up = kc_up[i]
    cur_kc_lo = kc_lo[i]
    kc_above_up = (cur_kc_up is not None) and (p > cur_kc_up)
    kc_below_lo = (cur_kc_lo is not None) and (p < cur_kc_lo)
    kc_just_broke_up = any(kc_break_up_marks[max(0, n - 3):n]) and kc_above_up
    kc_up_gap_pct = ((cur_kc_up - p) / p * 100.0) if (cur_kc_up is not None and p > 0) else None
    kc_break_up_imminent = (
        (kc_up_gap_pct is not None)
        and (0.0 < kc_up_gap_pct <= 2.5)
        and (p > prev_p)
        and had_recent_sq
    )

    sq_kc_fired_up = had_recent_sq and kc_above_up and (cur_hist >= prev_hist or p > prev_p)
    sq_kc_fired_down = had_recent_sq and kc_below_lo
    sq_just_released_up = (
        (not sq_now)
        and any(squeeze_on[max(0, n - 5):i])
        and (bb_mid[i] is not None and p > bb_mid[i])
        and (cur_hist > prev_hist)
    )

    valid_widths = [w for w in bb_width[max(0, n - 60):n] if w is not None]
    cur_bb_w = bb_width[i] or 0.0
    bb_tight = False
    if valid_widths:
        sorted_w = sorted(valid_widths)
        pct_rank = sum(1 for w in sorted_w if w <= cur_bb_w) / len(sorted_w)
        bb_tight = pct_rank <= 0.30

    div_level, div_text = detect_bullish_divergence(closes, rsi)

    # 4) 멀티 타임프레임 데이터 준비 (일봉·주봉·월봉)
    daily_b = (mtf_bars or {}).get("1d") or (bars if timeframe == "1d" else None)
    weekly_b = (mtf_bars or {}).get("1wk") or (bars if timeframe == "1wk" else (resample_bars(daily_b, "1wk") if daily_b else None))
    monthly_b = (mtf_bars or {}).get("1mo") or (bars if timeframe == "1mo" else (resample_bars(daily_b, "1mo") if daily_b else (resample_bars(weekly_b, "1mo") if weekly_b else None)))

    # 5) 일봉·주봉·월봉 동시 골든크로스 & 주봉 전설급 대바닥 상시 감시
    mtf_confluence = compute_mtf_confluence(daily_b, weekly_b, monthly_b, mult, cfg)
    weekly_legend = compute_weekly_legend(weekly_b, mult, cfg, p)

    # ---------------------------------------------------------
    # 🔮 미래 레이더: 동시 공명 · 켈트너 돌파 · 골든크로스 직전 통합
    # ---------------------------------------------------------
    pre_signals = []

    # 0) 일봉·주봉·월봉 동시 골든크로스 최우선 노출!
    for h in mtf_confluence["highlights"]:
        if h["level"] in ("double", "triple"):
            pre_signals.append({
                "type": "confluence",
                "source_name": "동시공명",
                "tag": h["tag"],
                "title": h["title"],
                "detail": h["detail"],
            })

    # 1) TTM 스퀴즈 + 켈트너 채널 상단/하단 돌파
    if sq_kc_fired_up:
        vol_txt = f" (거래량 {cur_vol_ratio:.1f}배 동반!)" if cur_vol_ratio >= 1.25 else ""
        pre_signals.append({
            "type": "fresh",
            "source_name": "켈트너 돌파",
            "tag": "🚀 켈트너 상단 돌파",
            "title": "스퀴즈 해소 + 켈트너 채널 상단 돌파!",
            "detail": f"압축돼 있던 주가가 켈트너 채널 상단({fmt_krw(cur_kc_up)}) 위로 강하게 뚫고 마감했어요{vol_txt}. 추세가 길게 뻗기 좋은 핵심 자리입니다."
        })
    elif kc_break_up_imminent:
        pre_signals.append({
            "type": "imminent",
            "source_name": "켈트너 상단",
            "tag": "켈트너 돌파 임박",
            "title": "스퀴즈 후 켈트너 채널 상단 돌파 직전!",
            "detail": f"켈트너 상단({fmt_krw(cur_kc_up)})까지 불과 {kc_up_gap_pct:.1f}% 남았어요. {soon_window} 안에 여길 뚫고 마감하면 진짜 상방 폭발입니다."
        })
    elif kc_just_broke_up:
        pre_signals.append({
            "type": "fresh",
            "source_name": "켈트너 돌파",
            "tag": "🚀 켈트너 상단 돌파",
            "title": "켈트너 채널 상단 돌파 발생!",
            "detail": f"종가가 켈트너 채널 상단({fmt_krw(cur_kc_up)})을 위로 돌파하며 강한 매수 탄력을 보이고 있어요."
        })
    elif sq_kc_fired_down:
        pre_signals.append({
            "type": "danger",
            "source_name": "켈트너 하단 이탈",
            "tag": "⚠️ 켈트너 하단 이탈",
            "title": "스퀴즈 후 켈트너 하단 이탈 (하방 돌파 주의!)",
            "detail": f"압축 에너지가 아래쪽(켈트너 하단 {fmt_krw(cur_kc_lo)} 이탈)으로 터졌어요. 성급한 저점 매수는 피하세요."
        })
    elif sq_just_released_up:
        pre_signals.append({
            "type": "fresh",
            "source_name": "스퀴즈",
            "tag": "스퀴즈 상방 해제",
            "title": "스퀴즈 압축 해제 중 (상방 탄력)",
            "detail": f"볼린저밴드가 켈트너 채널 바깥으로 풀리기 시작했어요. 켈트너 상단({fmt_krw(cur_kc_up)})까지 돌파하면 완벽한 확인 신호입니다."
        })
    elif sq_now or (bb_tight and recent_sq_count >= 2):
        kc_hint = f" 위쪽 켈트너 상단({fmt_krw(cur_kc_up)}) 돌파 시 진입!" if cur_kc_up else ""
        pre_signals.append({
            "type": "coil",
            "source_name": "스퀴즈",
            "tag": "스퀴즈 압축 중",
            "title": "TTM 스퀴즈 압축 중! (변동성 폭발 대기)",
            "detail": f"볼린저밴드 폭({cur_bb_w:.1f}%)이 켈트너 채널 안으로 꾹 눌려 힘이 모였어요.{kc_hint}"
        })

    # 2) DMI (+DI / -DI)
    di_gap = cur_mdi - cur_pdi
    dmi_just_crossed = (cur_pdi > cur_mdi) and (prev_pdi <= prev_mdi)
    dmi_imminent = (
        (0 < di_gap <= 6.5)
        and (cur_pdi > prev_pdi)
        and (cur_mdi <= prev_mdi or (cur_pdi - prev2_pdi) > 1.5)
    )
    if dmi_just_crossed:
        pre_signals.append({
            "type": "fresh",
            "source_name": "DMI",
            "tag": "DMI 골든크로스",
            "title": "DMI 골든크로스 방금 발생! (사는 힘 역전)",
            "detail": f"사는 힘(+DI {cur_pdi:.1f})이 방금 파는 힘(-DI {cur_mdi:.1f})을 위로 뚫었어요. 추세 전환의 첫 신호입니다."
        })
    elif dmi_imminent:
        pre_signals.append({
            "type": "imminent",
            "source_name": "DMI",
            "tag": "DMI 임박",
            "title": "DMI 골든크로스 직전! (사는 힘 역전 임박)",
            "detail": f"사는 힘(+DI {cur_pdi:.1f})이 파는 힘(-DI {cur_mdi:.1f})을 {di_gap:.1f} 차이로 바짝 추격 중! {soon_window} 내 교차 가능성이 높아요."
        })

    # 3) MACD
    macd_just_crossed = (cur_hist > 0) and (prev_hist <= 0)
    hist_shrinking = (cur_hist < 0) and (cur_hist > prev_hist) and (prev_hist >= prev2_hist * 0.95)
    recent_min_h = min([h for h in macd_hist[max(0, n - 8):n] if h is not None] or [cur_hist])
    hist_recovered_ratio = (1.0 - (cur_hist / recent_min_h)) if recent_min_h < 0 else 0.0
    macd_imminent = hist_shrinking and (hist_recovered_ratio >= 0.45 or abs(cur_hist) <= p * 0.004)
    if macd_just_crossed:
        pre_signals.append({
            "type": "fresh",
            "source_name": "MACD",
            "tag": "MACD 골든크로스",
            "title": "MACD 골든크로스 방금 발생!",
            "detail": "단기 상승 속도가 평균을 앞질러 막대기가 양수(+)로 돌아섰어요."
        })
    elif macd_imminent:
        pre_signals.append({
            "type": "imminent",
            "source_name": "MACD",
            "tag": "MACD 임박",
            "title": "MACD 골든크로스 직전! (양전환 임박)",
            "detail": f"하락 막대가 연속으로 줄어들며 0선에 거의 다 왔어요(바닥 대비 {int(hist_recovered_ratio*100)}% 회복). {soon_window} 안에 상승 교차 예정!"
        })

    # 4) 이평선 (5·20)
    short_ma_lbl = "5주선·20주선" if timeframe == "1wk" else ("5월선·20월선" if timeframe == "1mo" else "5일선·20일선")
    ma5_lbl = "5주선" if timeframe == "1wk" else ("5월선" if timeframe == "1mo" else "5일선")
    ma20_lbl = "20주선" if timeframe == "1wk" else ("20월선" if timeframe == "1mo" else "20일선")
    if ma5[i] is not None and ma20[i] is not None and ma5[i - 1] is not None and ma20[i - 1] is not None:
        ma_just_crossed = (ma5[i] > ma20[i]) and (ma5[i - 1] <= ma20[i - 1])
        ma_gap_pct = (ma20[i] - ma5[i]) / ma20[i] * 100.0
        if ma_just_crossed:
            pre_signals.append({
                "type": "fresh",
                "source_name": "이평선(5·20)",
                "tag": "이평선 골든크로스",
                "title": f"이평선({short_ma_lbl}) 골든크로스 방금 발생!",
                "detail": f"{ma5_lbl}({fmt_krw(ma5[i])})이 {ma20_lbl}({fmt_krw(ma20[i])})을 방금 위로 뚫었어요."
            })
        elif 0 < ma_gap_pct <= 1.8 and ma5[i] > ma5[i - 1]:
            pre_signals.append({
                "type": "imminent",
                "source_name": "이평선(5·20)",
                "tag": "이평선 임박",
                "title": f"이평선({short_ma_lbl}) 골든크로스 직전!",
                "detail": f"{ma5_lbl}({fmt_krw(ma5[i])})이 {ma20_lbl}({fmt_krw(ma20[i])}) 턱밑({ma_gap_pct:.1f}% 차이)까지 올라와 {soon_window} 내 교차가 임박했어요."
            })

    # 5) 일목 구름대 돌파 직전
    if cloud_top is not None and not above_cloud:
        cloud_gap_pct = (cloud_top - p) / p * 100.0
        if 0 < cloud_gap_pct <= 4.5 and p > prev_p:
            pre_signals.append({
                "type": "imminent",
                "source_name": "구름대",
                "tag": "구름대 돌파 임박",
                "title": "일목 구름대(저항) 돌파 직전!",
                "detail": f"구름대 천장({fmt_krw(cloud_top)})까지 불과 {cloud_gap_pct:.1f}% 남았어요. {soon_window} 안에 여길 뚫으면 매물 부담이 확 줄어듭니다."
            })

    # 6) ADX 시동 직전
    if 14 <= cur_adx < adx_threshold and cur_adx > prev_adx > prev2_adx:
        pre_signals.append({
            "type": "coil",
            "source_name": "ADX",
            "tag": "ADX 시동 중",
            "title": "추세 힘(ADX) 시동 걸리는 중!",
            "detail": f"추세 힘이 {prev2_adx:.1f} → {prev_adx:.1f} → {cur_adx:.1f}로 연속 상승 중! {int(adx_threshold)}을 넘기면 본격 추세장입니다."
        })

    # ---------------------------------------------------------
    # 💎 희귀 대바닥 통합 (현재 차트 + 상시 주봉 전설 바닥)
    # ---------------------------------------------------------
    rare_bottom_reasons = []
    if weekly_legend["legend_triggered"] or weekly_legend["near_triggered"]:
        for r in weekly_legend["reasons"]:
            rare_bottom_reasons.append(f"[주봉] {r}")

    if timeframe != "1wk":
        if cur_rsi <= 30:
            rare_bottom_reasons.append(f"[{timeframe_unit(timeframe)} 차트] RSI가 {cur_rsi:.1f}로 단기 과매도 구간이에요.")
        if div_level >= 2:
            rare_bottom_reasons.append(f"[{timeframe_unit(timeframe)} 차트] {div_text}")
        if (cur_rsi <= 38) and obv_rising_5 and (p < closes[max(0, i - 5)]):
            rare_bottom_reasons.append("주가는 빠지는데 수급(OBV)은 몰래 올라오는 '세력 매집 괴리'가 보여요.")

    is_legend_bottom = weekly_legend["legend_triggered"]
    is_rare_bottom = (
        is_legend_bottom
        or weekly_legend["near_triggered"]
        or (cur_rsi <= 30)
        or (div_level >= 3)
        or (len(rare_bottom_reasons) >= 2)
    )

    # ---------------------------------------------------------
    # 🎯 6대 핵심 축 100점 만점 채점
    # ---------------------------------------------------------
    axes = []

    # 축 1: 추세 위치
    s1 = 0
    if above_ma20:
        s1 += 6
    if above_ma60:
        s1 += 4
    if above_ma200:
        s1 += 4
    elif ma200[i] is None:
        s1 += 2
    if above_cloud:
        s1 += 6
    elif in_cloud:
        s1 += 3

    if above_cloud and above_ma20:
        a1_status = "좋음"
        a1_plain = f"주가가 {ma20_lbl}({fmt_krw(ma20[i])})과 구름대 위에 안착해 상승 길목에 있어요."
    elif above_ma20 and not above_cloud:
        a1_status = "보통"
        a1_plain = f"단기선({ma20_lbl})은 넘었지만, 위쪽 구름대({fmt_krw(cloud_top)})가 천장 역할을 하고 있어요."
    else:
        a1_status = "주의"
        a1_plain = f"아직 {ma20_lbl}({fmt_krw(ma20[i])}) 아래에 있어 단기 하락 압력이 남아 있어요."

    axes.append({
        "id": "trend",
        "name": "차트 위치 (이평선 · 구름대)",
        "short_name": "차트 위치",
        "score": s1,
        "max": 20,
        "status": a1_status,
        "metric": f"{ma20_lbl} {'위' if above_ma20 else '아래'} · 구름대 {'위' if above_cloud else ('안' if in_cloud else '아래')}",
        "plain": a1_plain,
        "tip": f"주가가 {ma20_lbl}과 일목 구름대 위에 있을수록 위에 물린 매물이 적어 잘 올라가요."
    })

    # 축 2: 사는 힘 vs 파는 힘 & 추세 강도 (DMI + ADX)
    s2 = 0
    buy_wins = cur_pdi > cur_mdi
    ratio_str = ""
    if cur_pdi > 0 and cur_mdi > 0:
        ratio_str = f"{cur_pdi / cur_mdi:.1f}배" if buy_wins else f"{cur_mdi / cur_pdi:.1f}배"

    if buy_wins:
        s2 += 10
    elif dmi_imminent:
        s2 += 6

    adx_pass = cur_adx >= adx_threshold
    if adx_pass and adx_rising:
        s2 += 10
    elif adx_pass:
        s2 += 7
    elif cur_adx >= 15 and adx_rising:
        s2 += 4

    if buy_wins and adx_pass:
        a2_status = "좋음"
        a2_plain = f"사는 힘({cur_pdi:.1f})이 파는 힘({cur_mdi:.1f})을 이겼고, 추세 힘(ADX {cur_adx:.1f})도 탄탄해요!"
    elif buy_wins and not adx_pass:
        a2_status = "보통"
        a2_plain = f"사는 힘({cur_pdi:.1f})이 조금 앞서지만, 추세 힘(ADX {cur_adx:.1f})이 기준({int(adx_threshold)})보다 약해 아직 본격 출발 전이에요."
    elif dmi_imminent:
        a2_status = "임박"
        a2_plain = f"아직 파는 힘({cur_mdi:.1f})이 살짝 세지만, 사는 힘({cur_pdi:.1f})이 바짝 따라붙어 {soon_window} 내 역전 직전이에요!"
    else:
        a2_status = "주의"
        a2_plain = f"지금은 파는 힘({cur_mdi:.1f})이 사는 힘({cur_pdi:.1f})보다 {ratio_str or '더'} 세요. 무리한 매수는 피할 구간입니다."

    axes.append({
        "id": "dmi",
        "name": "사는 힘 · 추세강도 (DMI · ADX)",
        "short_name": "사는 힘 · ADX",
        "score": s2,
        "max": 20,
        "status": a2_status,
        "metric": f"사는 힘 {cur_pdi:.1f} vs 파는 힘 {cur_mdi:.1f} · ADX {cur_adx:.1f}",
        "plain": a2_plain,
        "tip": f"사는 힘(+DI)이 파는 힘(-DI)보다 크고, 추세강도(ADX)가 {int(adx_threshold)} 이상으로 올라갈 때가 승률이 가장 높아요.",
        "extra": {
            "pdi": round(cur_pdi, 1),
            "mdi": round(cur_mdi, 1),
            "adx": round(cur_adx, 1),
            "adx_threshold": adx_threshold,
            "adx_rising": adx_rising,
            "buy_wins": buy_wins,
            "imminent": dmi_imminent,
        }
    })

    # 축 3: 상승 탄력 (MACD + 다중 타임프레임 보너스)
    s3 = 0
    if cur_macd > cur_sig and cur_hist > 0:
        s3 += 11
        if cur_hist > prev_hist:
            s3 += 4
        elif cur_macd > 0:
            s3 += 2
        a3_status = "좋음"
        a3_plain = "MACD가 골든크로스 상태예요! 상승 탄력이 살아 있습니다."
    elif macd_imminent:
        s3 += 8
        a3_status = "임박"
        a3_plain = f"아직 교차 전이지만 하락 막대가 빠르게 줄어 {soon_window} 내 골든크로스 직전이에요!"
    elif cur_hist > prev_hist:
        s3 += 4
        a3_status = "보통"
        a3_plain = "하락 속도가 조금씩 누그러지며 바닥을 다지는 중이에요."
    else:
        a3_status = "주의"
        a3_plain = "MACD가 데드크로스(하락 탄력) 구간이라 아직 반등 신호가 없어요."

    macd_mtf_note = [h["title"] for h in mtf_confluence["highlights"] if h["indicator"] == "macd"]
    if macd_mtf_note:
        s3 = min(15, s3 + 2)
        a3_plain += f" ({macd_mtf_note[0]})"

    axes.append({
        "id": "macd",
        "name": "상승 탄력 (MACD · 일/주/월 동조)",
        "short_name": "MACD 탄력",
        "score": s3,
        "max": 15,
        "status": a3_status,
        "metric": "골든크로스 유지" if cur_hist > 0 else ("교차 임박 ⚡" if macd_imminent else "데드크로스"),
        "plain": a3_plain,
        "tip": "일봉 MACD 골든크로스가 주봉·월봉과 동시에 겹치면 추세 신뢰도가 훨씬 올라가요."
    })

    # 축 4: TTM 스퀴즈 & 켈트너 채널 돌파
    s4 = 0
    if sq_kc_fired_up:
        s4 = 15
        a4_status = "좋음"
        a4_metric = "🚀 스퀴즈+켈트너 상단 돌파!"
        a4_plain = f"스퀴즈 압축 이후 주가가 켈트너 채널 상단({fmt_krw(cur_kc_up)})을 위로 뚫었어요! 스나이퍼 최상급 돌파 자리입니다."
    elif kc_break_up_imminent:
        s4 = 12
        a4_status = "임박"
        a4_metric = f"⚡ 켈트너 상단 돌파 직전 (-{kc_up_gap_pct:.1f}%)"
        a4_plain = f"스퀴즈 압축 상태에서 켈트너 상단({fmt_krw(cur_kc_up)}) 턱밑까지 올라왔어요. 돌파 마감 시 강한 추세가 열립니다."
    elif kc_just_broke_up or kc_above_up:
        s4 = 13
        a4_status = "좋음"
        a4_metric = "🚀 켈트너 상단 돌파 유지"
        a4_plain = f"주가가 켈트너 채널 상단({fmt_krw(cur_kc_up)}) 위에서 강한 상승 추세를 타고 있어요."
    elif sq_kc_fired_down:
        s4 = 1
        a4_status = "주의"
        a4_metric = "⚠️ 켈트너 하단 이탈"
        a4_plain = f"스퀴즈 압축 후 켈트너 하단({fmt_krw(cur_kc_lo)}) 아래로 무너져 하방 압력이 강해요."
    elif sq_now:
        s4 = 10
        a4_status = "임박"
        a4_metric = f"스퀴즈 압축 중 (상단 {fmt_krw(cur_kc_up)})"
        a4_plain = f"볼린저밴드가 켈트너 채널 안으로 쏙 들어간 스퀴즈 압축 상태예요. {fmt_krw(cur_kc_up)} 상향 돌파를 지켜보세요."
    elif bb_tight:
        s4 = 8
        a4_status = "보통"
        a4_metric = f"밴드폭 압축 ({cur_bb_w:.1f}%)"
        a4_plain = f"볼린저밴드 폭({cur_bb_w:.1f}%)이 평소보다 좁아져 에너지를 모으는 중이에요."
    elif bb_mid[i] is not None and p > bb_mid[i]:
        s4 = 9
        a4_status = "좋음"
        a4_metric = f"볼린저 중심선 위 (상단 {fmt_krw(cur_kc_up)})"
        a4_plain = "볼린저 중심선 위에서 안정적으로 우상향하고 있어요."
    else:
        s4 = 3
        a4_status = "주의"
        a4_metric = f"밴드 중심선 아래 (폭 {cur_bb_w:.1f}%)"
        a4_plain = "볼린저 중심선 아래에 머물러 있어 아직 상방 돌파 탄력이 부족해요."

    axes.append({
        "id": "squeeze",
        "name": "스퀴즈 · 켈트너 돌파",
        "short_name": "스퀴즈·켈트너",
        "score": s4,
        "max": 15,
        "status": a4_status,
        "metric": a4_metric,
        "plain": a4_plain,
        "tip": "스퀴즈(압축) 뒤 캔들이 켈트너 채널 상단을 위로 뚫고 마감할 때 진짜 추세가 시작돼요."
    })

    # 축 5: RSI + 주봉 전설 바닥
    s5 = 0
    if is_legend_bottom:
        s5 = 15
        a5_status = "좋음"
        a5_plain = f"👑 주봉 RSI {weekly_legend['weekly_rsi']} + 200주선({fmt_krw(weekly_legend['weekly_ma200'])}) 터치! 역사적 대바닥 조건이 켜졌어요."
    elif div_level >= 3:
        s5 = 15
        a5_status = "좋음"
        a5_plain = f"RSI {cur_rsi:.1f} + 3중 상승 다이버전스! 추세 반전 확률이 아주 높은 희귀 자리예요."
    elif div_level == 2:
        s5 = 13
        a5_status = "좋음"
        a5_plain = f"RSI {cur_rsi:.1f} · 가격은 눌렸는데 매도 힘은 줄어드는 상승 다이버전스가 떴어요."
    elif 45 <= cur_rsi <= 65:
        s5 = 12
        a5_status = "좋음"
        a5_plain = f"RSI {cur_rsi:.1f} — 너무 비싸지도, 너무 죽지도 않은 딱 좋은 상승 구간이에요."
    elif cur_rsi <= 32:
        s5 = 11
        a5_status = "임박"
        a5_plain = f"RSI {cur_rsi:.1f} — 공포에 과하게 던져진 과매도 구간이라 반등이 나올 만한 자리예요."
    elif 32 < cur_rsi < 45:
        s5 = 8
        a5_status = "보통"
        a5_plain = f"RSI {cur_rsi:.1f} — 침체에서 조금씩 고개를 드는 회복 초입 구간이에요."
    else:
        s5 = 5
        a5_status = "주의"
        a5_plain = f"RSI {cur_rsi:.1f} — 단기 과열(비싼 구간)이라 추격 매수보다 눌림목이 안전해요."

    w_rsi_lbl = f" · 주봉RSI {weekly_legend['weekly_rsi']}" if weekly_legend["weekly_rsi"] is not None else ""
    axes.append({
        "id": "rsi",
        "name": "과열 · 공포 온도계 (RSI · 주봉 바닥)",
        "short_name": "과열·공포(RSI)",
        "score": s5,
        "max": 15,
        "status": a5_status,
        "metric": f"RSI {cur_rsi:.1f}{w_rsi_lbl}",
        "plain": a5_plain,
        "tip": "주봉 RSI 30 이하와 200주선 터치가 겹치면 일봉 화면에서도 자동으로 전설급 대바닥 경보가 뜹니다."
    })

    # 축 6: 진짜 수급 검증
    s6 = 0
    if obv_above_ma:
        s6 += 6
    elif obv_rising_5:
        s6 += 4
    if cur_vol_ratio >= 1.3 and p >= opens[i]:
        s6 += 5
    elif cur_vol_ratio >= 0.9:
        s6 += 3
    if overhead_wall < 0.65:
        s6 += 4
    elif overhead_wall < 0.85:
        s6 += 2

    wall_txt = "위쪽 매물벽이 얇아 가벼워요." if overhead_wall < 0.65 else "바로 위에 두꺼운 매물벽(저항)이 있어요."
    if obv_above_ma and cur_vol_ratio >= 1.2:
        a6_status = "좋음"
        a6_plain = f"거래량이 평소 대비 {cur_vol_ratio:.1f}배 늘고 수급(OBV)도 유입 중! {wall_txt}"
    elif obv_above_ma or obv_rising_5:
        a6_status = "보통"
        a6_plain = f"수급(OBV)이 조금씩 들어오는 중(거래량 {cur_vol_ratio:.1f}배). {wall_txt}"
    else:
        a6_status = "주의"
        a6_plain = f"거래량({cur_vol_ratio:.1f}배)과 수급(OBV)이 아직 약해요. 거래량 실린 양봉을 기다리세요."

    axes.append({
        "id": "volume",
        "name": "수급 · 매물벽 (거래량 · OBV)",
        "short_name": "수급 · 매물벽",
        "score": s6,
        "max": 15,
        "status": a6_status,
        "metric": f"거래량 {cur_vol_ratio:.1f}배 · OBV {'유입' if (obv_above_ma or obv_rising_5) else '약세'}",
        "plain": a6_plain,
        "tip": "거래량과 OBV가 같이 올라야 속임수(가짜 반등)가 아닌 진짜 매수세입니다."
    })

    total_score = sum(a["score"] for a in axes)

    # ---------------------------------------------------------
    # 🏆 최종 판정 등급 & 쉬운 행동 가이드
    # ---------------------------------------------------------
    has_imminent = any(ps["type"] == "imminent" for ps in pre_signals)
    has_fresh = any(ps["type"] == "fresh" for ps in pre_signals)

    if is_legend_bottom:
        grade_code = "rare_bottom"
        grade_badge = "👑 전설급 대바닥 경보!"
        grade_summary = f"주봉 RSI({weekly_legend['weekly_rsi']}) 30 이하 + 200주선({fmt_krw(weekly_legend['weekly_ma200'])}) 터치가 동시에 떴어요!"
        action_guide = (
            "3~4년에 한 번 나오는 아주 희귀한 구간이에요. 한 번에 몰빵하지 말고, "
            "거래량 실린 양봉이나 일봉 MACD·DMI 반등을 확인하며 천천히 나눠 담기 좋은 자리입니다."
        )
    elif total_score >= 72 and buy_wins and adx_pass:
        grade_code = "entry"
        if sq_kc_fired_up:
            grade_badge = "🔥 스퀴즈·켈트너 돌파 진입"
            grade_summary = f"스퀴즈 압축 후 켈트너 상단({fmt_krw(cur_kc_up)})을 강하게 뚫고 사는 힘·추세까지 완벽히 맞물렸어요!"
        elif mtf_confluence["has_double"]:
            grade_badge = "🔥 동시 골든크로스 진입 후보"
            grade_summary = "일봉·주봉 등 여러 기간에서 상승 신호가 동시에 겹친 고승률 자리입니다!"
        else:
            grade_badge = "🔥 강력한 진입 후보"
            grade_summary = "사는 힘이 우세하고 추세 강도·탄력·수급까지 겹친 확률 높은 상승 자리입니다."
        action_guide = (
            f"분할 매수를 검토할 만한 자리예요. 단, {ma20_lbl}({fmt_krw(ma20[i])})을 종가로 깨거나 "
            f"직전 저점 이탈 시 짧게 손절 기준을 꼭 잡아두세요."
        )
    elif is_rare_bottom:
        grade_code = "rare_bottom"
        grade_badge = "💎 대바닥 후보 (과매도·바닥 근접)"
        grade_summary = "최근 과하게 빠져 '공포 구간(과매도)'이나 장기 바닥선(200주선) 근처까지 온 드문 자리예요."
        action_guide = (
            "당장 내일 급등한다는 뜻은 아니에요! 떨어지는 칼날을 한 번에 잡기보단, "
            "거래량 실린 양봉이 나오거나 MACD/DMI가 고개를 들 때 천천히 나눠 담기 좋은 구간입니다."
        )
    elif has_imminent or (has_fresh and total_score >= 52) or mtf_confluence["has_double"]:
        grade_code = "imminent"
        imm_list = [ps["source_name"] for ps in pre_signals if ps["type"] == "imminent"]
        fresh_list = [ps["source_name"] for ps in pre_signals if ps["type"] == "fresh"]
        if mtf_confluence["has_double"]:
            top_h = next(h for h in mtf_confluence["highlights"] if h["level"] in ("double", "triple"))
            grade_badge = top_h["tag"]
            grade_summary = top_h["detail"]
        elif imm_list:
            joined = "·".join(imm_list[:3])
            if all(x in ("구름대", "켈트너 상단") for x in imm_list):
                grade_badge = f"🔮 {joined} 돌파 임박"
            else:
                grade_badge = f"🔮 {joined} 골든크로스 임박"
            grade_summary = f"{joined} 상승 신호가 {soon_window} 안에 터지기 직전이에요! 미리 눈여겨볼 타이밍입니다."
        else:
            joined = "·".join(fresh_list[:3])
            grade_badge = f"🔮 {joined} 신호 방금 발생"
            grade_summary = f"{joined} 상승 신호가 방금 발생했어요! 추세 힘(ADX)과 거래량이 따라붙는지 확인해 보세요."
        target_line = fmt_krw(cur_kc_up if (sq_now and cur_kc_up) else (cloud_top if (cloud_top and not above_cloud) else (bb_up[i] or ma20[i])))
        action_guide = (
            f"관심 목록 맨 위에 두고 지켜보세요. 거래량이 평소보다 늘면서 {target_line} 부근을 "
            f"뚫어주거나 추세 강도(ADX)가 {int(adx_threshold)}을 넘길 때가 진짜 타이밍입니다."
        )
    elif (buy_wins or cur_hist > 0 or sq_now or bb_tight) and (not adx_pass):
        grade_code = "coil"
        grade_badge = "⚡ 에너지 모으는 중 (출발 대기)"
        grade_summary = f"반등 조짐은 보이지만 추세 힘(ADX {cur_adx:.1f})이 아직 기준({int(adx_threshold)}) 아래라 횡보 중이에요."
        action_guide = (
            f"지금 들어가면 지루하게 흔들릴 수 있어요. ADX가 {int(adx_threshold)} 위로 고개를 들고 "
            f"{ma20_lbl}({fmt_krw(ma20[i])}) 또는 켈트너 상단({fmt_krw(cur_kc_up)})을 돌파할 때 움직이면 승률이 확 올라갑니다."
        )
    else:
        grade_code = "wait"
        grade_badge = "🛡️ 관망 / 매수 주의"
        grade_summary = "아직 파는 힘이 우세하거나 뚜렷한 상승 방향이 잡히지 않은 구간입니다."
        action_guide = (
            "굳이 무리해서 들어갈 자리가 아니에요. 사는 힘(+DI)이 올라오고 MACD 하락 막대가 "
            "줄어들 때까지 현금을 쥐고 기다리는 게 가장 현명합니다."
        )

    # 6) 목표 매도가격 계산
    sell_targets = compute_sell_targets(
        curr_price=p,
        daily_bars=daily_b,
        weekly_bars=weekly_b,
        monthly_bars=monthly_b,
        mult=mult,
        vol_profile_curr=vol_profile,
        cloud_top=cloud_top,
        bb_up=bb_up[i],
        atr_val=atr_series[i],
    )

    view_len = min(n, 130)
    s_idx = n - view_len

    def sl(arr):
        return [round(x, 2) if (x is not None and math.isfinite(x)) else None for x in arr[s_idx:]]

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "calc_ms": elapsed_ms,
        "timeframe": timeframe,
        "unit_label": unit,
        "soon_window": soon_window,
        "fx_rate": round(fx_rate, 2),
        "orig_currency": currency,
        "latest": {
            "date": dates[i],
            "price": round(p, 0),
            "price_orig": round(bars[i]["close"], 2),
            "change_krw": round(change_krw, 0),
            "change_pct": round(change_pct, 2),
            "volume": int(volumes[i]),
            "vol_ratio": round(cur_vol_ratio, 2),
            "pdi": round(cur_pdi, 1),
            "mdi": round(cur_mdi, 1),
            "adx": round(cur_adx, 1),
            "rsi": round(cur_rsi, 1),
            "macd": round(cur_macd, 1),
            "macd_sig": round(cur_sig, 1),
            "macd_hist": round(cur_hist, 1),
            "ma5": round(ma5[i], 0) if ma5[i] else None,
            "ma20": round(ma20[i], 0) if ma20[i] else None,
            "ma60": round(ma60[i], 0) if ma60[i] else None,
            "ma120": round(ma120[i], 0) if ma120[i] else None,
            "ma200": round(ma200[i], 0) if ma200[i] else None,
            "bb_up": round(bb_up[i], 0) if bb_up[i] else None,
            "bb_mid": round(bb_mid[i], 0) if bb_mid[i] else None,
            "bb_lo": round(bb_lo[i], 0) if bb_lo[i] else None,
            "kc_up": round(cur_kc_up, 0) if cur_kc_up else None,
            "kc_lo": round(cur_kc_lo, 0) if cur_kc_lo else None,
            "cloud_top": round(cloud_top, 0) if cloud_top else None,
            "cloud_bot": round(cloud_bot, 0) if cloud_bot else None,
            "poc_price": round(poc_price, 0) if poc_price else None,
        },
        "score": total_score,
        "grade": {
            "code": grade_code,
            "badge": grade_badge,
            "summary": grade_summary,
            "action": action_guide,
        },
        "pre_signals": pre_signals,
        "mtf_confluence": mtf_confluence,
        "weekly_legend": weekly_legend,
        "keltner_status": {
            "squeeze_now": sq_now,
            "fired_up": sq_kc_fired_up,
            "fired_down": sq_kc_fired_down,
            "imminent_up": kc_break_up_imminent,
            "kc_up": round(cur_kc_up) if cur_kc_up else None,
            "kc_lo": round(cur_kc_lo) if cur_kc_lo else None,
        },
        "rare_bottom": {
            "active": is_rare_bottom,
            "legend": is_legend_bottom,
            "reasons": rare_bottom_reasons,
        },
        "axes": axes,
        "sell_targets": sell_targets,
        "chart": {
            "dates": dates[s_idx:],
            "opens": sl(opens),
            "highs": sl(highs),
            "lows": sl(lows),
            "closes": sl(closes),
            "volumes": [int(v) for v in volumes[s_idx:]],
            "ma5": sl(ma5),
            "ma20": sl(ma20),
            "ma60": sl(ma60),
            "ma120": sl(ma120),
            "ma200": sl(ma200),
            "bb_up": sl(bb_up),
            "bb_mid": sl(bb_mid),
            "bb_lo": sl(bb_lo),
            "kc_up": sl(kc_up),
            "kc_lo": sl(kc_lo),
            "squeeze_on": squeeze_on[s_idx:],
            "kc_break_up_marks": kc_break_up_marks[s_idx:],
            "span_a": sl(span_a),
            "span_b": sl(span_b),
            "future_span_a": [round(x, 2) if x is not None else None for x in fut_a],
            "future_span_b": [round(x, 2) if x is not None else None for x in fut_b],
            "macd": sl(macd_line),
            "macd_sig": sl(macd_sig),
            "macd_hist": sl(macd_hist),
            "pdi": sl(pdi),
            "mdi": sl(mdi),
            "adx": sl(adx),
            "rsi": sl(rsi),
            "obv": sl(obv),
            "obv_ma20": sl(obv_ma20),
            "vol_profile": vol_profile,
        },
    }
