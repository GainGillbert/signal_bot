"""
strategy_library.py — Library strategi bernama dengan parameter konfigurasi.
Setara dengan strategy-library.js di Meridian Meteora.
AI memilih strategi mana yang paling cocok untuk kondisi pasar saat ini.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Optional


@dataclass
class Strategy:
    """Definisi satu strategi trading."""
    name:            str
    description:     str
    timeframes:      list[str]
    regime:          list[str]       # Kondisi pasar yang cocok
    phase:           list[str]       # Fase market yang cocok
    min_adx:         Optional[float] # ADX minimum (None = tidak wajib)
    max_adx:         Optional[float]
    rsi_long_zone:   tuple           # (min, max) untuk long entry
    rsi_short_zone:  tuple
    sl_atr_mult:     float           # Stop Loss multiplier dari ATR
    tp1_atr_mult:    float
    tp2_atr_mult:    float
    min_confidence:  int             # Confidence minimum AI untuk strategi ini
    entry_logic:     str             # Deskripsi logika entry untuk AI
    exit_logic:      str
    risk_notes:      str
    priority:        int             # 1 = highest priority


# ─── Library Strategi Lengkap ─────────────────────────────────────────────────

STRATEGY_LIBRARY: dict[str, Strategy] = {

    # ── 1. Trend Sniper ───────────────────────────────────────────────────────
    "TREND_SNIPER": Strategy(
        name         = "Trend Sniper",
        description  = "Masuk searah tren kuat setelah pullback ke EMA21. High confluence required.",
        timeframes   = ["1H", "4H"],
        regime       = ["TRENDING_BULL", "TRENDING_BEAR"],
        phase        = ["BULL_MARKET_STRONG", "RECOVERY", "BEAR_MARKET"],
        min_adx      = 25,
        max_adx      = None,
        rsi_long_zone  = (45, 65),
        rsi_short_zone = (35, 55),
        sl_atr_mult  = 1.5,
        tp1_atr_mult = 2.5,
        tp2_atr_mult = 5.0,
        min_confidence = 72,
        entry_logic  = (
            "Entry saat harga pullback ke EMA21 di tren bullish (atau EMA21 di tren bearish). "
            "Konfirmasi: Volume di atas rata-rata, CVD confirmed, candle reversal (engulfing/hammer). "
            "Hindari entry jika RSI sudah overbought (>70 untuk long) atau oversold (<30 untuk short)."
        ),
        exit_logic   = (
            "TP1 di 2.5x ATR → pindahkan SL ke BEP. "
            "TP2 di 5.0x ATR (runner). "
            "Jika candle close di bawah EMA50 → exit paksa."
        ),
        risk_notes   = "Hindari di CHOPPY atau RANGING market. ADX harus > 25.",
        priority     = 1,
    ),

    # ── 2. Squeeze Breakout ───────────────────────────────────────────────────
    "SQUEEZE_BREAKOUT": Strategy(
        name         = "Squeeze Breakout",
        description  = "Masuk saat Bollinger Band menyempit (squeeze) menjelang breakout eksplosif.",
        timeframes   = ["1H", "4H"],
        regime       = ["SQUEEZE", "RANGING"],
        phase        = ["ACCUMULATION", "BULL_MARKET_STRONG", "RECOVERY"],
        min_adx      = None,
        max_adx      = 20,
        rsi_long_zone  = (40, 60),
        rsi_short_zone = (40, 60),
        sl_atr_mult  = 1.0,
        tp1_atr_mult = 3.0,
        tp2_atr_mult = 6.0,
        min_confidence = 75,
        entry_logic  = (
            "Entry SETELAH candle breakout dari BB squeeze dikonfirmasi dengan close di luar band. "
            "Jangan entry saat masih di dalam band. "
            "Volume breakout harus > 2x rata-rata. "
            "Arah breakout ditentukan oleh: tren 4H + CVD direction + OI trend."
        ),
        exit_logic   = (
            "TP1 di 3x ATR → trail SL ke high/low candle sebelumnya. "
            "TP2 di 6x ATR — berpotensi besar di pasar yang sudah compress lama. "
            "Invalidasi jika candle kembali masuk ke dalam BB."
        ),
        risk_notes   = "Setup paling explosive tapi juga paling sering fake breakout. Wajib konfirmasi volume.",
        priority     = 2,
    ),

    # ── 3. Mean Reversion Extreme ─────────────────────────────────────────────
    "MEAN_REVERSION_EXTREME": Strategy(
        name         = "Mean Reversion Extreme",
        description  = "Contrarian play di kondisi oversold/overbought ekstrem pada pasar ranging.",
        timeframes   = ["15M", "1H"],
        regime       = ["RANGING", "CHOPPY"],
        phase        = ["ACCUMULATION", "DISTRIBUTION", "BULL_MARKET_ROTATION"],
        min_adx      = None,
        max_adx      = 20,
        rsi_long_zone  = (10, 30),   # Oversold ekstrem
        rsi_short_zone = (70, 90),   # Overbought ekstrem
        sl_atr_mult  = 0.8,
        tp1_atr_mult = 1.5,
        tp2_atr_mult = 2.5,
        min_confidence = 70,
        entry_logic  = (
            "Entry saat RSI < 30 (long) atau RSI > 70 (short) DAN harga menyentuh lower/upper Bollinger 2σ. "
            "Konfirmasi wajib: CVD divergence (bullish div untuk long, bearish div untuk short). "
            "Orderbook imbalance mendukung arah entry. "
            "Fear & Greed < 25 untuk long, > 75 untuk short (extreme contrarian)."
        ),
        exit_logic   = (
            "Target kembali ke EMA21 atau BB midline. "
            "SL ketat: 0.8x ATR dari entry. "
            "Tidak cocok untuk hold lebih dari 4-8 candle."
        ),
        risk_notes   = "JANGAN gunakan di TRENDING market — akan selalu kena SL. Hanya di RANGING/CHOPPY.",
        priority     = 3,
    ),

    # ── 4. BTC Dominance Rotation Play ────────────────────────────────────────
    "BTC_DOM_ROTATION": Strategy(
        name         = "BTC Dominance Rotation",
        description  = "Memanfaatkan rotasi antara BTC dan Altcoin saat dominance berubah arah.",
        timeframes   = ["4H", "1D"],
        regime       = ["TRENDING_BULL", "TRENDING_BEAR", "TRENDING_MIXED"],
        phase        = ["BULL_MARKET_ROTATION", "BULL_MARKET_STRONG"],
        min_adx      = 20,
        max_adx      = None,
        rsi_long_zone  = (40, 65),
        rsi_short_zone = (35, 60),
        sl_atr_mult  = 2.0,
        tp1_atr_mult = 3.0,
        tp2_atr_mult = 6.0,
        min_confidence = 73,
        entry_logic  = (
            "Pantau perubahan BTC dominance: "
            "- BTC.D turun dari high + BTC harga stabil/naik = LONG altcoin kuat. "
            "- BTC.D naik tajam = Keluar altcoin, atau SHORT altcoin lemah. "
            "Pastikan altcoin target menunjukkan relative strength vs BTC."
        ),
        exit_logic   = (
            "Exit saat BTC.D kembali naik (untuk long altcoin). "
            "TP berdasarkan ATR 4H. "
            "Swing hold: bisa tahan 1-3 hari tergantung fase."
        ),
        risk_notes   = (
            "KONTEKS SANGAT PENTING: Di bull market penuh, BTC.D naik bersamaan alt naik = Normal. "
            "Di bear market, BTC.D naik = Danger untuk semua altcoin."
        ),
        priority     = 4,
    ),

    # ── 5. Funding Rate Squeeze ────────────────────────────────────────────────
    "FUNDING_SQUEEZE": Strategy(
        name         = "Funding Rate Squeeze Play",
        description  = "Memanfaatkan kondisi funding rate ekstrem untuk entry berlawanan arah crowd.",
        timeframes   = ["1H", "4H"],
        regime       = ["RANGING", "CHOPPY", "SQUEEZE"],
        phase        = ["ACCUMULATION", "BULL_MARKET_STRONG", "RECOVERY"],
        min_adx      = None,
        max_adx      = 30,
        rsi_long_zone  = (20, 45),
        rsi_short_zone = (55, 80),
        sl_atr_mult  = 1.2,
        tp1_atr_mult = 2.0,
        tp2_atr_mult = 4.0,
        min_confidence = 75,
        entry_logic  = (
            "Setup SHORT SQUEEZE (masuk LONG): "
            "Funding Rate sangat negatif (<-0.05%) + L/S Ratio < 0.7 (retail heavily short). "
            "Ini adalah setup 'short squeeze': Bandar akan pumpingkan harga untuk likuidasi short. "
            "\n"
            "Setup LONG SQUEEZE (masuk SHORT): "
            "Funding Rate sangat positif (>0.05%) + L/S Ratio > 1.8. "
            "Retail terlalu banyak long → rawan dump untuk likuidasi."
        ),
        exit_logic   = (
            "Target: setelah funding rate kembali ke normal (mendekati 0). "
            "TP1: 2x ATR. TP2: 4x ATR. "
            "Exit paksa jika funding rate bergerak lebih ekstrem searah crowd."
        ),
        risk_notes   = "Hanya berhasil jika funding rate benar-benar ekstrem. Jangan gunakan saat funding normal.",
        priority     = 2,
    ),

    # ── 6. Macro Catalyst Trade ────────────────────────────────────────────────
    "MACRO_CATALYST": Strategy(
        name         = "Macro Catalyst Trade",
        description  = "Trade berdasarkan event makro besar (FOMC, CPI, NFP). Directional bet.",
        timeframes   = ["1H", "4H"],
        regime       = ["TRENDING_BULL", "TRENDING_BEAR", "TRENDING_MIXED"],
        phase        = ["BULL_MARKET_STRONG", "BEAR_MARKET", "RECOVERY"],
        min_adx      = None,
        max_adx      = None,
        rsi_long_zone  = (30, 70),
        rsi_short_zone = (30, 70),
        sl_atr_mult  = 2.5,  # Lebih lebar karena volatilitas event
        tp1_atr_mult = 3.0,
        tp2_atr_mult = 7.0,
        min_confidence = 78,
        entry_logic  = (
            "HANYA saat ada event makro besar. Baca konteks: "
            "- Fed cut rate = Bullish BTC (masuk LONG) "
            "- Fed hawkish surprise = Bearish BTC (masuk SHORT atau exit) "
            "- CPI turun = Bullish "
            "- NFP sangat kuat (unemployment rendah) = Fed tidak buru-buru cut = Bearish "
            "Entry SETELAH volatilitas awal mereda (15-30 menit setelah rilis). "
            "Jangan entry saat spike pertama — tunggu arah jelas."
        ),
        exit_logic   = "Target lebar. SL lebih jauh karena volatilitas. Bisa swing 1-2 hari.",
        risk_notes   = "Timing adalah segalanya. Event-driven trade berisiko tinggi jika salah baca.",
        priority     = 5,
    ),

    # ── 7. SMC Liquidity Sweep (Smart Money Concepts) ─────────────────────────
    "SMC_LIQUIDITY_SWEEP": Strategy(
        name         = "SMC / Liquidity Sweep",
        description  = "Mencari jebakan harga (stop hunt/liquidity sweep) di support/resistance major sebelum harga berbalik arah (High Win Rate).",
        timeframes   = ["1H", "4H"],
        regime       = ["CHOPPY", "RANGING", "TRENDING_MIXED", "TRENDING_BULL", "TRENDING_BEAR"],
        phase        = ["ALL"], # Bisa dipakai di semua fase market
        min_adx      = None,
        max_adx      = 35.0, # Sangat akurat ketika market sedang konsolidasi/Ranging
        rsi_long_zone  = (10, 45), # Oversold setelah sweep
        rsi_short_zone = (55, 90), # Overbought setelah sweep
        sl_atr_mult  = 1.5,  # SL wajib sangat ketat, sedikit di bawah wick dari sweep
        tp1_atr_mult = 3.0,  # Minimum 1:2 RRR
        tp2_atr_mult = 5.0,  # Range ekstrim lainnya
        min_confidence = 80,
        entry_logic  = (
            "LONG ENTRY: Harga menembus swing low / support kuat ke bawah (membentuk ekor panjang/wick) lalu ditutup di ATAS support tersebut (Bullish Rejection). Ini menandakan likuiditas ritel (stop loss) telah disapu oleh 'Smart Money'. "
            "SHORT ENTRY: Harga menembus swing high (Sweep) lalu reject tajam ditutup di bawah resistance. "
            "Konfirmasi: Volume spike saat sweep terjadi."
        ),
        exit_logic   = "TP1 pada area swing sebelumnya (range tengah). TP2 di ujung likuiditas lawannya (opposite liquidity pool). SL tepat di ujung ekor candle sweep (atau 1.5x ATR).",
        risk_notes   = "Akurasi sangat tinggi (High Winrate) jika dikombinasikan dengan divergensi RSI. Risiko sangat kecil karena SL ditempatkan di bawah wick.",
        priority     = 1, # Tertinggi karena Win Rate tinggi
    ),
}


def get_applicable_strategies(regime: str, market_phase: str, adx: float = None) -> list[Strategy]:
    """
    Kembalikan strategies yang cocok untuk kondisi market saat ini.
    Jika tidak ada yang cocok (misal phase=UNKNOWN di run pertama),
    kembalikan semua strategi sorted by priority sebagai fallback.
    """
    applicable = []
    # Phase UNKNOWN atau RECOVERY = pakai semua strategi sebagai fallback
    phase_unknown = market_phase in ("UNKNOWN", "RECOVERY", None)

    for name, strat in STRATEGY_LIBRARY.items():
        # Cek regime match (jika tidak UNKNOWN)
        if regime not in ("UNKNOWN", None):
            if regime not in strat.regime and "ALL" not in strat.regime:
                continue
        # Cek phase match (skip jika UNKNOWN)
        if not phase_unknown:
            if market_phase not in strat.phase and "ALL" not in strat.phase:
                continue
        # ADX filter
        if strat.min_adx and adx and adx > 0 and adx < strat.min_adx: continue
        if strat.max_adx and adx and adx > 0 and adx > strat.max_adx: continue
        applicable.append(strat)

    # Fallback: jika tetap kosong, kembalikan semua sorted by priority
    if not applicable:
        applicable = list(STRATEGY_LIBRARY.values())

    return sorted(applicable, key=lambda s: s.priority)


def format_for_prompt(strategies: list[Strategy]) -> list[dict]:
    """Format strategi untuk dimasukkan ke prompt AI."""
    return [
        {
            "name":       s.name,
            "description": s.description,
            "timeframes": s.timeframes,
            "entry_logic": s.entry_logic,
            "exit_logic":  s.exit_logic,
            "sl_atr_mult": s.sl_atr_mult,
            "tp1_atr_mult": s.tp1_atr_mult,
            "tp2_atr_mult": s.tp2_atr_mult,
            "risk_notes":  s.risk_notes,
            "min_confidence": s.min_confidence,
        }
        for s in strategies
    ]
