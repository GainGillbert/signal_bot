"""
telegram_bot.py — Formatter, Sender, Screener Dashboard & Interactive Commands
Full-featured Telegram bot dengan command handling dan rich formatting.
"""
from __future__ import annotations
import urllib.request
import urllib.parse
import urllib.error
import json
import threading
from datetime import datetime
from typing import Callable, Optional
import config

PHASE_EMOJI = {
    "BULL_MARKET_STRONG":   "🚀",
    "BULL_MARKET_ROTATION": "🔄",
    "ACCUMULATION":         "🏦",
    "DISTRIBUTION":         "⚠️",
    "BEAR_MARKET":          "🐻",
    "RECOVERY":             "🌱",
    "UNKNOWN":              "📊",
}

CONFIDENCE_BAR = {
    range(90, 101): "🔥🔥🔥🔥🔥",
    range(80, 90):  "🔥🔥🔥🔥",
    range(70, 80):  "🔥🔥🔥",
    range(60, 70):  "🔥🔥",
    range(0, 60):   "🔥",
}


def _conf_bar(c: int) -> str:
    for rng, bar in CONFIDENCE_BAR.items():
        if c in rng: return bar
    return "🔥"


def _fmt_price(p) -> str:
    if p is None: return "—"
    try:
        f = float(p)
        return f"${f:,.4f}" if f < 1 else f"${f:,.2f}"
    except: return str(p)


