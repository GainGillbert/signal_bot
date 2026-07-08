"""
main.py — Meridian Signal Bot v3.0 — FULL INTEGRATION
Semua sistem terintegrasi: MTF Confluence, Whale Tracker, Decision Log,
Trailing Stop, Screener Dashboard, Interactive Telegram Commands, Backtester.
"""
import sys
import time
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone
import signal
import threading

# ─── Global Stop Event untuk Graceful Shutdown ─────────────────────────────────
stop_event = threading.Event()
scan_event = threading.Event()
active_scan_message_id = None

def _handle_signal(signum, frame):
    print(f"\n[Sistem] Sinyal penutupan diterima ({signum}). Menghentikan bot dengan aman...")
    stop_event.set()

signal.signal(signal.SIGINT, _handle_signal)
signal.signal(signal.SIGTERM, _handle_signal)

# ─── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        RotatingFileHandler("signal_bot.log", maxBytes=5*1024*1024, backupCount=3, encoding="utf-8"),
    ]
)
log = logging.getLogger("MeridianBot")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ─── Imports ───────────────────────────────────────────────────────────────────
try:
    import config
    from data_collector     import BinanceDataCollector
    from macro_collector    import MacroCollector
    from altcoin_screener   import AltcoinScreener
    from indicator_engine   import full_analysis
    from ai_analyst         import AIAnalyst
    from telegram_bot       import TelegramSignalBot
    from signal_tracker     import SignalTracker
    from signal_weights     import SignalWeightEngine
    from lesson_engine      import LessonEngine
    from strategy_library   import get_applicable_strategies, format_for_prompt
    from state_manager      import StateManager
    from multi_tf_confluence import MultiTFConfluence
    from whale_tracker      import WhaleTracker
    from decision_log       import DecisionLogger
    from market_session     import MarketSessionTracker
    from alt_data_collector import AltDataCollector
except ImportError as e:
    print(f"[FATAL] Import gagal: {e}")
    print("Jalankan: pip install openai python-dotenv yfinance ccxt")
    sys.exit(1)


# ─── Inisialisasi ──────────────────────────────────────────────────────────────
def init():
    dc       = BinanceDataCollector()
    macro    = MacroCollector(fred_api_key=config.FRED_API_KEY)
    screener = AltcoinScreener(dc)
    ai       = AIAnalyst(api_key=config.DEEPSEEK_API_KEY, model=config.DEEPSEEK_MODEL)
    tg       = TelegramSignalBot(config.TELEGRAM_TOKEN, config.TELEGRAM_CHAT_ID,
                                  allowed_user_id=config.TELEGRAM_USER_ID)
    tracker  = SignalTracker()
    weights  = SignalWeightEngine()
    lessons  = LessonEngine()
    state    = StateManager()
    mtf      = MultiTFConfluence(dc)
    whale    = WhaleTracker()
    dlog     = DecisionLogger()
    return dc, macro, screener, ai, tg, tracker, weights, lessons, state, mtf, whale, dlog


