"""
lesson_engine.py — Sistem pembelajaran AI dari trade masa lalu.
Setara dengan lessons.js di Meridian Meteora.
AI menghasilkan "lessons" dari setiap trade yang gagal atau berhasil luar biasa,
lalu lessons ini disertakan dalam prompt berikutnya agar bot tidak mengulangi kesalahan.
"""
from __future__ import annotations
import json
import os
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ai_analyst import AIAnalyst

LESSONS_FILE = "lessons.json"
MAX_LESSONS  = 50  # Simpan maks 50 lessons terbaru


class LessonEngine:
    """
    Menghasilkan, menyimpan, dan menyajikan "pelajaran" dari trade masa lalu.
    Lessons ini disertakan dalam setiap prompt AI agar bot tidak mengulangi kesalahan.
    """

    def __init__(self, file_path: str = LESSONS_FILE):
        self.path    = file_path
        self.lessons = self._load()

    def _load(self) -> list[dict]:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def _save(self):
        tmp_path = self.path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(self.lessons[-MAX_LESSONS:], f, indent=2, ensure_ascii=False, default=str)
        import os
        os.replace(tmp_path, self.path)

    # ─── Generate lesson dari trade yang closed ───────────────────────────
    def generate_lesson_from_trade(self, trade: dict, ai_analyst) -> str:
        """
        Minta AI untuk menghasilkan satu kalimat lesson dari trade ini.
        Mirip lessons.js di Meteora yang auto-generates insights.
        """
        outcome  = trade.get("outcome", "UNKNOWN")
        symbol   = trade.get("symbol")
        action   = trade.get("action")
        pnl      = trade.get("pnl_pct", 0)
        setup    = trade.get("setup_type", "UNKNOWN")
        phase    = trade.get("market_phase", "UNKNOWN")
        reason   = trade.get("reasoning", "")[:200]
        status   = trade.get("status")

        prompt = f"""
Trade yang baru selesai:
- Symbol: {symbol}
- Action: {action}
- Setup: {setup}
- Market Phase: {phase}
- Outcome: {outcome} ({status})
- P&L: {pnl:+.2f}%
- Reasoning awal: {reason}

Berikan SATU kalimat lesson singkat dalam Bahasa Indonesia (max 30 kata) yang bisa dipelajari dari trade ini.
Format: "LESSON: [kalimat pelajaran]"
Fokus pada: apa yang seharusnya dilakukan atau dihindari berdasarkan konteks yang salah/benar.
"""
        try:
            from openai import OpenAI
            import config
            client = OpenAI(api_key=config.DEEPSEEK_API_KEY, base_url="https://api.deepseek.com")
            resp   = client.chat.completions.create(
                model=config.DEEPSEEK_MODEL,
                messages=[
                    {"role": "system", "content": "Kamu adalah analis yang memberi satu kalimat pelajaran trading singkat."},
                    {"role": "user",   "content": prompt}
                ],
                max_tokens=80,
                temperature=0.3,
            )
            lesson_text = resp.choices[0].message.content.strip()
            return lesson_text.replace("LESSON:", "").strip()
        except Exception as e:
            # Fallback lesson tanpa AI
            if outcome == "LOSS":
                return f"Hindari {setup} di fase {phase} saat P&L = {pnl:.2f}%"
            return f"{setup} di fase {phase} berhasil menghasilkan {pnl:.2f}%"

    def record_lesson(self, trade: dict, lesson_text: str):
        """Simpan lesson ke file."""
        self.lessons.append({
            "id":         f"lesson_{len(self.lessons)+1:04d}",
            "timestamp":  datetime.now(timezone.utc).isoformat(),
            "symbol":     trade.get("symbol"),
            "outcome":    trade.get("outcome"),
            "pnl_pct":    trade.get("pnl_pct"),
            "setup":      trade.get("setup_type"),
            "phase":      trade.get("market_phase"),
            "lesson":     lesson_text,
            "source_trade_id": trade.get("id"),
        })
        self._save()

    # ─── Format lessons untuk prompt AI ──────────────────────────────────
    def get_lessons_for_prompt(self, n: int = 10) -> dict:
        """
        Kembalikan N lessons terbaru dalam format yang bisa dimasukkan ke prompt AI.
        AI akan membaca ini sebelum membuat keputusan.
        """
        recent = self.lessons[-n:]
        if not recent:
            return {
                "count": 0,
                "lessons": [],
                "instruction": "Belum ada lessons terkumpul. Mulai trading untuk belajar."
            }

        # Pisahkan berdasarkan outcome
        loss_lessons = [l["lesson"] for l in recent if l.get("outcome") == "LOSS"][-5:]
        win_lessons  = [l["lesson"] for l in recent if l.get("outcome") == "WIN"][-3:]

        return {
            "count": len(recent),
            "from_losses": loss_lessons,
            "from_wins":   win_lessons,
            "instruction": (
                "WAJIB BACA: Ini adalah pelajaran dari trade nyata bot ini sebelumnya. "
                "Jangan mengulangi kesalahan yang sama. "
                "Perkuat setup yang sudah terbukti menghasilkan profit."
            )
        }

    # ─── Summary untuk laporan ─────────────────────────────────────────────
    def get_summary(self) -> dict:
        total = len(self.lessons)
        from_loss = len([l for l in self.lessons if l.get("outcome") == "LOSS"])
        from_win  = len([l for l in self.lessons if l.get("outcome") == "WIN"])
        return {
            "total_lessons":    total,
            "from_losses":      from_loss,
            "from_wins":        from_win,
            "latest_lesson":    self.lessons[-1]["lesson"] if self.lessons else None,
        }
