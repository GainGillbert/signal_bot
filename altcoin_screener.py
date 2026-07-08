"""
altcoin_screener.py — Screener cerdas untuk menemukan altcoin terbaik
Menggunakan Binance (data teknikal + order flow) + CoinGecko (fundamental)
"""
from __future__ import annotations
import json
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from typing import Optional

from indicator_engine import full_analysis, rsi, ema, atr
from data_collector import BinanceDataCollector

BINANCE_FAPI = "https://fapi.binance.com"
CG_API       = "https://api.coingecko.com/api/v3"
DEFILLAMA    = "https://api.llama.fi"

_session = requests.Session()
_retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[418, 429, 500, 502, 503, 504])
_adapter = HTTPAdapter(pool_connections=20, pool_maxsize=100, max_retries=_retries)
_session.mount('http://', _adapter)
_session.mount('https://', _adapter)
_session.headers.update({"User-Agent": "Mozilla/5.0"})

def _get(url: str, timeout: int = 8) -> Optional[dict | list]:
    try:
        response = _session.get(url, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception:
        return None


class AltcoinScreener:
    """
    Memindai altcoin di Binance dan memberikan skor teknikal.
    Hanya yang terbaik yang akan dikirim ke AI untuk analisis mendalam.
    """

    def __init__(self, dc: BinanceDataCollector):
        self.dc = dc
        # Cache DeFiLlama protocol list (jarang berubah)
        self._dl_protocols: dict = {}

    # ─── Skor Teknikal Cepat (Layer 1 Screener) ──────────────────────────
    def score_pair(self, symbol: str, ohlcv_1h: list) -> dict:
        """
        Beri skor 0-10 untuk sebuah pair berdasarkan sinyal teknikal.
        Semakin tinggi = setup yang lebih menarik untuk dianalisis lebih lanjut.
        """
        if len(ohlcv_1h) < 50:
            return {"symbol": symbol, "score": 0, "bias": "NEUTRAL", "skip": True}

        closes  = [c[4] for c in ohlcv_1h]
        price   = closes[-1]
        score   = 0
        notes   = []
        bias    = "NEUTRAL"

        _rsi    = rsi(closes, 14)
        e9v     = ema(closes, 9)
        e21v    = ema(closes, 21)
        e50v    = ema(closes, 50)
        vol_now = ohlcv_1h[-1][5]
        vol_avg = sum(c[5] for c in ohlcv_1h[-20:-1]) / 19

        # Skor RSI
        bull_rsi, bear_rsi = False, False
        if _rsi:
            if 50 < _rsi < 70:   score += 1; bull_rsi = True; notes.append(f"RSI {_rsi} (momentum bullish)")
            elif 30 < _rsi < 50: score += 1; bear_rsi = True; notes.append(f"RSI {_rsi} (momentum bearish)")
            elif _rsi < 30:      score += 2; notes.append(f"RSI {_rsi} (oversold — peluang MR long)")
            elif _rsi > 70:      score += 2; notes.append(f"RSI {_rsi} (overbought — peluang MR short)")

        # Skor EMA Alignment
        if e9v and e21v and e50v:
            if price > e9v > e21v > e50v:
                score += 3; bias = "BULLISH"; notes.append("EMA Stack Bullish (9>21>50)")
            elif price < e9v < e21v < e50v:
                score += 3; bias = "BEARISH"; notes.append("EMA Stack Bearish")
            elif price > e21v and price < e50v:
                score += 1; notes.append("Price antara EMA21 & EMA50 — area interest")

        # Volume Spike
        if vol_avg and vol_now > vol_avg * 1.8:
            score += 2; notes.append(f"Volume spike {vol_now/vol_avg:.1f}x rata-rata")
        elif vol_avg and vol_now > vol_avg * 1.3:
            score += 1; notes.append("Volume di atas rata-rata")

        # Price Action: breakout dari high 24 candle
        high_24 = max(c[2] for c in ohlcv_1h[-25:-1])
        low_24  = min(c[3] for c in ohlcv_1h[-25:-1])
        if price > high_24 * 1.002: score += 2; bias = "BULLISH"; notes.append("Breakout high 24H!")
        if price < low_24 * 0.998:  score += 2; bias = "BEARISH"; notes.append("Breakdown low 24H!")

        return {
            "symbol":  symbol,
            "score":   min(score, 10),
            "bias":    bias,
            "notes":   notes,
            "price":   price,
            "rsi_1h":  _rsi,
            "skip":    False,
        }

    # ─── Data Fundamental CoinGecko ───────────────────────────────────────
    def get_coingecko_data(self, symbol: str) -> dict:
        """
        Ambil data fundamental dari CoinGecko berdasarkan simbol.
        Symbol harus diubah ke ID CoinGecko.
        """
        # Bersihkan simbol: BTCUSDT → BTC
        base = symbol.replace("USDT", "").replace("BUSD", "").lower()

        # Mapping khusus untuk simbol yang tidak sesuai
        special_map = {
            "btc": "bitcoin", "eth": "ethereum", "sol": "solana",
            "bnb": "binancecoin", "ada": "cardano", "avax": "avalanche-2",
            "dot": "polkadot", "link": "chainlink", "uni": "uniswap",
            "atom": "cosmos", "near": "near-protocol", "arb": "arbitrum",
            "op": "optimism", "matic": "matic-network", "sui": "sui",
            "apt": "aptos", "inj": "injective-protocol", "sei": "sei-network",
            "fet": "fetch-ai", "tia": "celestia", "strk": "starknet",
            "jup": "jupiter-exchange-solana", "wif": "dogwifcoin",
            "bonk": "bonk", "pepe": "pepe", "floki": "floki",
            "not": "notcoin", "ton": "the-open-network",
        }

        cg_id = special_map.get(base, base)
        url   = (f"{CG_API}/coins/{cg_id}"
                 f"?localization=false&tickers=false&community_data=true"
                 f"&developer_data=false")
        data  = _get(url)
        if not data: return {}

        mcap_rank = data.get("market_cap_rank")
        mcap      = data.get("market_data", {}).get("market_cap", {}).get("usd")
        price_ch  = data.get("market_data", {}).get("price_change_percentage_24h")

        # Twittersentiment proxy dari GitHub stars dan social (CG)
        community = data.get("community_data", {})
        twitter_f = community.get("twitter_followers", 0)

        # Token economics
        supply_data = {
            "circulating": data.get("market_data", {}).get("circulating_supply"),
            "total":       data.get("market_data", {}).get("total_supply"),
            "max":         data.get("market_data", {}).get("max_supply"),
        }

        return {
            "coingecko_id":    cg_id,
            "market_cap_rank": mcap_rank,
            "market_cap_usd":  mcap,
            "change_24h_pct":  round(price_ch, 2) if price_ch else None,
            "twitter_followers": twitter_f,
            "supply":          supply_data,
            "categories":      data.get("categories", [])[:5],
        }

    # ─── Token Unlock Awareness ───────────────────────────────────────────
    def flag_token_unlock_risk(self, symbol: str, cg_data: dict) -> str:
        """
        Beri flag risiko token unlock berdasarkan rasio supply.
        Data unlock yang tepat memerlukan tokenunlocks.app (tidak ada API publik gratis).
        """
        supply = cg_data.get("supply", {})
        circ   = supply.get("circulating")
        total  = supply.get("total")
        max_s  = supply.get("max")

        if not circ or not total: return "UNLOCK_DATA_UNAVAILABLE"
        ratio  = circ / total
        if ratio < 0.30:
            return "HIGH_UNLOCK_RISK — Hanya 30% supply beredar. Kemungkinan unlock besar ke depan."
        elif ratio < 0.50:
            return "MODERATE_UNLOCK_RISK — 30-50% supply beredar."
        elif ratio < 0.75:
            return "LOW_UNLOCK_RISK — Supply sudah >50% beredar."
        else:
            return "MINIMAL_UNLOCK_RISK — Supply hampir sepenuhnya beredar."

    # ─── DeFiLlama TVL ───────────────────────────────────────────────────
    def get_defillama_tvl(self, protocol_slug: str) -> Optional[dict]:
        """
        Ambil TVL (Total Value Locked) dari DeFiLlama untuk protokol DeFi.
        """
        url  = f"{DEFILLAMA}/protocol/{protocol_slug}"
        data = _get(url)
        if not data: return None
        tvl_hist = data.get("tvl", [])
        if len(tvl_hist) < 2: return None
        cur = tvl_hist[-1].get("totalLiquidityUSD", 0)
        prev = tvl_hist[-2].get("totalLiquidityUSD", 0)
        ch  = round((cur - prev) / prev * 100, 2) if prev else 0
        return {
            "tvl_usd":    round(cur, 0),
            "change_pct": ch,
            "trend":      "GROWING" if ch > 2 else "SHRINKING" if ch < -2 else "STABLE"
        }

    # ─── Screen Top Altcoins ──────────────────────────────────────────────
    def get_top_candidates(self, all_pairs: list[str],
                            top_n: int = 6,
                            trending_coins: list = None) -> list[dict]:
        """
        Jalankan screener pada semua pair, kembalikan top N candidates
        yang akan dikirim ke AI untuk analisis mendalam.
        """
        import concurrent.futures
        trending_coins = trending_coins or []
        scored = []

        def _score_sym(sym):
            try:
                ohlcv_1h = self.dc.get_ohlcv(sym, "1h", 100)
                if not ohlcv_1h or len(ohlcv_1h) < 50:
                    return None
                result = self.score_pair(sym, ohlcv_1h)
                if result.get("skip"): return None

                # Bonus score jika trending di CoinGecko
                base = sym.replace("USDT", "")
                if base in trending_coins:
                    result["score"] += 1.5
                    result["notes"].append("Trending di CoinGecko!")
                    result["is_trending"] = True
                else:
                    result["is_trending"] = False

                result["ohlcv_1h"] = ohlcv_1h  # Simpan untuk analisis selanjutnya
                return result

            except Exception as e:
                print(f"[Screener] Error on {sym}: {e}")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            for res in executor.map(_score_sym, all_pairs):
                if res:
                    scored.append(res)

        # Sort by score descending, ambil top N
        scored.sort(key=lambda x: x["score"], reverse=True)
        candidates = scored[:top_n]

        # Enrich top candidates dengan data lebih dalam secara paralel
        def _enrich_cand(c):
            sym = c["symbol"]
            try:
                # Order flow
                c["orderflow"] = self.dc.get_orderflow(sym)

                # 4H data
                ohlcv_4h = self.dc.get_ohlcv(sym, "4h", 50)

                # Full technical analysis
                c["technicals"] = full_analysis(c["ohlcv_1h"], ohlcv_4h)

                # CoinGecko data
                cg = self.get_coingecko_data(sym)
                c["fundamental"] = cg
                c["unlock_risk"] = self.flag_token_unlock_risk(sym, cg)

                # Remove raw OHLCV to save memory
                del c["ohlcv_1h"]
                return c
            except Exception as e:
                print(f"[Screener Enrich] Error on {sym}: {e}")
                if "ohlcv_1h" in c:
                    del c["ohlcv_1h"]
                return c

        enriched = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            for c_enriched in executor.map(_enrich_cand, candidates):
                enriched.append(c_enriched)

        return enriched
