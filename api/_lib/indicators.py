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
    if timeframe == "4h":
        return "봉(4h)"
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
    """
    공식 John Carter TTM 스퀴즈 표준 켈트너 채널:
    - 볼린저밴드와 동일한 SMA(period) 중심선 + SMA(True Range, period) 사용
    - 주봉/월봉 추세장에서 EMA vs SMA 중심선 어긋남으로 스퀴즈가 사라지던 버그를 근본 해결합니다.
    """
    n = len(closes)
    mid = sma(closes, period)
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
    tr_sma = sma(tr, period)
    upper = [None] * n
    lower = [None] * n
    for i in range(n):
        if mid[i] is not None and tr_sma[i] is not None:
            upper[i] = mid[i] + mult * tr_sma[i]
            lower[i] = mid[i] - mult * tr_sma[i]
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
    rsi[period] = (50.0 if avg_gain == 0 else 100.0) if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        if avg_loss == 0:
            rsi[i] = 50.0 if avg_gain == 0 else 100.0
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
    """분봉/일봉 데이터를 일봉(1d)·주봉(1wk)·월봉(1mo)으로 자동 집계"""
    groups = {}
    order = []
    for b in bars:
        ds = str(b.get("date", ""))[:10]
        try:
            dt = datetime.datetime.strptime(ds, "%Y-%m-%d").date()
            if mode == "1d":
                key = ds
            elif mode == "1wk":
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



def detect_cloud_breakout(opens, highs, lows, closes, volumes, vol_ma20, ma20, span_a, span_b, fut_a, fut_b, timeframe="1d"):
    """
    ☁️ 일목 구름대 돌파 & 안착 (저평가 탈출) 정밀 감지 + 휩소 필터링
    - 캔들만 살짝 찌른 훼이크와 '이평선 동반·2~3일 안착·양운 전환·후행스팬 열림'을 구분합니다.
    """
    n = len(closes)
    i = n - 1
    unit = timeframe_unit(timeframe)
    ma20_lbl = "240분 20선" if timeframe == "4h" else ("20주선" if timeframe == "1wk" else ("20월선" if timeframe == "1mo" else "20일선"))
    marks = [False] * n

    def ctop(k):
        if 0 <= k < n and span_a[k] is not None and span_b[k] is not None:
            return max(span_a[k], span_b[k])
        return None

    def cbot(k):
        if 0 <= k < n and span_a[k] is not None and span_b[k] is not None:
            return min(span_a[k], span_b[k])
        return None

    # 차트 마커용: 과거 구름 아래에서 상단을 뚫고 올라온 봉 표시
    for k in range(1, n):
        t_cur, t_prev = ctop(k), ctop(k - 1)
        if t_cur is not None and t_prev is not None:
            if closes[k] > t_cur and closes[k - 1] <= t_prev:
                # 직전 12봉 중 최소 3봉 이상 구름 아래/안에 있었는지 체크 (자잘한 횡보 노이즈 제거)
                under_cnt = sum(
                    1 for j in range(max(0, k - 12), k)
                    if ctop(j) is not None and closes[j] <= ctop(j)
                )
                if under_cnt >= 3:
                    marks[k] = True

    cur_top = ctop(i)
    cur_bot = cbot(i)
    p = closes[i]
    prev_p = closes[i - 1] if i >= 1 else p

    if cur_top is None:
        return {
            "tier": "none", "points": 0, "marks": marks, "checks": [],
            "title": "", "tag": "", "detail": "", "chikou_open": False, "future_bullish": False,
        }

    above_cloud = p > cur_top
    in_cloud = cur_bot <= p <= cur_top

    # 최근 20봉 내 구름 상단 돌파 지점 찾기 (돌파 직후 1~2주 안착 흐름이 절벽처럼 끊기지 않게 보호)
    cross_idx = None
    for k in range(i, max(0, i - 21), -1):
        if marks[k]:
            cross_idx = k
            break

    # 최근 30봉 동안 구름 아래에 깔려있던 저평가/침체 이력 확인
    was_deep_under = sum(
        1 for k in range(max(0, i - 30), i)
        if cbot(k) is not None and closes[k] < cbot(k)
    ) >= 3

    # 연속 구름대 위 안착 일수
    hold_days = 0
    for k in range(i, max(-1, i - 15), -1):
        tk = ctop(k)
        if tk is not None and closes[k] > tk:
            hold_days += 1
        else:
            break

    # 휩소 필터 5가지 검증
    ma20_above_cloud = (ma20[i] is not None) and (ma20[i] >= cur_top)
    ma20_climbing_in = (
        ma20[i] is not None and i >= 3 and ma20[i - 3] is not None
        and ma20[i] >= cur_bot and ma20[i] > ma20[i - 3]
    )
    ma20_confirm = ma20_above_cloud or ma20_climbing_in

    # 미래 구름대 양운(빨강) 전환 여부
    valid_fut = [
        (a, b) for a, b in zip(fut_a or [], fut_b or [])
        if a is not None and b is not None
    ]
    future_bullish = bool(valid_fut and valid_fut[-1][0] > valid_fut[-1][1])

    # 후행스팬 상방 열림 (현재 종가 > 26봉 전 고가)
    chikou_open = (i >= 26) and (p > highs[i - 26])

    # 돌파 구간 거래량 동반 여부
    win_start = max(0, (cross_idx - 1) if cross_idx is not None else (i - 5))
    vol_confirm = any(
        (vol_ma20[k] and vol_ma20[k] > 0 and volumes[k] / vol_ma20[k] >= 1.25 and closes[k] >= opens[k])
        for k in range(win_start, i + 1)
    )

    checks = []
    if hold_days >= 2:
        checks.append(f"구름 위 {hold_days}{unit} 연속 안착")
    if ma20_above_cloud:
        checks.append(f"{ma20_lbl} 구름대 위 동반 돌파")
    elif ma20_climbing_in:
        checks.append(f"{ma20_lbl} 구름 상단 추격 상승")
    if future_bullish:
        checks.append("미래 구름 양운(빨강) 전환")
    if chikou_open:
        checks.append("후행스팬 상방 열림")
    if vol_confirm:
        checks.append("돌파 거래량 유입")

    confirm_cnt = len(checks)

    # Tier 판정
    if above_cloud and (cross_idx is not None or was_deep_under) and (hold_days >= 2 or ma20_confirm) and confirm_cnt >= 2:
        tier = "settled"
        pts = 10
        tag = "☁️ 구름대 완전 안착"
        title = "구름대 돌파 & 안착 완료! (저평가 추세 전환)"
        detail = (
            f"구름대 천장({fmt_krw(cur_top)}) 위로 올라와 안착했어요 "
            f"[{', '.join(checks[:3])}]. 휩소 위험이 낮아진 신뢰도 높은 상승 전환 자리입니다."
        )
    elif above_cloud and (cross_idx is not None or was_deep_under):
        tier = "fresh"
        pts = 7
        tag = "☁️ 구름대 돌파"
        title = "일목 구름대 상단 돌파 발생!"
        extra_c = f" ({', '.join(checks[:2])})" if checks else ""
        detail = (
            f"구름대 상단({fmt_krw(cur_top)})을 위로 뚫었어요{extra_c}. "
            f"1~2{unit} 동안 {fmt_krw(cur_top)}을 깨지 않고 버티면 완벽한 안착입니다."
        )
    elif (not above_cloud) and (
        ((0 < (cur_top - p) / p * 100.0 <= 5.0) and (p > closes[max(0, i - 3)]))
        or (in_cloud and p >= prev_p and (cur_top - p) / p * 100.0 <= 6.5)
    ):
        tier = "imminent"
        pts = 4
        gap_pct = (cur_top - p) / p * 100.0
        tag = "☁️ 구름대 돌파 임박"
        title = "일목 구름대(저항) 돌파 직전!"
        detail = (
            f"구름대 천장({fmt_krw(cur_top)})까지 불과 {gap_pct:.1f}% 남았어요"
            + (" (미래 구름 양운 전환 중!)" if future_bullish else "")
            + f". 여길 뚫고 안착하면 저평가 탈출 추세가 열립니다."
        )
    elif above_cloud and ma20_above_cloud and chikou_open:
        tier = "trend"
        pts = 6 if future_bullish else 4
        tag = "☁️ 구름 위 안착 유지" if future_bullish else ""
        title = ""
        detail = ""
    else:
        tier = "none"
        pts = 0
        tag = ""
        title = ""
        detail = ""

    return {
        "tier": tier,
        "points": pts,
        "marks": marks,
        "checks": checks,
        "hold_days": hold_days,
        "ma20_confirm": ma20_confirm,
        "future_bullish": future_bullish,
        "chikou_open": chikou_open,
        "cloud_top": round(cur_top) if cur_top else None,
        "tag": tag,
        "title": title,
        "detail": detail,
    }


