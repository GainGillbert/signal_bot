from flask import Flask, render_template, jsonify
import os
from datetime import datetime
from db_handler import DBHandler

app = Flask(__name__)
db = DBHandler()

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/stats")
def api_stats():
    signals = db.get_all_signals()
    
    total_signals = len(signals)
    closed_trades = 0
    wins = 0
    losses = 0
    total_pnl = 0.0
    open_signals = 0
    
    for s in signals:
        status = s.get("status", "")
        if status == "OPEN":
            open_signals += 1
        elif status in ["TP1_HIT", "TP2_HIT", "SL_HIT", "TRAILING_STOP_HIT", "CLOSED", "EXPIRED"]:
            closed_trades += 1
            pnl = float(s.get("pnl_pct") or 0)
            total_pnl += pnl
            if pnl > 0:
                wins += 1
            elif pnl < 0:
                losses += 1
                
    winrate = (wins / closed_trades * 100) if closed_trades > 0 else 0
    
    return jsonify({
        "total_trades": total_signals,
        "wins": wins,
        "losses": losses,
        "winrate": round(winrate, 1),
        "total_pnl": round(total_pnl, 2),
        "open_signals": open_signals,
        "scan_count": db.get_state("scan_count", 0),
        "last_market_phase": db.get_state("last_market_phase", "UNKNOWN")
    })

@app.route("/api/signals")
def api_signals():
    signals = db.get_all_signals()
    return jsonify(signals[:200])

@app.route("/api/decisions")
def api_decisions():
    logs = db.get_recent_logs(200)
    return jsonify(logs)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
