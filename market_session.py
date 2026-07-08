"""
market_session.py — Tracking Global Market Sessions
Melacak sesi trading aktif (Sydney, Tokyo, London, New York) berdasarkan waktu UTC,
serta mengidentifikasi periode overlap (volatilitas tinggi).
"""
from datetime import datetime, timezone

# Jadwal Sesi Trading Forex/Crypto Global (UTC)
# Format: (Start Hour, End Hour)
SESSIONS_UTC = {
    "SYDNEY":   (22, 7),   # 22:00 - 07:00 UTC
    "TOKYO":    (0,  9),   # 00:00 - 09:00 UTC
    "LONDON":   (8,  17),  # 08:00 - 17:00 UTC
    "NEW_YORK": (13, 22),  # 13:00 - 22:00 UTC
}

SESSION_CHARACTERISTICS = {
    "SYDNEY": "Volatilitas rendah, konsolidasi, awal dari siklus harian.",
    "TOKYO": "Volume sedang, sering membentuk range (Asia Box). Likuiditas di pasangkan dengan Sydney.",
    "LONDON": "Volatilitas tinggi, penentuan arah tren harian, breakout dari range Asia.",
    "NEW_YORK": "Volume paling besar. Sering memutarbalikkan atau memperkuat tren London. Likuiditas maksimal.",
}

class MarketSessionTracker:
    @staticmethod
    def get_active_sessions() -> list[str]:
        now_utc = datetime.now(timezone.utc)
        hour = now_utc.hour
        
        active = []
        for session, (start, end) in SESSIONS_UTC.items():
            if start < end:
                if start <= hour < end:
                    active.append(session)
            else: # Lewat tengah malam (contoh: 22:00 - 07:00)
                if hour >= start or hour < end:
                    active.append(session)
        return active

    @staticmethod
    def get_session_context() -> dict:
        active = MarketSessionTracker.get_active_sessions()
        
        overlap_note = ""
        if "LONDON" in active and "NEW_YORK" in active:
            overlap_note = "OVERLAP LONDON-NEW YORK (Likuiditas & Volatilitas Ekstrem)"
        elif "SYDNEY" in active and "TOKYO" in active:
            overlap_note = "OVERLAP SYDNEY-TOKYO (Sesi Asia, Cenderung Range-bound)"
        elif "TOKYO" in active and "LONDON" in active:
            overlap_note = "TRANSISI ASIA-EROPA (Peluang Breakout Awal)"
            
        characteristics = {sess: SESSION_CHARACTERISTICS[sess] for sess in active}
        
        return {
            "active_sessions": active,
            "overlap_status": overlap_note,
            "characteristics": characteristics,
            "summary": f"{' + '.join(active)} {f'[{overlap_note}]' if overlap_note else ''}"
        }

if __name__ == "__main__":
    ctx = MarketSessionTracker.get_session_context()
    print("Sesi Aktif:", ctx["active_sessions"])
    print("Status:", ctx["overlap_status"])
    print("Summary:", ctx["summary"])
