"""
indicator_engine.py — Kalkulasi semua indikator teknikal dari raw OHLCV
"""
from __future__ import annotations
from typing import Optional
from collections import defaultdict


# ─── Fungsi Dasar ────────────────────────────────────────────────────────────

def sma(closes: list, n: int) -> Optional[float]:
    return sum(closes[-n:]) / n if len(closes) >= n else None

def ema(closes: list, n: int) -> Optional[float]:
    if len(closes) < n: return None
    k, e = 2 / (n + 1), sum(closes[:n]) / n
    for p in closes[n:]: e = p * k + e * (1 - k)
    return round(e, 6)

def rsi(closes: list, n: int = 14) -> Optional[float]:
    if len(closes) < n + 1: return None
    g = [max(closes[i] - closes[i-1], 0) for i in range(-n, 0)]
    l = [max(closes[i-1] - closes[i], 0) for i in range(-n, 0)]
    ag, al = sum(g) / n, sum(l) / n
    return round(100 - 100 / (1 + ag / al), 2) if al else 100.0

def atr(ohlcv: list, n: int = 14) -> Optional[float]:
    if len(ohlcv) < n + 1: return None
    trs = [max(ohlcv[i][2] - ohlcv[i][3],
               abs(ohlcv[i][2] - ohlcv[i-1][4]),
               abs(ohlcv[i][3] - ohlcv[i-1][4])) for i in range(-n, 0)]
    return sum(trs) / n

def bollinger(closes: list, n: int = 20, mult: float = 2.0):
    if len(closes) < n: return None, None, None
    m = sum(closes[-n:]) / n
    std = (sum((x - m) ** 2 for x in closes[-n:]) / n) ** 0.5
    return round(m - mult * std, 4), round(m, 4), round(m + mult * std, 4)

def macd(closes: list, fast=12, slow=26, signal=9):
    """Returns (macd_line, signal_line, histogram)"""
    if len(closes) < slow + signal: return None, None, None
    e_fast = ema(closes, fast)
    e_slow = ema(closes, slow)
    if e_fast is None or e_slow is None: return None, None, None
    # Simplified: macd = EMA(fast) - EMA(slow)
    macd_val = round(e_fast - e_slow, 4)
    # Signal line = EMA of macd series (simplified with last value)
    return macd_val, None, None

def vwap(ohlcv: list) -> Optional[float]:
    """Volume Weighted Average Price dari candle yang ada."""
    if not ohlcv: return None
    tv = tpv = 0.0
    for c in ohlcv:
        tp = (c[2] + c[3] + c[4]) / 3
        tpv += tp * c[5]
        tv  += c[5]
    return round(tpv / tv, 4) if tv else None

def volume_sma(ohlcv: list, n: int = 20) -> Optional[float]:
    if len(ohlcv) < n: return None
    return sum(c[5] for c in ohlcv[-n:]) / n

def adx(ohlcv: list, n: int = 14) -> Optional[float]:
    if len(ohlcv) < n * 2: return None
    pdm, mdm, trl = [], [], []
    for i in range(1, n * 2):
        c, p = ohlcv[-(n*2)+i], ohlcv[-(n*2)+i-1]
        hd, ld = c[2] - p[2], p[3] - c[3]
        pdm.append(hd if hd > ld and hd > 0 else 0)
        mdm.append(ld if ld > hd and ld > 0 else 0)
        trl.append(max(c[2]-c[3], abs(c[2]-p[4]), abs(c[3]-p[4])))
    at = sum(trl[-n:]) / n or 1e-9
    pdi = sum(pdm[-n:]) / at * 100
    mdi = sum(mdm[-n:]) / at * 100
    return round(abs(pdi - mdi) / (pdi + mdi) * 100, 2) if (pdi + mdi) else 0


# ─── CVD & Order Flow ────────────────────────────────────────────────────────

