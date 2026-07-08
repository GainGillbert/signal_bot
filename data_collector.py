"""
data_collector.py — Pengumpul data market dari Binance (OHLCV + Order Flow + Orderbook)
"""
from __future__ import annotations
import json
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from typing import Optional

BINANCE_REST  = "https://api.binance.com"
BINANCE_FAPI  = "https://fapi.binance.com"    # Futures

# Setup Global Session untuk Connection Pooling
_session = requests.Session()
_retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[418, 429, 500, 502, 503, 504])
_adapter = HTTPAdapter(pool_connections=20, pool_maxsize=100, max_retries=_retries)
_session.mount('http://', _adapter)
_session.mount('https://', _adapter)
_session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})

def _get(url: str, timeout: int = 8) -> Optional[dict | list]:
    try:
        response = _session.get(url, timeout=timeout)
        if response.status_code == 400:
            return None
        response.raise_for_status()
        return response.json()
    except Exception as e:
        if "400 Client Error" not in str(e):
            print(f"[DataCollector] Error '{e}' on {url[:60]}")
        return None


# Simbol yang harus difilter dari screener altcoin
_LEVERAGE_PATTERNS = (
    "UP", "DOWN", "BULL", "BEAR",
    "3L", "3S", "2L", "2S", "5L", "5S",
    "10L", "10S",
    # Commodity tokens (emas, perak, dll) — bukan crypto normal
    "XAU", "XAG", "OIL",
    # Simbol saham tokenized yang sering bermasalah
    "SKHYNIX", "TSLA", "AMZN", "NVDA", "AAPL", "GOOGL",
)

def _is_bad_symbol(symbol: str) -> bool:
    """Cek apakah simbol ini leverage token, commodity, atau saham tokenized."""
    base = symbol.replace("USDT", "").replace("BUSD", "")
    for pat in _LEVERAGE_PATTERNS:
        if base.endswith(pat) or base.startswith(pat):
            return True
    return False


