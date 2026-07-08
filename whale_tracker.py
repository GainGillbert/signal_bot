"""
whale_tracker.py — Melacak pergerakan uang besar (whale movements) untuk
konteks sinyal trading Binance Futures.

Sumber data (semua gratis / public API):
  1. Binance aggTrades  — filter trade besar by qty
  2. blockchain.info   — BTC exchange netflow proxy
  3. Alternative.me    — fear/greed + fallback large-tx feed
  4. Binance Futures   — taker long/short ratio
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import requests

logger = logging.getLogger(__name__)

# ─── Konstanta ────────────────────────────────────────────────────────────────
BINANCE_REST      = "https://api.binance.com"
BINANCE_FUTURES   = "https://fapi.binance.com"
BLOCKCHAIN_INFO   = "https://blockchain.info"
ALT_ME            = "https://api.alternative.me"

DEFAULT_TIMEOUT   = 8   # detik
DEFAULT_TRAIL_PCT = 1.5


# ─── Helper ───────────────────────────────────────────────────────────────────

def _get(url: str, params: Optional[dict] = None, timeout: int = DEFAULT_TIMEOUT) -> Optional[dict | list]:
    """HTTP GET dengan error handling sederhana. Return None jika gagal."""
    try:
        resp = requests.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        logger.warning("HTTP GET gagal [%s]: %s", url, exc)
        return None


# ─── WhaleTracker ─────────────────────────────────────────────────────────────

class WhaleTracker:
    """
    Mengumpulkan sinyal pergerakan whale dari berbagai sumber publik dan
    merangkumnya menjadi satu dict yang siap dikirim ke AI analyst.

    Penggunaan:
        tracker = WhaleTracker()
        summary = tracker.get_summary('BTCUSDT')
    """

    # ── Exchange Netflow ────────────────────────────────────────────────────

    def get_exchange_flow(self, symbol: str = "BTC") -> dict:
        """
        Perkiraan netflow exchange untuk BTC menggunakan blockchain.info.

        Pendekatan:
          - Ambil total output address bursa besar (proxy via stats endpoint)
          - Jika volume transaksi tinggi & mempool fee melonjak → sign inflow
          - Ini bukan on-chain netflow sesungguhnya, tapi proxy gratis terbaik.

        Returns:
            {
                'direction': 'INFLOW' | 'OUTFLOW' | 'NEUTRAL' | 'UNKNOWN',
                'raw_mempool_size': int,
                'note': str
            }
        """
        fallback = {
            "direction": "UNKNOWN",
            "raw_mempool_size": None,
            "note": "Data not available — API fallback",
        }

        if symbol.upper() not in ("BTC", "BTCUSDT"):
            # blockchain.info hanya untuk BTC
            fallback["note"] = f"Exchange flow hanya tersedia untuk BTC (bukan {symbol})"
            return fallback

        # 1. Stats endpoint
        stats = _get(f"{BLOCKCHAIN_INFO}/stats?format=json")
        if not stats:
            return fallback

        mempool_size = stats.get("mempool_size", 0)
        n_tx         = stats.get("n_tx", 0)
        total_fees   = stats.get("total_fees_btc", 0)

        # Heuristik sederhana:
        #  - Jika mempool besar (> 20 MB) & fee tinggi → kemungkinan INFLOW (orang
        #    buru-buru kirim ke exchange untuk dijual)
        #  - Jika mempool kecil & fee rendah → kemungkinan OUTFLOW / holding
        direction = "NEUTRAL"
        note      = "Aktivitas on-chain normal"

        if mempool_size > 20_000_000:   # > 20 MB
            direction = "INFLOW"
            note      = f"Mempool besar ({mempool_size:,} bytes) → potensi tekanan jual ke exchange"
        elif mempool_size < 5_000_000:  # < 5 MB
            direction = "OUTFLOW"
            note      = f"Mempool rendah ({mempool_size:,} bytes) → aktivitas pengiriman ke exchange sepi (holders)"
        else:
            note = f"Mempool sedang ({mempool_size:,} bytes) → netflow netral"

        return {
            "direction":        direction,
            "raw_mempool_size": mempool_size,
            "n_tx_24h":         n_tx,
            "note":             note,
        }

    # ── Large Trades ────────────────────────────────────────────────────────

    def get_large_trades(
        self,
        symbol: str = "BTCUSDT",
        min_value_usd: float = 500_000,
    ) -> dict:
        """
        Ambil aggTrades Binance terbaru dan filter hanya yang nilainya
        >= min_value_usd.

        Returns:
            {
                'buy_pressure': 'HIGH' | 'MODERATE' | 'LOW' | 'UNKNOWN',
                'recent_count': int,
                'buy_count':    int,
                'sell_count':   int,
                'total_buy_usd': float,
                'total_sell_usd': float,
            }
        """
        fallback = {
            "buy_pressure":   "UNKNOWN",
            "recent_count":   0,
            "buy_count":      0,
            "sell_count":     0,
            "total_buy_usd":  0.0,
            "total_sell_usd": 0.0,
            "note":           "API gagal — data tidak tersedia",
        }

        # Ambil 500 aggTrade terakhir (limit maks = 1000)
        data = _get(
            f"{BINANCE_REST}/api/v3/aggTrades",
            params={"symbol": symbol.upper(), "limit": 500},
        )
        if not data or not isinstance(data, list):
            return fallback

        # Filter berdasarkan nilai USD
        large_buys  = []
        large_sells = []

        for trade in data:
            try:
                qty   = float(trade["q"])
                price = float(trade["p"])
                value = qty * price
                if value < min_value_usd:
                    continue
                is_buy = not trade.get("m", True)  # m=True → market maker = SELL side
                if is_buy:
                    large_buys.append(value)
                else:
                    large_sells.append(value)
            except (KeyError, ValueError):
                continue

        total_buy  = sum(large_buys)
        total_sell = sum(large_sells)
        count      = len(large_buys) + len(large_sells)

        # Tentukan tekanan beli
        if count == 0:
            pressure = "LOW"
        elif total_buy + total_sell == 0:
            pressure = "LOW"
        else:
            buy_ratio = total_buy / (total_buy + total_sell)
            if buy_ratio >= 0.65:
                pressure = "HIGH"
            elif buy_ratio >= 0.45:
                pressure = "MODERATE"
            else:
                pressure = "LOW"

        return {
            "buy_pressure":   pressure,
            "recent_count":   count,
            "buy_count":      len(large_buys),
            "sell_count":     len(large_sells),
            "total_buy_usd":  round(total_buy, 2),
            "total_sell_usd": round(total_sell, 2),
            "threshold_usd":  min_value_usd,
        }

    # ── Taker Long/Short Ratio ──────────────────────────────────────────────

    def get_taker_ratio(
        self,
        symbol: str = "BTCUSDT",
        period: str  = "5m",
        limit: int   = 1,
    ) -> dict:
        """
        Ambil taker buy/sell volume ratio dari Binance Futures.
        Endpoint: GET /futures/data/takerlongshortRatio

        Returns:
            {
                'value': float,          # buySellRatio (> 1 = buyer dominan)
                'bias':  str,            # 'BUYERS_DOMINANT' | 'SELLERS_DOMINANT' | 'NEUTRAL'
                'buy_vol':  float,
                'sell_vol': float,
            }
        """
        fallback = {
            "value":    0.5,
            "bias":     "UNKNOWN",
            "buy_vol":  None,
            "sell_vol": None,
            "note":     "API gagal — data tidak tersedia",
        }

        data = _get(
            f"{BINANCE_FUTURES}/futures/data/takerlongshortRatio",
            params={"symbol": symbol.upper(), "period": period, "limit": limit},
        )
        if not data or not isinstance(data, list) or len(data) == 0:
            return fallback

        latest   = data[-1]
        buy_vol  = float(latest.get("buyVol",  0))
        sell_vol = float(latest.get("sellVol", 0))
        ratio    = float(latest.get("buySellRatio", 0.5))

        if ratio >= 1.1:
            bias = "BUYERS_DOMINANT"
        elif ratio <= 0.9:
            bias = "SELLERS_DOMINANT"
        else:
            bias = "NEUTRAL"

        return {
            "value":    round(ratio, 4),
            "bias":     bias,
            "buy_vol":  round(buy_vol, 2),
            "sell_vol": round(sell_vol, 2),
            "period":   period,
        }

    # ── Fear & Greed (Alternative.me fallback) ──────────────────────────────

    def _get_fear_greed(self) -> Optional[dict]:
        """
        Ambil Fear & Greed Index dari alternative.me sebagai konteks
        sentimen tambahan.
        """
        data = _get(f"{ALT_ME}/fng/?limit=1&format=json")
        if not data:
            return None
        try:
            entry = data["data"][0]
            return {
                "value":       int(entry["value"]),
                "label":       entry["value_classification"],
                "timestamp":   entry["timestamp"],
            }
        except (KeyError, IndexError, TypeError):
            return None

    # ── Overall Summary ─────────────────────────────────────────────────────

    def get_summary(self, symbol: str = "BTCUSDT") -> dict:
        """
        Kumpulkan semua sinyal whale dan kembalikan satu dict lengkap
        siap dikirim ke AI analyst.

        Returns:
            {
                'exchange_flow':  { 'direction': ..., 'note': ... },
                'large_trades':   { 'buy_pressure': ..., 'recent_count': ... },
                'taker_ratio':    { 'value': float, 'bias': str },
                'fear_greed':     { 'value': int, 'label': str } | None,
                'whale_bias':     'ACCUMULATING' | 'DISTRIBUTING' | 'NEUTRAL' | 'UNKNOWN',
                'fetched_at':     str (ISO timestamp),
            }
        """
        base_symbol = symbol.replace("USDT", "").replace("BUSD", "")

        # Ambil semua sumber (biarkan gagal sendiri-sendiri)
        exchange_flow = self.get_exchange_flow(base_symbol)
        large_trades  = self.get_large_trades(symbol)
        taker_ratio   = self.get_taker_ratio(symbol)
        fear_greed    = self._get_fear_greed()

        # ── Hitung whale_bias berdasarkan voting 3 sinyal ──────────────────
        bull_score = 0
        bear_score = 0

        # 1. Exchange flow
        if exchange_flow.get("direction") == "OUTFLOW":
            bull_score += 1   # Outflow = holding = bullish
        elif exchange_flow.get("direction") == "INFLOW":
            bear_score += 1   # Inflow = akan dijual = bearish

        # 2. Large trades
        pressure = large_trades.get("buy_pressure", "")
        if pressure == "HIGH":
            bull_score += 2
        elif pressure == "MODERATE":
            bull_score += 1
        elif pressure == "LOW":
            bear_score += 1

        # 3. Taker ratio
        bias = taker_ratio.get("bias", "")
        if bias == "BUYERS_DOMINANT":
            bull_score += 1
        elif bias == "SELLERS_DOMINANT":
            bear_score += 1

        # 4. Fear & Greed (minor signal)
        if fear_greed:
            fg_val = fear_greed.get("value", 50)
            if fg_val >= 70:   # Extreme greed → possible distribution
                bear_score += 1
            elif fg_val <= 25:  # Extreme fear → possible accumulation
                bull_score += 1

        # Tentukan whale_bias
        if bull_score > bear_score + 1:
            whale_bias = "ACCUMULATING"
        elif bear_score > bull_score + 1:
            whale_bias = "DISTRIBUTING"
        elif bull_score == 0 and bear_score == 0:
            whale_bias = "UNKNOWN"
        else:
            whale_bias = "NEUTRAL"

        return {
            "exchange_flow": exchange_flow,
            "large_trades":  large_trades,
            "taker_ratio":   taker_ratio,
            "fear_greed":    fear_greed,
            "whale_bias":    whale_bias,
            "fetched_at":    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }


# ─── CLI test cepat ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    import json
    logging.basicConfig(level=logging.INFO)
    wt = WhaleTracker()
    result = wt.get_summary("BTCUSDT")
    print(json.dumps(result, indent=2, ensure_ascii=False))