def cvd_analysis(ohlcv: list, n: int = 30) -> dict:
    """Cumulative Volume Delta + divergence detection."""
    if len(ohlcv) < n:
        return {"cvd": 0, "divergence": "UNKNOWN", "direction": "NEUTRAL"}
    seg = ohlcv[-n:]
    cum, dels = 0.0, []
    for c in seg:
        rng = c[2] - c[3] or 1e-9
        bp  = (c[4] - c[3]) / rng
        d   = c[5] * (bp - 0.5) * 2
        cum += d; dels.append(cum)
    pc = ohlcv[-1][4] - ohlcv[-n][4]
    dc = dels[-1] - dels[0]
    if   pc > 0 and dc > 0:  div = "CONFIRMED_BULLISH"
    elif pc < 0 and dc < 0:  div = "CONFIRMED_BEARISH"
    elif pc > 0 and dc < 0:  div = "BEARISH_DIV"     # Harga naik tapi selling pressure → warning
    else:                     div = "BULLISH_DIV"     # Harga turun tapi buying pressure → peluang
    return {
        "cvd":       round(cum, 2),
        "divergence": div,
        "direction":  "BULLISH" if dc > 0 else "BEARISH"
    }


# ─── Price Action Pattern ────────────────────────────────────────────────────

def detect_patterns(ohlcv: list) -> dict:
    """Deteksi pola candlestick pada candle terakhir."""
    if len(ohlcv) < 3: return {}
    c   = ohlcv[-1]; prev = ohlcv[-2]; prev2 = ohlcv[-3]
    o, h, l, cl = c[1], c[2], c[3], c[4]
    bd  = abs(cl - o); rng = h - l or 1e-9
    lw  = min(cl, o) - l; uw = h - max(cl, o)

    patterns = []
    # Bullish
    if lw > bd * 2 and cl > o and bd / rng > 0.1:
        patterns.append("HAMMER")
    if bd / rng > 0.75 and cl > o:
        patterns.append("BULLISH_MARUBOZU")
    if prev[4] < prev[1] and cl > o and o < prev[4] and cl > prev[1]:
        patterns.append("BULLISH_ENGULFING")
    if prev[4] < prev[1] and cl > o and cl > prev[4]:
        patterns.append("BULLISH_HARAMI")

    # Bearish
    if uw > bd * 2 and cl < o and bd / rng > 0.1:
        patterns.append("SHOOTING_STAR")
    if bd / rng > 0.75 and cl < o:
        patterns.append("BEARISH_MARUBOZU")
    if prev[4] > prev[1] and cl < o and o > prev[4] and cl < prev[1]:
        patterns.append("BEARISH_ENGULFING")
    if prev[4] > prev[1] and cl < o and cl < prev[4]:
        patterns.append("BEARISH_HARAMI")

    # Doji / Indecision
    if bd / rng < 0.1:
        patterns.append("DOJI")

    return {
        "patterns": patterns,
        "bias": "BULLISH" if any(p.startswith("BULL") or p == "HAMMER" for p in patterns)
                else "BEARISH" if any(p.startswith("BEAR") or p == "SHOOTING_STAR" for p in patterns)
                else "NEUTRAL"
    }


# ─── Volume Profile (simplified POC) ────────────────────────────────────────

def volume_profile(ohlcv: list, n: int = 50, bins: int = 12) -> dict:
    """Point of Control (level harga dengan volume terbesar)."""
    data = ohlcv[-n:]
    lo   = min(c[3] for c in data)
    hi   = max(c[2] for c in data)
    if hi == lo: return {"poc": lo, "value_area": (lo, hi)}
    bsz = (hi - lo) / bins
    prof = defaultdict(float)
    for c in data:
        tp  = (c[1] + c[2] + c[3] + c[4]) / 4
        idx = min(int((tp - lo) / bsz), bins - 1)
        prof[idx] += c[5]
    poc_idx = max(prof, key=prof.get)
    poc = lo + poc_idx * bsz + bsz / 2
    # Value Area: ~70% volume di sekitar POC
    return {
        "poc":        round(poc, 2),
        "range_lo":   round(lo, 2),
        "range_hi":   round(hi, 2)
    }


