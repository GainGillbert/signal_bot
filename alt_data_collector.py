"""
alt_data_collector.py — Alternative Data Collector
Mengumpulkan data On-Chain dan Alternative Data (seperti DeFi TVL, Open Interest).
Hanya menyajikan anomali agar AI tidak bias oleh terlalu banyak data.
"""
import urllib.request
import urllib.parse
import json

class AltDataCollector:
    @staticmethod
    def get_binance_open_interest(symbol: str) -> dict:
        """Mengambil Open Interest terbaru dari Binance Futures."""
        url = f"https://fapi.binance.com/fapi/v1/openInterest?symbol={symbol}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
                data = json.loads(r.read().decode("utf-8"))
                oi_val = float(data.get("openInterest", 0))
                return {"open_interest": oi_val, "error": None}
        except Exception as e:
            return {"open_interest": 0, "error": str(e)}

    @staticmethod
    def get_defi_tvl_trend() -> dict:
        """Mengambil trend TVL Global dari DefiLlama."""
        url = "https://api.llama.fi/charts"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
                data = json.loads(r.read().decode("utf-8"))
                if len(data) >= 2:
                    today = float(data[-1]["totalLiquidityUSD"])
                    yesterday = float(data[-2]["totalLiquidityUSD"])
                    change_pct = (today - yesterday) / yesterday * 100
                    return {
                        "global_tvl_usd": today,
                        "change_24h_pct": change_pct,
                        "anomaly": abs(change_pct) > 3.0, # Flag as anomaly if > 3% jump/drop
                        "error": None
                    }
        except Exception as e:
            pass
        return {"global_tvl_usd": 0, "change_24h_pct": 0, "anomaly": False, "error": "Fetch failed"}

    @staticmethod
    def get_alt_data_summary(symbol: str) -> dict:
        """
        Menggabungkan Alt-Data.
        Hanya mengembalikan data ke AI JIKA terjadi anomali (untuk mencegah bias).
        """
        oi_data = AltDataCollector.get_binance_open_interest(symbol)
        tvl_data = AltDataCollector.get_defi_tvl_trend()
        
        summary = {"is_anomaly_present": False, "notes": []}
        
        if tvl_data.get("anomaly"):
            summary["is_anomaly_present"] = True
            direction = "NAIK" if tvl_data["change_24h_pct"] > 0 else "TURUN"
            summary["notes"].append(f"[DEFILLAMA] TVL Global {direction} signifikan ({tvl_data['change_24h_pct']:+.1f}%).")
            
        # Jika OI sangat tinggi (tidak bisa dipastikan tanpa history, tapi kita bisa berikan nilainya)
        if oi_data.get("open_interest", 0) > 0:
            summary["notes"].append(f"[BINANCE] Open Interest {symbol}: {oi_data['open_interest']:,.0f} kontrak.")
            
        return summary
