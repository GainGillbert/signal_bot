"""
multi_tf_confluence.py — Multi-Timeframe Confluence Scanner
Scan 15M + 1H + 4H sekaligus dan hanya loloskan sinyal jika 2/3 TF setuju.
Ini adalah filter paling ampuh untuk eliminasi false signal.
"""
from __future__ import annotations
from indicator_engine import full_analysis
from typing import Optional


# ─── Skor Per Timeframe ────────────────────────────────────────────────────────

def _score_tf(tech: dict, tf_label: str) -> dict:
    """
    Berikan skor bias untuk satu timeframe: +1 LONG, -1 SHORT, 0 NEUTRAL.
    Kembalikan dict dengan score, reasons, dan strength.
    """
    if not tech:
        return {"bias": "NEUTRAL", "score": 0, "reasons": [], "strength": 0}

    inds = tech.get("indicators", {})
    regime = tech.get(f"regime_{tf_label.lower()}", tech.get("regime_1h", {}))
    cvd    = tech.get("cvd", {})
    pa     = tech.get("price_action", {})

    score   = 0
    reasons = []

    # ── EMA Stack ────────────────────────────────────────────────────────
    ema_bias = regime.get("ema_bias", "NEUTRAL")
    if ema_bias in ("STRONG_BULL", "BULL"):
        score += 1
        reasons.append(f"EMA bullish stack ({tf_label})")
    elif ema_bias in ("STRONG_BEAR", "BEAR"):
        score -= 1
        reasons.append(f"EMA bearish stack ({tf_label})")

    # ── RSI ───────────────────────────────────────────────────────────────
    rsi_key = f"rsi_{tf_label.lower()}"
    rsi = inds.get(rsi_key) or inds.get("rsi_1h")
    if rsi:
        if rsi < 35:
            score += 0.5
            reasons.append(f"RSI oversold {rsi:.0f} ({tf_label})")
        elif rsi > 65:
            score -= 0.5
            reasons.append(f"RSI overbought {rsi:.0f} ({tf_label})")

    # ── CVD ───────────────────────────────────────────────────────────────
    cvd_div = cvd.get("divergence", "NONE")
    if "BULLISH" in cvd_div:
        score += 1
        reasons.append(f"CVD bullish divergence ({tf_label})")
    elif "BEARISH" in cvd_div:
        score -= 1
        reasons.append(f"CVD bearish divergence ({tf_label})")
    elif cvd_div == "CONFIRMED_BULLISH":
        score += 0.5
    elif cvd_div == "CONFIRMED_BEARISH":
        score -= 0.5

    # ── Price Action Patterns ─────────────────────────────────────────────
    patterns = pa.get("patterns", [])
    bullish_pats = {"BULLISH_ENGULFING", "HAMMER", "MORNING_STAR", "DOJI_BOTTOM"}
    bearish_pats = {"BEARISH_ENGULFING", "SHOOTING_STAR", "EVENING_STAR", "DOJI_TOP"}
    for p in patterns:
        if p in bullish_pats:
            score += 0.5
            reasons.append(f"Pattern {p} ({tf_label})")
        elif p in bearish_pats:
            score -= 0.5
            reasons.append(f"Pattern {p} ({tf_label})")

    # ── Volume ────────────────────────────────────────────────────────────
    vol_spike = pa.get("volume_spike", False)
    vol_bias  = pa.get("volume_bias", "NEUTRAL")
    if vol_spike and vol_bias == "BULLISH":
        score += 0.5
        reasons.append(f"Bullish volume spike ({tf_label})")
    elif vol_spike and vol_bias == "BEARISH":
        score -= 0.5
        reasons.append(f"Bearish volume spike ({tf_label})")

    # ── BB Position ───────────────────────────────────────────────────────
    bb = inds.get("bb_position", "MIDDLE")
    if bb == "BELOW_LOWER":
        score += 0.3
        reasons.append(f"Price below lower BB ({tf_label})")
    elif bb == "ABOVE_UPPER":
        score -= 0.3
        reasons.append(f"Price above upper BB ({tf_label})")

    # Normalize ke -3..+3
    score = max(-3.0, min(3.0, score))

    # Determine bias
    if score >= 1.5:
        bias = "STRONG_LONG"
    elif score >= 0.5:
        bias = "LONG"
    elif score <= -1.5:
        bias = "STRONG_SHORT"
    elif score <= -0.5:
        bias = "SHORT"
    else:
        bias = "NEUTRAL"

    return {
        "tf":       tf_label,
        "bias":     bias,
        "score":    round(score, 2),
        "reasons":  reasons,
        "strength": abs(score),
    }


# ─── Main Confluence Analyzer ─────────────────────────────────────────────────