# ─── Deteksi Regime Pasar ────────────────────────────────────────────────────

def detect_regime(ohlcv: list) -> dict:
    """Deteksi kondisi market: TRENDING_BULL / TRENDING_BEAR / RANGING / CHOPPY / SQUEEZE."""
    closes = [c[4] for c in ohlcv]
    _adx   = adx(ohlcv, 14)
    _, bb_mid, _ = bollinger(closes, 20)
    lo, _, hi    = bollinger(closes, 20)
    bb_w = round((hi - lo) / bb_mid * 100, 3) if None not in (lo, bb_mid, hi) and bb_mid else None
    e9   = ema(closes, 9)
    e21  = ema(closes, 21)
    e50  = ema(closes, 50)
    price = closes[-1]

    if bb_w is not None and bb_w < 1.5:
        regime = "SQUEEZE"
    elif _adx and _adx >= 25:
        if e9 and e21 and e50:
            if price > e9 > e21 > e50:    regime = "TRENDING_BULL"
            elif price < e9 < e21 < e50:  regime = "TRENDING_BEAR"
            else:                         regime = "TRENDING_MIXED"
        else:
            regime = "TRENDING_MIXED"
    elif bb_w is not None and bb_w < 3.0:
        regime = "RANGING"
    else:
        regime = "CHOPPY"

    return {
        "regime": regime,
        "adx":    round(_adx, 2) if _adx else None,
        "bb_width": bb_w,
        "ema_alignment": {
            "ema9": round(e9, 2) if e9 else None,
            "ema21": round(e21, 2) if e21 else None,
            "ema50": round(e50, 2) if e50 else None,
        }
    }

# ─── Smart Money Concepts (SMC) & Market Structure ───────────────────────────

def find_swing_points(ohlcv: list, window: int = 5) -> dict:
    """Mendeteksi Swing Highs dan Swing Lows terbaru."""
    if len(ohlcv) < window * 2 + 1:
        return {"highs": [], "lows": []}
    
    highs, lows = [], []
    for i in range(window, len(ohlcv) - window):
        is_high = True
        is_low = True
        c = ohlcv[i]
        
        for j in range(1, window + 1):
            if ohlcv[i-j][2] >= c[2] or ohlcv[i+j][2] >= c[2]:
                is_high = False
            if ohlcv[i-j][3] <= c[3] or ohlcv[i+j][3] <= c[3]:
                is_low = False
                
        if is_high: highs.append({"idx": i, "price": c[2], "type": "SH"})
        if is_low: lows.append({"idx": i, "price": c[3], "type": "SL"})
        
    return {"highs": highs, "lows": lows}

def detect_market_structure(swings: dict) -> str:
    """HH/HL (BULLISH) atau LH/LL (BEARISH)"""
    highs, lows = swings["highs"], swings["lows"]
    if len(highs) < 2 or len(lows) < 2: return "CHOPPY"
    
    last_h, prev_h = highs[-1]["price"], highs[-2]["price"]
    last_l, prev_l = lows[-1]["price"], lows[-2]["price"]
    
    if last_h > prev_h and last_l > prev_l: return "BULLISH_STRUCTURE (HH, HL)"
    if last_h < prev_h and last_l < prev_l: return "BEARISH_STRUCTURE (LH, LL)"
    return "CONSOLIDATION"

