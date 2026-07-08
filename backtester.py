"""
backtester.py — Backtesting Engine untuk Meridian Signal Bot
Validasi strategi menggunakan data historis Binance.
Output: Win Rate, PnL, Max Drawdown, Sharpe Ratio per strategi.
"""
from __future__ import annotations
import json
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from typing import Optional
from indicator_engine import full_analysis
from strategy_library import STRATEGY_LIBRARY, get_applicable_strategies


# ─── Ambil Data Historis dari Binance ─────────────────────────────────────────

def _fetch_historical_klines(symbol: str, interval: str, start_ts: int, end_ts: int) -> list:
    """
    Ambil semua OHLCV dari Binance antara start_ts dan end_ts (Unix ms).
    Otomatis paginate jika data > 1000 candle.
    """
    all_candles = []
    current_start = start_ts

    while current_start < end_ts:
        url = (
            f"https://api.binance.com/api/v3/klines?"
            f"symbol={symbol}&interval={interval}"
            f"&startTime={current_start}&endTime={end_ts}&limit=1000"
        )
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode())
        except Exception as e:
            print(f"  [Backtester] Error fetch: {e}")
            break

        if not data:
            break

        all_candles.extend(data)
        # Next page dari candle terakhir
        last_ts = data[-1][0]
        if last_ts <= current_start:
            break
        current_start = last_ts + 1
        time.sleep(0.2)  # Rate limit

    # Convert ke format [ts, open, high, low, close, volume]
    return [[int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])]
            for c in all_candles]


# ─── Simulasi Trade ────────────────────────────────────────────────────────────

def _simulate_trade(
    candles: list, entry_idx: int, action: str,
    sl_pct: float, tp1_pct: float, tp2_pct: float,
    max_candles: int = 96
) -> dict:
    """
    Simulasi satu trade dari entry_idx.
    Kembalikan hasil: outcome, pnl_pct, candles_held, exit_reason.
    """
    entry_price = candles[entry_idx][4]  # Close price sebagai entry

    if action == "LONG":
        sl_price  = entry_price * (1 - sl_pct / 100)
        tp1_price = entry_price * (1 + tp1_pct / 100)
        tp2_price = entry_price * (1 + tp2_pct / 100)
    else:  # SHORT
        sl_price  = entry_price * (1 + sl_pct / 100)
        tp1_price = entry_price * (1 - tp1_pct / 100)
        tp2_price = entry_price * (1 - tp2_pct / 100)

    for i in range(entry_idx + 1, min(entry_idx + max_candles, len(candles))):
        high  = candles[i][2]
        low   = candles[i][3]
        close = candles[i][4]
        candles_held = i - entry_idx

        if action == "LONG":
            # Cek SL dulu (worst case)
            if low <= sl_price:
                pnl = round((sl_price - entry_price) / entry_price * 100, 3)
                return {"outcome": "LOSS", "pnl_pct": pnl, "candles_held": candles_held, "exit": "SL_HIT"}
            # Cek TP2
            if high >= tp2_price:
                pnl = round((tp2_price - entry_price) / entry_price * 100, 3)
                return {"outcome": "WIN", "pnl_pct": pnl, "candles_held": candles_held, "exit": "TP2_HIT"}
            # Cek TP1
            if high >= tp1_price:
                pnl = round((tp1_price - entry_price) / entry_price * 100, 3)
                return {"outcome": "WIN", "pnl_pct": pnl, "candles_held": candles_held, "exit": "TP1_HIT"}
        else:  # SHORT
            if high >= sl_price:
                pnl = round((entry_price - sl_price) / entry_price * 100, 3)
                return {"outcome": "LOSS", "pnl_pct": -abs(pnl), "candles_held": candles_held, "exit": "SL_HIT"}
            if low <= tp2_price:
                pnl = round((entry_price - tp2_price) / entry_price * 100, 3)
                return {"outcome": "WIN", "pnl_pct": pnl, "candles_held": candles_held, "exit": "TP2_HIT"}
            if low <= tp1_price:
                pnl = round((entry_price - tp1_price) / entry_price * 100, 3)
                return {"outcome": "WIN", "pnl_pct": pnl, "candles_held": candles_held, "exit": "TP1_HIT"}

    # Expired
    final_price = candles[min(entry_idx + max_candles - 1, len(candles) - 1)][4]
    if action == "LONG":
        pnl = round((final_price - entry_price) / entry_price * 100, 3)
    else:
        pnl = round((entry_price - final_price) / entry_price * 100, 3)
    return {
        "outcome": "WIN" if pnl > 0 else "LOSS",
        "pnl_pct": pnl,
        "candles_held": max_candles,
        "exit": "EXPIRED"
    }


# ─── Deteksi Setup ─────────────────────────────────────────────────────────────

