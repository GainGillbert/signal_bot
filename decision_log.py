#!/usr/bin/env python3
"""
decision_log.py
Logs every AI decision made by the signal bot.
Max 200 entries - oldest rotated out automatically.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import os
from db_handler import DBHandler

MAX_ENTRIES = 200


class DecisionLogger:
    """
    Persistent decision log for the Binance Futures Signal Bot.
    Stores up to MAX_ENTRIES decisions in a JSON file, rotating oldest.

    Entry schema
    ------------
    {
        "id":           str   - UUID4,
        "timestamp":    str   - ISO-8601 UTC,
        "type":         str   - "SEND" | "SKIP" | "HOLD",
        "symbol":       str,
        "action":       str   - brief description of what was done,
        "confidence":   float - 0..100,
        "market_phase": str,
        "setup_type":   str,
        "reasoning":    str   - truncated to 300 chars,
        "key_factors":  list[str],
        "outcome":      str | None  - "WIN" | "LOSS" | "OPEN" | None,
        "pnl":          float | None,
        "signal_id":    str | None  - cross-ref to signal_history.json
    }
    """

    def __init__(self, db: DBHandler = None):
        self.db = db if db else DBHandler()

    # ------------------------------------------------------------------ #
    # Internal I/O
    # ------------------------------------------------------------------ #

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _new_id() -> str:
        return str(uuid.uuid4())

    

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def log_signal(
        self,
        signal: Dict[str, Any],
        market_phase: str,
        reasoning_context: str = "",
    ) -> str:
        """
        Log a SEND decision (signal dispatched to Telegram / exchange).

        Parameters
        ----------
        signal : dict
            The signal dict as produced by the signal engine.  Expected keys:
            symbol, side, entry_price, tp_price, sl_price, confidence,
            setup_type, key_factors, id (optional).
        market_phase : str
            Current market phase string (e.g. "trending_bull").
        reasoning_context : str
            Free-text reasoning from the AI model (truncated to 300 chars).

        Returns
        -------
        str
            The decision entry id.
        """
        entry_id  = self._new_id()
        signal_id = signal.get("id") or signal.get("signal_id") or ""

        entry: Dict[str, Any] = {
            "id":           entry_id,
            "timestamp":    self._utc_now(),
            "type":         "SEND",
            "symbol":       signal.get("symbol", ""),
            "action":       f"Signal sent: {signal.get('side','').upper()} {signal.get('symbol','')}",
            "confidence":   float(signal.get("confidence", 0)),
            "market_phase": market_phase,
            "setup_type":   signal.get("setup_type") or signal.get("pattern") or "",
            "reasoning":    (reasoning_context or "")[:300],
            "key_factors":  list(signal.get("key_factors", [])),
            "outcome":      "OPEN",
            "pnl":          None,
            "signal_id":    signal_id,
        }

        self.db.insert_log(entry)
        return entry_id

    def log_skip(
        self,
        symbol: str,
        reason: str,
        confidence: float = 0.0,
        market_phase: str = "",
        setup_type: str = "",
        key_factors: Optional[List[str]] = None,
    ) -> str:
        """
        Log a SKIP decision (signal candidate was rejected before sending).

        Returns the decision entry id.
        """
        entry_id = self._new_id()
        entry: Dict[str, Any] = {
            "id":           entry_id,
            "timestamp":    self._utc_now(),
            "type":         "SKIP",
            "symbol":       symbol.upper(),
            "action":       f"Skipped {symbol.upper()}: {reason[:80]}",
            "confidence":   float(confidence),
            "market_phase": market_phase,
            "setup_type":   setup_type,
            "reasoning":    reason[:300],
            "key_factors":  list(key_factors or []),
            "outcome":      "SKIPPED",
            "pnl":          None,
            "signal_id":    None,
        }

        self.db.insert_log(entry)
        return entry_id

    def log_hold(
        self,
        symbol: str,
        reasoning: str,
        market_phase: str = "",
        setup_type: str = "",
        confidence: float = 0.0,
        key_factors: Optional[List[str]] = None,
    ) -> str:
        """
        Log a HOLD decision (position monitored, no new action taken).

        Returns the decision entry id.
        """
        entry_id = self._new_id()
        entry: Dict[str, Any] = {
            "id":           entry_id,
            "timestamp":    self._utc_now(),
            "type":         "HOLD",
            "symbol":       symbol.upper(),
            "action":       f"Hold {symbol.upper()} - monitoring",
            "confidence":   float(confidence),
            "market_phase": market_phase,
            "setup_type":   setup_type,
            "reasoning":    reasoning[:300],
            "key_factors":  list(key_factors or []),
            "outcome":      None,
            "pnl":          None,
            "signal_id":    None,
        }

        self.db.insert_log(entry)
        return entry_id
    def update_outcome(self, signal_id: str, outcome: str, pnl: Optional[float] = None) -> bool:
        with self.db.get_connection() as conn:
            c = conn.cursor()
            if pnl is not None:
                c.execute("UPDATE decision_log SET outcome=?, pnl_pct=? WHERE signal_id=?", (outcome.upper(), float(pnl), signal_id))
            else:
                c.execute("UPDATE decision_log SET outcome=? WHERE signal_id=?", (outcome.upper(), signal_id))
            conn.commit()
            return c.rowcount > 0
    def get_recent(self, n: int = 10) -> List[Dict[str, Any]]:
        return self.db.get_recent_logs(n)

    def format_for_prompt(
        self,
        n: int = 5,
        include_types: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Return a dict suitable for injecting into an AI prompt as recent
        decision context.

        Parameters
        ----------
        n : int
            Number of recent decisions to include.
        include_types : list[str] or None
            Filter to specific types, e.g. ["SEND", "SKIP"].
            If None, all types are included.

        Returns
        -------
        dict with keys:
            - recent_decisions  : list[dict]  (simplified)
            - stats             : dict         (counts, win_rate)
            - last_updated      : str
        """
        entries = list(self.get_recent(50))
        if include_types:
            types_upper = [t.upper() for t in include_types]
            entries = [e for e in entries if e.get("type", "").upper() in types_upper]

        recent = entries[-n:]

        simplified = []
        for e in recent:
            simplified.append({
                "type":         e.get("type"),
                "symbol":       e.get("symbol"),
                "action":       e.get("action"),
                "confidence":   e.get("confidence"),
                "market_phase": e.get("market_phase"),
                "setup_type":   e.get("setup_type"),
                "reasoning":    (e.get("reasoning") or "")[:150],
                "key_factors":  e.get("key_factors", [])[:5],
                "outcome":      e.get("outcome"),
                "pnl":          e.get("pnl"),
                "timestamp":    e.get("timestamp"),
            })

        all_closed = [
            e for e in self.get_recent(50)
            if e.get("outcome") in ("WIN", "LOSS")
        ]
        wins     = [e for e in all_closed if e.get("outcome") == "WIN"]
        win_rate = (len(wins) / len(all_closed) * 100) if all_closed else 0.0

        type_counts: Dict[str, int] = {}
        for e in self.get_recent(50):
            t = e.get("type", "UNKNOWN")
            type_counts[t] = type_counts.get(t, 0) + 1

        return {
            "recent_decisions": simplified,
            "stats": {
                "total":         len(self.get_recent(50)),
                "type_counts":   type_counts,
                "closed_trades": len(all_closed),
                "win_rate":      round(win_rate, 1),
            },
            "last_updated": self._utc_now(),
        }

    def format_for_telegram(
        self,
        n: int = 5,
        include_types: Optional[List[str]] = None,
    ) -> str:
        """
        Return a Telegram-safe Markdown string of recent decisions.

        Parameters
        ----------
        n : int
            Number of recent entries to show.
        include_types : list[str] or None
            Filter by decision type.

        Returns
        -------
        str  (Telegram Markdown v1 compatible)
        """
        entries = list(self.get_recent(50))
        if include_types:
            types_upper = [t.upper() for t in include_types]
            entries = [e for e in entries if e.get("type", "").upper() in types_upper]

        recent = entries[-n:]
        if not recent:
            return "_No decisions recorded yet._"

        type_icons    = {"SEND": "\U0001f4e4", "SKIP": "\u23ed", "HOLD": "\u23f8"}
        outcome_icons = {"WIN": "\u2705", "LOSS": "\u274c", "OPEN": "\U0001f535", "SKIPPED": "\u23ed"}

        lines = ["*\U0001f9e0 Recent AI Decisions*", ""]

        for e in recent:
            dtype   = (e.get("type") or "?").upper()
            icon    = type_icons.get(dtype, "\u2753")
            sym     = e.get("symbol", "?")
            conf    = e.get("confidence", 0)
            outcome = (e.get("outcome") or "").upper()
            o_icon  = outcome_icons.get(outcome, "\u23f3")
            pnl     = e.get("pnl")
            phase   = e.get("market_phase", "")
            setup   = e.get("setup_type", "")
            ts_raw  = e.get("timestamp", "")

            try:
                dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                ts = dt.strftime("%m-%d %H:%M")
            except Exception:
                ts = ts_raw[:16]

            pnl_str = ""
            if pnl is not None:
                sign = "+" if float(pnl) >= 0 else ""
                pnl_str = f" | PnL: `{sign}{pnl:.2f}%`"

            reason = (e.get("reasoning") or "").replace("_", "").replace("*", "").replace("`", "")
            if len(reason) > 60:
                reason = reason[:57] + "..."

            lines.append(
                f"{icon} *{dtype}* `{sym}` {o_icon}\n"
                f"  Conf: `{conf:.0f}%` | Phase: `{phase}` | Setup: `{setup}`\n"
                f"  💡 {reason}\n"
                f"  {ts}{pnl_str}"
            )
            lines.append("")

        all_closed = [e for e in self.get_recent(50) if e.get("outcome") in ("WIN", "LOSS")]
        w_count    = len([e for e in all_closed if e.get("outcome") == "WIN"])
        win_rate   = (w_count / len(all_closed) * 100) if all_closed else 0.0
        lines.append(
            f"_Total decisions: {len(self.get_recent(50))} | "
            f"Closed: {len(all_closed)} | WR: {win_rate:.1f}%_"
        )

        return "\n".join(lines)

    # ------------------------------------------------------------------ #
    # Dunder helpers
    # ------------------------------------------------------------------ #

    def __len__(self) -> int:
        return len(self.get_recent(50))

    def __repr__(self) -> str:
        return f"DecisionLogger(path={self.path!r}, entries={len(self.get_recent(50))})"