def detect_fvg(ohlcv: list) -> list:
    """Mendeteksi Fair Value Gaps (Bullish & Bearish) dari 20 candle terakhir."""
    fvgs = []
    lookback = min(len(ohlcv), 20)
    for i in range(len(ohlcv) - lookback + 1, len(ohlcv) - 1):
        prev_c = ohlcv[i-1]
        next_c = ohlcv[i+1]
        
        # Bullish FVG: Low candle ke-3 > High candle ke-1
        if next_c[3] > prev_c[2]:
            gap_size = next_c[3] - prev_c[2]
            fvgs.append({"type": "BULLISH_FVG", "top": round(next_c[3], 4), "bottom": round(prev_c[2], 4)})
            
        # Bearish FVG: High candle ke-3 < Low candle ke-1
        elif next_c[2] < prev_c[3]:
            gap_size = prev_c[3] - next_c[2]
            fvgs.append({"type": "BEARISH_FVG", "top": round(prev_c[3], 4), "bottom": round(next_c[2], 4)})
            
    return fvgs[-3:] # Return 3 FVG terbaru

def detect_orderblocks(ohlcv: list, swings: dict) -> list:
    """Mendeteksi Order Blocks di dekat swing points."""
    obs = []
    if len(ohlcv) < 10 or not swings["highs"] or not swings["lows"]: return obs
    
    # Deteksi Bullish OB (Candle merah terakhir sebelum rally kuat membuat Swing High baru)
    for sl in swings["lows"][-2:]:
        for i in range(sl["idx"] - 1, max(0, sl["idx"] - 10), -1):
            c = ohlcv[i]
            if c[4] < c[1]: # Merah
                obs.append({"type": "BULLISH_OB", "top": round(c[2], 4), "bottom": round(c[3], 4)})
                break
                
    # Deteksi Bearish OB (Candle hijau terakhir sebelum drop kuat membuat Swing Low baru)
    for sh in swings["highs"][-2:]:
        for i in range(sh["idx"] - 1, max(0, sh["idx"] - 10), -1):
            c = ohlcv[i]
            if c[4] > c[1]: # Hijau
                obs.append({"type": "BEARISH_OB", "top": round(c[2], 4), "bottom": round(c[3], 4)})
                break
                
    return obs

def detect_liquidity_sweeps(ohlcv: list, swings: dict) -> list:
    """Mendeteksi candle yang menyapu likuiditas (wicks melepasi swing lama lalu berbalik)"""
    sweeps = []
    if len(ohlcv) < 2 or not swings["highs"] or not swings["lows"]: return sweeps
    last_c = ohlcv[-1]
    
    for h in swings["highs"][-3:]:
        if last_c[2] > h["price"] and last_c[4] < h["price"]:
            sweeps.append(f"Swept SH at {h['price']} (Bearish Wick)")
            
    for l in swings["lows"][-3:]:
        if last_c[3] < l["price"] and last_c[4] > l["price"]:
            sweeps.append(f"Swept SL at {l['price']} (Bullish Wick)")
            
    return sweeps

def detect_macro_patterns(swings: dict) -> list:
    """Head & Shoulders, Double Tops/Bottoms"""
    patterns = []
    highs, lows = swings["highs"], swings["lows"]
    
    if len(highs) >= 2:
        h1, h2 = highs[-2]["price"], highs[-1]["price"]
        if abs(h1 - h2) / h1 < 0.005:
            patterns.append("DOUBLE_TOP")
            
    if len(lows) >= 2:
        l1, l2 = lows[-2]["price"], lows[-1]["price"]
        if abs(l1 - l2) / l1 < 0.005:
            patterns.append("DOUBLE_BOTTOM")
            
    if len(highs) >= 3:
        ls, head, rs = highs[-3]["price"], highs[-2]["price"], highs[-1]["price"]
        if head > ls and head > rs and abs(ls - rs) / ls < 0.01:
            patterns.append("HEAD_AND_SHOULDERS")
            
    if len(lows) >= 3:
        ls, head, rs = lows[-3]["price"], lows[-2]["price"], lows[-1]["price"]
        if head < ls and head < rs and abs(ls - rs) / ls < 0.01:
            patterns.append("INVERSE_HEAD_AND_SHOULDERS")
            
    return patterns


# ─── Full Technical Summary ───────────────────────────────────────────────────