class MultiTFConfluence:
    """
    Analisis confluence dari 3 timeframe: 15M, 1H, 4H.
    Hanya keluarkan sinyal jika minimal 2 dari 3 TF agree.
    """

    def __init__(self, data_collector):
        self.dc = data_collector

    def analyze(self, symbol: str) -> dict:
        """
        Ambil data 3 TF, hitung confluence, kembalikan hasil lengkap.
        """
        # Ambil OHLCV 3 timeframe
        ohlcv_15m = self.dc.get_ohlcv(symbol, "15m", 100)
        ohlcv_1h  = self.dc.get_ohlcv(symbol, "1h",  150)
        ohlcv_4h  = self.dc.get_ohlcv(symbol, "4h",  80)

        results = {}

        # Analisis tiap TF
        if ohlcv_15m and len(ohlcv_15m) >= 30:
            tech_15m = full_analysis(ohlcv_15m)
            results["15M"] = _score_tf(tech_15m, "15M")
        else:
            results["15M"] = {"bias": "NEUTRAL", "score": 0, "reasons": [], "strength": 0, "tf": "15M"}

        if ohlcv_1h and len(ohlcv_1h) >= 50:
            tech_1h = full_analysis(ohlcv_1h)
            results["1H"] = _score_tf(tech_1h, "1H")
        else:
            results["1H"] = {"bias": "NEUTRAL", "score": 0, "reasons": [], "strength": 0, "tf": "1H"}

        if ohlcv_4h and len(ohlcv_4h) >= 30:
            tech_4h = full_analysis(ohlcv_4h)
            results["4H"] = _score_tf(tech_4h, "4H")
        else:
            results["4H"] = {"bias": "NEUTRAL", "score": 0, "reasons": [], "strength": 0, "tf": "4H"}

        # ── Hitung Confluence ──────────────────────────────────────────────
        scores = [results[tf]["score"] for tf in ("15M", "1H", "4H")]
        avg_score = sum(scores) / 3

        # Hitung berapa TF yang agree
        long_count  = sum(1 for s in scores if s > 0.3)
        short_count = sum(1 for s in scores if s < -0.3)

        # Confluence level
        if long_count >= 3:
            confluence = "STRONG_LONG"
            conf_score = min(95, 70 + int(abs(avg_score) * 10))
        elif long_count == 2:
            confluence = "MODERATE_LONG"
            conf_score = min(85, 60 + int(abs(avg_score) * 8))
        elif short_count >= 3:
            confluence = "STRONG_SHORT"
            conf_score = min(95, 70 + int(abs(avg_score) * 10))
        elif short_count == 2:
            confluence = "MODERATE_SHORT"
            conf_score = min(85, 60 + int(abs(avg_score) * 8))
        else:
            confluence = "MIXED"
            conf_score = max(20, 50 - int(abs(avg_score) * 5))

        # Dominant TF (4H > 1H > 15M dalam hal bobot)
        weighted_score = (results["4H"]["score"] * 0.5 +
                          results["1H"]["score"] * 0.35 +
                          results["15M"]["score"] * 0.15)

        # Semua reasons gabungan
        all_reasons = []
        for tf_data in results.values():
            all_reasons.extend(tf_data.get("reasons", []))

        # Apakah ada confluence yang cukup untuk trading?
        tradeable = long_count >= 2 or short_count >= 2
        direction = "LONG" if avg_score > 0 else "SHORT" if avg_score < 0 else "NEUTRAL"

        return {
            "symbol":          symbol,
            "confluence":      confluence,
            "tradeable":       tradeable,
            "direction":       direction,
            "avg_score":       round(avg_score, 3),
            "weighted_score":  round(weighted_score, 3),
            "conf_score_boost": conf_score,  # Bisa dipakai untuk boost confidence AI
            "timeframes":      results,
            "reasons":         all_reasons[:10],
            "long_tf_count":   long_count,
            "short_tf_count":  short_count,
            "summary": (
                f"{long_count}/3 TF LONG | {short_count}/3 TF SHORT | "
                f"Avg Score: {avg_score:+.2f} | "
                f"{'TRADEABLE ✅' if tradeable else 'MIXED ⚠️'}"
            )
        }

    def screen_batch(self, symbols: list[str], min_conf: str = "MODERATE") -> list[dict]:
        """
        Screen multiple symbols, kembalikan hanya yang confluence cukup.
        min_conf: "MODERATE" (2/3 TF agree) atau "STRONG" (3/3 TF agree)
        """
        results = []
        for sym in symbols:
            try:
                result = self.analyze(sym)
                if min_conf == "STRONG":
                    if result["confluence"] not in ("STRONG_LONG", "STRONG_SHORT"):
                        continue
                else:
                    if not result["tradeable"]:
                        continue
                results.append(result)
            except Exception as e:
                pass  # Skip errors silently
        return sorted(results, key=lambda x: abs(x["weighted_score"]), reverse=True)
