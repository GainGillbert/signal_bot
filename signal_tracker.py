"""
signal_tracker.py — Melacak setiap sinyal yang dikirim, memantau hasilnya,
dan mencatat P&L aktual untuk keperluan evaluasi dan pembelajaran AI.
Mirip dengan signal-tracker.js + decision-log.js di Meridian Meteora.

Update: Trailing stop support ditambahkan.
  - trailing_stop_active  : bool   — aktif setelah TP1 tercapai
  - trailing_stop_price   : float  — harga stop saat ini (diperbarui setiap scan)
  - peak_price            : float  — harga terbaik yang pernah dicapai sejak trailing aktif
  - trail_distance_pct    : float  — jarak trailing dari peak (default 1.5 %)
"""
from __future__ import annotations
import time
import logging
from datetime import datetime, timezone
from typing import Optional

from db_handler import DBHandler

logger = logging.getLogger(__name__)

class SignalTracker:
    """
    Menyimpan semua sinyal yang pernah dikirim, memantau status (OPEN/CLOSED),
    dan menghitung P&L aktual saat TP/SL/TrailingStop tercapai.
    Menggunakan SQLite (DBHandler) untuk operasi data.
    """

    def __init__(self, db: DBHandler = None):
        self.db = db if db else DBHandler()

    @property
    def signals(self):
        """Menjaga kompatibilitas dengan kode lama yang mengakses .signals secara langsung."""
        return self.db.get_all_signals()

    def _save(self):
        # Compatibility dummy, writes happen immediately in DB
        pass


    # ─── Tambah sinyal baru ───────────────────────────────────────────────
    def record_signal(self, signal: dict, market_phase: str) -> str:
        """Catat sinyal baru yang baru saja dikirim ke Telegram."""
        signal_id = f"{signal['symbol']}_{int(time.time())}"
        entry = {
            "id":           signal_id,
            "timestamp":    datetime.now(timezone.utc).isoformat(),
            "symbol":       signal.get("symbol"),
            "action":       signal.get("action"),
            "confidence":   signal.get("confidence"),
            "entry_zone":   signal.get("entry_zone"),
            "entry_price":  signal.get("entry_price_actual"),  # diisi saat dikonfirmasi
            "stop_loss":    signal.get("stop_loss"),
            "tp1":          signal.get("tp1"),
            "tp2":          signal.get("tp2"),
            "market_phase": market_phase,
            "setup_type":   signal.get("setup_type"),
            "timeframe":    signal.get("timeframe"),
            "reasoning":    signal.get("reasoning", "")[:300],
            "status":       "OPEN",  # OPEN | TP1_HIT | TP2_HIT | SL_HIT | EXPIRED | MANUALLY_CLOSED | TRAILING_STOP_HIT
            "outcome":      None,    # WIN | LOSS | BREAKEVEN | PENDING
            "pnl_pct":      None,
            "closed_at":    None,
            "candles_held": 0,
            "lesson":       None,    # AI-generated lesson from this trade
            # ── Trailing stop fields ──────────────────────────────────────
            "trailing_stop_active": False,   # Aktif saat TP1 tercapai
            "trailing_stop_price":  None,    # Harga trailing stop saat ini
            "peak_price":           None,    # High terbaik (LONG) / Low terbaik (SHORT)
            "trail_distance_pct":   1.5,     # Default 1.5 % dari peak
        }
        self.db.insert_signal(entry)
        return signal_id

    # ─── Update status sinyal (cek TP/SL) ────────────────────────────────
    def update_open_signals(self, current_prices: dict) -> dict:
        """
        Cek semua sinyal OPEN terhadap harga saat ini.
        Kembalikan dict {"closed": [...], "alerts": [...]}.
        """
        results = {"closed": [], "alerts": []}

        for sig in self.db.get_open_signals():
            if sig["status"] != "OPEN":
                continue

            sym   = sig["symbol"]
            price = current_prices.get(sym)
            if not price:
                continue

            action = sig["action"]
            sl     = sig.get("stop_loss")
            tp1    = sig.get("tp1")
            tp2    = sig.get("tp2")
            entry  = sig.get("entry_price")

            if not entry or not sl or not tp1:
                continue

            entry_actual = sig.get("entry_price_actual")
            # --- PENANGANAN LIMIT ORDER YANG BELUM TERISI ---
            if entry_actual is None and sig.get("execution_type", "").upper() == "LIMIT":
                # Jika harga belum fill, tapi malah lari ke TP duluan (Missed Entry)
                if action == "LONG" and price >= tp1:
                    self._close_signal(sig, "CANCELED", "MISSED", 0.0)
                    results["closed"].append(sig)
                    continue
                elif action == "SHORT" and price <= tp1:
                    self._close_signal(sig, "CANCELED", "MISSED", 0.0)
                    results["closed"].append(sig)
                    continue
                
                # Jika harga menyentuh entry, order FILLED
                if (action == "LONG" and price <= entry) or (action == "SHORT" and price >= entry):
                    sig["entry_price_actual"] = entry
                    results["alerts"].append({"type": "LIMIT_HIT", "signal": sig, "price": entry})
                    self.db.update_signal(sig)
                continue
            
            # Jika signal adalah MARKET atau LIMIT yang SUDAH FILLED:
            # Gunakan entry_actual sebagai basis PNL
            if entry_actual:
                entry = entry_actual

            sig["candles_held"] = sig.get("candles_held", 0) + 1
            self.db.update_signal(sig)

            if action == "LONG":
                # 1. Hard stop loss
                if price <= sl:
                    pnl = round((sl - entry) / entry * 100, 3)
                    self._close_signal(sig, "SL_HIT", "LOSS", pnl)
                    results["closed"].append(sig)
                    continue

                # 2. Trailing stop (prioritas sebelum TP agar tidak skip)
                if sig.get("trailing_stop_active") and sig.get("trailing_stop_price"):
                    if price <= sig["trailing_stop_price"]:
                        pnl = round((price - entry) / entry * 100, 3)
                        self._close_signal(sig, "TRAILING_STOP_HIT",
                                           "WIN" if pnl > 0 else "LOSS", pnl)
                        results["closed"].append(sig)
                        continue
                    # Perbarui peak & trailing stop
                    self._update_peak_long(sig, price)

                # 3. TP2
                elif tp2 and price >= tp2:
                    if not sig.get("tp2_hit"):
                        sig["tp2_hit"] = True
                        results["alerts"].append({"type": "TP2_HIT", "signal": sig, "price": price})
                        # Asumsi TP2 menutup penuh posisi (jika tidak ada TP3)
                        pnl = round((tp2 - entry) / entry * 100, 3)
                        self._close_signal(sig, "TP2_HIT", "WIN", pnl)
                        results["closed"].append(sig)
                    continue

                # 4. TP1 — activate trailing stop
                elif price >= tp1 and not sig.get("trailing_stop_active"):
                    self.activate_trailing_stop(sig["id"], price)
                    results["alerts"].append({"type": "TP1_HIT", "signal": sig, "price": price})
                    continue

                # 5. Expired
                elif sig["candles_held"] > 96:
                    pnl = round((price - entry) / entry * 100, 3)
                    self._close_signal(sig, "EXPIRED", "WIN" if pnl > 0 else "LOSS", pnl)
                    results["closed"].append(sig)
                    continue

            elif action == "SHORT":
                # 1. Hard stop loss
                if price >= sl:
                    pnl = round((entry - sl) / entry * 100, 3)
                    self._close_signal(sig, "SL_HIT", "LOSS", -abs(pnl))
                    results["closed"].append(sig)
                    continue

                # 2. Trailing stop
                if sig.get("trailing_stop_active") and sig.get("trailing_stop_price"):
                    if price >= sig["trailing_stop_price"]:
                        pnl = round((entry - price) / entry * 100, 3)
                        self._close_signal(sig, "TRAILING_STOP_HIT",
                                           "WIN" if pnl > 0 else "LOSS", pnl)
                        results["closed"].append(sig)
                        continue
                    # Perbarui peak & trailing stop
                    self._update_peak_short(sig, price)

                # 3. TP2
                elif tp2 and price <= tp2:
                    if not sig.get("tp2_hit"):
                        sig["tp2_hit"] = True
                        results["alerts"].append({"type": "TP2_HIT", "signal": sig, "price": price})
                        pnl = round((entry - tp2) / entry * 100, 3)
                        self._close_signal(sig, "TP2_HIT", "WIN", pnl)
                        results["closed"].append(sig)
                    continue

                # 4. TP1 — activate trailing stop
                elif price <= tp1 and not sig.get("trailing_stop_active"):
                    self.activate_trailing_stop(sig["id"], price)
                    results["alerts"].append({"type": "TP1_HIT", "signal": sig, "price": price})
                    continue

                # 5. Expired
                elif sig["candles_held"] > 96:
                    pnl = round((entry - price) / entry * 100, 3)
                    self._close_signal(sig, "EXPIRED", "WIN" if pnl > 0 else "LOSS", pnl)
                    results["closed"].append(sig)
                    continue

        if results["closed"] or results["alerts"]:
            self._save()
        return results

    def _close_signal(self, sig: dict, status: str, outcome: str, pnl: float):
        sig["status"]    = status
        sig["outcome"]   = outcome
        sig["pnl_pct"]   = pnl
        sig["closed_at"] = datetime.now(timezone.utc).isoformat()
        self.db.update_signal(sig)

    # ─── Trailing Stop — Internal Helpers ────────────────────────────────

    def _update_peak_long(self, sig: dict, current_price: float):
        """Perbarui peak_price dan trailing_stop_price untuk posisi LONG."""
        peak = sig.get("peak_price") or current_price
        if current_price > peak:
            sig["peak_price"] = current_price
            trail_pct = sig.get("trail_distance_pct", 1.5)
            sig["trailing_stop_price"] = round(
                current_price * (1 - trail_pct / 100), 8
            )
            self.db.update_signal(sig)

    def _update_peak_short(self, sig: dict, current_price: float):
        """Perbarui peak_price dan trailing_stop_price untuk posisi SHORT."""
        peak = sig.get("peak_price") or current_price
        if current_price < peak:
            sig["peak_price"] = current_price
            trail_pct = sig.get("trail_distance_pct", 1.5)
            sig["trailing_stop_price"] = round(
                current_price * (1 + trail_pct / 100), 8
            )
            self.db.update_signal(sig)

    # ─── Trailing Stop — Public API ───────────────────────────────────────

    def update_trailing_stops(self, current_prices: dict) -> list[dict]:
        """
        Dipanggil setiap scan. Untuk semua sinyal OPEN dengan
        trailing_stop_active=True, perbarui peak_price dan trailing_stop_price.
        Jika harga melewati trailing stop → tutup sinyal.

        Returns: list sinyal yang baru ditutup oleh trailing stop.
        """
        just_closed = []

        for sig in self.db.get_open_signals():
            if sig["status"] != "OPEN":
                continue
            if not sig.get("trailing_stop_active"):
                continue

            sym   = sig["symbol"]
            price = current_prices.get(sym)
            if not price:
                continue

            action        = sig["action"]
            entry         = sig.get("entry_price")
            trail_price   = sig.get("trailing_stop_price")

            if not entry or not trail_price:
                continue

            if action == "LONG":
                if price <= trail_price:
                    pnl = round((price - entry) / entry * 100, 3)
                    self._close_signal(sig, "TRAILING_STOP_HIT",
                                       "WIN" if pnl > 0 else "LOSS", pnl)
                    just_closed.append(sig)
                else:
                    self._update_peak_long(sig, price)

            elif action == "SHORT":
                if price >= trail_price:
                    pnl = round((entry - price) / entry * 100, 3)
                    self._close_signal(sig, "TRAILING_STOP_HIT",
                                       "WIN" if pnl > 0 else "LOSS", pnl)
                    just_closed.append(sig)
                else:
                    self._update_peak_short(sig, price)

        if just_closed:
            self._save()
        return just_closed

    def activate_trailing_stop(
        self,
        signal_id: str,
        trigger_price: float,
        trail_distance_pct: float = 1.5,
    ) -> Optional[dict]:
        """
        Aktifkan trailing stop untuk sinyal tertentu — biasanya dipanggil
        saat TP1 tercapai agar sisa posisi dilindungi dengan trailing.

        Args:
            signal_id         : ID sinyal dari record_signal()
            trigger_price     : Harga saat trailing diaktifkan (biasanya TP1)
            trail_distance_pct: Jarak trailing dari peak dalam persen (default 1.5 %)

        Returns:
            Dict sinyal yang diperbarui, atau None jika tidak ditemukan.
        """
        for sig in self.db.get_open_signals():
            if sig["id"] != signal_id:
                continue
            if sig["status"] != "OPEN":
                logger.warning(
                    "activate_trailing_stop: sinyal %s sudah closed (%s)",
                    signal_id, sig["status"],
                )
                return None

            action = sig["action"]
            sig["trailing_stop_active"] = True
            sig["trail_distance_pct"]   = trail_distance_pct
            sig["peak_price"]           = trigger_price

            # Hitung trailing stop awal dari trigger price
            if action == "LONG":
                sig["trailing_stop_price"] = round(
                    trigger_price * (1 - trail_distance_pct / 100), 8
                )
            elif action == "SHORT":
                sig["trailing_stop_price"] = round(
                    trigger_price * (1 + trail_distance_pct / 100), 8
                )
            else:
                logger.warning(
                    "activate_trailing_stop: action tidak dikenal '%s' untuk %s",
                    action, signal_id,
                )

            logger.info(
                "✅ Trailing stop aktif untuk %s (%s) | peak=%.4f | stop=%.4f | dist=%.1f%%",
                signal_id, action, trigger_price,
                sig["trailing_stop_price"] or 0, trail_distance_pct,
            )
            self.db.update_signal(sig)
            return sig

        logger.warning("activate_trailing_stop: sinyal %s tidak ditemukan.", signal_id)
        return None

    # ─── Statistik Performa ───────────────────────────────────────────────
    def get_performance_stats(self, last_n: int = 50) -> dict:
        """Hitung statistik performa dari N sinyal terakhir yang sudah closed."""
        closed = [s for s in self.signals if s["status"] != "OPEN"][-last_n:]
        if not closed:
            return {"total": 0, "win_rate": 0, "avg_pnl": 0, "avg_win": 0, "avg_loss": 0}

        wins   = [s for s in closed if s["outcome"] == "WIN"]
        losses = [s for s in closed if s["outcome"] == "LOSS"]
        total  = len(closed)

        avg_win  = round(sum(s["pnl_pct"] for s in wins) / len(wins), 3)   if wins   else 0
        avg_loss = round(sum(s["pnl_pct"] for s in losses) / len(losses), 3) if losses else 0
        avg_pnl  = round(sum(s.get("pnl_pct", 0) for s in closed) / total, 3)

        # Per-setup performa
        by_setup = {}
        for s in closed:
            setup = s.get("setup_type", "UNKNOWN")
            if setup not in by_setup: by_setup[setup] = {"wins": 0, "total": 0}
            by_setup[setup]["total"] += 1
            if s["outcome"] == "WIN": by_setup[setup]["wins"] += 1

        # Per-phase performa
        by_phase = {}
        for s in closed:
            phase = s.get("market_phase", "UNKNOWN")
            if phase not in by_phase: by_phase[phase] = {"wins": 0, "total": 0}
            by_phase[phase]["total"] += 1
            if s["outcome"] == "WIN": by_phase[phase]["wins"] += 1

        # Trailing stop stats
        trailing_hits = [s for s in closed if s["status"] == "TRAILING_STOP_HIT"]

        return {
            "total":     total,
            "wins":      len(wins),
            "losses":    len(losses),
            "win_rate":  round(len(wins) / total * 100, 1),
            "avg_pnl":   avg_pnl,
            "avg_win":   avg_win,
            "avg_loss":  avg_loss,
            "profit_factor": round(abs(avg_win / avg_loss), 2) if avg_loss else float("inf"),
            "by_setup":  {k: {"wr": round(v["wins"]/v["total"]*100,1), "n": v["total"]} for k, v in by_setup.items()},
            "by_phase":  {k: {"wr": round(v["wins"]/v["total"]*100,1), "n": v["total"]} for k, v in by_phase.items()},
            "open_count":         len([s for s in self.signals if s["status"] == "OPEN"]),
            "trailing_stop_hits": len(trailing_hits),
        }

    # ─── Get open signals ─────────────────────────────────────────────────
    def get_open_signals(self) -> list[dict]:
        return [s for s in self.signals if s["status"] == "OPEN"]

    # ─── Get recent losses for lessons ───────────────────────────────────
    def get_recent_failures(self, n: int = 5) -> list[dict]:
        """Ambil N trade terakhir yang LOSS, untuk dikirim ke AI sebagai bahan pelajaran."""
        losses = [s for s in self.signals if s["outcome"] == "LOSS"]
        return losses[-n:]

    def get_recent_wins(self, n: int = 5) -> list[dict]:
        """Ambil N trade terakhir yang WIN, untuk reinforcement AI."""
        wins = [s for s in self.signals if s["outcome"] == "WIN"]
        return wins[-n:]