class BinanceDataCollector:
    """
    Mengambil semua data market dari Binance (Spot + Futures).
    Tidak membutuhkan API key untuk data publik.
    """

    # ─── OHLCV ────────────────────────────────────────────────────────────
    def get_ohlcv(self, symbol: str, interval: str = "1h", limit: int = 200) -> list:
        """
        Ambil OHLCV dari Binance Spot.
        Format setiap candle: [timestamp_ms, open, high, low, close, volume]
        """
        url = f"{BINANCE_REST}/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
        data = _get(url)
        if not data: return []
        return [[int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])]
                for c in data]

    # ─── Orderbook (Bid/Ask Imbalance) ────────────────────────────────────
    def get_orderbook_imbalance(self, symbol: str, depth: int = 20) -> dict:
        """
        Analisis imbalance antara bid dan ask.
        Ratio > 1.2 = demand (beli) lebih kuat
        Ratio < 0.8 = supply (jual) lebih kuat
        """
        url = f"{BINANCE_REST}/api/v3/depth?symbol={symbol}&limit={depth}"
        data = _get(url)
        if not data: return {"bid_vol": 0, "ask_vol": 0, "ratio": 1.0, "bias": "NEUTRAL"}

        bid_vol = sum(float(b[1]) for b in data.get("bids", []))
        ask_vol = sum(float(a[1]) for a in data.get("asks", []))
        ratio   = round(bid_vol / ask_vol, 3) if ask_vol else 1.0

        return {
            "bid_vol":  round(bid_vol, 2),
            "ask_vol":  round(ask_vol, 2),
            "ratio":    ratio,
            "bias":     "BUYERS_DOMINANT" if ratio > 1.2
                        else "SELLERS_DOMINANT" if ratio < 0.8
                        else "BALANCED"
        }

    # ─── Harga Ticker 24H ─────────────────────────────────────────────────
    def get_ticker_24h(self, symbol: str) -> dict:
        url = f"{BINANCE_REST}/api/v3/ticker/24hr?symbol={symbol}"
        data = _get(url) or {}
        return {
            "price":        float(data.get("lastPrice", 0)),
            "change_pct":   round(float(data.get("priceChangePercent", 0)), 2),
            "volume_usdt":  round(float(data.get("quoteVolume", 0)), 0),
            "high_24h":     float(data.get("highPrice", 0)),
            "low_24h":      float(data.get("lowPrice", 0)),
        }

    # ─── Futures: Funding Rate ─────────────────────────────────────────────
    def get_funding_rate(self, symbol: str = "BTCUSDT") -> dict:
        url = f"{BINANCE_FAPI}/fapi/v1/fundingRate?symbol={symbol}&limit=3"
        data = _get(url) or []
        if not data: return {"current": None, "avg_3": None}
        rates = [float(d.get("fundingRate", 0)) for d in data]
        return {
            "current_pct": round(rates[-1] * 100, 5),
            "avg_3_pct":   round(sum(rates) / len(rates) * 100, 5),
            "note": (
                "CROWDED_LONG (Waspada dump)" if rates[-1] > 0.02
                else "CROWDED_SHORT (Potensi squeeze)" if rates[-1] < -0.005
                else "NEUTRAL"
            )
        }

    # ─── Futures: Long/Short Ratio ─────────────────────────────────────────
    def get_ls_ratio(self, symbol: str = "BTCUSDT") -> dict:
        url = f"{BINANCE_FAPI}/futures/data/globalLongShortAccountRatio?symbol={symbol}&period=1h&limit=4"
        data = _get(url) or []
        if not data: return {"current": None, "4h_ago": None, "trend": "UNKNOWN"}
        ratios = [float(d.get("longShortRatio", 1.0)) for d in data]
        cur, old = ratios[-1], ratios[0]
        trend = "LONGS_INCREASING" if cur > old else "SHORTS_INCREASING"
        note  = (
            "CROWDED_LONG (Rawan long squeeze)" if cur > 1.8
            else "CROWDED_SHORT (Rawan short squeeze)" if cur < 0.7
            else "BALANCED"
        )
        return {
            "current": round(cur, 3),
            "4h_ago":  round(old, 3),
            "trend":   trend,
            "note":    note
        }

    # ─── Futures: Open Interest ───────────────────────────────────────────
    def get_open_interest(self, symbol: str = "BTCUSDT") -> dict:
        url = f"{BINANCE_FAPI}/futures/data/openInterestHist?symbol={symbol}&period=1h&limit=8"
        data = _get(url) or []
        if not data or len(data) < 2: return {"value": None, "change_8h_pct": None}
        vals = [float(d.get("sumOpenInterest", 0)) for d in data]
        ch   = round((vals[-1] - vals[0]) / vals[0] * 100, 3) if vals[0] else 0
        interpretation = (
            "BULLISH_CONFIRMATION" if ch > 2 else
            "BEARISH_CONFIRMATION" if ch < -2 else
            "NEUTRAL"
        )
        return {
            "value_btc":   round(vals[-1], 2),
            "change_8h_pct": ch,
            "interpretation": interpretation
        }

    # ─── Futures: Liquidation Data ────────────────────────────────────────
    def get_liquidations_proxy(self, symbol: str = "BTCUSDT") -> dict:
        """
        Proxy untuk data likuidasi: menggunakan order buku yang sangat dalam
        sebagai indikator tekanan satu arah.
        """
        url = f"{BINANCE_FAPI}/fapi/v1/ticker/24hr?symbol={symbol}"
        data = _get(url) or {}
        return {
            "price":      float(data.get("lastPrice", 0)),
            "change_pct": round(float(data.get("priceChangePercent", 0)), 2),
        }

    # ─── Screener: Top Pairs by Volume ────────────────────────────────────
    def get_top_futures_pairs(self, min_volume_usdt: float = 30_000_000,
                              exclude: set = None, limit: int = 40) -> list[str]:
        """
        Ambil semua USDT futures pair dari Binance, sort by 24h quote volume.
        Kembalikan list simbol teratas (exclude stablecoins dll).
        """
        exclude = exclude or set()
        url = f"{BINANCE_FAPI}/fapi/v1/ticker/24hr"
        data = _get(url) or []

        candidates = []
        for d in data:
            sym = d.get("symbol", "")
            if not sym.endswith("USDT"):          continue
            if sym in exclude:                    continue
            if _is_bad_symbol(sym):               continue  # Filter leverage/commodity tokens
            vol = float(d.get("quoteVolume", 0))
            if vol < min_volume_usdt:             continue
            candidates.append((sym, vol))

        candidates.sort(key=lambda x: x[1], reverse=True)
        return [s for s, _ in candidates[:limit]]

    # ─── Semua Order Flow untuk 1 Symbol ─────────────────────────────────
    def get_orderflow(self, symbol: str) -> dict:
        time.sleep(0.1)  # Anti-rate-limit
        return {
            "funding_rate":     self.get_funding_rate(symbol),
            "ls_ratio":         self.get_ls_ratio(symbol),
            "open_interest":    self.get_open_interest(symbol),
            "orderbook":        self.get_orderbook_imbalance(symbol, 20),
        }