def detect_dual_ma_breakout(opens, closes, volumes, vol_ma20, ma20, ma60, ma120, ma200, timeframe="1d"):
    """
    ⚡ 2개 이평선 동시 관통 돌파 (이중 이평선 돌파) 정밀 감지
    - 중기 핵심(20·60선)과 장기 대세 전환(60·120선, 60·200선, 120·200선)을 모두 감지합니다.
    - 두 이평선의 수렴(모임) 여부, 기울기 안정화, 거래량 동반, 안착 유지까지 검증합니다.
    """
    n = len(closes)
    i = n - 1
    unit = timeframe_unit(timeframe)
    suf = "선(240분)" if timeframe == "4h" else ("주선" if timeframe == "1wk" else ("월선" if timeframe == "1mo" else "일선"))
    marks = [False] * n

    pairs = [
        (ma60, ma200, f"60·200{suf}", "장기 대세"),
        (ma60, ma120, f"60·120{suf}", "중장기"),
        (ma120, ma200, f"120·200{suf}", "초장기"),
        (ma20, ma60, f"20·60{suf}", "중기 수급"),
    ]

    # 차트 마커용: 최근 45봉 내에서 2개 이평선을 1~3봉 사이에 동시에 뚫고 올라온 봉 표시
    for k in range(max(3, n - 45), n):
        for ma_a, ma_b, _, _ in pairs:
            if ma_a[k] is None or ma_b[k] is None:
                continue
            hi_ma = max(ma_a[k], ma_b[k])
            if closes[k] > hi_ma:
                prev_k = max(0, k - 3)
                if ma_a[prev_k] is not None and ma_b[prev_k] is not None:
                    lo_prev = min(ma_a[prev_k], ma_b[prev_k])
                    hi_prev = max(ma_a[k - 1], ma_b[k - 1]) if (ma_a[k - 1] and ma_b[k - 1]) else hi_ma
                    if closes[prev_k] < lo_prev and closes[k - 1] <= hi_prev:
                        marks[k] = True
                        break

    p = closes[i]
    best = None  # (rank_score, dict)

    for ma_a, ma_b, label, scope_lbl in pairs:
        if ma_a[i] is None or ma_b[i] is None:
            continue
        hi_now = max(ma_a[i], ma_b[i])
        lo_now = min(ma_a[i], ma_b[i])
        if lo_now <= 0:
            continue
        spread_pct = (hi_now - lo_now) / lo_now * 100.0

        # 1) 최근 1~20봉 안에 두 이평선 아래 -> 두 이평선 위 동시 관통 돌파 및 안착 유지 검사
        pierced_from = None
        if p > hi_now:
            for k in range(i - 1, max(-1, i - 21), -1):
                if ma_a[k] is None or ma_b[k] is None:
                    continue
                if closes[k] < min(ma_a[k], ma_b[k]):
                    pierced_from = k
                    break

        if pierced_from is not None:
            bars_since = i - pierced_from
            checks = []
            if spread_pct <= 7.0:
                checks.append(f"두 선 {spread_pct:.1f}% 수렴 돌파")
            vol_surge = any(
                (vol_ma20[k] and vol_ma20[k] > 0 and volumes[k] / vol_ma20[k] >= 1.25 and closes[k] >= opens[k])
                for k in range(pierced_from, i + 1)
            )
            if vol_surge:
                checks.append("거래량 증가 동반")
            hold_cnt = 0
            for k in range(i, pierced_from, -1):
                if ma_a[k] is not None and ma_b[k] is not None and closes[k] > max(ma_a[k], ma_b[k]):
                    hold_cnt += 1
                else:
                    break
            if hold_cnt >= 2:
                checks.append(f"{hold_cnt}{unit} 연속 위 안착")
            elif p > opens[i] and (p - hi_now) / hi_now >= 0.005:
                checks.append("강한 양봉 종가 돌파")

            prev5 = max(0, i - 5)
            slope_ok = (ma_b[prev5] is not None) and (ma_b[i] >= ma_b[prev5] * 0.985)
            if slope_ok:
                checks.append("장기선 하락 진정(횡보·우상향)")

            if bars_since > 10:
                # 돌파 후 11~20봉이 지났지만 여전히 두 이평선 위를 깨지 않고 안착 유지 중!
                tier = "hold"
                pts = 6
                tag = f"⚡ {label} 돌파 유지"
                title = f"이중 이평선({label}) 돌파 후 위쪽 안착 유지"
                detail = (
                    f"최근 {bars_since}{unit} 전 {label}을 돌파한 뒤 지금까지 상단선({fmt_krw(hi_now)}) 위를 "
                    f"안정적으로 지켜내고 있어요."
                )
                rank = (2, len(checks), -spread_pct)
            elif len(checks) >= 2:
                tier = "confirmed"
                pts = 10
                tag = f"⚡ {label} 이중돌파"
                title = f"이중 이평선({label}) 동시 관통 안착! ({scope_lbl} 전환)"
                detail = (
                    f"두 이평선({fmt_krw(lo_now)}·{fmt_krw(hi_now)})을 한 번에 위로 뚫고 안착했어요 "
                    f"[{', '.join(checks[:3])}]. 큰 수급이 들어온 신뢰도 높은 상승 초입입니다."
                )
                rank = (3, len(checks), -spread_pct)
            else:
                tier = "fresh"
                pts = 7
                tag = f"⚡ {label} 동시돌파"
                title = f"이중 이평선({label}) 동시 돌파!"
                detail = (
                    f"주가가 {label}({fmt_krw(lo_now)}·{fmt_krw(hi_now)}) 위로 올라섰어요. "
                    f"거래량이 유지되며 {fmt_krw(hi_now)} 위에서 안착하는지 확인해 보세요."
                )
                rank = (2, len(checks), -spread_pct)

            cand = {
                "tier": tier, "points": pts, "pair": label, "checks": checks,
                "spread_pct": round(spread_pct, 1), "upper_ma": round(hi_now), "lower_ma": round(lo_now),
                "tag": tag, "title": title, "detail": detail,
            }
            if best is None or rank > best[0]:
                best = (rank, cand)
            continue

        # 2) 수렴 후 이중 이평선 관통 직전(임박) 검사
        if spread_pct <= 5.5 and p <= hi_now:
            gap_pct = (hi_now - p) / p * 100.0
            if 0.0 < gap_pct <= 3.5 and p > closes[max(0, i - 3)]:
                cand = {
                    "tier": "imminent", "points": 4, "pair": label,
                    "checks": [f"두 선 {spread_pct:.1f}% 바짝 수렴", f"상단선까지 {gap_pct:.1f}% 남음"],
                    "spread_pct": round(spread_pct, 1), "upper_ma": round(hi_now), "lower_ma": round(lo_now),
                    "tag": f"⚡ {label} 돌파 임박",
                    "title": f"이중 이평선({label}) 수렴·관통 직전!",
                    "detail": (
                        f"{label}({fmt_krw(lo_now)}·{fmt_krw(hi_now)})이 {spread_pct:.1f}% 간격으로 바짝 모여 "
                        f"돌파까지 {gap_pct:.1f}% 남았어요. 거래량 실린 양봉으로 뚫으면 강한 추세가 열립니다."
                    ),
                }
                rank = (1, -gap_pct, -spread_pct)
                if best is None or rank > best[0]:
                    best = (rank, cand)

    if best is None:
        return {
            "tier": "none", "points": 0, "pair": "", "checks": [], "marks": marks,
            "tag": "", "title": "", "detail": "",
        }
    out = best[1]
    out["marks"] = marks
    return out



def detect_cup_and_handle(opens, highs, lows, closes, volumes, vol_ma20, timeframe="1d"):
    """
    ☕ 컵앤핸들 (Cup & Handle — William O'Neil) 정밀 감지
    - 좌측 테두리(고점) -> 둥근 U자형 컵 바닥(깊이 12~45%) -> 우측 테두리 회복 -> 거래량 감소 손잡이(3~15% 조정)
    - 급락 V자 패턴을 거르고 실제 둥근 바닥 + 손잡이 돌파/임박만 선별합니다.
    """
    n = len(closes)
    i = n - 1
    unit = timeframe_unit(timeframe)
    empty = {
        "tier": "none", "points": 0, "rim_price": None, "cup_depth_pct": 0.0,
        "handle_depth_pct": 0.0, "checks": [], "tag": "", "title": "", "detail": "",
    }
    if n < 36:
        return empty

    lookback = min(n - 1, 115)
    start_idx = n - 1 - lookback
    p = closes[i]

    best = None  # (rank, dict)

    # 손잡이 길이 3~18봉, 컵 전체 길이 18~95봉 탐색
    # 우측 테두리(right_rim_idx)는 최근 2~18봉 사이 고점 후보에서 찾음
    r_start = max(start_idx + 18, n - 19)
    r_end = n - 2  # 최소 1~2봉은 손잡이/돌파 여유

    # 우측 테두리 후보 (최근 구간 최고점 + 상위 국지 고점)
    r_candidates = set()
    if r_end >= r_start:
        max_r = max(range(r_start, r_end + 1), key=lambda k: highs[k])
        r_candidates.add(max_r)
        for k in range(r_start + 1, r_end):
            if highs[k] >= highs[k - 1] and highs[k] >= highs[k + 1]:
                r_candidates.add(k)

    for r_idx in r_candidates:
        right_rim = highs[r_idx]
        if right_rim <= 0:
            continue

        # 손잡이 구간: r_idx 이후 ~ 현재(i)
        handle_len = i - r_idx
        if handle_len < 2 or handle_len > 20:
            continue

        # 좌측 테두리 탐색: r_idx 기준 16~90봉 이전 구간 중 최고점
        l_win_start = max(start_idx, r_idx - 90)
        l_win_end = r_idx - 16
        if l_win_end <= l_win_start:
            continue
        l_idx = max(range(l_win_start, l_win_end + 1), key=lambda k: highs[k])
        left_rim = highs[l_idx]
        if left_rim <= 0:
            continue

        # 좌·우 테두리 높이 균형 (우측이 좌측의 90% ~ 107% 범위)
        rim_ratio = right_rim / left_rim
        if not (0.90 <= rim_ratio <= 1.07):
            continue

        # 컵 바닥: l_idx와 r_idx 사이 최저점
        cup_span = r_idx - l_idx
        if cup_span < 16:
            continue
        b_idx = min(range(l_idx + 2, r_idx - 1), key=lambda k: lows[k])
        cup_low = lows[b_idx]
        rim_pivot = max(left_rim, right_rim)
        cup_depth_pct = (rim_pivot - cup_low) / rim_pivot * 100.0
        if not (11.0 <= cup_depth_pct <= 46.0):
            continue

        # U자형 둥근 바닥 검증 (급락 V자 제외: 바닥이 컵 중간 15%~85% 구간에 위치 & 바닥권 체류)
        b_pos = (b_idx - l_idx) / cup_span
        if not (0.15 <= b_pos <= 0.85):
            continue
        bottom_zone_limit = cup_low + (rim_pivot - cup_low) * 0.38
        bottom_bars = sum(1 for k in range(l_idx + 1, r_idx) if closes[k] <= bottom_zone_limit)
        if bottom_bars < 3:
            continue

        # 손잡이 검증: r_idx+1 ~ i 구간 저점이 테두리 대비 1.5%~16% 이내 조정 (컵 깊이의 50% 초과 하락 금지)
        h_lows = lows[r_idx + 1:i + 1]
        if not h_lows:
            continue
        handle_low = min(h_lows)
        handle_depth_pct = (right_rim - handle_low) / right_rim * 100.0
        if handle_depth_pct > min(16.5, cup_depth_pct * 0.55):
            continue
        if handle_depth_pct < 1.2 and p <= right_rim:
            continue

        # 거래량 검증: 손잡이 구간 평균 거래량이 컵 우측 상승 구간보다 줄어들었는지 확인
        cup_vols = volumes[b_idx:r_idx + 1]
        hdl_vols = volumes[r_idx + 1:i] if i > r_idx + 1 else volumes[r_idx + 1:i + 1]
        avg_cup_v = (sum(cup_vols) / len(cup_vols)) if cup_vols else 0.0
        avg_hdl_v = (sum(hdl_vols) / len(hdl_vols)) if hdl_vols else 0.0
        vol_dry_in_handle = (avg_cup_v > 0) and (avg_hdl_v <= avg_cup_v * 0.95)

        cur_vol_ok = bool(vol_ma20[i] and vol_ma20[i] > 0 and volumes[i] >= vol_ma20[i] * 1.15)
        pivot_price = right_rim

        checks = [
            f"U자형 컵 깊이 {cup_depth_pct:.1f}% ({cup_span}{unit})",
            f"손잡이 조정 -{handle_depth_pct:.1f}% ({handle_len}{unit})",
        ]
        if vol_dry_in_handle:
            checks.append("손잡이 거래량 감소(매물 소화)")

        # 상태 판정: 돌파 / 손잡이 돌파 임박
        if p >= pivot_price * 0.998 and p >= opens[i] * 0.995:
            # 최근 1~4봉 내 돌파
            just_broke = any(closes[k] < pivot_price for k in range(max(r_idx + 1, i - 4), i))
            if just_broke or p <= pivot_price * 1.07:
                if cur_vol_ok:
                    checks.append("돌파 거래량 증가 동반")
                tier = "breakout"
                pts = 10
                tag = "☕ 컵앤핸들 돌파!"
                title = f"☕ 컵앤핸들 손잡이 돌파 발생! (돌파선 {fmt_krw(pivot_price)})"
                detail = (
                    f"둥근 U자 바닥(깊이 {cup_depth_pct:.1f}%)과 손잡이(-{handle_depth_pct:.1f}%)를 거쳐 "
                    f"돌파선({fmt_krw(pivot_price)}) 위로 올라섰어요 [{', '.join(checks[:3])}]. 대표적 대세 상승 패턴입니다."
                )
                rank = (3, 1 if vol_dry_in_handle else 0, -handle_depth_pct)
            else:
                continue
        elif p >= pivot_price * 0.935 and p < pivot_price:
            gap_pct = (pivot_price - p) / p * 100.0
            tier = "imminent"
            pts = 7
            tag = "☕ 컵앤핸들 돌파 임박"
            title = f"☕ 컵앤핸들 손잡이 완성 · 돌파 직전! (-{gap_pct:.1f}%)"
            detail = (
                f"U자 컵(깊이 {cup_depth_pct:.1f}%) 이후 손잡이(-{handle_depth_pct:.1f}%)가 깔끔하게 만들어졌어요. "
                f"돌파선({fmt_krw(pivot_price)})까지 불과 {gap_pct:.1f}% 남아 거래량 실리면 큰 시세가 나오기 좋은 자리입니다."
            )
            rank = (2, 1 if vol_dry_in_handle else 0, -gap_pct)
        else:
            continue

        cand = {
            "tier": tier, "points": pts, "rim_price": round(pivot_price),
            "cup_depth_pct": round(cup_depth_pct, 1), "handle_depth_pct": round(handle_depth_pct, 1),
            "checks": checks, "tag": tag, "title": title, "detail": detail,
        }
        if best is None or rank > best[0]:
            best = (rank, cand)

    if best is not None:
        return best[1]

    # 손잡이 형성 전 '컵 우측 테두리 회복 중' 약신호 체크
    if n >= 45:
        w_start = max(0, n - 85)
        l_idx = max(range(w_start, n - 18), key=lambda k: highs[k])
        left_rim = highs[l_idx]
        b_idx = min(range(l_idx + 2, n - 4), key=lambda k: lows[k])
        cup_low = lows[b_idx]
        depth = (left_rim - cup_low) / left_rim * 100.0 if left_rim > 0 else 0.0
        if 14.0 <= depth <= 45.0 and (left_rim * 0.90 <= p <= left_rim * 0.995) and p > closes[max(0, i - 5)]:
            gap = (left_rim - p) / p * 100.0
            return {
                "tier": "forming", "points": 4, "rim_price": round(left_rim),
                "cup_depth_pct": round(depth, 1), "handle_depth_pct": 0.0,
                "checks": [f"U자 컵 깊이 {depth:.1f}% 회복 중", f"좌측 고점({fmt_krw(left_rim)})까지 {gap:.1f}%"],
                "tag": "☕ 컵 우측 회복 중",
                "title": "☕ 컵앤핸들 — 컵 우측 테두리 회복 중",
                "detail": f"깊이 {depth:.1f}%의 둥근 바닥을 다지고 좌측 고점({fmt_krw(left_rim)}) 부근까지 올라왔어요. 짧은 손잡이 조정 후 돌파를 주시하세요.",
            }

    return empty


