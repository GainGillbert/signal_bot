"""
signal_weights.py — Sistem bobot dinamis berdasarkan performa historis.
Setara dengan signal-weights.js di Meridian Meteora.
AI yang "belajar sendiri" — bobot disesuaikan berdasarkan trade yang menang/kalah.
"""
from __future__ import annotations
import json
import os
from typing import Dict


WEIGHTS_FILE = "signal_weights.json"

DEFAULT_WEIGHTS = {
    # ── Setup Type Weights (semakin tinggi = diprioritaskan AI) ──────────
    "setup_weights": {
        "TREND_FOLLOW":      1.0,
        "BREAKOUT":          1.0,
        "MEAN_REVERSION":    1.0,
        "SQUEEZE_PLAY":      1.0,
        "ACCUMULATION_ENTRY": 1.0,
    },
    # ── Market Phase Weights (konteks pasar terbaik untuk trading) ───────
    "phase_weights": {
        "BULL_MARKET_STRONG":   1.2,
        "BULL_MARKET_ROTATION": 0.9,
        "ACCUMULATION":         1.1,
        "DISTRIBUTION":         0.7,
        "BEAR_MARKET":          0.6,
        "RECOVERY":             1.0,
    },
    # ── Indicator Reliability ─────────────────────────────────────────────
    "indicator_reliability": {
        "rsi_oversold":       1.0,
        "rsi_overbought":     1.0,
        "ema_bullish_stack":  1.0,
        "ema_bearish_stack":  1.0,
        "cvd_confirmed":      1.0,
        "cvd_divergence":     1.2,  # Divergence lebih kuat dari konfirmasi
        "volume_spike":       1.0,
        "breakout_high":      1.0,
        "bb_squeeze":         1.1,
    },
    # ── Minimum Confidence per Market Phase ───────────────────────────────
    "min_confidence_override": {
        "BEAR_MARKET":        78,   # Lebih selektif di bear market
        "DISTRIBUTION":       75,
        "BULL_MARKET_STRONG": 65,   # Lebih longgar di bull market
        "ACCUMULATION":       68,
    },
    # ── Statistik (diperbarui otomatis) ──────────────────────────────────
    "stats": {
        "total_adjusted": 0,
        "last_updated":   None,
    }
}


class SignalWeightEngine:
    """
    Sistem bobot dinamis: menyesuaikan kepentingan setiap faktor sinyal
    berdasarkan track record aktual dari SignalTracker.
    """

    def __init__(self, weights_file: str = WEIGHTS_FILE):
        self.path    = weights_file
        self.weights = self._load()

    def _load(self) -> dict:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    # Merge dengan defaults untuk keys baru
                    merged = DEFAULT_WEIGHTS.copy()
                    for k in loaded:
                        if k in merged and isinstance(merged[k], dict):
                            merged[k].update(loaded[k])
                        else:
                            merged[k] = loaded[k]
                    return merged
            except Exception:
                pass
        return DEFAULT_WEIGHTS.copy()

    def _save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.weights, f, indent=2, ensure_ascii=False)

    # ─── Sesuaikan bobot berdasarkan hasil trade ──────────────────────────
    def update_from_stats(self, performance_stats: dict):
        """
        Perbarui bobot berdasarkan statistik performa dari SignalTracker.
        Setup yang sering menang → bobot naik.
        Setup yang sering kalah → bobot turun.
        """
        from datetime import datetime

        # Update setup weights
        by_setup = performance_stats.get("by_setup", {})
        for setup, data in by_setup.items():
            if setup not in self.weights["setup_weights"]: continue
            wr  = data.get("wr", 50) / 100
            n   = data.get("n", 0)
            if n < 5: continue  # Butuh minimal 5 sample

            current = self.weights["setup_weights"][setup]
            # Smoothly adjust: win rate > 65% → naik, < 45% → turun
            if wr > 0.65:
                new = min(current * 1.05, 2.0)
            elif wr < 0.45:
                new = max(current * 0.95, 0.3)
            else:
                new = current
            self.weights["setup_weights"][setup] = round(new, 3)

        # Update phase weights
        by_phase = performance_stats.get("by_phase", {})
        for phase, data in by_phase.items():
            if phase not in self.weights["phase_weights"]: continue
            wr = data.get("wr", 50) / 100
            n  = data.get("n", 0)
            if n < 5: continue

            current = self.weights["phase_weights"][phase]
            if wr > 0.65: new = min(current * 1.05, 2.0)
            elif wr < 0.45: new = max(current * 0.95, 0.3)
            else: new = current
            self.weights["phase_weights"][phase] = round(new, 3)

        self.weights["stats"]["total_adjusted"] += 1
        self.weights["stats"]["last_updated"] = datetime.utcnow().isoformat()
        self._save()

    # ─── Hitung bobot untuk bundle yang dikirim ke AI ─────────────────────
    def get_adjusted_min_confidence(self, market_phase: str) -> int:
        """Kembalikan confidence minimum yang sudah disesuaikan untuk fase ini."""
        overrides = self.weights.get("min_confidence_override", {})
        return overrides.get(market_phase, 70)

    def get_phase_multiplier(self, market_phase: str) -> float:
        return self.weights["phase_weights"].get(market_phase, 1.0)

    def get_setup_multiplier(self, setup_type: str) -> float:
        return self.weights["setup_weights"].get(setup_type, 1.0)

    def enrich_prompt_context(self, performance_stats: dict) -> dict:
        """
        Buat ringkasan performa untuk disertakan dalam prompt AI,
        agar AI tahu setup mana yang historisnya lebih baik.
        """
        if not performance_stats or performance_stats.get("total", 0) < 5:
            return {"note": "Belum cukup data historis untuk personalisasi bobot."}

        by_setup = performance_stats.get("by_setup", {})
        best  = sorted(by_setup.items(), key=lambda x: x[1]["wr"], reverse=True)[:2]
        worst = sorted(by_setup.items(), key=lambda x: x[1]["wr"])[:2]

        by_phase = performance_stats.get("by_phase", {})
        best_p  = sorted(by_phase.items(), key=lambda x: x[1]["wr"], reverse=True)[:1]
        worst_p = sorted(by_phase.items(), key=lambda x: x[1]["wr"])[:1]

        return {
            "overall": {
                "win_rate":     performance_stats.get("win_rate"),
                "total_trades": performance_stats.get("total"),
                "avg_pnl_pct":  performance_stats.get("avg_pnl"),
            },
            "best_setups":  [{"setup": k, "wr": v["wr"], "n": v["n"]} for k, v in best],
            "worst_setups": [{"setup": k, "wr": v["wr"], "n": v["n"]} for k, v in worst],
            "best_phases":  [{"phase": k, "wr": v["wr"]} for k, v in best_p],
            "worst_phases": [{"phase": k, "wr": v["wr"]} for k, v in worst_p],
            "instruction":  (
                "PENTING: Berdasarkan track record bot ini, PRIORITASKAN setup dengan win rate tertinggi. "
                "HINDARI setup dengan win rate rendah kecuali ada faktor sangat kuat."
            )
        }