class TelegramSignalBot:
    """Full-featured Telegram bot dengan sinyal, dashboard, dan interactive commands."""

    def __init__(self, token: str, chat_id: str, allowed_user_id: str = None):
        self.token          = token
        self.chat_id        = chat_id
        self.allowed_uid    = str(allowed_user_id) if allowed_user_id else None
        self.base           = f"https://api.telegram.org/bot{token}"
        self._update_offset = 0
        self._handlers: dict[str, Callable] = {}
        self._polling      = False
        self._poll_thread  = None

    def _send(self, text: str, parse_mode: str = "Markdown", chat_id: str = None):
        target = chat_id or self.chat_id
        if not self.token or not target:
            print(f"[Telegram] Tidak dikonfigurasi.\n{text[:100]}")
            return False
        # Truncate if too long (Telegram limit: 4096 chars)
        if len(text) > 4000:
            text = text[:3950] + "\n...[truncated]"
        try:
            payload = urllib.parse.urlencode({
                "chat_id":    target,
                "text":       text,
                "parse_mode": parse_mode,
            }).encode("utf-8")
            req = urllib.request.Request(f"{self.base}/sendMessage", data=payload)
            with urllib.request.urlopen(req, timeout=10) as r:
                if r.status == 200:
                    try:
                        resp = json.loads(r.read().decode('utf-8'))
                        return resp.get("result", {}).get("message_id", True)
                    except:
                        return True
                return False
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:200]
            print(f"[Telegram] HTTP {e.code}: {body}")
            # Retry without parse_mode if formatting error
            if e.code == 400 and parse_mode == "Markdown":
                return self._send(text.replace("*", "").replace("`", "").replace("_", ""), "HTML", chat_id)
            return False
        except Exception as e:
            print(f"[Telegram] Error: {e}")
            return False

    def edit_message(self, text: str, message_id: int, parse_mode: str = "Markdown", chat_id: str = None) -> bool:
        target = chat_id or self.chat_id
        if not self.token or not target or not message_id:
            return False
        if len(text) > 4000:
            text = text[:3950] + "\n...[truncated]"
        try:
            payload = urllib.parse.urlencode({
                "chat_id":    target,
                "message_id": message_id,
                "text":       text,
                "parse_mode": parse_mode,
            }).encode("utf-8")
            req = urllib.request.Request(f"{self.base}/editMessageText", data=payload)
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status == 200
        except urllib.error.HTTPError as e:
            # Retry without parse_mode if formatting error
            if e.code == 400 and parse_mode == "Markdown":
                return self.edit_message(text.replace("*", "").replace("`", "").replace("_", ""), message_id, "HTML", chat_id)
            return False
        except Exception:
            return False

    # ─── Register command handler ─────────────────────────────────────────────
    def on_command(self, command: str, handler: Callable):
        """Daftarkan handler untuk command Telegram (contoh: /status)."""
        self._handlers[command.lower()] = handler

    # ─── Long-Polling untuk menerima commands ────────────────────────────────
    def start_polling(self):
        """Mulai polling Telegram updates di background thread."""
        if not self.token:
            return
        self._polling = True
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()
        print("[Telegram] Command polling dimulai.")

    def stop_polling(self):
        self._polling = False

    def _poll_loop(self):
        while self._polling:
            try:
                url = (f"{self.base}/getUpdates?"
                       f"offset={self._update_offset}&timeout=20&allowed_updates=message")
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    data = json.loads(r.read().decode("utf-8", errors="replace"))

                updates = data.get("result", [])
                for upd in updates:
                    self._update_offset = upd["update_id"] + 1
                    self._process_update(upd)
            except Exception:
                import time; time.sleep(5)

    def _process_update(self, update: dict):
        msg = update.get("message", {})
        if not msg: return

        sender_id = str(msg.get("from", {}).get("id", ""))
        chat_id   = str(msg.get("chat", {}).get("id", ""))
        text      = msg.get("text", "").strip()

        if not text.startswith("/"): return

        # Auth check
        if self.allowed_uid and sender_id != self.allowed_uid:
            self._send("⛔ Unauthorized.", chat_id=chat_id)
            return

        parts   = text.split()
        command = parts[0].lower().split("@")[0]  # /status@botname → /status
        args    = parts[1:]

        handler = self._handlers.get(command)
        if handler:
            try:
                response = handler(args, chat_id)
                if response:
                    self._send(response, chat_id=chat_id)
            except Exception as e:
                self._send(f"❌ Error: {str(e)[:200]}", chat_id=chat_id)
        else:
            # List available commands
            cmds = " | ".join(self._handlers.keys())
            self._send(f"❓ Command tidak dikenal.\nTersedia: {cmds}", chat_id=chat_id)

    # ─── Format Sinyal Trading ────────────────────────────────────────────────
    def format_signal(self, signal: dict, market_phase: str) -> str:
        action    = signal.get("action", "HOLD")
        symbol    = signal.get("symbol", "???")
        conf      = signal.get("confidence", 0)
        entry     = signal.get("entry_zone", "—")
        sl        = signal.get("stop_loss")
        tp1       = signal.get("tp1")
        tp2       = signal.get("tp2")
        tp3       = signal.get("tp3")
        rr        = signal.get("risk_reward", "—")
        tf        = signal.get("timeframe", "1H")
        setup     = signal.get("setup_type", "—")
        confluence = signal.get("confluence", [])
        risks     = signal.get("risk_factors", [])
        reasoning = signal.get("reasoning", "—")
        invalid   = signal.get("invalidation", "—")
        mtf       = signal.get("mtf_confluence", {})

        action_emoji = "🟢 LONG" if action == "LONG" else "🔴 SHORT" if action == "SHORT" else "⏸ HOLD"
        phase_emoji  = PHASE_EMOJI.get(market_phase, "📊")
        conf_bar     = _conf_bar(conf)
        ts           = datetime.now().strftime("%d %b %Y %H:%M WIB")
        
        # Rank & Risk Allocation
        if conf >= 90:
            rank = "🏆 [Rank SS]"
            risk = "High (2% - 3%)"
        elif conf >= 80:
            rank = "🥇 [Rank S]"
            risk = "Normal (1% - 1.5%)"
        elif conf >= 70:
            rank = "🥈 [Rank A]"
            risk = "Low (0.5% - 1%)"
        else:
            rank = "🥉 [Rank B]"
            risk = "Degen (0.25% - 0.5%)"

        execution  = signal.get("execution_type", "MARKET").upper()
        exec_label = f" *[{execution}]* " if execution == "LIMIT" else " "

        msg  = f"{'─'*32}\n"
        msg += f"{action_emoji} *{symbol}*{exec_label}{rank}\n"
        msg += f"{'─'*32}\n"
        msg += f"⏰ {ts} | Fase: {phase_emoji} `{market_phase}`\n"
        msg += f"📈 Timeframe : `{tf}` | Setup: `{setup}`\n"
        msg += f"⚡ Confidence: {conf_bar} `{conf}/100`\n"
        msg += f"💰 Saran Risk: `{risk}`\n"

        # Multi-TF info jika tersedia
        if mtf and mtf.get("summary"):
            msg += f"🔭 MTF : `{mtf['summary']}`\n"
        msg += "\n"

        msg += f"📍 *Entry Zone* : `{entry}`\n"
        msg += f"🛑 *Stop Loss*  : `{_fmt_price(sl)}`\n"
        msg += f"🎯 *Take Profit 1* : `{_fmt_price(tp1)}`\n"
        msg += f"🎯 *Take Profit 2* : `{_fmt_price(tp2)}`\n"
        if tp3:
            msg += f"🎯 *Take Profit 3* : `{_fmt_price(tp3)}`\n"
        msg += f"⚖️ *Risk/Reward* : `{rr}`\n\n"

        if confluence:
            msg += f"✅ *Konfluensi:*\n"
            for f in confluence[:5]:
                msg += f"  • {f}\n"
            msg += "\n"

        if risks:
            msg += f"⚠️ *Faktor Risiko:*\n"
            for r in risks[:3]:
                msg += f"  • {r}\n"
            msg += "\n"

        msg += f"🧠 *Analisis AI:*\n_{reasoning[:250]}_\n\n"
        msg += f"❌ *Invalidasi:* _{invalid}_\n"
        msg += f"{'─'*32}\n"
        msg += f"_📊 Meridian Signal Bot | Bukan saran finansial_"
        return msg

    def send_signal(self, signal: dict, market_phase: str) -> bool:
        return self._send(self.format_signal(signal, market_phase))
        
    def send_tp_alert(self, symbol: str, tp_type: str, price: float) -> bool:
        if tp_type == "LIMIT_HIT":
            msg = (
                f"🎯 *[ENTRY LIMIT TERSENTUH]* `{symbol}`\n"
                f"Harga entry: `{_fmt_price(price)}`\n"
                f"_Posisi sekarang OPEN, mulai memantau TP/SL._"
            )
        else:
            msg = (
                f"🎉 *[{tp_type} HIT]* `{symbol}`\n"
                f"Harga menyentuh: `{_fmt_price(price)}`\n"
                f"_SL digeser ke breakeven / mode trailing diaktifkan._"
            )
        return self._send(msg)
        
    def send_ai_adaptation(self, message: str) -> bool:
        msg = (
            f"🧠 *[AI ADAPTATION]*\n"
            f"_{message}_"
        )
        return self._send(msg)

    # ─── Screener Dashboard ───────────────────────────────────────────────────
    def send_screener_dashboard(self, candidates: list[dict], market_phase: str,
                                 macro_data: dict, btc_price: float) -> bool:
        """
        Kirim snapshot screener berkala ke Telegram.
        Format tabel top altcoin dengan bias dan score.
        """
        ts = datetime.now().strftime("%H:%M WIB")
        phase_e = PHASE_EMOJI.get(market_phase, "📊")
        fg  = macro_data.get("fear_greed", {}).get("value", "?")
        btcd = macro_data.get("crypto_global", {}).get("btc_dominance_pct", "?")

        msg  = f"📡 *SCREENER SNAPSHOT — {ts}*\n"
        msg += f"{'═'*30}\n"

        if not candidates:
            msg += "_Tidak ada kandidat terdeteksi._\n"
        else:
            for c in candidates[:8]:
                sym   = c.get("symbol", "?").replace("USDT", "")
                score = c.get("score", 0)
                bias  = c.get("bias", "NEUTRAL")
                pct24 = c.get("change_24h_pct", 0) or 0
                trend = "🔥" if c.get("is_trending") else ""

                bias_emoji = "🟢" if "BULL" in bias else "🔴" if "BEAR" in bias else "⚪"
                pct_str    = f"{pct24:+.1f}%" if pct24 else "—"

                msg += f"{bias_emoji} *{sym:<8}* Score:`{score:.1f}` {pct_str} {trend}\n"

        msg += f"{'─'*30}\n"
        msg += f"{phase_e} Fase: `{market_phase}`\n"
        msg += f"😱 Fear&Greed: `{fg}` | BTC.D: `{btcd}%`\n"
        msg += f"₿ BTC: `${btc_price:,.0f}`\n"
        msg += f"{'─'*30}\n"
        msg += f"_Meridian Signal Bot | {ts}_"
        return self._send(msg)

    # ─── Market Briefing ──────────────────────────────────────────────────────
    def send_briefing(self, ai_response: dict, briefing_text: str = "") -> bool:
        phase     = ai_response.get("market_phase", "UNKNOWN")
        macro_ass = ai_response.get("macro_assessment", "")
        alt_out   = ai_response.get("altcoin_outlook", "")
        top_risks = ai_response.get("top_risks_today", [])
        phase_e   = PHASE_EMOJI.get(phase, "📊")
        ts        = datetime.now().strftime("%d %b %Y %H:%M WIB")
        session   = "🌅 MORNING" if datetime.utcnow().hour < 12 else "🌙 EVENING"

        msg  = f"{'═'*30}\n"
        msg += f"{session} MARKET BRIEFING\n"
        msg += f"{'═'*30}\n"
        msg += f"⏰ {ts}\n"
        msg += f"{phase_e} *Fase Pasar:* `{phase}`\n\n"

        if briefing_text:
            msg += f"{briefing_text[:400]}\n\n"
        if macro_ass:
            msg += f"🌍 *Macro:*\n_{macro_ass[:300]}_\n\n"
        if alt_out:
            msg += f"🪙 *Altcoin Outlook:*\n_{alt_out[:300]}_\n\n"
        if top_risks:
            msg += f"⚠️ *Top Risks:*\n"
            for r in top_risks[:4]:
                msg += f"  • {r}\n"

        msg += f"{'─'*30}\n"
        msg += f"_Meridian Signal Bot | AI Powered by DeepSeek_"
        return self._send(msg)

    # ─── Signal Closed Notification ──────────────────────────────────────────
    def send_signal_closed(self, trade: dict, lesson: str = "") -> bool:
        outcome = trade.get("outcome", "?")
        pnl     = trade.get("pnl_pct", 0)
        sym     = trade.get("symbol", "?")
        status  = trade.get("status", "?")
        setup   = trade.get("setup_type", "?")

        emoji = "✅" if outcome == "WIN" else "❌" if outcome == "LOSS" else "⏸"
        pnl_str = f"{pnl:+.2f}%"

        msg  = f"{emoji} *[SIGNAL CLOSED]* `{sym}`\n"
        msg += f"{'─'*28}\n"
        msg += f"Status  : `{status}`\n"
        msg += f"Outcome : *{outcome}*\n"
        msg += f"P&L     : `{pnl_str}`\n"
        msg += f"Setup   : `{setup}`\n"
        if lesson:
            msg += f"\n🎓 *Lesson:*\n_{lesson}_"
        return self._send(msg)

    # ─── Trailing Stop Notification ───────────────────────────────────────────
    def send_trailing_stop_update(self, symbol: str, new_sl: float, peak: float) -> bool:
        msg = (
            f"📈 *Trailing Stop Update* `{symbol}`\n"
            f"Peak price : `{_fmt_price(peak)}`\n"
            f"New SL     : `{_fmt_price(new_sl)}`\n"
            f"_SL digeser mengikuti harga._"
        )
        return self._send(msg)

    # ─── Performance Report ───────────────────────────────────────────────────
    def send_performance_report(self, stats: dict) -> bool:
        if not stats or stats.get("total", 0) == 0:
            return self._send("📊 Belum ada data performa (0 trade closed).")

        msg  = f"📊 *PERFORMANCE REPORT*\n"
        msg += f"{'═'*28}\n"
        msg += f"Total Trade  : `{stats['total']}`\n"
        msg += f"Win Rate     : `{stats['win_rate']}%`\n"
        msg += f"Total PnL    : `{stats['avg_pnl']:+.2f}% per trade`\n"
        msg += f"Avg Win      : `{stats['avg_win']:+.2f}%`\n"
        msg += f"Avg Loss     : `{stats['avg_loss']:+.2f}%`\n"
        msg += f"Profit Factor: `{stats['profit_factor']}x`\n"
        msg += f"Open signals : `{stats['open_count']}`\n"

        by_setup = stats.get("by_setup", {})
        if by_setup:
            msg += f"\n*Per Setup:*\n"
            for setup, data in sorted(by_setup.items(), key=lambda x: -x[1]["wr"])[:5]:
                msg += f"  `{setup:<20}` WR={data['wr']}% (n={data['n']})\n"

        msg += f"{'─'*28}\n"
        msg += f"_Meridian Signal Bot_"
        return self._send(msg)

    # ─── Startup ─────────────────────────────────────────────────────────────
    def send_startup(self) -> bool:
        ts = datetime.now().strftime("%d %b %Y %H:%M WIB")
        msg = (
            f"🤖 *MERIDIAN SIGNAL BOT v3.0 — AKTIF*\n"
            f"{'─'*30}\n"
            f"⏰ Waktu     : `{ts}`\n"
            f"🔁 Interval  : Setiap {config.SCAN_INTERVAL_SEC // 60} menit\n"
            f"🧠 AI Engine : DeepSeek\n"
            f"📡 Data      : Binance + CoinGecko + Macro\n"
            f"⚡ Min. Conf : 65/100\n"
            f"🔭 MTF       : 15M + 1H + 4H\n"
            f"📚 Lessons   : Aktif\n"
            f"🐋 Whale     : Aktif\n"
            f"{'─'*30}\n"
            f"Commands: /status /perf /scan /lessons /signals\n"
            f"_Bot siap memindai market._"
        )
        return self._send(msg)

    # ─── Error ───────────────────────────────────────────────────────────────
    def send_error(self, error: str) -> bool:
        msg = f"🚨 *BOT ERROR*\n```\n{error[:300]}\n```"
        return self._send(msg)

    # ─── Heartbeat ───────────────────────────────────────────────────────────
    def send_heartbeat(self, scan_count: int, signal_count: int) -> bool:
        ts = datetime.now().strftime("%H:%M WIB")
        msg = (
            f"💓 *Heartbeat* — {ts}\n"
            f"📡 Total Scan   : `{scan_count}` kali\n"
            f"📨 Total Sinyal : `{signal_count}` sinyal\n"
            f"_Bot berjalan normal._"
        )
        return self._send(msg)