def full_analysis(ohlcv_1h: list, ohlcv_4h: list = None) -> dict:
    """Rangkuman analisis teknikal lengkap untuk satu aset."""
    closes_1h = [c[4] for c in ohlcv_1h]
    price     = closes_1h[-1]

    # Regime
    regime_data = detect_regime(ohlcv_1h)

    # Indicators 1H
    _rsi   = rsi(closes_1h, 14)
    e9v    = ema(closes_1h, 9)
    e21v   = ema(closes_1h, 21)
    e50v   = ema(closes_1h, 50)
    e200v  = ema(closes_1h, 200)
    bb_lo, bb_mid, bb_hi = bollinger(closes_1h, 20)
    _atr   = atr(ohlcv_1h, 14)
    _vwap  = vwap(ohlcv_1h[-24:])  # VWAP harian (24 candle 1h)
    vol_now = ohlcv_1h[-1][5]
    vol_avg = volume_sma(ohlcv_1h, 20)
    vol_ratio = round(vol_now / vol_avg, 2) if vol_avg else None

    # CVD & Patterns
    _cvd = cvd_analysis(ohlcv_1h, 30)
    _pa  = detect_patterns(ohlcv_1h)
    _vp  = volume_profile(ohlcv_1h, 50)
    
    # SMC & Market Structure
    swings = find_swing_points(ohlcv_1h, window=5)
    structure = detect_market_structure(swings)
    fvgs = detect_fvg(ohlcv_1h)
    obs = detect_orderblocks(ohlcv_1h, swings)
    liq_sweeps = detect_liquidity_sweeps(ohlcv_1h, swings)
    chart_patterns = detect_macro_patterns(swings)

    # BB position
    bb_pos = None
    if None not in (bb_lo, bb_hi, bb_mid):
        pct = (price - bb_lo) / (bb_hi - bb_lo) * 100
        if pct < 15:   bb_pos = "NEAR_LOWER_BAND"
        elif pct < 35: bb_pos = "LOWER_HALF"
        elif pct < 65: bb_pos = "MIDDLE"
        elif pct < 85: bb_pos = "UPPER_HALF"
        else:          bb_pos = "NEAR_UPPER_BAND"

    # EMA confluence
    ema_bullets = []
    if e9v and e21v and e50v:
        if price > e9v > e21v > e50v: ema_bullets.append("price > EMA9 > EMA21 > EMA50 (BULLISH STACK)")
        elif price < e9v < e21v < e50v: ema_bullets.append("price < EMA9 < EMA21 < EMA50 (BEARISH STACK)")
        else: ema_bullets.append("EMA tidak sejajar (MIXED)")

    # 4H data jika tersedia
    rsi_4h = None
    regime_4h = None
    if ohlcv_4h and len(ohlcv_4h) >= 20:
        closes_4h = [c[4] for c in ohlcv_4h]
        rsi_4h    = rsi(closes_4h, 14)
        regime_4h = detect_regime(ohlcv_4h)["regime"]

    return {
        "price": price,
        "atr":   round(_atr, 2) if _atr else None,
        "regime_1h": regime_data,
        "regime_4h": regime_4h,
        "indicators": {
            "rsi_1h":    _rsi,
            "rsi_4h":    rsi_4h,
            "ema9":      round(e9v, 2) if e9v else None,
            "ema21":     round(e21v, 2) if e21v else None,
            "ema50":     round(e50v, 2) if e50v else None,
            "ema200":    round(e200v, 2) if e200v else None,
            "bb_lower":  bb_lo,
            "bb_mid":    bb_mid,
            "bb_upper":  bb_hi,
            "bb_position": bb_pos,
            "vwap_24h":  _vwap,
            "volume_ratio_vs_avg": vol_ratio,
        },
        "ema_notes":  ema_bullets,
        "cvd":        _cvd,
        "patterns":   _pa,
        "volume_profile": _vp,
        "smc_data": {
            "market_structure": structure,
            "fvg": fvgs,
            "order_blocks": obs,
            "liquidity_sweeps": liq_sweeps,
            "macro_patterns": chart_patterns
        }
    }
