"""
macro_collector.py — Data Makroekonomi & Geopolitik
Sumber: Yahoo Finance, CoinGecko, Alternative.me, FRED API
"""
from __future__ import annotations
import json
import urllib.request
from typing import Optional
from datetime import datetime


import time

def _get(url: str, timeout: int = 10, retries: int = 3) -> Optional[dict | list]:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            return None
        except Exception:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
            else:
                return None
    return None


def _yf_quote(ticker: str, period: str = "5d", interval: str = "1h") -> dict:
    """Ambil data terbaru dari Yahoo Finance via yfinance."""
    try:
        import yfinance as yf
        df = yf.download(ticker, period=period, interval=interval,
                         auto_adjust=True, progress=False)
        if df is None or len(df) < 2: return {}
        closes = df["Close"].dropna().values.flatten()
        if len(closes) < 2: return {}
        latest  = float(closes[-1])
        prev24  = float(closes[max(0, len(closes) - 25)])  # ~24h lalu
        prev7d  = float(closes[max(0, len(closes) - 169)])
        return {
            "price":       round(latest, 4),
            "change_24h":  round((latest - prev24) / prev24 * 100, 3) if prev24 else None,
            "change_7d":   round((latest - prev7d) / prev7d * 100, 3) if prev7d else None,
        }
    except Exception:
        return {}


