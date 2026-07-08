"""
config.py — Centralized configuration for Meridian Signal Bot
"""
import os
from dotenv import load_dotenv
load_dotenv()

# ─── Telegram ───────────────────────────────────────────────────────────
TELEGRAM_TOKEN   = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
TELEGRAM_USER_ID = os.getenv("TELEGRAM_USER_ID", "")    # User ID pemilik bot (security)

# ─── DeepSeek AI ────────────────────────────────────────────────────────
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_MODEL   = "deepseek-chat"
AI_TEMPERATURE   = 0.15  # Rendah = lebih deterministik/rasional

# ─── FRED API (Ekonomi / Fed Data) ──────────────────────────────────────
FRED_API_KEY = os.getenv("FRED_API_KEY", "")   # Opsional, gratis di fred.stlouisfed.org

# ─── Binance ─────────────────────────────────────────────────────────────
BINANCE_API_KEY    = os.getenv("BINANCE_API_KEY", "")
BINANCE_SECRET_KEY = os.getenv("BINANCE_SECRET_KEY", "")

# ─── Strategi Bot ────────────────────────────────────────────────────────
SCAN_INTERVAL_SEC    = 1200      # 20 menit
MIN_CONFIDENCE       = 65        # Minimum AI confidence untuk kirim sinyal (AI yang menilai, bukan aturan kaku)
MAX_SIGNALS_PER_SCAN = 3         # Maks sinyal per siklus (anti-spam)
MAX_OPEN_TRADES      = 5         # Maks total open posisi di portofolio

# ─── Multi-Style Trading ──────────────────────────────────────────────────
DEFAULT_TRADING_STYLE = "DAY_TRADE"  # Pilihan: SCALPING, DAY_TRADE, SWING
STYLE_TIMEFRAMES = {
    "SCALPING":  {"base": "5m",  "macro1": "15m", "macro2": "1h"},
    "DAY_TRADE": {"base": "15m", "macro1": "1h",  "macro2": "4h"},
    "SWING":     {"base": "1h",  "macro1": "4h",  "macro2": "1d"},
}

# Altcoin Screener
MIN_VOLUME_USDT_24H  = 30_000_000   # Minimum volume 24h ($30M)
TOP_N_SCREENER       = 30           # Ambil top 30 by volume, screen semua
TOP_N_AI_ANALYSIS    = 6            # Kirim hanya top 6 ke DeepSeek (hemat API)

# Threshold confidence: SATU nilai global, biarkan AI yang menentukan kelayakan per konteks
# AI sudah didesain untuk menaikkan standar sendiri di kondisi BEAR_MARKET
PRIORITY_PAIRS = ["BTCUSDT", "ETHUSDT"]

# Pairs yang dikecualikan dari screener (stablecoins, wrapped tokens)
EXCLUDE_PAIRS = {
    "USDCUSDT","BUSDUSDT","TUSDUSDT","USDTUSDT","FDUSDUSDT",
    "WBTCUSDT","STETHUSDT","CBBTCUSDT","SOLVBTCUSDT"
}

# Waktu Market Briefing (WIB = UTC+7), dikirim jam 02:00 & 14:00 UTC (= 09:00 & 21:00 WIB)
BRIEFING_HOURS_UTC = [2, 14]

# ─── Logging ─────────────────────────────────────────────────────────────
LOG_FILE = "signal_bot.log"