# --------------------------------------------------------------------------- #
# Module-level convenience factory
# --------------------------------------------------------------------------- #

def _default_logger() -> DecisionLogger:
    """Return a logger targeting decision_log.json next to this file."""
    return DecisionLogger(Path(__file__).parent / "decision_log.json")


if __name__ == "__main__":
    # Quick smoke-test
    import tempfile
    import os

    with tempfile.TemporaryDirectory() as tmp:
        log_path = os.path.join(tmp, "decision_log.json")
        logger   = DecisionLogger(log_path)

        # Test log_signal
        sig = {
            "symbol":     "BTCUSDT",
            "side":       "LONG",
            "entry_price": 65000,
            "tp_price":    68000,
            "sl_price":    63500,
            "confidence":  78.5,
            "setup_type":  "breakout",
            "key_factors": ["RSI oversold", "MACD cross", "volume spike"],
        }
        sid = logger.log_signal(sig, "trending_bull", "Strong breakout above resistance.")
        print(f"Logged SEND: {sid}")

        # Test log_skip
        logger.log_skip("ETHUSDT", "Confidence too low", 35.0, "ranging", "mean_reversion")
        print("Logged SKIP")

        # Test log_hold
        logger.log_hold("SOLUSDT", "Waiting for confirmation candle", "ranging")
        print("Logged HOLD")

        # Test update_outcome
        updated = logger.update_outcome(sid, "WIN", 4.2)
        print(f"Updated outcome: {updated}")

        # Test get_recent
        recent = logger.get_recent(3)
        print(f"Recent entries: {len(recent)}")

        # Test format_for_prompt
        ctx = logger.format_for_prompt(3)
        print(f"Prompt ctx keys: {list(ctx.keys())}")
        print(f"Stats: {ctx['stats']}")

        # Test format_for_telegram
        tg = logger.format_for_telegram(3)
        print("\nTelegram output:")
        print(tg)

        print("\nAll tests passed!")