class MacroCollector:
    """Pengumpul data makroekonomi dari berbagai sumber gratis."""

    def __init__(self, fred_api_key: str = ""):
        self.fred_key = fred_api_key

    # ─── DXY (US Dollar Index) ────────────────────────────────────────────
    def get_dxy(self) -> dict:
        data = _yf_quote("DX-Y.NYB", period="5d", interval="1h")
        if not data:
            return {"price": None, "change_24h": None, "trend": "UNKNOWN"}

        price   = data.get("price")
        ch24    = data.get("change_24h", 0)
        trend   = "STRENGTHENING" if ch24 and ch24 > 0.2 else \
                  "WEAKENING"     if ch24 and ch24 < -0.2 else "STABLE"

        interp = (
            "BEARISH_CRYPTO (Dollar menguat → likuiditas ketat)" if trend == "STRENGTHENING"
            else "BULLISH_CRYPTO (Dollar melemah → likuiditas longgar)" if trend == "WEAKENING"
            else "NEUTRAL"
        )
        return {
            "price":         price,
            "change_24h_pct": ch24,
            "trend":         trend,
            "crypto_impact": interp,
        }

    # ─── Gold XAU/USD ─────────────────────────────────────────────────────
    def get_gold(self) -> dict:
        data = _yf_quote("GC=F", period="5d", interval="1h")
        if not data:
            return {"price": None, "change_24h": None}
        return {
            "price":         data.get("price"),
            "change_24h_pct": data.get("change_24h"),
            "change_7d_pct": data.get("change_7d"),
        }

    # ─── S&P 500 ──────────────────────────────────────────────────────────
    def get_sp500(self) -> dict:
        data = _yf_quote("^GSPC", period="5d", interval="1h")
        if not data:
            return {"change_24h": None, "note": "Data tidak tersedia"}
        ch = data.get("change_24h", 0)
        note = (
            "RISK_ON (Saham naik → Risk appetite tinggi)" if ch and ch > 0.5
            else "RISK_OFF (Saham turun → Risk appetite turun)" if ch and ch < -0.5
            else "NEUTRAL"
        )
        return {
            "price":         data.get("price"),
            "change_24h_pct": ch,
            "market_mode":   note,
        }

    # ─── Fear & Greed Index ───────────────────────────────────────────────
    def get_fear_greed(self) -> dict:
        data = _get("https://api.alternative.me/fng/?limit=2")
        if data and data.get("data"):
            entries = data["data"]
            cur = entries[0]
            val = int(cur.get("value", 50))
            label = cur.get("value_classification", "Neutral")
            # Contrarian interpretation
            interp = (
                "EXTREME_FEAR — potensi reversal bullish (contrarian buy zone)"
                if val <= 20 else
                "FEAR — market masih pesimis, hati-hati"
                if val <= 40 else
                "NEUTRAL — tidak ada edge kuat"
                if val <= 60 else
                "GREED — retail mulai euphoria, waspadai koreksi"
                if val <= 80 else
                "EXTREME_GREED — potensi reversal bearish (contrarian sell zone)"
            )
            return {
                "value": val,
                "label": label,
                "interpretation": interp,
            }
        return {"value": 50, "label": "Neutral", "interpretation": "Data tidak tersedia"}

    # ─── BTC Dominance + Global Market Cap ───────────────────────────────
    def get_crypto_global(self) -> dict:
        data = _get("https://api.coingecko.com/api/v3/global")
        if not data: return {}
        d   = data.get("data", {})
        btc_d = round(d.get("market_cap_percentage", {}).get("btc", 0), 2)
        eth_d = round(d.get("market_cap_percentage", {}).get("eth", 0), 2)
        mcap_ch = round(d.get("market_cap_change_percentage_24h_usd", 0), 2)
        return {
            "btc_dominance_pct": btc_d,
            "eth_dominance_pct": eth_d,
            "total_mcap_change_24h_pct": mcap_ch,
            "btc_dom_note": (
                "BTC SEASON — Altcoin relatif melemah" if btc_d > 58
                else "ALT SEASON — Likuiditas mengalir ke altcoin" if btc_d < 48
                else "TRANSITION — BTC dan Alt bergerak bersama (Phase transisi)"
            )
        }

    # ─── CoinGecko Trending ───────────────────────────────────────────────
    def get_trending_coins(self) -> list[str]:
        """Coin yang sedang trending di CoinGecko (social momentum)."""
        data = _get("https://api.coingecko.com/api/v3/search/trending")
        if not data: return []
        coins = data.get("coins", [])
        return [c["item"]["symbol"].upper() for c in coins[:7]]

    # ─── FRED: Data Ekonomi Fed ───────────────────────────────────────────
    def get_fred_data(self) -> dict:
        """
        Ambil data ekonomi kunci dari FRED API.
        Jika tidak ada API key, return hardcoded terbaru (diperbarui manual).
        """
        if not self.fred_key:
            # Fallback: data terakhir yang diketahui (update manual per bulan)
            return {
                "fed_funds_rate": {
                    "current": 4.25,
                    "note": "Fed rate saat ini 4.25% (cut 25bps Dec 2024). Data ini memerlukan FRED_API_KEY untuk realtime.",
                    "crypto_impact": "MODERATELY_BEARISH — Suku bunga masih tinggi, namun tren pemotongan mulai."
                },
                "cpi_yoy": {
                    "current": 2.9,
                    "note": "CPI sekitar 2.9% YoY. Mendekati target 2% Fed.",
                    "crypto_impact": "NEUTRAL — Inflasi mulai terkendali."
                },
                "unemployment": {
                    "current": 4.1,
                    "note": "Unemployment 4.1%. Cukup kuat, Fed tidak terburu-buru memotong.",
                    "crypto_impact": "SLIGHTLY_BEARISH — Tenaga kerja kuat, Fed hawkish."
                },
                "yield_curve_10y2y": {
                    "current": 0.2,
                    "note": "Kurva imbal hasil sedikit positif (un-inverting).",
                    "crypto_impact": "NEUTRAL_TO_BULLISH — Normalisasi kurva yield biasanya precedes rally risk assets."
                },
                "source": "MANUAL_FALLBACK — Daftarkan FRED_API_KEY di env untuk data realtime"
            }

        # Jika ada API key, ambil dari FRED
        results = {}
        series_map = {
            "fed_funds_rate":     "FEDFUNDS",
            "cpi_yoy":            "CPIAUCSL",
            "unemployment":       "UNRATE",
            "yield_10y":          "GS10",
            "yield_2y":           "GS2",
        }
        for label, series_id in series_map.items():
            url = (f"https://api.stlouisfed.org/fred/series/observations"
                   f"?series_id={series_id}&api_key={self.fred_key}"
                   f"&sort_order=desc&limit=2&file_type=json")
            d = _get(url)
            if d and d.get("observations"):
                obs = d["observations"][0]
                results[label] = {
                    "current": float(obs.get("value", 0)),
                    "date":    obs.get("date"),
                }
        return results

    # ─── Upcoming Economic Events ─────────────────────────────────────────
    def get_upcoming_events(self) -> list[str]:
        """
        Daftar event ekonomi yang perlu diperhatikan.
        Di-hardcode berdasarkan kalender umum, karena tidak ada API gratis yang bagus.
        """
        # Dalam implementasi nyata, ini bisa diambil dari forexfactory.com scraper
        # atau investing.com API. Untuk sekarang, AI akan diinformasikan bahwa
        # event ini perlu diperhatikan secara manual.
        return [
            "FOMC Meeting (jadwal: setiap 6 minggu)",
            "US CPI Release (jadwal: pertengahan bulan)",
            "US NFP / Non-Farm Payrolls (jadwal: Jumat pertama tiap bulan)",
            "US GDP Data (jadwal: akhir bulan/kuartal)",
            "Perhatikan: Setiap statement dari Fed Chair (Jerome Powell)"
        ]

    # ─── Semua Makro dalam 1 Panggilan ────────────────────────────────────
    def get_all(self) -> dict:
        result = {}
        try: result["dxy"]    = self.get_dxy()
        except Exception as e: result["dxy"] = {"error": str(e)}

        try: result["gold"]   = self.get_gold()
        except Exception as e: result["gold"] = {"error": str(e)}

        try: result["sp500"]  = self.get_sp500()
        except Exception as e: result["sp500"] = {"error": str(e)}

        try: result["fear_greed"] = self.get_fear_greed()
        except Exception as e: result["fear_greed"] = {"error": str(e)}

        try: result["crypto_global"] = self.get_crypto_global()
        except Exception as e: result["crypto_global"] = {"error": str(e)}

        try: result["fed_data"] = self.get_fred_data()
        except Exception as e: result["fed_data"] = {"error": str(e)}

        try: result["trending_coins"] = self.get_trending_coins()
        except Exception as e: result["trending_coins"] = []

        result["upcoming_events"] = self.get_upcoming_events()
        result["timestamp_utc"]   = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

        return result
