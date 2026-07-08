import websocket
import json
import time
import threading
import logging
from datetime import datetime
from signal_tracker import SignalTracker
from telegram_bot import TelegramSignalBot
import config
from ai_analyst import AIAnalyst
from lesson_engine import LessonEngine
from decision_log import DecisionLogger
from state_manager import StateManager
from signal_weights import SignalWeightEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("tracker_daemon")

# Initialize components
tracker = SignalTracker()
tg = TelegramSignalBot(config.TELEGRAM_TOKEN, config.TELEGRAM_CHAT_ID)
ai = AIAnalyst(api_key=config.DEEPSEEK_API_KEY, model=config.DEEPSEEK_MODEL)
lessons = LessonEngine()
dlog = DecisionLogger()
state = StateManager()
weights = SignalWeightEngine()

# Cache for open signals to avoid querying SQLite on every tick (though SQLite is fast)
last_db_sync = 0
open_signals_cache = []
symbols_to_track = set()

def sync_from_db():
    global last_db_sync, open_signals_cache, symbols_to_track
    now = time.time()
    # Sync every 10 seconds
    if now - last_db_sync > 10:
        open_signals_cache = tracker.get_open_signals()
        symbols_to_track = {s["symbol"] for s in open_signals_cache}
        last_db_sync = now

def on_message(ws, message):
    try:
        data = json.loads(message)
        sync_from_db()
        
        if not symbols_to_track:
            return
            
        current_prices = {}
        for item in data:
            sym = item.get("s")
            if sym in symbols_to_track:
                current_prices[sym] = float(item.get("c"))
                
        if not current_prices:
            return
            
        # 1. Update Trailing Stops
        trailing_closed = tracker.update_trailing_stops(current_prices)
        
        # 2. Check TP / SL
        update_res = tracker.update_open_signals(current_prices)
        just_closed = update_res.get("closed", [])
        alerts = update_res.get("alerts", [])
        
        for al in alerts:
            tg.send_tp_alert(al["signal"]["symbol"], al["type"], al["price"])
            
        all_closed = trailing_closed + just_closed
        
        # Process Closed Signals
        for trade in all_closed:
            # Force re-sync immediately so we don't process it twice
            last_db_sync = 0 
            
            logger.info(f"[CLOSED] {trade['symbol']} -> {trade['status']} | P&L: {trade.get('pnl_pct', 0):+.2f}%")
            try:
                lesson_text = lessons.generate_lesson_from_trade(trade, ai)
                lessons.record_lesson(trade, lesson_text)
                tg.send_signal_closed(trade, lesson_text)
            except Exception as e:
                logger.error(f"Error generating lesson: {e}")
                
            dlog.update_outcome(trade.get("id"), trade.get("outcome"), trade.get("pnl_pct"))
            
        if all_closed:
            stats = tracker.get_performance_stats(50)
            weights.update_from_stats(stats)
            tg.send_ai_adaptation(f"AI memperbarui bobot strategi setelah {len(all_closed)} trade ditutup (Real-Time Daemon).")

    except Exception as e:
        logger.error(f"Error parsing message: {e}")

def on_error(ws, error):
    logger.error(f"WebSocket Error: {error}")

def on_close(ws, close_status_code, close_msg):
    logger.info("WebSocket Closed. Reconnecting in 5 seconds...")
    time.sleep(5)
    start_ws()

def on_open(ws):
    logger.info("Connected to Binance WebSocket !miniTicker@arr")
    global last_db_sync
    last_db_sync = 0

def start_ws():
    # Binance Futures miniTicker all symbols
    url = "wss://fstream.binance.com/ws/!miniTicker@arr"
    ws = websocket.WebSocketApp(
        url,
        on_open=on_open,
        on_message=on_message,
        on_error=on_error,
        on_close=on_close
    )
    ws.run_forever()

if __name__ == "__main__":
    logger.info("Starting Tracker Daemon...")
    tg._send("🚀 *Tracker Daemon WebSocket Started!*\nMemantau harga secara real-time.")
    while True:
        try:
            start_ws()
        except KeyboardInterrupt:
            logger.info("Tracker Daemon stopped by user.")
            break
        except Exception as e:
            logger.error(f"Fatal error in daemon: {e}")
            time.sleep(5)