def detect_vcp_pattern(opens, highs, lows, closes, volumes, vol_ma20, ma60, timeframe="1d"):
    """
    📐 VCP (변동성 축소 패턴 — Mark Minervini Volatility Contraction Pattern)
    - 3개 연속 구간(약 45봉)에 걸쳐 변동폭이 단계적으로 축소 (예: 18% -> 10% -> 4.5%)
    - 마지막 타이트 구간에서 거래량 감소 + 피벗 고점 상단 응축/돌파
    """
    n = len(closes)
    i = n - 1
    empty = {
        "tier": "none", "points": 0, "pivot_price": None, "contractions": [],
        "checks": [], "tag": "", "title": "", "detail": "",
    }
    if n < 50:
        return empty

    p = closes[i]
    # 60선 위(또는 3% 이내 근접) 강세 베이스에서만 VCP 인정
    if ma60[i] is not None and p < ma60[i] * 0.97:
        return empty

    # 최근 45봉을 3개 구간(18봉 -> 15봉 -> 12봉)으로 나눠 변동폭 축소 확인
    seg1_h, seg1_l = max(highs[n - 46:n - 28]), min(lows[n - 46:n - 28])
    seg2_h, seg2_l = max(highs[n - 28:n - 13]), min(lows[n - 28:n - 13])
    seg3_h, seg3_l = max(highs[n - 13:n - 1]), min(lows[n - 13:n - 1])

    if seg1_h <= 0 or seg2_h <= 0 or seg3_h <= 0:
        return empty

    r1 = (seg1_h - seg1_l) / seg1_h * 100.0
    r2 = (seg2_h - seg2_l) / seg2_h * 100.0
    r3 = (seg3_h - seg3_l) / seg3_h * 100.0

    # 단계적 수축 조건: r1 >= 8%, r2 < r1 * 0.85, r3 < r2 * 0.85, r3 <= 9.5%
    if not (r1 >= 8.0 and r2 < r1 * 0.85 and r3 < r2 * 0.85 and r3 <= 9.5):
        return empty

    # 저점이 점차 높아지거나 지지 유지 (Higher Lows)
    if seg3_l < seg1_l * 0.97:
        return empty

    # 거래량 수축 확인 (마지막 구간 평균 거래량 < 앞 구간 평균 거래량)
    v_early = sum(volumes[n - 46:n - 13]) / 33.0
    v_late = sum(volumes[n - 13:n - 1]) / 12.0
    vol_dry = (v_early > 0) and (v_late <= v_early * 0.92)

    pivot = max(seg2_h, seg3_h)
    contractions = [round(r1, 1), round(r2, 1), round(r3, 1)]
    checks = [f"변동폭 3단 축소 ({r1:.1f}% → {r2:.1f}% → {r3:.1f}%)"]
    if vol_dry:
        checks.append("마지막 구간 거래량 감소(매도 고갈)")

    if p > seg3_h and p >= pivot * 0.995 and p >= opens[i]:
        cur_vol_surge = bool(vol_ma20[i] and vol_ma20[i] > 0 and volumes[i] >= vol_ma20[i] * 1.2)
        if cur_vol_surge:
            checks.append("피벗 돌파 거래량 폭발")
        return {
            "tier": "breakout", "points": 9, "pivot_price": round(pivot),
            "contractions": contractions, "checks": checks,
            "tag": "📐 VCP 피벗 돌파!",
            "title": f"📐 VCP(변동성 축소) 피벗 돌파! ({r1:.0f}%→{r2:.0f}%→{r3:.0f}%)",
            "detail": f"변동폭이 3단계({r1:.1f}%→{r2:.1f}%→{r3:.1f}%)로 좁혀지며 매물이 마른 뒤 피벗({fmt_krw(pivot)})을 위로 뚫었어요!",
        }
    elif p >= pivot * 0.945 and (vol_dry or r3 <= 6.5):
        gap = max(0.0, (pivot - p) / p * 100.0)
        return {
            "tier": "tight", "points": 6, "pivot_price": round(pivot),
            "contractions": contractions, "checks": checks,
            "tag": "📐 VCP 초압축 임박",
            "title": f"📐 VCP 변동성 3단 축소 완료 · 돌파 임박! (-{gap:.1f}%)",
            "detail": f"변동폭이 {r1:.1f}%→{r2:.1f}%→{r3:.1f}%로 타이트하게 눌렸어요. 피벗({fmt_krw(pivot)}) 돌파 시 강한 슈팅이 나오기 좋은 자리입니다.",
        }

    return empty


def detect_double_bottom(opens, highs, lows, closes, rsi, volumes, vol_ma20, timeframe="1d"):
    """
    🇼 쌍바닥 (W-패턴 / Double Bottom) + 넥라인 돌파 정밀 감지
    - 두 개의 뚜렷한 스윙 저점(간격 8~55봉, 2차 저점이 1차 대비 -3.5% ~ +6% 범위)
    - 특히 2차 저점이 1차보다 높거나 RSI가 더 높은 '짝궁댕이·다이버전스 쌍바닥'에 높은 신뢰도 부여
    """
    n = len(closes)
    i = n - 1
    empty = {
        "tier": "none", "points": 0, "neckline": None, "low1": None, "low2": None,
        "checks": [], "tag": "", "title": "", "detail": "",
    }
    if n < 35:
        return empty

    lookback = min(n - 3, 95)
    start = max(2, n - lookback)

    # 스윙 저점(국지 최저) 탐색
    pivots = []
    for k in range(start, n - 2):
        if lows[k] <= lows[k - 1] and lows[k] <= lows[k - 2] and lows[k] <= lows[k + 1] and lows[k] <= lows[k + 2]:
            pivots.append(k)

    # 근접 저점 병합 (최소 6봉 간격)
    merged = []
    for k in pivots:
        if not merged or (k - merged[-1]) >= 6:
            merged.append(k)
        elif lows[k] < lows[merged[-1]]:
            merged[-1] = k

    if len(merged) < 2:
        return empty

    p = closes[i]
    # 가장 최근 2차 저점 후보(최근 25봉 이내)와 짝이 되는 1차 저점 탐색
    best = None
    for idx2_pos in range(len(merged) - 1, 0, -1):
        i2 = merged[idx2_pos]
        if (i - i2) > 25:
            break
        l2 = lows[i2]
        for idx1_pos in range(idx2_pos - 1, -1, -1):
            i1 = merged[idx1_pos]
            span = i2 - i1
            if span < 8 or span > 60:
                continue
            l1 = lows[i1]
            if l1 <= 0:
                continue
            diff_pct = (l2 - l1) / l1 * 100.0
            # 2차 저점이 1차 저점 대비 -3.5% ~ +6.5% 범위 (짝궁댕이 쌍바닥 포함!)
            if not (-3.5 <= diff_pct <= 6.5):
                continue

            # 중간 넥라인 고점 확인 (두 저점 대비 최소 +6% 이상 반등했어야 진짜 W자!)
            neck_idx = max(range(i1 + 1, i2), key=lambda k: highs[k])
            neck = highs[neck_idx]
            min_l = min(l1, l2)
            height_pct = (neck - min_l) / min_l * 100.0
            if height_pct < 6.0:
                continue

            # 2차 저점 이후 현재가가 넥라인을 돌파했거나 턱밑(-5.5%)까지 회복했는지 체크
            rsi_higher = (rsi[i1] is not None and rsi[i2] is not None and rsi[i2] > rsi[i1] + 1.5)
            higher_low = l2 >= l1 * 0.995
            checks = [f"1·2차 바닥 지지 ({fmt_krw(l1)} → {fmt_krw(l2)})"]
            if higher_low:
                checks.append("2차 저점 상승(짝궁댕이 쌍바닥)")
            if rsi_higher:
                checks.append("2차 바닥 RSI 상승 다이버전스")

            if p >= neck * 0.998 and p <= neck * 1.09:
                # 넥라인 돌파 (최근 1~6봉 이내 돌파)
                recent_below = any(closes[k] < neck for k in range(max(i2, i - 6), i))
                if not recent_below:
                    continue
                if vol_ma20[i] and vol_ma20[i] > 0 and volumes[i] >= vol_ma20[i] * 1.15:
                    checks.append("넥라인 돌파 거래량 동반")
                cand = {
                    "tier": "breakout", "points": 9, "neckline": round(neck),
                    "low1": round(l1), "low2": round(l2), "checks": checks,
                    "tag": "🇼 쌍바닥 넥라인 돌파!",
                    "title": f"🇼 쌍바닥(W-패턴) 넥라인 돌파! ({fmt_krw(neck)})",
                    "detail": f"두 번의 바닥({fmt_krw(l1)}·{fmt_krw(l2)})을 다진 뒤 중간 고점 넥라인({fmt_krw(neck)})을 위로 뚫었어요 [{', '.join(checks[:2])}].",
                }
                rank = (3, 1 if rsi_higher else 0, 1 if higher_low else 0)
            elif p >= neck * 0.945 and p < neck and p > closes[max(i2, i - 4)]:
                gap = (neck - p) / p * 100.0
                cand = {
                    "tier": "imminent", "points": 6, "neckline": round(neck),
                    "low1": round(l1), "low2": round(l2), "checks": checks,
                    "tag": "🇼 쌍바닥 돌파 임박",
                    "title": f"🇼 쌍바닥(W-패턴) 넥라인 돌파 직전! (-{gap:.1f}%)",
                    "detail": f"이중 바닥({fmt_krw(l1)}·{fmt_krw(l2)}) 완성 후 넥라인({fmt_krw(neck)})까지 {gap:.1f}% 남았어요. 여길 뚫으면 본격 추세 반전입니다.",
                }
                rank = (2, 1 if rsi_higher else 0, -gap)
            else:
                continue

            if best is None or rank > best[0]:
                best = (rank, cand)

    return best[1] if best is not None else empty


