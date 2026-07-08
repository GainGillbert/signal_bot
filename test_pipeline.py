"""
test_pipeline.py - Test lengkap pipeline signal bot
"""
import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, '.')

import config
from data_collector import BinanceDataCollector
from macro_collector import MacroCollector
from indicator_engine import full_analysis
from ai_analyst import AIAnalyst
from telegram_bot import TelegramSignalBot

def main():
    dc  = BinanceDataCollector()
    mc  = MacroCollector()
    ai  = AIAnalyst(api_key=config.DEEPSEEK_API_KEY)
    tg  = TelegramSignalBot(config.TELEGRAM_TOKEN, config.TELEGRAM_CHAT_ID)

    print("[1] Mengambil data BTC 1H dan 4H...")
    ohlcv_1h = dc.get_ohlcv("BTCUSDT", "1h", 100)
    ohlcv_4h = dc.get_ohlcv("BTCUSDT", "4h", 50)
    print(f"  -> {len(ohlcv_1h)} candle 1H | BTC harga saat ini: ${ohlcv_1h[-1][4]:,.2f}")

    print("[2] Menghitung indikator teknikal...")
    tech = full_analysis(ohlcv_1h, ohlcv_4h)
    print(f"  -> Regime 1H: {tech['regime_1h']['regime']}")
    print(f"  -> RSI 1H: {tech['indicators']['rsi_1h']}")
    print(f"  -> CVD: {tech['cvd']['divergence']}")

    print("[3] Mengambil order flow BTC...")
    of = dc.get_orderflow("BTCUSDT")
    print(f"  -> Funding Rate: {of['funding_rate']['current_pct']}%")
    print(f"  -> L/S Ratio: {of['ls_ratio']['current']} ({of['ls_ratio']['note']})")
    print(f"  -> OI: {of['open_interest']['change_8h_pct']}% (8h) — {of['open_interest']['interpretation']}")

    print("[4] Mengambil data makro...")
    macro = mc.get_all()
    dxy_trend = macro.get("dxy", {}).get("trend", "UNKNOWN")
    fg_val    = macro.get("fear_greed", {}).get("value", "?")
    btcd      = macro.get("crypto_global", {}).get("btc_dominance_pct", "?")
    print(f"  -> DXY Trend: {dxy_trend}")
    print(f"  -> Fear&Greed: {fg_val}")
    print(f"  -> BTC Dominance: {btcd}%")

    print("[5] Mengirim bundle ke AI DeepSeek...")
    bundle = {
        "btc": {
            "symbol":    "BTCUSDT",
            "technicals": tech,
            "orderflow":  of,
        },
        "macro_environment": macro,
        "altcoin_candidates": []
    }

    result = ai.analyze(bundle)

    if "error" in result:
        print(f"[ERROR] AI Error: {result['error']}")
        return

    phase   = result.get("market_phase", "UNKNOWN")
    briefing = result.get("market_briefing", "")
    signals  = result.get("signals", [])

    print(f"\n{'='*55}")
    print("HASIL ANALISIS AI DEEPSEEK")
    print(f"{'='*55}")
    print(f"Fase Pasar    : {phase}")
    print(f"Market Brief  : {briefing[:200]}...")
    print(f"Jumlah Sinyal : {len(signals)}")
    print()

    for s in signals:
        sym  = s.get("symbol", "?")
        act  = s.get("action", "HOLD")
        conf = s.get("confidence", 0)
        r    = s.get("reasoning", "")[:150]
        print(f"  [{act}] {sym} — Confidence: {conf}/100")
        print(f"  Reasoning: {r}")
        print()

    # Kirim ke Telegram
    print("[6] Mengirim startup message ke Telegram...")
    tg.send_startup()

    for s in signals:
        if s.get("action") != "HOLD" and s.get("confidence", 0) >= 65:
            print(f"  Mengirim sinyal {s['symbol']} {s['action']}...")
            ok = tg.send_signal(s, phase)
            print(f"  -> {'BERHASIL!' if ok else 'GAGAL'}")

    print("\nTest selesai! Cek Telegram Anda untuk sinyal.")

if __name__ == "__main__":
    main()
