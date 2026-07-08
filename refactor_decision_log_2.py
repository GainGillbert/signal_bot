import re

with open("decision_log.py", "r", encoding="utf-8") as f:
    code = f.read()

# Fix update_outcome
new_update_outcome = """
    def update_outcome(self, signal_id: str, outcome: str, pnl: Optional[float] = None) -> bool:
        with self.db.get_connection() as conn:
            c = conn.cursor()
            if pnl is not None:
                c.execute("UPDATE decision_log SET outcome=?, pnl_pct=? WHERE signal_id=?", (outcome.upper(), float(pnl), signal_id))
            else:
                c.execute("UPDATE decision_log SET outcome=? WHERE signal_id=?", (outcome.upper(), signal_id))
            conn.commit()
            return c.rowcount > 0
"""
code = re.sub(r"\s+def update_outcome.*?return True\n", new_update_outcome, code, flags=re.DOTALL)

# Fix get_recent
new_get_recent = """
    def get_recent(self, n: int = 10) -> List[Dict[str, Any]]:
        return self.db.get_recent_logs(n)
"""
code = re.sub(r"\s+def get_recent.*?return list\(self\._entries\[-n:\]\)\n", new_get_recent, code, flags=re.DOTALL)

# Fix format_for_prompt internal accesses
code = code.replace("self._entries", "self.get_recent(50)")

with open("decision_log.py", "w", encoding="utf-8") as f:
    f.write(code)
