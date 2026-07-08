import sqlite3
import json
import time
from datetime import datetime, timezone
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_data.db")

class DBHandler:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._init_db()

    def get_connection(self):
        return sqlite3.connect(self.db_path, timeout=10.0)

    def _init_db(self):
        with self.get_connection() as conn:
            c = conn.cursor()
            # Tabel Signals
            c.execute('''
                CREATE TABLE IF NOT EXISTS signals (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT,
                    symbol TEXT,
                    action TEXT,
                    confidence INTEGER,
                    entry_zone TEXT,
                    entry_price REAL,
                    entry_price_actual REAL,
                    stop_loss REAL,
                    tp1 REAL,
                    tp2 REAL,
                    tp3 REAL,
                    market_phase TEXT,
                    setup_type TEXT,
                    timeframe TEXT,
                    reasoning TEXT,
                    status TEXT,
                    outcome TEXT,
                    pnl_pct REAL,
                    closed_at TEXT,
                    candles_held INTEGER,
                    lesson TEXT,
                    trailing_stop_active BOOLEAN,
                    trailing_stop_price REAL,
                    peak_price REAL,
                    trail_distance_pct REAL,
                    execution_type TEXT
                )
            ''')
            # Tabel State
            c.execute('''
                CREATE TABLE IF NOT EXISTS bot_state (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            ''')
            
            # Tabel Logs
            c.execute('''
                CREATE TABLE IF NOT EXISTS decision_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    symbol TEXT,
                    action TEXT,
                    confidence INTEGER,
                    market_phase TEXT,
                    reasoning TEXT,
                    outcome TEXT,
                    pnl_pct REAL,
                    signal_id TEXT
                )
            ''')
            conn.commit()

    # -- State Management --
    def get_state(self, key: str, default=None):
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT value FROM bot_state WHERE key=?", (key,))
            row = c.fetchone()
            if row:
                try:
                    return json.loads(row[0])
                except:
                    return row[0]
            return default

    def set_state(self, key: str, value):
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute("REPLACE INTO bot_state (key, value) VALUES (?, ?)", (key, json.dumps(value)))
            conn.commit()

    # -- Signals Management --
    def insert_signal(self, sig: dict):
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute('''
                INSERT OR REPLACE INTO signals (
                    id, timestamp, symbol, action, confidence, entry_zone,
                    entry_price, entry_price_actual, stop_loss, tp1, tp2, tp3,
                    market_phase, setup_type, timeframe, reasoning, status,
                    outcome, pnl_pct, closed_at, candles_held, lesson,
                    trailing_stop_active, trailing_stop_price, peak_price,
                    trail_distance_pct, execution_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                sig.get("id"),
                sig.get("timestamp"),
                sig.get("symbol"),
                sig.get("action"),
                sig.get("confidence"),
                sig.get("entry_zone"),
                sig.get("entry_price"),
                sig.get("entry_price_actual"),
                sig.get("stop_loss"),
                sig.get("tp1"),
                sig.get("tp2"),
                sig.get("tp3"),
                sig.get("market_phase"),
                sig.get("setup_type"),
                sig.get("timeframe"),
                sig.get("reasoning"),
                sig.get("status", "OPEN"),
                sig.get("outcome"),
                sig.get("pnl_pct"),
                sig.get("closed_at"),
                sig.get("candles_held", 0),
                sig.get("lesson"),
                1 if sig.get("trailing_stop_active") else 0,
                sig.get("trailing_stop_price"),
                sig.get("peak_price"),
                sig.get("trail_distance_pct", 1.5),
                sig.get("execution_type", "MARKET")
            ))
            conn.commit()

    def update_signal(self, sig: dict):
        self.insert_signal(sig)

    def get_all_signals(self) -> list:
        with self.get_connection() as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM signals ORDER BY timestamp DESC")
            rows = c.fetchall()
            return [dict(r) for r in rows]

    def get_recent_failures(self, symbol: str, limit: int = 3) -> list:
        with self.get_connection() as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute('''
                SELECT * FROM signals 
                WHERE symbol = ? AND status != 'OPEN' AND pnl_pct < 0 
                ORDER BY timestamp DESC LIMIT ?
            ''', (symbol, limit))
            rows = c.fetchall()
            return [dict(r) for r in rows]

    def get_open_signals(self) -> list:
        with self.get_connection() as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM signals WHERE status = 'OPEN' ORDER BY timestamp DESC")
            rows = c.fetchall()
            return [dict(r) for r in rows]
            
    # -- Decision Logs --
    def insert_log(self, log_entry: dict):
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute('''
                INSERT INTO decision_log (
                    timestamp, symbol, action, confidence, market_phase, reasoning, outcome, pnl_pct, signal_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                log_entry.get("timestamp"),
                log_entry.get("symbol"),
                log_entry.get("action"),
                log_entry.get("confidence"),
                log_entry.get("market_phase"),
                log_entry.get("reasoning"),
                log_entry.get("outcome"),
                log_entry.get("pnl_pct"),
                log_entry.get("signal_id")
            ))
            conn.commit()
            
    def get_recent_logs(self, limit=100) -> list:
        with self.get_connection() as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM decision_log ORDER BY timestamp DESC LIMIT ?", (limit,))
            rows = c.fetchall()
            return [dict(r) for r in rows]
