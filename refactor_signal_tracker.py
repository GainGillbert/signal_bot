import re

with open("signal_tracker.py", "r", encoding="utf-8") as f:
    code = f.read()

# Fix record_signal
code = re.sub(
    r"self\.signals\.append\(entry\)\s+self\._save\(\)",
    "self.db.insert_signal(entry)",
    code
)

# Fix update_open_signals loop
code = code.replace("for sig in self.signals:", "for sig in self.db.get_open_signals():")

# Fix update limit price
code = re.sub(
    r"(sig\[\"entry_price_actual\"\] = limit_price\n\s+results\[\"alerts\"\].append\(\{.*?\}\))",
    r"\1\n                            self.db.update_signal(sig)",
    code
)

# Fix candles_held
code = re.sub(
    r"(sig\[\"candles_held\"\] = sig\.get\(\"candles_held\", 0\) \+ 1)",
    r"\1\n            self.db.update_signal(sig)",
    code
)

# Fix _close_signal
code = re.sub(
    r"(sig\[\"closed_at\"\] = datetime\.now\(timezone\.utc\)\.isoformat\(\))",
    r"\1\n        self.db.update_signal(sig)",
    code
)

# Fix _update_peak_long
code = re.sub(
    r"(sig\[\"trailing_stop_price\"\] = round\(\n\s+current_price \* \(1 - trail_pct / 100\), 8\n\s+\))",
    r"\1\n            self.db.update_signal(sig)",
    code
)

# Fix _update_peak_short
code = re.sub(
    r"(sig\[\"trailing_stop_price\"\] = round\(\n\s+current_price \* \(1 \+ trail_pct / 100\), 8\n\s+\))",
    r"\1\n            self.db.update_signal(sig)",
    code
)

# Fix activate_trailing_stop
code = code.replace(
    "self._save()\n            return sig",
    "self.db.update_signal(sig)\n            return sig"
)

with open("signal_tracker.py", "w", encoding="utf-8") as f:
    f.write(code)