# ─── Setup Telegram Commands ───────────────────────────────────────────────────
def setup_commands(tg, tracker, weights, lessons, state, dlog, dc):
    """Daftarkan semua /command yang bisa dikirim via Telegram."""

    def cmd_status(args, chat_id):
        sc = state.get("scan_count", 0)
        sg = state.get("signal_count", 0)
        ph = state.get("last_market_phase", "?")
        ts = state.get("last_scan_at", "?")
        oh = len(tracker.get_open_signals())
        return (
            f"🤖 *BOT STATUS*\n"
            f"{'─'*24}\n"
            f"Total Scan    : `{sc}`\n"
            f"Total Sinyal  : `{sg}`\n"
            f"Fase Pasar    : `{ph}`\n"
            f"Last Scan     : `{ts}`\n"
            f"Open Signals  : `{oh}`\n"
            f"{'─'*24}\n"
            f"{state.summary()}"
        )

    def cmd_perf(args, chat_id):
        n = int(args[0]) if args and args[0].isdigit() else 30
        stats = tracker.get_performance_stats(n)
        tg.send_performance_report(stats)
        return None  # Already sent inside

    def cmd_signals(args, chat_id):
        mode = args[0] if args else "open"
        sigs = tracker.get_open_signals() if mode == "open" else tracker.signals[-10:]
        if not sigs:
            return f"📭 Tidak ada sinyal `{mode}`."
        lines = []
        for s in sigs:
            sym    = s.get("symbol", "?")
            action = s.get("action", "?")
            conf   = s.get("confidence", 0)
            status = s.get("status", "?")
            entry  = s.get("entry_zone", "?")
            tp1    = s.get("tp1", "?")
            tp2    = s.get("tp2", "-")
            sl     = s.get("stop_loss", "?")
            pnl    = s.get("pnl_pct")
            
            icon = "🟢" if action == "LONG" else "🔴" if action == "SHORT" else "⚪"
            pnl_s = f" 📈 P&L: *{pnl:+.2f}%*" if pnl is not None else ""
            
            lines.append(
                f"{icon} *{sym}* ({action}) | Conf: `{conf}`\n"
                f"   🔸 Entry: `{entry}`\n"
                f"   🎯 TP1: `{tp1}` | TP2: `{tp2}`\n"
                f"   🛑 SL: `{sl}`\n"
                f"   {pnl_s}\n"
            )
        return f"📋 *Signals ({mode.upper()}):*\n\n" + "\n".join(lines)

    def cmd_lessons(args, chat_id):
        n = int(args[0]) if args and args[0].isdigit() else 5
        ls = lessons.lessons[-n:]
        if not ls:
            return "📚 Belum ada lessons tersimpan."
        lines = [f"  {i+1}. _{l['lesson']}_ ({l.get('outcome','?')}, {l.get('symbol','?')})"
                 for i, l in enumerate(ls)]
        return f"🎓 *Lessons Terbaru ({len(ls)}):*\n" + "\n".join(lines)

    def cmd_scan(args, chat_id):
        global active_scan_message_id
        mid = tg._send("⏳ Manual scan dimulai... Mohon tunggu sesaat.", chat_id=chat_id)
        if isinstance(mid, int):
            active_scan_message_id = mid
        scan_event.set()
        return None

    def cmd_decisions(args, chat_id):
        n = int(args[0]) if args and args[0].isdigit() else 5
        return dlog.format_for_telegram(n)

    def cmd_weights(args, chat_id):
        w = weights.weights
        setup_w = w.get("setup_weights", {})
        phase_w = w.get("phase_weights", {})
        lines = ["*Setup Weights:*"]
        for k, v in setup_w.items():
            bar = "█" * int(v * 5) + "░" * max(0, 10 - int(v * 5))
            lines.append(f"  `{k:<25}` {v:.2f} {bar}")
        lines.append("*Phase Weights:*")
        for k, v in phase_w.items():
            lines.append(f"  `{k:<25}` {v:.2f}")
        return "\n".join(lines)
        
    def cmd_style(args, chat_id):
        current = state.get("trading_style", config.DEFAULT_TRADING_STYLE)
        if not args:
            styles = ", ".join(config.STYLE_TIMEFRAMES.keys())
            return f"🎯 *Trading Style Saat Ini:* `{current}`\nGunakan `/style [style]` untuk ubah. Pilihan: {styles}"
        new_style = args[0].upper()
        if new_style not in config.STYLE_TIMEFRAMES:
            return f"❌ Style tidak dikenal. Pilihan: {', '.join(config.STYLE_TIMEFRAMES.keys())}"
        state.set("trading_style", new_style)
        return f"✅ Trading Style diubah ke: `{new_style}`"

    def cmd_help(args, chat_id):
        return (
            "📖 *MERIDIAN SIGNAL BOT — COMMANDS*\n"
            f"{'─'*30}\n"
            "/status   — Status bot + open signals\n"
            "/perf [N] — Performance report (N trade terakhir)\n"
            "/signals [open|all] — List sinyal\n"
            "/lessons [N] — Tampilkan N lessons terbaru\n"
            "/decisions [N] — Keputusan AI terbaru\n"
            "/weights  — Bobot sinyal saat ini\n"
            "/style [TYPE] — Ganti/Lihat Trading Style\n"
            "/scan     — Trigger scan manual\n"
            "/backup   — Backup semua data (JSON)\n"
            "/list     — Tampilkan pesan ini\n"
            "/help     — Tampilkan pesan ini"
        )

    def cmd_backup(args, chat_id):
        import zipfile
        import glob
        from datetime import datetime
        from pathlib import Path
        
        backup_dir = Path("backups")
        backup_dir.mkdir(exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_path = backup_dir / f"bot_backup_{ts}.zip"
        
        try:
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for file in glob.glob("*.json"):
                    zipf.write(file)
            return f"✅ *Backup Berhasil!*\nData memori bot telah diamankan ke: `{zip_path.name}`"
        except Exception as e:
            return f"❌ *Backup Gagal!*\nError: {e}"

    tg.on_command("/status",    cmd_status)
    tg.on_command("/perf",      cmd_perf)
    tg.on_command("/signals",   cmd_signals)
    tg.on_command("/lessons",   cmd_lessons)
    tg.on_command("/scan",      cmd_scan)
    tg.on_command("/backup",    cmd_backup)
    tg.on_command("/decisions", cmd_decisions)
    tg.on_command("/weights",   cmd_weights)
    tg.on_command("/style",     cmd_style)
    tg.on_command("/help",      cmd_help)
    tg.on_command("/list",      cmd_help)


# ─── Cek Sinyal Terbuka ────────────────────────────────────────────────────────
def check_open_signals(dc, tracker, lessons, ai, tg, weights, dlog):
    open_sigs = tracker.get_open_signals()
    if not open_sigs: return

    symbols = list({s["symbol"] for s in open_sigs})
    prices  = {}
    for sym in symbols:
        ohlcv = dc.get_ohlcv(sym, "1h", 3)
        if ohlcv: prices[sym] = ohlcv[-1][4]

    # Update trailing stops dulu
    trailing_closed = tracker.update_trailing_stops(prices)

    # Cek TP/SL biasa
    update_res = tracker.update_open_signals(prices)
    just_closed = update_res.get("closed", [])
    alerts      = update_res.get("alerts", [])
    
    for al in alerts:
        tg.send_tp_alert(al["signal"]["symbol"], al["type"], al["price"])
    
    all_closed = trailing_closed + just_closed

    for trade in all_closed:
        lesson_text = lessons.generate_lesson_from_trade(trade, ai)
        lessons.record_lesson(trade, lesson_text)
        tg.send_signal_closed(trade, lesson_text)
        dlog.update_outcome(trade.get("id"), trade.get("outcome"), trade.get("pnl_pct"))
        log.info(f"[CLOSED] {trade['symbol']} → {trade['status']} | P&L: {trade.get('pnl_pct',0):+.2f}%")

    if all_closed:
        stats = tracker.get_performance_stats(50)
        old_w = weights.weights.get("setup_weights", {}).copy()
        weights.update_from_stats(stats)
        tg.send_ai_adaptation(f"AI memperbarui bobot strategi setelah {len(all_closed)} trade ditutup.")


# ─── Scan Utama ────────────────────────────────────────────────────────────────
def run_scan(dc, macro, screener, ai, tg, tracker, weights, lessons,
             state, mtf, whale, dlog, progress_msg_id=None) -> list[dict]:
    sc_num = state.get("scan_count", 0) + 1
    ts     = datetime.now().strftime("%Y-%m-%d %H:%M WIB")
    
    progress_lines = [f"🔍 *Scanning Cycle #{sc_num}*"]
    def _update_tg(msg):
        if progress_msg_id:
            progress_lines.append(msg)
            tg.edit_message("\n".join(progress_lines), progress_msg_id)

    log.info(f"{'='*55}")
    log.info(f"SCAN #{sc_num} — {ts}")
    log.info(f"{'='*55}")

    # ── Trading Style & Timeframes
    style = state.get("trading_style", config.DEFAULT_TRADING_STYLE)
    tfs   = config.STYLE_TIMEFRAMES.get(style, config.STYLE_TIMEFRAMES["DAY_TRADE"])
    tf_base, tf_m1, tf_m2 = tfs["base"], tfs["macro1"], tfs["macro2"]
    
    # [1] BTC data
    log.info(f"[1/6] Data BTC ({tf_base}, {tf_m1})...")
    _update_tg(f"✅ Data BTC ({tf_base}, {tf_m1}) — _done_")
    ohlcv_base = dc.get_ohlcv("BTCUSDT", tf_base, 200)
    ohlcv_m1   = dc.get_ohlcv("BTCUSDT", tf_m1, 100)
    if not ohlcv_base:
        log.error("Gagal ambil data BTC → skip.")
        return []
    btc_price = ohlcv_base[-1][4]
    btc_tech  = full_analysis(ohlcv_base, ohlcv_m1)
    btc_of    = dc.get_orderflow("BTCUSDT")
    btc_tick  = dc.get_ticker_24h("BTCUSDT")

    btc_regime = btc_tech["regime_1h"]["regime"]
    btc_adx    = btc_tech["regime_1h"].get("adx", 0)
    last_phase = state.get("last_market_phase", "UNKNOWN")

    # [2] Makro, Whale & Alt Data
    log.info("[2/6] Data Makro, Session, Whale & Alt-Data...")
    _update_tg("✅ Data Makro & Session — _done_")
    macro_data  = macro.get_all()
    whale_data  = whale.get_summary("BTCUSDT")
    session     = MarketSessionTracker.get_session_context()["summary"]
    alt_data    = AltDataCollector.get_alt_data_summary("BTCUSDT")
    log.info(f"   → Whale bias: {whale_data.get('whale_bias', '?')}")
    log.info(f"   → Session: {session}")

    # [3] Strategy selection
    log.info("[3/6] Strategy selection...")
    _update_tg("✅ Strategy Selection — _done_")
    applicable = get_applicable_strategies(btc_regime, last_phase, btc_adx)
    strat_fmt  = format_for_prompt(applicable[:3])
    log.info(f"   → {len(applicable)} strategi: {[s.name for s in applicable[:3]]}")

    # [4] Altcoin screener
    log.info("[4/6] Screener altcoin...")
    _update_tg("✅ Screener Altcoin — _done_")
    trending  = macro_data.get("trending_coins", [])
    all_pairs = dc.get_top_futures_pairs(
        min_volume_usdt=config.MIN_VOLUME_USDT_24H,
        exclude=config.EXCLUDE_PAIRS,
        limit=config.TOP_N_SCREENER
    )
    for p in config.PRIORITY_PAIRS:
        if p not in all_pairs: all_pairs.insert(0, p)
    alt_pairs = [p for p in all_pairs if p != "BTCUSDT"]
    alt_cands = screener.get_top_candidates(alt_pairs, config.TOP_N_AI_ANALYSIS, trending)
    log.info(f"   → {len(alt_cands)} kandidat altcoin")

    # [4b] MTF Confluence untuk top 5 kandidat
    log.info("[4b] Multi-TF Confluence check...")
    _update_tg("✅ Multi-TF Confluence — _done_")
    mtf_results = {}
    for c in alt_cands[:5]:
        sym = c.get("symbol")
        try:
            mtf_result = mtf.analyze(sym)
            mtf_results[sym] = mtf_result
            if not mtf_result["tradeable"]:
                log.info(f"   [MTF-FILTER] {sym} → {mtf_result['confluence']} (skip)")
        except Exception:
            pass
        time.sleep(0.3)

    # [5] AI Analysis
    log.info("[5/6] DeepSeek AI Analysis...")
    _update_tg("⏳ DeepSeek AI Analysis... _(sedang proses)_")
    perf_stats   = tracker.get_performance_stats(50)
    lessons_data = lessons.get_lessons_for_prompt(20)
    weights_ctx  = weights.enrich_prompt_context(perf_stats)
    recent_decs  = dlog.format_for_prompt(5)

    # Enrich altcoin candidates dengan MTF data
    alt_for_ai = []
    for c in alt_cands:
        sym = c.get("symbol")
        entry = {k: v for k, v in c.items() if k not in ("ohlcv_1h", "ohlcv_4h")}
        if sym in mtf_results:
            entry["mtf_confluence"] = {
                "summary":   mtf_results[sym]["summary"],
                "direction": mtf_results[sym]["direction"],
                "tradeable": mtf_results[sym]["tradeable"],
                "score":     mtf_results[sym]["avg_score"],
            }
        
        # [ALGORITHMIC ALPHA OPTIMIZATION] - RAG Loss Memory
        # Tarik data loss historis spesifik untuk koin ini
        failures = tracker.db.get_recent_failures(sym, limit=3)
        if failures:
            entry["recent_failures"] = []
            for f in failures:
                entry["recent_failures"].append({
                    "setup_type": f.get("setup_type"),
                    "action": f.get("action"),
                    "pnl": f.get("pnl_pct"),
                    "lesson": f.get("lesson")
                })
        
        alt_for_ai.append(entry)

    # Cek BTC failures juga
    btc_failures = tracker.db.get_recent_failures("BTCUSDT", limit=3)
    btc_fail_ctx = []
    if btc_failures:
        for f in btc_failures:
            btc_fail_ctx.append({
                "setup_type": f.get("setup_type"),
                "action": f.get("action"),
                "pnl": f.get("pnl_pct"),
                "lesson": f.get("lesson")
            })

    # Cek maksimal open trades (hanya berlaku untuk auto-scan, manual scan via /scan diizinkan)
    is_manual = progress_msg_id is not None
    current_open = len(tracker.get_open_signals())

    market_bundle = {
        "scan_timestamp":        ts,
        "trading_style":         style,
        "market_session":        session,
        "alt_data_summary":      alt_data,
        "btc": {
            "symbol":    "BTCUSDT",
            "price":     btc_price,
            "ticker":    btc_tick,
            "technicals": btc_tech,
            "orderflow":  btc_of,
            "recent_failures": btc_fail_ctx
        },
        "macro_environment":      macro_data,
        "whale_data":             whale_data,
        "applicable_strategies":  strat_fmt,
        "altcoin_candidates":     alt_for_ai,
        "bot_memory": {
            "performance":     weights_ctx,
            "lessons":         lessons_data,
            "recent_decisions": recent_decs,
            "open_signals":    len(tracker.get_open_signals()),
            "scan_count":      sc_num,
            "last_phase":      last_phase,
        }
    }

    ai_response = ai.analyze(market_bundle)
    if "error" in ai_response:
        log.error(f"AI Error: {ai_response['error']}")
        state.set_error(ai_response["error"])
        tg.send_error(ai_response["error"])
        return []

    market_phase = ai_response.get("market_phase", "UNKNOWN")
    signals      = ai_response.get("signals", [])
    log.info(f"   → Fase: {market_phase} | Sinyal: {len(signals)}")
    if progress_msg_id:
        progress_lines[-1] = f"✅ DeepSeek AI Analysis — Fase: `{market_phase}` | Sinyal: {len(signals)}"
        tg.edit_message("\n".join(progress_lines), progress_msg_id)

    # [6] Filter & kirim sinyal
    log.info("[6/6] Filter & kirim sinyal...")
    _update_tg(f"✅ Filter & Kirim Sinyal — _selesai_\n\n*Scan selesai!*")
    sent_signals = []
    open_syms    = {s["symbol"] for s in tracker.get_open_signals()}

    for signal in signals:
        action = signal.get("action", "HOLD")
        conf   = signal.get("confidence", 0)
        sym    = signal.get("symbol", "?")

        if action == "HOLD":
            reasoning_str = signal.get("reasoning") or ""
            dlog.log_hold(sym, reasoning_str, market_phase)
            continue

        if conf < config.MIN_CONFIDENCE:
            log.info(f"   [SKIP] {sym} conf={conf} < {config.MIN_CONFIDENCE}")
            dlog.log_skip(sym, f"Confidence terlalu rendah ({conf})", conf, market_phase)
            continue

        if sym in open_syms:
            log.info(f"   [SKIP] {sym} sudah ada sinyal OPEN aktif")
            dlog.log_skip(sym, "Sudah ada sinyal OPEN", conf, market_phase)
            continue
            
        # Pengecualian S/SS Tier: Jika limit posisi penuh, HANYA izinkan sinyal S/SS (confidence >= 80)
        if current_open >= config.MAX_OPEN_TRADES and not is_manual:
            if conf >= 80:
                log.info(f"   [S-TIER EXCEPTION] {sym} conf={conf}. Mengabaikan max limit!")
            else:
                log.info(f"   [SKIP] {sym} limit tercapai, conf={conf} < 80 (bukan S-Tier)")
                dlog.log_skip(sym, "Limit posisi tercapai (Bukan S-Tier)", conf, market_phase)
                continue

        # [ALGORITHMIC ALPHA OPTIMIZATION]
        # Cari data kandidat asli untuk mengambil ATR dan Volume
        orig_cand = next((c for c in alt_for_ai if c.get("symbol") == sym), None)
        if sym == "BTCUSDT":
            # btc data ada di market_bundle["btc"]["technicals"]
            orig_cand = btc_tech
        
        if orig_cand:
            setup_type = signal.get("setup_type", "").upper()
            
            # 1. Hard-Filter Volume Breakout
            if "BREAKOUT" in setup_type and not orig_cand.get("volume_spike", False):
                log.info(f"   [SKIP] {sym} Setup Breakout dibatalkan otomatis (Tidak ada volume spike)")
                dlog.log_skip(sym, "Breakout Setup tanpa konfirmasi volume (Algorithmic Drop)", conf, market_phase)
                continue
                
            # 2. Algorithmic TP/SL Override (RRR Enforcement)
            atr_val = orig_cand.get("atr")
            try:
                entry_price = float(signal.get("entry_price", 0))
            except (ValueError, TypeError):
                entry_price = 0
                
            if atr_val and entry_price > 0:
                if action == "LONG":
                    signal["stop_loss"] = round(entry_price - (1.5 * atr_val), 5)
                    signal["tp1"] = round(entry_price + (1.5 * atr_val), 5)  # RRR 1:1
                    signal["tp2"] = round(entry_price + (3.0 * atr_val), 5)  # RRR 1:2
                    signal["tp3"] = round(entry_price + (4.5 * atr_val), 5)  # RRR 1:3
                elif action == "SHORT":
                    signal["stop_loss"] = round(entry_price + (1.5 * atr_val), 5)
                    signal["tp1"] = round(entry_price - (1.5 * atr_val), 5)
                    signal["tp2"] = round(entry_price - (3.0 * atr_val), 5)
                    signal["tp3"] = round(entry_price - (4.5 * atr_val), 5)
                
                log.info(f"   [ALGO OVERRIDE] {sym} TP/SL dikalkulasi ulang dgn 1.5 ATR ({atr_val})")
                signal["risk_factors"] = signal.get("risk_factors", [])
                signal["risk_factors"].append(f"🔒 Algo TP/SL Enforced (ATR: {atr_val})")

        # MTF confluence check — jangan block tapi informasikan
        mtf_ok = True
        if sym in mtf_results and not mtf_results[sym]["tradeable"]:
            log.info(f"   [MTF-WARN] {sym} confluence MIXED tapi AI confident — send dengan warning")
            signal["risk_factors"] = signal.get("risk_factors", [])
            signal["risk_factors"].append(f"MTF Confluence MIXED: {mtf_results[sym]['summary']}")

        # Attach MTF data ke signal untuk display di Telegram
        if sym in mtf_results:
            signal["mtf_confluence"] = mtf_results[sym]

        log.info(f"   [SEND] {sym} {action} conf={conf}/100")
        ok = tg.send_signal(signal, market_phase)

        if ok:
            # Record entry price actual
            tick = dc.get_ticker_24h(sym)
            if signal.get("execution_type", "").upper() == "LIMIT":
                signal["entry_price_actual"] = None
            else:
                signal["entry_price_actual"] = tick.get("price")
            sig_id = tracker.record_signal(signal, market_phase)
            reasoning_str = signal.get("reasoning") or ""
            dlog.log_signal(signal, market_phase, reasoning_str)
            log.info(f"   → Signal ID: {sig_id}")
            sent_signals.append(signal)
            time.sleep(1.5)

        if len(sent_signals) >= config.MAX_SIGNALS_PER_SCAN:
            break

    # [Screener Dashboard — kirim setiap 4 scan = 1 jam]
    if sc_num % 4 == 0:
        log.info("   Mengirim Screener Dashboard...")
        tg.send_screener_dashboard(alt_cands[:8], market_phase, macro_data, btc_price)

    state.after_scan(market_phase, len(sent_signals))
    return sent_signals


# ─── MAIN LOOP ─────────────────────────────────────────────────────────────────
def main():
    global active_scan_message_id
    log.info("Meridian Signal Bot v3.0 dimulai...")
    dc, macro, screener, ai, tg, tracker, weights, lessons, state, mtf, whale, dlog = init()

    # Setup Telegram commands
    setup_commands(tg, tracker, weights, lessons, state, dlog, dc)

    # Start Telegram command polling (background thread)
    tg.start_polling()

    # Startup notification
    tg.send_startup()
    log.info(f"State: scan={state.get('scan_count',0)}, signals={state.get('signal_count',0)}")

    while not stop_event.is_set():
        try:
            now_utc = datetime.now(timezone.utc)

            # Briefing pagi/malam
            last_brief = state.get("last_briefing_hour", -1)
            if now_utc.hour in config.BRIEFING_HOURS_UTC and now_utc.hour != last_brief:
                log.info("Menyiapkan Market Briefing...")
                b_ohlcv  = dc.get_ohlcv("BTCUSDT", "1h", 100)
                b_tech   = full_analysis(b_ohlcv) if b_ohlcv else {}
                b_macro  = macro.get_all()
                b_bundle = {
                    "btc": {"technicals": b_tech},
                    "macro_environment": b_macro,
                    "bot_memory": {
                        "lessons": lessons.get_lessons_for_prompt(5),
                        "performance": tracker.get_performance_stats(20),
                    }
                }
                brief_text = ai.get_market_briefing(b_bundle)
                ai_brief   = ai.analyze(b_bundle)
                tg.send_briefing(ai_brief, brief_text)
                state.after_briefing(now_utc.hour)

            # Cek sinyal terbuka (TP/SL/Trailing)
            check_open_signals(dc, tracker, lessons, ai, tg, weights, dlog)

            # Scan utama
            if active_scan_message_id is None:
                mid = tg._send("⏳ *Automatic scan dimulai...* Mohon tunggu sesaat.")
                if isinstance(mid, int):
                    active_scan_message_id = mid

            sent = run_scan(dc, macro, screener, ai, tg, tracker, weights,
                            lessons, state, mtf, whale, dlog, active_scan_message_id)
            active_scan_message_id = None
            sc    = state.get("scan_count", 0)
            sg    = state.get("signal_count", 0)

            # Heartbeat + Performance setiap 12 scan (~3 jam)
            if sc > 0 and sc % 12 == 0:
                tg.send_heartbeat(sc, sg)
                stats = tracker.get_performance_stats(30)
                if stats["total"] > 0:
                    tg.send_performance_report(stats)
                lsum = lessons.get_summary()
                if lsum["total_lessons"] > 0:
                    tg._send(f"🎓 *{lsum['total_lessons']} lessons tersimpan*\n"
                             f"_Terbaru: {lsum['latest_lesson']}_")

        except KeyboardInterrupt:
            log.info("Bot dihentikan.")
            tg.stop_polling()
            tg.send_error("Bot dihentikan manual (Ctrl+C).")
            break
        except Exception as e:
            log.error(f"Error: {e}", exc_info=True)
            state.set_error(str(e))
            try: tg.send_error(str(e)[:400])
            except: pass

        log.info(f"Menunggu {config.SCAN_INTERVAL_SEC // 60} menit... (Tekan Ctrl+C untuk berhenti)")
        # Tunggu sampai timeout, atau sampai scan_event dipanggil, atau stop_event
        waited = 0
        while waited < config.SCAN_INTERVAL_SEC:
            if stop_event.is_set() or scan_event.is_set():
                break
                
            # Cek TP/SL setiap 30 detik selama fase menunggu
            if waited > 0 and waited % 30 == 0:
                check_open_signals(dc, tracker, lessons, ai, tg, weights, dlog)
                
            time.sleep(1)
            waited += 1
            
        if scan_event.is_set():
            scan_event.clear()

    log.info("Proses utama selesai. Bot shutdown gracefully.")


if __name__ == "__main__":
    main()