def eval_long_squeeze_from_bars(bars, mult, cfg):
    """
    주어진 봉 리스트(예: 일봉에서 집계한 주봉)에서 '상방 편향 롱 스퀴즈(압축 또는 방금 상방 돌파)' 여부를 판별합니다.
    - 100% 결정론적으로 동작하여 스캐너/관심목록/상세화면 점수가 단 1점도 어긋나지 않습니다.
    """
    if not bars or len(bars) < 26:
        return {"active": False, "fired": False, "squeeze_bars": 0, "level": 0}
    hs = [b["high"] * mult for b in bars]
    ls = [b["low"] * mult for b in bars]
    cs = [b["close"] * mult for b in bars]
    n = len(cs)
    i = n - 1

    bb_u, bb_m, bb_l, _ = calc_bollinger(cs, int(cfg["bb_period"]), float(cfg["bb_mult"]))
    kc_u, _, kc_l = calc_keltner(hs, ls, cs, int(cfg["kc_period"]), float(cfg["kc_mult"]))
    _, _, hist = calc_macd(cs, int(cfg["macd_fast"]), int(cfg["macd_slow"]), int(cfg["macd_signal"]))

    sq = [
        bool(bb_u[k] is not None and kc_u[k] is not None and bb_u[k] < kc_u[k] and bb_l[k] > kc_l[k])
        for k in range(n)
    ]
    sq_now = sq[i]
    had_recent = any(sq[max(0, n - 5):i]) or sq_now
    if not had_recent:
        return {"active": False, "fired": False, "squeeze_bars": 0, "level": 0}

    # 연속 스퀴즈 봉 수
    sq_streak = 0
    for k in range(i, max(-1, i - 25), -1):
        if sq[k]:
            sq_streak += 1
        elif sq_streak > 0:
            break

    # 상방 편향(롱) 체크: 종가 > 중심선 또는 MACD 히스토그램 상승/양수
    cur_h = hist[i] if hist[i] is not None else 0.0
    prev_h = hist[i - 1] if (i >= 1 and hist[i - 1] is not None) else cur_h
    bull_bias = ((bb_m[i] is not None and cs[i] >= bb_m[i] * 0.99) or cur_h > prev_h or cur_h > 0)
    fired_up = had_recent and (kc_u[i] is not None and cs[i] > kc_u[i]) and bull_bias

    return {
        "active": bool(had_recent and bull_bias),
        "fired": bool(fired_up),
        "squeeze_bars": sq_streak,
        "level": 2 if sq_now else 1,
    }