def _detect_setup(candles: list, idx: int, lookback: int = 100) -> Optional[dict]:
    """
    Deteksi apakah candle di idx menghasilkan setup yang bisa di-trade.
    Gunakan indicator_engine untuk analisis.
    Kembalikan setup dict atau None.
    """
    if idx < lookback:
        return None

    window = candles[idx - lookback: idx + 1]
    try:
        tech = full_analysis(window)
    except Exception:
        return None

    regime = tech.get("regime_1h", {})
    inds   = tech.get("indicators", {})
    cvd    = tech.get("cvd", {})
    rsi    = inds.get("rsi_1h", 50)
    ema_bias = regime.get("ema_bias", "NEUTRAL")
    cvd_div  = cvd.get("divergence", "NONE")
    adx      = regime.get("adx", 0)

    # ── TREND_SNIPER setup ────────────────────────────────────────────────
    if ema_bias in ("STRONG_BULL", "BULL") and 45 <= rsi <= 65 and adx >= 20:
        return {"setup": "TREND_FOLLOW", "action": "LONG",
                "sl_pct": 1.5, "tp1_pct": 2.5, "tp2_pct": 5.0}
    if ema_bias in ("STRONG_BEAR", "BEAR") and 35 <= rsi <= 55 and adx >= 20:
        return {"setup": "TREND_FOLLOW", "action": "SHORT",
                "sl_pct": 1.5, "tp1_pct": 2.5, "tp2_pct": 5.0}

    # ── MEAN_REVERSION setup ─────────────────────────────────────────────
    if rsi < 25 and "BULLISH" in cvd_div:
        return {"setup": "MEAN_REVERSION", "action": "LONG",
                "sl_pct": 0.8, "tp1_pct": 1.5, "tp2_pct": 2.5}
    if rsi > 75 and "BEARISH" in cvd_div:
        return {"setup": "MEAN_REVERSION", "action": "SHORT",
                "sl_pct": 0.8, "tp1_pct": 1.5, "tp2_pct": 2.5}

    # ── BREAKOUT setup ────────────────────────────────────────────────────
    pa = tech.get("price_action", {})
    if pa.get("volume_spike") and ema_bias in ("STRONG_BULL", "BULL"):
        return {"setup": "BREAKOUT", "action": "LONG",
                "sl_pct": 1.0, "tp1_pct": 3.0, "tp2_pct": 6.0}
    if pa.get("volume_spike") and ema_bias in ("STRONG_BEAR", "BEAR"):
        return {"setup": "BREAKOUT", "action": "SHORT",
                "sl_pct": 1.0, "tp1_pct": 3.0, "tp2_pct": 6.0}

    return None


# ─── Main Backtester ────────────────────────────────────────────────────────────

