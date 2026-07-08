"""
state_manager.py — Persistensi state bot antar restart.
Setara dengan state.js di Meridian Meteora.
Menyimpan: scan count, last scan time, open signals, last AI market phase, dll.
"""
from __future__ import annotations
import json
from datetime import datetime, timezone
from db_handler import DBHandler

class StateManager:
    """Menyimpan dan memuat state bot agar tidak kehilangan data saat restart."""

    def __init__(self, db: DBHandler = None):
        self.db = db if db else DBHandler()
        self._cache = self._default_state()
        self._load()

    def _load(self):
        # Fetch all from DB and override defaults
        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT key, value FROM bot_state")
            for row in c.fetchall():
                key, val_str = row
                try:
                    self._cache[key] = json.loads(val_str)
                except:
                    self._cache[key] = val_str

    def _default_state(self) -> dict:
        return {
            "scan_count":         0,
            "signal_count":       0,
            "started_at":         datetime.now(timezone.utc).isoformat(),
            "last_scan_at":       None,
            "last_briefing_hour": -1,
            "last_market_phase":  "UNKNOWN",
            "consecutive_holds":  0,
            "last_error":         None,
            "heartbeat_count":    0,
            "trading_style":      "DAY_TRADE",
        }

    def get(self, key: str, default=None):
        return self._cache.get(key, default)

    def set(self, key: str, value):
        self._cache[key] = value
        self.db.set_state(key, value)

    def increment(self, key: str, by: int = 1):
        val = self._cache.get(key, 0) + by
        self.set(key, val)

    def after_scan(self, market_phase: str, signals_sent: int):
        self.increment("scan_count", 1)
        self.increment("signal_count", signals_sent)
        self.set("last_scan_at", datetime.now(timezone.utc).isoformat())
        self.set("last_market_phase", market_phase)
        if signals_sent == 0:
            self.increment("consecutive_holds", 1)
        else:
            self.set("consecutive_holds", 0)

    def after_briefing(self, hour: int):
        self.set("last_briefing_hour", hour)

    def set_error(self, error: str):
        self.set("last_error", {
            "message": str(error)[:500],
            "time":    datetime.now(timezone.utc).isoformat()
        })

    def summary(self) -> str:
        uptime_start = self.get("started_at", "?")
        return (
            f"Bot berjalan sejak: {uptime_start}\n"
            f"Total scan: {self.get('scan_count', 0)}\n"
            f"Total sinyal: {self.get('signal_count', 0)}\n"
            f"Fase pasar terakhir: {self.get('last_market_phase', '?')}\n"
            f"HOLD berturut-turut: {self.get('consecutive_holds', 0)}x"
        )