def analyze_bars(bars, settings=None, fx_rate=1.0, currency="KRW", timeframe="1d", mtf_bars=None):
    """전체 지표 + 일·주·월봉 동시 골든크로스 + 켈트너 돌파 + 주봉 전설 바닥 + 목표 매도가격 계산"""
    t0 = time.perf_counter()
    cfg = dict(DEFAULT_SETTINGS)
    if settings:
        cfg.update(settings)

    unit = timeframe_unit(timeframe)
    soon_window = "4~12시간(240분봉 1~3개)" if timeframe == "4h" else f"1~3{unit}"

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

    eff_bb_p = min(int(cfg["bb_period"]), max(10, n - 2)) if n < int(cfg["bb_period"]) + 2 else int(cfg["bb_period"])
    eff_kc_p = min(int(cfg["kc_period"]), max(10, n - 2)) if n < int(cfg["kc_period"]) + 2 else int(cfg["kc_period"])
    kc_mult_std = float(cfg["kc_mult"])

    bb_up, bb_mid, bb_lo, bb_width = calc_bollinger(closes, eff_bb_p, float(cfg["bb_mult"]))
    kc_up, kc_mid, kc_lo = calc_keltner(highs, lows, closes, eff_kc_p, kc_mult_std)
    kc_up_wide, _, kc_lo_wide = calc_keltner(highs, lows, closes, eff_kc_p, max(2.0, kc_mult_std + 0.5))
    kc_up_tight, _, kc_lo_tight = calc_keltner(highs, lows, closes, eff_kc_p, min(1.0, max(0.8, kc_mult_std - 0.5)))
    _, atr_series = calc_atr_wilder(highs, lows, closes, min(14, max(8, n - 2)))

    # 3단계 스퀴즈 레벨: 3=초압축(1.0x), 2=표준 스퀴즈(1.5x), 1=저압축(2.0x), 0=일반
    squeeze_levels = [0] * n
    squeeze_on = [False] * n
    kc_break_up_marks = [False] * n
    for idx_s in range(n):
        if bb_up[idx_s] is not None and kc_up[idx_s] is not None:
            if kc_up_tight[idx_s] is not None and bb_up[idx_s] < kc_up_tight[idx_s] and bb_lo[idx_s] > kc_lo_tight[idx_s]:
                squeeze_levels[idx_s] = 3
                squeeze_on[idx_s] = True
            elif bb_up[idx_s] < kc_up[idx_s] and bb_lo[idx_s] > kc_lo[idx_s]:
                squeeze_levels[idx_s] = 2
                squeeze_on[idx_s] = True
            elif kc_up_wide[idx_s] is not None and bb_up[idx_s] < kc_up_wide[idx_s] and bb_lo[idx_s] > kc_lo_wide[idx_s]:
                squeeze_levels[idx_s] = 1
                # 주봉/월봉은 큰 봉이라 저압축(2.0x)도 시각적 압축 구간으로 함께 추적
                squeeze_on[idx_s] = timeframe in ("1wk", "1mo")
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
    cur_vol_ratio = (volumes[i] / vol_ma20[i]) if (vol_ma20[i] and vol_ma20[i] > 0) else 0.0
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
    daily_b = (mtf_bars or {}).get("1d") or (bars if timeframe == "1d" else (resample_bars(bars, "1d") if timeframe == "4h" else None))
    weekly_b = (mtf_bars or {}).get("1wk") or (bars if timeframe == "1wk" else (resample_bars(daily_b, "1wk") if daily_b else None))
    monthly_b = (mtf_bars or {}).get("1mo") or (bars if timeframe == "1mo" else (resample_bars(daily_b, "1mo") if daily_b else (resample_bars(weekly_b, "1mo") if weekly_b else None)))

    # 5) 일봉·주봉·월봉 동시 골든크로스 & 주봉 전설급 대바닥 상시 감시
    mtf_confluence = compute_mtf_confluence(daily_b, weekly_b, monthly_b, mult, cfg)
    weekly_legend = compute_weekly_legend(weekly_b, mult, cfg, p)

    # 5-b) ☁️ 구름대 · ⚡ 이중이평 · ☕ 컵앤핸들 · 📐 VCP · 🇼 쌍바닥 · 🔥 주봉 대형 롱스퀴즈 통합 감지 (v9)
    cloud_pat = detect_cloud_breakout(
        opens, highs, lows, closes, volumes, vol_ma20, ma20, span_a, span_b, fut_a, fut_b, timeframe=timeframe
    )
    dual_ma_pat = detect_dual_ma_breakout(
        opens, closes, volumes, vol_ma20, ma20, ma60, ma120, ma200, timeframe=timeframe
    )
    cup_pat = detect_cup_and_handle(opens, highs, lows, closes, volumes, vol_ma20, timeframe=timeframe)
    vcp_pat = detect_vcp_pattern(opens, highs, lows, closes, volumes, vol_ma20, ma60, timeframe=timeframe)
    w_pat = detect_double_bottom(opens, highs, lows, closes, rsi, volumes, vol_ma20, timeframe=timeframe)

    above_ma120 = (ma120[i] is not None) and (p >= ma120[i])
    chikou_open = cloud_pat["chikou_open"]
    future_bullish = cloud_pat["future_bullish"]

    # 결정론적 주봉/월봉 대형 롱 스퀴즈 감지 (일봉 조회 시 bars 자체에서 주봉 집계 -> 스캐너·관심목록·상세 100% 일치!)
    cur_bull_bias = ((bb_mid[i] is not None and p >= bb_mid[i] * 0.99) or cur_hist > prev_hist or cur_hist > 0 or cur_pdi > prev_pdi)
    is_cur_long_squeeze = bool((sq_now or had_recent_sq) and cur_bull_bias and (not sq_kc_fired_down))
    if timeframe in ("1wk", "1mo"):
        htf_long_squeeze = {
            "active": is_cur_long_squeeze,
            "fired": bool(sq_kc_fired_up),
            "label": "월봉 대형 롱 스퀴즈" if timeframe == "1mo" else "주봉 대형 롱 스퀴즈",
            "bonus": 4 if is_cur_long_squeeze else 0,
        }
    elif timeframe == "1d":
        det_weekly = resample_bars(bars, "1wk")
        w_sq_info = eval_long_squeeze_from_bars(det_weekly, mult, cfg)
        htf_long_squeeze = {
            "active": w_sq_info["active"],
            "fired": w_sq_info["fired"],
            "label": "주봉 대형 롱 스퀴즈 돌파!" if w_sq_info["fired"] else "주봉 대형 롱 스퀴즈 동반",
            "bonus": 4 if w_sq_info["active"] else 0,
        }
    else:
        htf_long_squeeze = {"active": False, "fired": False, "label": "", "bonus": 0}

    # ---------------------------------------------------------
    # 🔮 미래 레이더: 동시 공명 · 구름대 안착 · 이중이평 관통 · 켈트너 · 골든크로스
    # ---------------------------------------------------------
    pre_signals = []

    # 0-a) ☁️ 구름대 안착 돌파 & ⚡ 이중 이평선 관통 돌파 최우선 노출
    if cloud_pat["tier"] in ("settled", "fresh"):
        pre_signals.append({
            "type": "fresh",
            "source_name": "구름대 안착" if cloud_pat["tier"] == "settled" else "구름대 돌파",
            "tag": cloud_pat["tag"],
            "title": cloud_pat["title"],
            "detail": cloud_pat["detail"],
        })
    elif cloud_pat["tier"] == "imminent":
        pre_signals.append({
            "type": "imminent",
            "source_name": "구름대",
            "tag": cloud_pat["tag"],
            "title": cloud_pat["title"],
            "detail": cloud_pat["detail"],
        })

    if dual_ma_pat["tier"] in ("confirmed", "fresh"):
        pre_signals.append({
            "type": "fresh",
            "source_name": f"이중이평({dual_ma_pat['pair']})",
            "tag": dual_ma_pat["tag"],
            "title": dual_ma_pat["title"],
            "detail": dual_ma_pat["detail"],
        })

    if cup_pat["tier"] in ("breakout", "imminent", "forming"):
        pre_signals.append({
            "type": "fresh" if cup_pat["tier"] == "breakout" else ("imminent" if cup_pat["tier"] == "imminent" else "coil"),
            "source_name": "컵앤핸들",
            "tag": cup_pat["tag"],
            "title": cup_pat["title"],
            "detail": cup_pat["detail"],
        })

    if vcp_pat["tier"] in ("breakout", "tight"):
        pre_signals.append({
            "type": "fresh" if vcp_pat["tier"] == "breakout" else "imminent",
            "source_name": "VCP",
            "tag": vcp_pat["tag"],
            "title": vcp_pat["title"],
            "detail": vcp_pat["detail"],
        })

    if w_pat["tier"] in ("breakout", "imminent"):
        pre_signals.append({
            "type": "fresh" if w_pat["tier"] == "breakout" else "imminent",
            "source_name": "쌍바닥(W)",
            "tag": w_pat["tag"],
            "title": w_pat["title"],
            "detail": w_pat["detail"],
        })

    if htf_long_squeeze["active"]:
        pre_signals.append({
            "type": "confluence" if htf_long_squeeze["fired"] else "coil",
            "source_name": "주봉 롱스퀴즈",
            "tag": "🔥 " + htf_long_squeeze["label"],
            "title": f"🔥 {htf_long_squeeze['label']}! (대형 상승 에너지)",
            "detail": "일봉보다 훨씬 큰 주봉/월봉 단위의 롱 스퀴즈가 겹쳐 있어, 돌파 시 목표 수익 폭이 크게 열릴 확률이 높아요 (+4점 가중치 반영)."
        })
    elif dual_ma_pat["tier"] == "imminent":
        pre_signals.append({
            "type": "imminent",
            "source_name": f"이중이평({dual_ma_pat['pair']})",
            "tag": dual_ma_pat["tag"],
            "title": dual_ma_pat["title"],
            "detail": dual_ma_pat["detail"],
        })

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

    # 2) DMI (+DI / -DI) — 오랜 침체 후 첫 골든크로스 임박/발생 정밀 감지!
    di_gap = cur_mdi - cur_pdi
    dmi_just_crossed = (cur_pdi > cur_mdi) and (prev_pdi <= prev_mdi)
    prev3_pdi = pdi[i - 3] if i >= 3 and pdi[i - 3] is not None else prev2_pdi
    prev3_mdi = mdi[i - 3] if i >= 3 and mdi[i - 3] is not None else prev_mdi

    # 직전까지 연속으로 파는 힘(-DI)이 우세했던 침체 기간 카운트
    neg_di_streak = 0
    for k in range(i - 1, max(-1, i - 65), -1):
        if pdi[k] is not None and mdi[k] is not None and mdi[k] >= pdi[k]:
            neg_di_streak += 1
        else:
            break

    # 최근 1~3봉 추세로 +DI 상승 & -DI 하락/수렴 중이면 1봉 숨고르기에도 임박 신호 유지!
    pdi_trending_up = (cur_pdi > prev_pdi) or (cur_pdi > prev2_pdi and cur_pdi >= prev_pdi - 0.8) or (cur_pdi > prev3_pdi + 1.5)
    mdi_easing = (cur_mdi <= prev_mdi + 0.5) or (cur_mdi < prev3_mdi - 1.0)
    dmi_imminent = (0 < di_gap <= 7.0) and pdi_trending_up and mdi_easing

    # 오랜 침체(10봉 이상 -DI 우세) 후 첫 반전 + ADX 고점 꺾임(하락 에너지 고갈) 확인
    recent_adx_peak = max([x for x in adx[max(0, i - 12):i] if x is not None] or [cur_adx])
    adx_exhausted_turn = (recent_adx_peak >= 22.0) and (cur_adx < recent_adx_peak - 2.0)
    long_awaited_dmi = (neg_di_streak >= 10) and (dmi_just_crossed or dmi_imminent)

    if dmi_just_crossed:
        if neg_di_streak >= 10:
            pre_signals.append({
                "type": "confluence",
                "source_name": "DMI 장기반전",
                "tag": f"🔄 {neg_di_streak}{unit} 만의 DMI 반전!",
                "title": f"🔄 오랜 침체 끝! {neg_di_streak}{unit} 만의 첫 DMI 골든크로스!",
                "detail": f"긴 하락(-DI 우세 {neg_di_streak}{unit}) 끝에 사는 힘(+DI {cur_pdi:.1f})이 드디어 파는 힘(-DI {cur_mdi:.1f})을 역전했어요. 중장기 추세 전환 핵심 신호입니다."
            })
        else:
            pre_signals.append({
                "type": "fresh",
                "source_name": "DMI",
                "tag": "DMI 골든크로스",
                "title": "DMI 골든크로스 방금 발생! (사는 힘 역전)",
                "detail": f"사는 힘(+DI {cur_pdi:.1f})이 방금 파는 힘(-DI {cur_mdi:.1f})을 위로 뚫었어요. 추세 전환의 첫 신호입니다."
            })
    elif dmi_imminent:
        if neg_di_streak >= 10:
            ex_note = " (ADX 고점 꺾임=하락 에너지 고갈!)" if adx_exhausted_turn else ""
            pre_signals.append({
                "type": "imminent",
                "source_name": "DMI 장기반전",
                "tag": f"🔄 {neg_di_streak}{unit} 만의 DMI 임박",
                "title": f"🔄 오랜 침체 끝! {neg_di_streak}{unit} 만의 첫 DMI 골든크로스 직전!",
                "detail": f"오래 눌려있던 사는 힘(+DI {cur_pdi:.1f})이 파는 힘(-DI {cur_mdi:.1f}) 턱밑({di_gap:.1f} 차이)까지 추격했어요{ex_note}. {soon_window} 내 추세 반전 주목!"
            })
        else:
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
    short_ma_lbl = "240분 5·20선" if timeframe == "4h" else ("5주선·20주선" if timeframe == "1wk" else ("5월선·20월선" if timeframe == "1mo" else "5일선·20일선"))
    ma5_lbl = "240분 5선" if timeframe == "4h" else ("5주선" if timeframe == "1wk" else ("5월선" if timeframe == "1mo" else "5일선"))
    ma20_lbl = "240분 20선" if timeframe == "4h" else ("20주선" if timeframe == "1wk" else ("20월선" if timeframe == "1mo" else "20일선"))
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

    # (구름대 돌파·안착·임박 신호는 상단 cloud_pat에서 통합 처리됨)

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
        tf_tag_lbl = "240분봉" if timeframe == "4h" else ("월봉" if timeframe == "1mo" else "일봉")
        if cur_rsi <= 30:
            rare_bottom_reasons.append(f"[{tf_tag_lbl} 차트] RSI가 {cur_rsi:.1f}로 단기 과매도 구간이에요.")
        if div_level >= 2:
            rare_bottom_reasons.append(f"[{tf_tag_lbl} 차트] {div_text}")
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
    # 🎯 v7 정밀 6대 핵심 축 100점 만점 채점 (세부 항목별 득점 breakdown 포함)
    #    총합 = 20 + 20 + 15 + 15 + 15 + 15 = 정확히 100점
    #    추세 우량주뿐 아니라 저평가 바닥 탈출(구름대 안착·이중이평 관통)도 정당하게 평가!
    # ---------------------------------------------------------
    axes = []

    # =========================================================
    # 축 1: 차트 위치 (이평선 · 구름대 · 후행스팬) — 20점
    # =========================================================
    s1 = 0
    b1 = []

    if above_ma20:
        s1 += 4
        b1.append({"ok": True, "label": f"{ma20_lbl} 위 안착", "pts": "+4/4"})
    else:
        b1.append({"ok": False, "label": f"{ma20_lbl} 아직 아래", "pts": "0/4"})

    if above_ma60:
        s1 += 4
        b1.append({"ok": True, "label": "60선(중기 수급선) 위", "pts": "+4/4"})
    else:
        b1.append({"ok": False, "label": "60선 아직 아래", "pts": "0/4"})

    if above_ma120:
        s1 += 2
        b1.append({"ok": True, "label": "120선 위", "pts": "+2/2"})
    elif ma120[i] is None:
        s1 += 1
        b1.append({"ok": True, "label": "120선 미형성(기본)", "pts": "+1/2"})
    else:
        b1.append({"ok": False, "label": "120선 아직 아래", "pts": "0/2"})

    if above_ma200:
        s1 += 3
        b1.append({"ok": True, "label": "200선(장기 추세선) 위", "pts": "+3/3"})
    elif ma200[i] is None:
        s1 += 1
        b1.append({"ok": True, "label": "200선 미형성(기본)", "pts": "+1/3"})
    else:
        b1.append({"ok": False, "label": "200선 아직 아래", "pts": "0/3"})

    if above_cloud:
        s1 += 5
        b1.append({"ok": True, "label": "일목 구름대 위 안착", "pts": "+5/5"})
    elif in_cloud:
        s1 += 3
        b1.append({"ok": True, "label": "일목 구름대 내부(돌파 시도)", "pts": "+3/5"})
    else:
        b1.append({"ok": False, "label": "일목 구름대 아래", "pts": "0/5"})

    if chikou_open:
        s1 += 2
        b1.append({"ok": True, "label": "후행스팬 상방 열림", "pts": "+2/2"})
    else:
        b1.append({"ok": False, "label": "후행스팬 저항 구간", "pts": "0/2"})

    if above_cloud and above_ma20:
        a1_status = "좋음"
        a1_plain = f"주가가 {ma20_lbl}({fmt_krw(ma20[i])})과 구름대 위에 안착해 매물 부담이 가벼워진 자리예요."
    elif above_ma20 and (in_cloud or above_ma60):
        a1_status = "보통"
        a1_plain = f"단기·중기선은 돌려세웠고 구름대 천장({fmt_krw(cloud_top)}) 돌파를 시험하는 전환 구간이에요."
    elif above_ma20:
        a1_status = "보통"
        a1_plain = f"단기선({ma20_lbl})은 회복했지만 위쪽 구름대({fmt_krw(cloud_top)})가 아직 저항 역할을 하고 있어요."
    else:
        a1_status = "주의"
        a1_plain = f"아직 {ma20_lbl}({fmt_krw(ma20[i])}) 아래에 있어 단기 하락 압력이 남아 있어요."

    axes.append({
        "id": "trend",
        "name": "차트 위치 (이평선 · 구름대 · 후행스팬)",
        "short_name": "차트 위치",
        "score": s1,
        "max": 20,
        "status": a1_status,
        "metric": f"{ma20_lbl} {'위' if above_ma20 else '아래'} · 구름대 {'위' if above_cloud else ('안' if in_cloud else '아래')}",
        "plain": a1_plain,
        "breakdown": b1,
        "tip": f"주가가 {ma20_lbl}·60선과 구름대 위로 올라오고 후행스팬까지 열리면 본격 상승 구간입니다."
    })

    # =========================================================
    # 축 2: 구조 돌파 · 차트 패턴 (구름대 · 이중이평 · 스퀴즈 · 컵앤핸들 · VCP · 쌍바닥) — 20점
    # =========================================================
    p_cloud = cloud_pat["points"]
    p_dual = dual_ma_pat["points"]
    p_cup = cup_pat["points"]
    p_vcp = vcp_pat["points"]
    p_w = w_pat["points"]
    p_htf_sq = htf_long_squeeze["bonus"]  # 주봉/월봉 대형 롱 스퀴즈 +4점!

    if sq_kc_fired_up:
        p_kc, kc_lbl = 10, "🚀 스퀴즈 해소 + 켈트너 상단 돌파"
    elif kc_break_up_imminent:
        p_kc, kc_lbl = 7, f"⚡ 켈트너 상단 돌파 직전 (-{kc_up_gap_pct:.1f}%)"
    elif kc_just_broke_up or kc_above_up:
        p_kc, kc_lbl = 7, "🚀 켈트너 상단 돌파 유지"
    elif sq_now and cur_bull_bias:
        sq_lvl_txt = "초압축" if squeeze_levels[i] >= 3 else ("표준 압축" if squeeze_levels[i] == 2 else "저압축")
        p_kc, kc_lbl = 6 if squeeze_levels[i] >= 3 else 5, f"🌀 롱 스퀴즈 {sq_lvl_txt} 진행 중"
    elif sq_now:
        p_kc, kc_lbl = 3, "🌀 스퀴즈 압축 중 (방향 탐색)"
    elif bb_tight:
        p_kc, kc_lbl = 4, f"볼린저 밴드폭 압축 ({cur_bb_w:.1f}%)"
    elif bb_mid[i] is not None and p > bb_mid[i]:
        p_kc, kc_lbl = 4, "볼린저 중심선 위 안정 흐름"
    elif sq_kc_fired_down:
        p_kc, kc_lbl = 0, "⚠️ 스퀴즈 후 켈트너 하단 이탈"
    else:
        p_kc, kc_lbl = 0, "스퀴즈·켈트너 돌파 신호 없음"

    s2_raw = p_cloud + p_dual + p_kc + p_htf_sq + p_cup + p_vcp + p_w
    s2_pat = min(20, s2_raw)

    # 투명한 세부 득점 내역 (기본 3축 + 켜진 고급 패턴만 깔끔하게 표시)
    b2 = [
        {
            "ok": p_cloud > 0,
            "label": (cloud_pat["tag"] if cloud_pat["tag"] else ("구름 위 기존 추세 유지" if p_cloud > 0 else "구름대 돌파 신호 없음")),
            "pts": f"+{p_cloud}/10",
        },
        {
            "ok": p_dual > 0,
            "label": (dual_ma_pat["tag"] if dual_ma_pat["tag"] else "이중 이평선(20·60 / 60·120) 동시 돌파 없음"),
            "pts": f"+{p_dual}/10",
        },
        {
            "ok": p_kc > 0,
            "label": kc_lbl,
            "pts": f"+{p_kc}/10",
        },
    ]
    if p_htf_sq > 0:
        b2.append({"ok": True, "label": f"🔥 {htf_long_squeeze['label']} (대형 가중치)", "pts": f"+{p_htf_sq}/4"})
    if p_cup > 0:
        b2.append({"ok": True, "label": cup_pat["tag"], "pts": f"+{p_cup}/10"})
    if p_vcp > 0:
        b2.append({"ok": True, "label": vcp_pat["tag"], "pts": f"+{p_vcp}/9"})
    if p_w > 0:
        b2.append({"ok": True, "label": w_pat["tag"], "pts": f"+{p_w}/9"})

    active_pats = []
    if cup_pat["tier"] in ("breakout", "imminent"):
        active_pats.append(cup_pat["tag"])
    if vcp_pat["tier"] in ("breakout", "tight"):
        active_pats.append(vcp_pat["tag"])
    if w_pat["tier"] in ("breakout", "imminent"):
        active_pats.append(w_pat["tag"])
    if cloud_pat["tier"] in ("settled", "fresh"):
        active_pats.append(cloud_pat["tag"])
    if dual_ma_pat["tier"] in ("confirmed", "fresh", "hold"):
        active_pats.append(dual_ma_pat["tag"])
    if sq_kc_fired_up or kc_just_broke_up:
        active_pats.append("🚀 켈트너 돌파")
    if htf_long_squeeze["active"]:
        active_pats.append("🔥 " + htf_long_squeeze["label"])

    if s2_pat >= 14:
        a2p_status = "좋음"
        a2p_metric = " + ".join(active_pats[:2]) if active_pats else "강력한 구조 돌파"
        a2p_plain = f"핵심 차트 패턴이 겹쳐 켜졌어요! ({', '.join(active_pats[:3]) if active_pats else kc_lbl}) 대세 상승 초입 확률이 매우 높습니다."
    elif s2_pat >= 9:
        a2p_status = "좋음" if active_pats else "임박"
        a2p_metric = active_pats[0] if active_pats else (cloud_pat["tag"] or dual_ma_pat["tag"] or kc_lbl)
        a2p_plain = (
            cup_pat["detail"] if cup_pat["tier"] in ("breakout", "imminent")
            else (vcp_pat["detail"] if vcp_pat["tier"] in ("breakout", "tight")
            else (w_pat["detail"] if w_pat["tier"] in ("breakout", "imminent")
            else (cloud_pat["detail"] if cloud_pat["tier"] in ("settled", "fresh")
            else (dual_ma_pat["detail"] if dual_ma_pat["tier"] in ("confirmed", "fresh", "hold")
            else f"{kc_lbl} — 상승 에너지가 뚜렷하게 붙고 있어요."))))
        )
    elif s2_pat >= 4:
        is_any_imm = (
            cloud_pat["tier"] == "imminent" or dual_ma_pat["tier"] == "imminent"
            or cup_pat["tier"] == "forming" or sq_now or htf_long_squeeze["active"]
        )
        a2p_status = "임박" if is_any_imm else "보통"
        a2p_metric = active_pats[0] if active_pats else (cloud_pat["tag"] or dual_ma_pat["tag"] or kc_lbl)
        a2p_plain = (
            cloud_pat["detail"] if cloud_pat["tier"] == "imminent"
            else (dual_ma_pat["detail"] if dual_ma_pat["tier"] == "imminent"
            else (cup_pat["detail"] if cup_pat["tier"] == "forming"
            else f"{kc_lbl} — 뚜렷한 돌파 패턴 완성을 기다리는 중이에요."))
        )
    else:
        a2p_status = "주의"
        a2p_metric = "돌파 패턴 미발생"
        a2p_plain = "구름대·이중이평·컵앤핸들·VCP·쌍바닥·스퀴즈 중 아직 켜진 돌파 신호가 없어요."

    axes.append({
        "id": "breakout",
        "name": "구조 돌파 · 차트 패턴 (구름·이중이평·컵·VCP·스퀴즈)",
        "short_name": "돌파·패턴",
        "score": s2_pat,
        "max": 20,
        "status": a2p_status,
        "metric": a2p_metric,
        "plain": a2p_plain,
        "breakdown": b2,
        "tip": "구름대 안착 · 이중이평 관통 · 컵앤핸들 · VCP · 쌍바닥 · 주봉 롱스퀴즈가 겹치면 최대 20점까지 가산됩니다."
    })

    # =========================================================
    # 축 3: 사는 힘 · 추세강도 (DMI · ADX · 장기반전 인식) — 15점
    # =========================================================
    s3_dmi = 0
    b3 = []
    buy_wins = cur_pdi > cur_mdi
    ratio_str = ""
    if cur_pdi > 0 and cur_mdi > 0:
        ratio_str = f"{cur_pdi / cur_mdi:.1f}배" if buy_wins else f"{cur_mdi / cur_pdi:.1f}배"

    pdi_rebounding = (cur_pdi > prev_pdi) and (cur_mdi < prev_mdi)
    dmi_contested = (0.0 < di_gap <= 3.5) and (cur_hist > 0 or above_ma20)
    if buy_wins:
        s3_dmi += 7
        lbl_di = f"🔄 {neg_di_streak}{unit} 만의 사는 힘 역전 (+DI {cur_pdi:.1f} > -DI {cur_mdi:.1f})" if long_awaited_dmi else f"사는 힘(+DI {cur_pdi:.1f}) > 파는 힘(-DI {cur_mdi:.1f})"
        b3.append({"ok": True, "label": lbl_di, "pts": "+7/7"})
    elif long_awaited_dmi:
        s3_dmi += 6
        b3.append({"ok": True, "label": f"🔄 {neg_di_streak}{unit} 침체 끝! DMI 첫 골든크로스 직전 (차이 {di_gap:.1f})", "pts": "+6/7"})
    elif dmi_imminent:
        s3_dmi += 5
        b3.append({"ok": True, "label": f"사는 힘 역전 직전 (차이 {di_gap:.1f})", "pts": "+5/7"})
    elif dmi_contested:
        s3_dmi += 3
        b3.append({"ok": True, "label": f"매수·매도 박빙 (+DI {cur_pdi:.1f} vs -DI {cur_mdi:.1f})", "pts": "+3/7"})
    elif pdi_rebounding:
        s3_dmi += 2
        b3.append({"ok": True, "label": "매수세(+DI) 바닥 반등 시작", "pts": "+2/7"})
    else:
        b3.append({"ok": False, "label": f"파는 힘(-DI {cur_mdi:.1f}) 우세", "pts": "0/7"})

    adx_pass = cur_adx >= adx_threshold
    adx_bottom_ignition = (cur_adx >= 12.0) and (cur_adx > prev_adx) and (prev_adx >= prev2_adx * 0.98)
    bull_dir_ok = buy_wins or dmi_imminent or dmi_contested or pdi_rebounding

    if not bull_dir_ok:
        if adx_pass:
            b3.append({"ok": False, "label": f"하락 추세 강함 주의 (ADX {cur_adx:.1f} · -DI 우세)", "pts": "0/8"})
        else:
            b3.append({"ok": False, "label": f"ADX {cur_adx:.1f} 횡보·약세 (매수 방향 미전환)", "pts": "0/8"})
    elif adx_pass and adx_rising:
        s3_dmi += 8
        b3.append({"ok": True, "label": f"추세강도 ADX {cur_adx:.1f} (기준 {int(adx_threshold)} 돌파+상승)", "pts": "+8/8"})
    elif long_awaited_dmi and adx_exhausted_turn:
        # 오랜 하락 끝 ADX가 고점에서 꺾여 내려오며 DMI 골든크로스 직전/발생 = 교과서적 바닥 에너지 고갈!
        s3_dmi += 6
        b3.append({"ok": True, "label": f"하락 에너지 고갈 · ADX 고점 꺾임 ({recent_adx_peak:.0f}→{cur_adx:.1f})", "pts": "+6/8"})
    elif adx_pass:
        s3_dmi += 6
        b3.append({"ok": True, "label": f"추세강도 ADX {cur_adx:.1f} (기준 {int(adx_threshold)} 유지)", "pts": "+6/8"})
    elif adx_bottom_ignition:
        s3_dmi += 5
        b3.append({"ok": True, "label": f"ADX {cur_adx:.1f} 바닥 탈출 시동 (연속 상승)", "pts": "+5/8"})
    elif long_awaited_dmi:
        s3_dmi += 4
        b3.append({"ok": True, "label": f"장기 침체 탈출 초입 (ADX {cur_adx:.1f})", "pts": "+4/8"})
    elif adx_rising:
        s3_dmi += 3
        b3.append({"ok": True, "label": f"ADX {cur_adx:.1f} 고개 드는 중", "pts": "+3/8"})
    else:
        b3.append({"ok": False, "label": f"ADX {cur_adx:.1f} 횡보·약세 (기준 {int(adx_threshold)} 미만)", "pts": "0/8"})

    if buy_wins and (adx_pass or adx_bottom_ignition):
        a3d_status = "좋음"
        a3d_plain = f"사는 힘({cur_pdi:.1f})이 파는 힘({cur_mdi:.1f})을 이겼고, 추세 힘(ADX {cur_adx:.1f})도 탄탄하게 받쳐줘요!"
    elif long_awaited_dmi:
        a3d_status = "좋음" if buy_wins else "임박"
        a3d_plain = f"{neg_di_streak}{unit} 동안 눌려 있던 하락 에너지가 고갈되며 드디어 DMI 첫 골든크로스 {'성공!' if buy_wins else '직전이에요!'}"
    elif buy_wins:
        a3d_status = "보통"
        a3d_plain = f"사는 힘({cur_pdi:.1f})이 조금 앞서지만, 추세 힘(ADX {cur_adx:.1f})이 아직 기준({int(adx_threshold)}) 아래예요."
    elif dmi_imminent:
        a3d_status = "임박"
        a3d_plain = f"사는 힘({cur_pdi:.1f})이 파는 힘({cur_mdi:.1f})을 바짝 추격해 {soon_window} 내 역전 직전이에요!"
    else:
        a3d_status = "주의"
        a3d_plain = f"지금은 파는 힘({cur_mdi:.1f})이 사는 힘({cur_pdi:.1f})보다 {ratio_str or '더'} 세요."

    axes.append({
        "id": "dmi",
        "name": "사는 힘 · 추세강도 (DMI · ADX)",
        "short_name": "사는 힘 · ADX",
        "score": s3_dmi,
        "max": 15,
        "status": a3d_status,
        "metric": f"사는 힘 {cur_pdi:.1f} vs 파는 힘 {cur_mdi:.1f} · ADX {cur_adx:.1f}",
        "plain": a3d_plain,
        "breakdown": b3,
        "tip": f"사는 힘(+DI)이 파는 힘(-DI)을 이기거나 오랜 침체 끝에 ADX가 고점에서 꺾이며 교차 직전일 때 신뢰도가 높아요.",
        "extra": {
            "pdi": round(cur_pdi, 1),
            "mdi": round(cur_mdi, 1),
            "adx": round(cur_adx, 1),
            "adx_threshold": adx_threshold,
            "adx_rising": adx_rising,
            "buy_wins": buy_wins,
            "imminent": dmi_imminent,
            "neg_streak": neg_di_streak,
        }
    })

    # =========================================================
    # 축 4: 상승 탄력 (MACD 골든크로스 · 일/주/월 동조) — 15점
    # =========================================================
    s4_macd = 0
    b4 = []
    if cur_macd > cur_sig and cur_hist > 0:
        if (cur_macd < 0) and (not above_ma20) and (not buy_wins):
            # 20선 아래 하락장 속 기술적 반등은 과대평가 방지 (최대 7점)
            s4_macd = 7
            b4.append({"ok": True, "label": "0선 아래 단기 반등(20선 회복 확인 필요)", "pts": "+7/15"})
            a4m_status = "보통"
            a4m_plain = "MACD가 소폭 돌아섰지만 아직 20선 아래 하락장이라 20선 돌파 확인이 필요해요."
        else:
            s4_macd += 9
            b4.append({"ok": True, "label": "MACD 골든크로스 유지", "pts": "+9/9"})
            if cur_hist > prev_hist:
                s4_macd += 3
                b4.append({"ok": True, "label": "상승 막대(히스토그램) 확대", "pts": "+3/3"})
            else:
                s4_macd += 1
                b4.append({"ok": True, "label": "상승 막대 유지 중", "pts": "+1/3"})
            if cur_macd > 0:
                s4_macd += 3
                b4.append({"ok": True, "label": "0선 위 강세 구간", "pts": "+3/3"})
            else:
                s4_macd += 2
                b4.append({"ok": True, "label": "0선 아래 저점 반등 초입", "pts": "+2/3"})
            a4m_status = "좋음"
            a4m_plain = "MACD가 골든크로스 상태예요! 상승 탄력이 살아 있습니다."
    elif macd_imminent:
        s4_macd = 9
        b4.append({"ok": True, "label": f"하락 막대 축소 · {soon_window} 내 골든크로스 임박", "pts": "+9/15"})
        a4m_status = "임박"
        a4m_plain = f"아직 교차 전이지만 하락 막대가 빠르게 줄어 {soon_window} 내 골든크로스 직전이에요!"
    elif cur_macd > 0 and above_ma20:
        s4_macd = 6 if cur_hist > prev_hist else 4
        lbl_m = "0선 위 눌림 반등 시도" if cur_hist > prev_hist else "0선 위 단기 숨고르기"
        b4.append({"ok": True, "label": lbl_m, "pts": f"+{s4_macd}/15"})
        a4m_status = "보통"
        a4m_plain = "MACD가 여전히 0선 위 강세 영역에 있으며 단기 숨고르기 중이에요."
    elif cur_hist > prev_hist:
        s4_macd = 5
        b4.append({"ok": True, "label": "하락 속도 둔화 (바닥 다지기)", "pts": "+5/15"})
        a4m_status = "보통"
        a4m_plain = "하락 속도가 조금씩 누그러지며 바닥을 다지는 중이에요."
    else:
        s4_macd = 0
        b4.append({"ok": False, "label": "MACD 데드크로스(하락 탄력)", "pts": "0/15"})
        a4m_status = "주의"
        a4m_plain = "MACD가 데드크로스(하락 탄력) 구간이라 아직 반등 신호가 없어요."

    macd_mtf_note = [h["title"] for h in mtf_confluence["highlights"] if h["indicator"] == "macd"]
    if macd_mtf_note:
        a4m_plain += f" ({macd_mtf_note[0]})"

    axes.append({
        "id": "macd",
        "name": "상승 탄력 (MACD · 일/주/월 동조)",
        "short_name": "MACD 탄력",
        "score": s4_macd,
        "max": 15,
        "status": a4m_status,
        "metric": "골든크로스 유지" if cur_hist > 0 else ("교차 임박 ⚡" if macd_imminent else "데드크로스"),
        "plain": a4m_plain,
        "breakdown": b4,
        "tip": "0선 아래에서 저점 골든크로스가 뜬 뒤 0선을 돌파하면 대세 상승이 길어집니다."
    })

    # =========================================================
    # 축 5: 과열 · 공포 온도계 (RSI · 다이버전스) — 15점
    # =========================================================
    prev_rsi = rsi[i - 1] if (i >= 1 and rsi[i - 1] is not None) else cur_rsi
    rsi_turning_up = cur_rsi > prev_rsi
    b5 = []

    if div_level >= 3:
        s5 = 15
        a5_status = "좋음"
        a5_plain = f"RSI {cur_rsi:.1f} + 3중 상승 다이버전스! 추세 반전 확률이 아주 높은 희귀 자리예요."
        b5.append({"ok": True, "label": "3중 상승 다이버전스 감지", "pts": "+15/15"})
    elif div_level == 2:
        s5 = 13
        a5_status = "좋음"
        a5_plain = f"RSI {cur_rsi:.1f} · 가격은 눌렸는데 매도 힘은 줄어드는 상승 다이버전스가 떴어요."
        b5.append({"ok": True, "label": "상승 다이버전스 감지", "pts": "+13/15"})
    elif 45 <= cur_rsi <= 65:
        s5 = 12
        a5_status = "좋음"
        a5_plain = f"RSI {cur_rsi:.1f} — 과열 없이 힘 있게 오르기 가장 좋은 건강한 상승 구간이에요."
        b5.append({"ok": True, "label": f"건강한 상승 구간 (RSI {cur_rsi:.1f})", "pts": "+12/15"})
    elif 35 <= cur_rsi < 45 and rsi_turning_up:
        s5 = 11
        a5_status = "임박"
        a5_plain = f"RSI {cur_rsi:.1f} — 저평가 침체 구간에서 고개를 들며 반등이 시작되는 초입이에요."
        b5.append({"ok": True, "label": f"저평가 회복 반등 초입 (RSI {cur_rsi:.1f} ↑)", "pts": "+11/15"})
    elif cur_rsi <= 35:
        s5 = 11
        a5_status = "임박"
        a5_plain = f"RSI {cur_rsi:.1f} — 공포에 과하게 던져진 과매도 구간이라 반등이 나올 만한 자리예요."
        b5.append({"ok": True, "label": f"과매도 저평가 구간 (RSI {cur_rsi:.1f})", "pts": "+11/15"})
    elif 35 < cur_rsi < 45:
        s5 = 8
        a5_status = "보통"
        a5_plain = f"RSI {cur_rsi:.1f} — 침체에서 바닥을 다지는 구간이에요."
        b5.append({"ok": True, "label": f"침체 바닥권 (RSI {cur_rsi:.1f})", "pts": "+8/15"})
    elif 65 < cur_rsi <= 74:
        s5 = 8
        a5_status = "보통"
        a5_plain = f"RSI {cur_rsi:.1f} — 강한 상승세지만 살짝 비싸져 눌림 분할 접근이 좋아요."
        b5.append({"ok": True, "label": f"강세·약과열 구간 (RSI {cur_rsi:.1f})", "pts": "+8/15"})
    else:
        s5 = 4
        a5_status = "주의"
        a5_plain = f"RSI {cur_rsi:.1f} — 단기 극과열 구간이라 추격 매수는 위험해요."
        b5.append({"ok": False, "label": f"단기 과열 주의 (RSI {cur_rsi:.1f})", "pts": "+4/15"})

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
        "breakdown": b5,
        "tip": "RSI 35~65 구간에서 고개를 들며 오를 때 저평가 탈출·건강한 상승 승률이 가장 높아요."
    })

    # =========================================================
    # 축 6: 진짜 수급 검증 (거래량 · OBV · 매물벽) — 15점
    # =========================================================
    s6 = 0
    b6 = []
    if obv_above_ma:
        s6 += 6
        b6.append({"ok": True, "label": "OBV 20선 위 (매집 자금 유입)", "pts": "+6/6"})
    elif obv_rising_5:
        s6 += 4
        b6.append({"ok": True, "label": "최근 5봉 OBV 상승 전환", "pts": "+4/6"})
    else:
        b6.append({"ok": False, "label": "OBV 수급 약세", "pts": "0/6"})

    recent3_vol_surge = any(
        (vol_ma20[k] and vol_ma20[k] > 0 and volumes[k] / vol_ma20[k] >= 1.3 and closes[k] >= opens[k])
        for k in range(max(0, i - 2), i + 1)
    )
    if cur_vol_ratio >= 1.4 and p >= opens[i]:
        s6 += 5
        b6.append({"ok": True, "label": f"양봉 거래량 폭발 ({cur_vol_ratio:.1f}배)", "pts": "+5/5"})
    elif recent3_vol_surge:
        s6 += 4
        b6.append({"ok": True, "label": f"최근 3{unit} 내 양봉 거래량 유입", "pts": "+4/5"})
    elif cur_vol_ratio >= 0.9:
        s6 += 2
        b6.append({"ok": True, "label": f"평균 수준 거래량 ({cur_vol_ratio:.1f}배)", "pts": "+2/5"})
    else:
        b6.append({"ok": False, "label": f"거래량 한산 ({cur_vol_ratio:.1f}배)", "pts": "0/5"})

    if overhead_wall < 0.65:
        s6 += 4
        b6.append({"ok": True, "label": "위쪽 매물벽 얇음 (상승 가벼움)", "pts": "+4/4"})
    elif overhead_wall < 0.85:
        s6 += 2
        b6.append({"ok": True, "label": "위쪽 매물벽 보통", "pts": "+2/4"})
    else:
        b6.append({"ok": False, "label": "바로 위 두꺼운 매물벽 주의", "pts": "0/4"})

    wall_txt = "위쪽 매물벽이 얇아 가벼워요." if overhead_wall < 0.65 else "바로 위에 두꺼운 매물벽(저항)이 있어요."
    if obv_above_ma and (cur_vol_ratio >= 1.2 or recent3_vol_surge):
        a6_status = "좋음"
        a6_plain = f"수급(OBV)이 살아 있고 거래량도 붙어 있어요(현재 {cur_vol_ratio:.1f}배)! {wall_txt}"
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
        "breakdown": b6,
        "tip": "거래량과 OBV가 같이 올라야 휩소(가짜 돌파)가 아닌 진짜 매수세입니다."
    })

    total_score = sum(a["score"] for a in axes)

    # ---------------------------------------------------------
    # 🏆 최종 판정 등급 & 쉬운 행동 가이드 (v7 전환 돌파 반영)
    # ---------------------------------------------------------
    has_imminent = any(ps["type"] == "imminent" for ps in pre_signals)
    has_fresh = any(ps["type"] == "fresh" for ps in pre_signals)
    has_strong_structural = (
        cloud_pat["tier"] == "settled"
        or dual_ma_pat["tier"] == "confirmed"
        or cup_pat["tier"] == "breakout"
        or vcp_pat["tier"] == "breakout"
        or w_pat["tier"] == "breakout"
        or sq_kc_fired_up
    )
    adx_ok_for_entry = adx_pass or (adx_bottom_ignition and has_strong_structural)

    if is_legend_bottom:
        grade_code = "rare_bottom"
        grade_badge = "👑 전설급 대바닥 경보!"
        grade_summary = f"주봉 RSI({weekly_legend['weekly_rsi']}) 30 이하 + 200주선({fmt_krw(weekly_legend['weekly_ma200'])}) 터치가 동시에 떴어요!"
        action_guide = (
            "3~4년에 한 번 나오는 아주 희귀한 구간이에요. 한 번에 몰빵하지 말고, "
            "거래량 실린 양봉이나 일봉 MACD·DMI 반등을 확인하며 천천히 나눠 담기 좋은 자리입니다."
        )
    elif total_score >= 70 and buy_wins and adx_ok_for_entry:
        grade_code = "entry"
        if cup_pat["tier"] == "breakout":
            grade_badge = "🔥 ☕ 컵앤핸들 대세 돌파!"
            grade_summary = f"컵앤핸들 손잡이 돌파선({fmt_krw(cup_pat['rim_price'])})을 뚫고 수급·추세까지 맞물린 최상급 자리입니다!"
        elif vcp_pat["tier"] == "breakout":
            grade_badge = "🔥 📐 VCP 피벗 돌파 진입!"
            grade_summary = f"변동성 3단 축소 후 피벗({fmt_krw(vcp_pat['pivot_price'])})을 상향 돌파한 고승률 자리입니다!"
        elif w_pat["tier"] == "breakout":
            grade_badge = "🔥 🇼 쌍바닥 넥라인 돌파!"
            grade_summary = f"이중 바닥 다지기 후 넥라인({fmt_krw(w_pat['neckline'])})을 강하게 뚫은 추세 반전 자리입니다!"
        elif cloud_pat["tier"] == "settled" and dual_ma_pat["tier"] in ("confirmed", "fresh"):
            grade_badge = "🔥 구름대·이중이평 대세 전환!"
            grade_summary = f"구름대 안착과 {dual_ma_pat['pair']} 이중 돌파가 동시에 터진 교과서적인 저평가 대세 전환 자리입니다!"
        elif sq_kc_fired_up:
            grade_badge = "🔥 스퀴즈·켈트너 돌파 진입"
            grade_summary = f"스퀴즈 압축 후 켈트너 상단({fmt_krw(cur_kc_up)})을 강하게 뚫고 사는 힘·추세까지 완벽히 맞물렸어요!"
        elif cloud_pat["tier"] == "settled":
            grade_badge = "🔥 구름대 안착·저평가 탈출!"
            grade_summary = f"구름대({fmt_krw(cloud_top)})를 뚫고 안착하며 하락 매물을 소화한 신뢰도 높은 상승 전환 자리예요!"
        elif dual_ma_pat["tier"] == "confirmed":
            grade_badge = f"🔥 {dual_ma_pat['pair']} 이중 관통 진입!"
            grade_summary = f"두 이평선({dual_ma_pat['pair']})을 수급과 함께 한 번에 관통 안착한 강력한 진입 후보입니다!"
        elif mtf_confluence["has_double"]:
            grade_badge = "🔥 동시 골든크로스 진입 후보"
            grade_summary = "일봉·주봉 등 여러 기간에서 상승 신호가 동시에 겹친 고승률 자리입니다!"
        else:
            grade_badge = "🔥 강력한 진입 후보"
            grade_summary = "사는 힘이 우세하고 추세 강도·탄력·수급까지 겹친 확률 높은 상승 자리입니다."
        action_guide = (
            f"분할 매수를 검토할 만한 자리예요. 단, {ma20_lbl}({fmt_krw(ma20[i])})이나 방금 돌파한 구름대 상단"
            f"({fmt_krw(cloud_top)})을 종가로 깨면 짧게 손절 기준을 꼭 지켜주세요."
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
        elif fresh_list and total_score >= 56:
            joined = "·".join(fresh_list[:2])
            grade_badge = f"🔮 {joined} 전환 확인 중"
            grade_summary = f"{joined} 돌파가 방금 나왔어요! 1~2{unit} 안착과 거래량·ADX 상승이 이어지면 진입 자리입니다."
        elif imm_list:
            joined = "·".join(imm_list[:3])
            if all(x in ("구름대", "켈트너 상단") or x.startswith("이중이평") for x in imm_list):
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
            f"지금 들어가면 지루하게 흔들릴 수 있어요. ADX가 고개를 들고 "
            f"{ma20_lbl}({fmt_krw(ma20[i])})·구름대 상단({fmt_krw(cloud_top)})을 돌파할 때 움직이면 승률이 확 올라갑니다."
        )
    elif above_ma20 and above_cloud and buy_wins and adx_pass and total_score >= 58:
        grade_code = "coil"
        grade_badge = "⚡ 상승 추세 (눌림목·숨고르기)"
        grade_summary = f"구름대와 {ma20_lbl} 위 상승 추세지만 단기 과열(RSI {cur_rsi:.1f}) 또는 MACD 숨고르기 중이에요."
        action_guide = (
            f"추격 매수보다 {ma20_lbl}({fmt_krw(ma20[i])}) 부근 눌림목이나 MACD 재돌파를 기다려 "
            f"분할 진입하는 편이 손익비가 훨씬 유리합니다."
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

    view_len = min(n, 150)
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
        "breakout_patterns": {
            "cloud_tier": cloud_pat["tier"],
            "cloud_tag": cloud_pat["tag"],
            "cloud_checks": cloud_pat["checks"],
            "cloud_hold_days": cloud_pat.get("hold_days", 0),
            "future_bullish": future_bullish,
            "chikou_open": chikou_open,
            "dual_ma_tier": dual_ma_pat["tier"],
            "dual_ma_pair": dual_ma_pat["pair"],
            "dual_ma_tag": dual_ma_pat["tag"],
            "dual_ma_checks": dual_ma_pat["checks"],
            "cup_tier": cup_pat["tier"],
            "cup_tag": cup_pat["tag"],
            "cup_rim": cup_pat["rim_price"],
            "vcp_tier": vcp_pat["tier"],
            "vcp_tag": vcp_pat["tag"],
            "vcp_pivot": vcp_pat["pivot_price"],
            "w_tier": w_pat["tier"],
            "w_tag": w_pat["tag"],
            "w_neckline": w_pat["neckline"],
            "htf_long_squeeze": htf_long_squeeze,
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
            "squeeze_levels": squeeze_levels[s_idx:],
            "kc_break_up_marks": kc_break_up_marks[s_idx:],
            "cloud_break_marks": cloud_pat["marks"][s_idx:],
            "dual_ma_break_marks": dual_ma_pat["marks"][s_idx:],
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