class Backtester:
    """
    Backtest bot signal berdasarkan data historis Binance.
    Scan candle by candle, deteksi setup, simulasi trade.
    """

    def run(
        self,
        symbol: str = "BTCUSDT",
        interval: str = "1h",
        months_back: int = 3,
        min_trades: int = 10,
    ) -> dict:
        """
        Jalankan backtest untuk satu symbol dan interval.
        """
        print(f"\n{'='*55}")
        print(f"BACKTEST: {symbol} | {interval} | {months_back} bulan")
        print(f"{'='*55}")

        # Hitung timestamp
        end_ts   = int(datetime.now(timezone.utc).timestamp() * 1000)
        start_ts = end_ts - (months_back * 30 * 24 * 3600 * 1000)

        print(f"Mengambil data historis...")
        candles = _fetch_historical_klines(symbol, interval, start_ts, end_ts)
        print(f"  → {len(candles)} candle dimuat ({months_back} bulan)")

        if len(candles) < 200:
            return {"error": "Tidak cukup data historis"}

        # Scan candle by candle (setiap 4 candle untuk efisiensi)
        trades = []
        active_trade = None
        LOOKBACK = 100
        STEP = 4  # Cek setiap 4 candle

        print(f"Mensimulasikan trade...")
        for idx in range(LOOKBACK, len(candles) - 1, STEP):
            # Skip jika ada trade aktif
            if active_trade:
                result = _simulate_trade(
                    candles, active_trade["entry_idx"],
                    active_trade["action"],
                    active_trade["sl_pct"],
                    active_trade["tp1_pct"],
                    active_trade["tp2_pct"],
                )
                if result["exit"] != "EXPIRED" or (idx - active_trade["entry_idx"]) >= 96:
                    result["setup"] = active_trade["setup"]
                    result["entry_price"] = candles[active_trade["entry_idx"]][4]
                    result["entry_ts"] = candles[active_trade["entry_idx"]][0]
                    trades.append(result)
                    active_trade = None
                continue

            # Deteksi setup baru
            setup = _detect_setup(candles, idx, LOOKBACK)
            if setup:
                active_trade = {**setup, "entry_idx": idx}

        print(f"  → {len(trades)} trade disimulasikan")

        if len(trades) < min_trades:
            print(f"  ⚠️ Kurang dari {min_trades} trade — hasil mungkin tidak representatif")

        # ── Hitung Statistik ──────────────────────────────────────────────
        wins   = [t for t in trades if t["outcome"] == "WIN"]
        losses = [t for t in trades if t["outcome"] == "LOSS"]

        win_rate = round(len(wins) / len(trades) * 100, 1) if trades else 0
        avg_win  = round(sum(t["pnl_pct"] for t in wins) / len(wins), 3) if wins else 0
        avg_loss = round(sum(t["pnl_pct"] for t in losses) / len(losses), 3) if losses else 0
        total_pnl = round(sum(t["pnl_pct"] for t in trades), 2)
        profit_factor = round(abs(avg_win / avg_loss), 2) if avg_loss else float("inf")

        # Max Drawdown
        cumulative = 0
        peak = 0
        max_dd = 0
        for t in trades:
            cumulative += t["pnl_pct"]
            if cumulative > peak:
                peak = cumulative
            dd = peak - cumulative
            if dd > max_dd:
                max_dd = dd
        max_dd = round(max_dd, 2)

        # Per-setup stats
        by_setup = {}
        for t in trades:
            s = t.get("setup", "UNKNOWN")
            if s not in by_setup:
                by_setup[s] = {"wins": 0, "losses": 0, "pnl": 0}
            by_setup[s]["pnl"] += t["pnl_pct"]
            if t["outcome"] == "WIN":
                by_setup[s]["wins"] += 1
            else:
                by_setup[s]["losses"] += 1

        setup_stats = {
            k: {
                "total": v["wins"] + v["losses"],
                "win_rate": round(v["wins"] / (v["wins"] + v["losses"]) * 100, 1),
                "total_pnl": round(v["pnl"], 2),
            }
            for k, v in by_setup.items()
        }

        # Sharpe Ratio (sederhana, tanpa risk-free rate)
        import statistics
        pnls = [t["pnl_pct"] for t in trades]
        sharpe = 0
        if len(pnls) > 1:
            try:
                sharpe = round((sum(pnls) / len(pnls)) / statistics.stdev(pnls), 3)
            except Exception:
                sharpe = 0

        result = {
            "symbol":          symbol,
            "interval":        interval,
            "period_months":   months_back,
            "total_trades":    len(trades),
            "wins":            len(wins),
            "losses":          len(losses),
            "win_rate_pct":    win_rate,
            "total_pnl_pct":   total_pnl,
            "avg_win_pct":     avg_win,
            "avg_loss_pct":    avg_loss,
            "profit_factor":   profit_factor,
            "max_drawdown_pct": max_dd,
            "sharpe_ratio":    sharpe,
            "by_setup":        setup_stats,
        }

        # Print hasil
        self._print_result(result)
        return result

    def run_multi(self, symbols: list[str], interval: str = "1h", months_back: int = 3) -> list[dict]:
        """Backtest multiple symbols dan tampilkan perbandingan."""
        results = []
        for sym in symbols:
            r = self.run(sym, interval, months_back)
            if "error" not in r:
                results.append(r)
            time.sleep(1)

        if results:
            print(f"\n{'='*55}")
            print("SUMMARY PERBANDINGAN BACKTEST")
            print(f"{'='*55}")
            print(f"{'Symbol':<12} {'WR%':>6} {'Total PnL%':>10} {'Sharpe':>8} {'MaxDD%':>8}")
            print("─" * 50)
            for r in sorted(results, key=lambda x: x["win_rate_pct"], reverse=True):
                print(f"{r['symbol']:<12} {r['win_rate_pct']:>6.1f} {r['total_pnl_pct']:>10.2f} "
                      f"{r['sharpe_ratio']:>8.3f} {r['max_drawdown_pct']:>8.2f}")

        return results

    def _print_result(self, r: dict):
        print(f"\n📊 HASIL BACKTEST: {r['symbol']} {r['interval']} ({r['period_months']} bulan)")
        print(f"─────────────────────────────────────────")
        print(f"  Total Trade    : {r['total_trades']}")
        print(f"  Win Rate       : {r['win_rate_pct']}%")
        print(f"  Total PnL      : {r['total_pnl_pct']:+.2f}%")
        print(f"  Avg Win        : +{r['avg_win_pct']:.2f}%")
        print(f"  Avg Loss       : {r['avg_loss_pct']:.2f}%")
        print(f"  Profit Factor  : {r['profit_factor']}x")
        print(f"  Max Drawdown   : -{r['max_drawdown_pct']:.2f}%")
        print(f"  Sharpe Ratio   : {r['sharpe_ratio']:.3f}")
        print(f"\n  Per-Setup:")
        for setup, stats in r["by_setup"].items():
            print(f"    {setup:<25} WR={stats['win_rate']}% N={stats['total']} PnL={stats['total_pnl']:+.1f}%")


# ─── CLI Entry Point ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    bt = Backtester()

    if len(sys.argv) >= 2:
        sym = sys.argv[1].upper()
        months = int(sys.argv[2]) if len(sys.argv) >= 3 else 3
        bt.run(sym, "1h", months)
    else:
        # Default: backtest BTC, ETH, SOL untuk 3 bulan terakhir
        bt.run_multi(["BTCUSDT", "ETHUSDT", "SOLUSDT"], "1h", 3)
