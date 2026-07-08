#!/usr/bin/env python3
"""
CLI tool for controlling the Binance Futures Signal Bot.
Usage: python cli.py <command> [args...]
"""

import sys
import json
from datetime import datetime
from pathlib import Path

# Paths
BOT_DIR          = Path(__file__).parent
STATE_FILE       = BOT_DIR / "bot_state.json"
SIGNAL_HIST_FILE = BOT_DIR / "signal_history.json"
LESSONS_FILE     = BOT_DIR / "lessons.json"
WEIGHTS_FILE     = BOT_DIR / "signal_weights.json"
BLACKLIST_FILE   = BOT_DIR / "blacklist.json"
LOG_FILE         = BOT_DIR / "signal_bot.log"
DECISION_FILE    = BOT_DIR / "decision_log.json"

# ANSI colours
RESET   = "\033[0m"
BOLD    = "\033[1m"
DIM     = "\033[2m"
GREEN   = "\033[92m"
RED     = "\033[91m"
YELLOW  = "\033[93m"
CYAN    = "\033[96m"
MAGENTA = "\033[95m"
WHITE   = "\033[97m"
BLUE    = "\033[94m"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _load_json(path: Path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default if default is not None else {}
    except json.JSONDecodeError as e:
        _warn(f"JSON parse error in {path.name}: {e}")
        return default if default is not None else {}


def _save_json(path: Path, data):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    tmp.replace(path)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fmt_ts(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return ts[:16] if ts else "\u2014"


def _pnl_color(pnl) -> str:
    try:
        v = float(pnl)
        color = GREEN if v >= 0 else RED
        sign  = "+" if v >= 0 else ""
        return f"{color}{sign}{v:.2f}%{RESET}"
    except (TypeError, ValueError):
        return f"{DIM}\u2014{RESET}"


def _confidence_bar(conf, width=10) -> str:
    try:
        v = float(conf)
        filled = round(v / 100 * width)
        bar = "\u2588" * filled + "\u2591" * (width - filled)
        color = GREEN if v >= 70 else YELLOW if v >= 50 else RED
        return f"{color}{bar}{RESET} {v:.0f}%"
    except (TypeError, ValueError):
        return "\u2591" * width + " \u2014"


def _side_emoji(side: str) -> str:
    s = (side or "").upper()
    return "\U0001f7e2 LONG " if s == "LONG" else "\U0001f534 SHORT" if s == "SHORT" else "\u2b1c \u2014    "


def _outcome_badge(outcome: str) -> str:
    o = (outcome or "").upper()
    if o == "WIN":     return f"{GREEN}\u2705 WIN {RESET}"
    if o == "LOSS":    return f"{RED}\u274c LOSS{RESET}"
    if o == "OPEN":    return f"{CYAN}\U0001f535 OPEN{RESET}"
    if o == "SKIPPED": return f"{YELLOW}\u23ed  SKIP{RESET}"
    return f"{DIM}\u2754 {o or 'PENDING':5}{RESET}"


def _print_header(title: str, width: int = 72):
    border = "\u2550" * width
    print(f"\n{CYAN}\u2554{border}\u2557{RESET}")
    pad = (width - len(title)) // 2
    print(f"{CYAN}\u2551{RESET}{' ' * pad}{BOLD}{WHITE}{title}{RESET}{' ' * (width - pad - len(title))}{CYAN}\u2551{RESET}")
    print(f"{CYAN}\u255a{border}\u255d{RESET}")


def _print_section(title: str):
    print(f"\n{BLUE}\u250c{'\u2500' * (len(title) + 2)}\u2510{RESET}")
    print(f"{BLUE}\u2502{RESET} {BOLD}{title}{RESET} {BLUE}\u2502{RESET}")
    print(f"{BLUE}\u2514{'\u2500' * (len(title) + 2)}\u2518{RESET}")


def _divider(width: int = 72, char: str = "\u2500"):
    print(f"{DIM}{char * width}{RESET}")


def _warn(msg: str):
    print(f"{YELLOW}\u26a0  {msg}{RESET}", file=sys.stderr)


def _error(msg: str):
    print(f"{RED}\u2716  {msg}{RESET}", file=sys.stderr)


def _ok(msg: str):
    print(f"{GREEN}\u2714  {msg}{RESET}")


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def cmd_status():
    """Show bot_state.json + summary from signal_history.json."""
    _print_header("\U0001f4ca  BOT STATUS DASHBOARD")

    state   = _load_json(STATE_FILE)
    signals = _load_json(SIGNAL_HIST_FILE, default=[])

    _print_section("\U0001f916  Bot State")
    if not state:
        print(f"  {DIM}No bot_state.json found \u2014 bot may not have run yet.{RESET}")
    else:
        kv = [
            ("Mode",           state.get("mode", "\u2014")),
            ("Running",        "\u2705 Yes" if state.get("running") else "\u274c No"),
            ("Last Scan",      _fmt_ts(state.get("last_scan", ""))),
            ("Last Signal",    _fmt_ts(state.get("last_signal_time", ""))),
            ("Open Positions", state.get("open_positions", 0)),
            ("Market Phase",   state.get("market_phase", "\u2014")),
            ("BTC Trend",      state.get("btc_trend", "\u2014")),
            ("Signals Today",  state.get("signals_today", 0)),
            ("Version",        state.get("version", "\u2014")),
        ]
        for k, v in kv:
            print(f"  {CYAN}{k:<18}{RESET} {WHITE}{v}{RESET}")

    _print_section("\U0001f4c8  Signal Summary")
    if not signals:
        print(f"  {DIM}No signals recorded yet.{RESET}")
    else:
        total  = len(signals)
        open_s = [s for s in signals if str(s.get("outcome", "")).upper() in ("OPEN", "", "PENDING")]
        closed = [s for s in signals if str(s.get("outcome", "")).upper() in ("WIN", "LOSS")]
        wins   = [s for s in closed  if str(s.get("outcome", "")).upper() == "WIN"]
        losses = [s for s in closed  if str(s.get("outcome", "")).upper() == "LOSS"]
        wr     = (len(wins) / len(closed) * 100) if closed else 0.0

        def _avg(lst):
            vals = []
            for s in lst:
                try: vals.append(float(s.get("pnl", 0)))
                except (TypeError, ValueError): pass
            return (sum(vals) / len(vals)) if vals else 0.0

        gp = sum(float(s.get("pnl", 0)) for s in wins   if s.get("pnl") is not None)
        gl = abs(sum(float(s.get("pnl", 0)) for s in losses if s.get("pnl") is not None))
        pf = (gp / gl) if gl > 0 else float("inf")

        rows = [
            ("Total Signals",   f"{total}"),
            ("Open",            f"{CYAN}{len(open_s)}{RESET}"),
            ("Closed",          f"{len(closed)} ({len(wins)}W / {len(losses)}L)"),
            ("Win Rate",        f"{GREEN if wr>=50 else RED}{wr:.1f}%{RESET}"),
            ("Avg Win PnL",     _pnl_color(_avg(wins))),
            ("Avg Loss PnL",    _pnl_color(_avg(losses))),
            ("Profit Factor",   f"{GREEN if pf>=1 else RED}{pf:.2f}{RESET}" if pf != float("inf") else f"{GREEN}\u221e{RESET}"),
        ]
        for k, v in rows:
            print(f"  {CYAN}{k:<18}{RESET} {v}")

    if signals:
        _print_section("\U0001f550  Last 3 Signals")
        for sig in reversed(signals[-3:]):
            sym  = sig.get("symbol", "?")
            side = _side_emoji(sig.get("side", ""))
            ts   = _fmt_ts(sig.get("timestamp", ""))
            out  = _outcome_badge(sig.get("outcome", ""))
            pnl  = _pnl_color(sig.get("pnl"))
            ep   = sig.get("entry_price", "\u2014")
            print(f"  {side} {BOLD}{sym:<12}{RESET} {ts}  {out}  PnL:{pnl}  Entry:{ep}")
    print()


def cmd_signals(filter_arg: str = "all", n_arg: str = "20"):
    """List signals from signal_history.json."""
    try:
        n = int(n_arg)
    except ValueError:
        n = 20

    signals = _load_json(SIGNAL_HIST_FILE, default=[])
    filt = filter_arg.lower() if filter_arg else "all"

    if filt == "open":
        signals = [s for s in signals if str(s.get("outcome", "")).upper() in ("OPEN", "", "PENDING")]
    elif filt == "closed":
        signals = [s for s in signals if str(s.get("outcome", "")).upper() in ("WIN", "LOSS")]

    signals = signals[-n:]
    _print_header(f"\U0001f4cb  SIGNALS \u2014 {filt.upper()} (last {len(signals)})")

    if not signals:
        print(f"\n  {DIM}No signals found.{RESET}\n")
        return

    _divider()
    print(
        f"  {'#':<4} {'TS':>8} {'SYMBOL':<11} {'SIDE':>7} "
        f"{'ENTRY':>10} {'TP':>10} {'SL':>10} {'CONF':>7} {'OUTCOME':>8} {'PNL':>8}"
    )
    _divider()

    def _fp(v):
        try: return f"{float(v):,.4f}"
        except (TypeError, ValueError): return str(v) if v else "\u2014"

    for i, sig in enumerate(signals, 1):
        print(
            f"  {i:<4} {_fmt_ts(sig.get('timestamp', '')):>8} "
            f"{BOLD}{sig.get('symbol','?'):<11}{RESET} "
            f"{_side_emoji(sig.get('side',''))} "
            f"{_fp(sig.get('entry_price')):>10} "
            f"{_fp(sig.get('tp_price')):>10} "
            f"{_fp(sig.get('sl_price')):>10} "
            f"{sig.get('confidence', 0):>5.0f}%  "
            f"{_outcome_badge(sig.get('outcome',''))} "
            f"{_pnl_color(sig.get('pnl')):>8}"
        )

    _divider()
    print(f"  {DIM}Showing {len(signals)} signal(s) \u00b7 filter={filt}{RESET}\n")


def _streaks(closed: list):
    max_w = max_l = cur_w = cur_l = 0
    for s in closed:
        if str(s.get("outcome", "")).upper() == "WIN":
            cur_w += 1; cur_l = 0
        else:
            cur_l += 1; cur_w = 0
        max_w = max(max_w, cur_w)
        max_l = max(max_l, cur_l)
    return max_w, max_l


def cmd_performance(n_arg: str = "all"):
    """Show win rate, avg PnL, profit factor."""
    signals = _load_json(SIGNAL_HIST_FILE, default=[])
    try:
        n = int(n_arg); signals = signals[-n:]; label = f"last {n}"
    except (ValueError, TypeError):
        label = "all"

    _print_header(f"\U0001f3c6  PERFORMANCE REPORT ({label})")
    closed = [s for s in signals if str(s.get("outcome", "")).upper() in ("WIN", "LOSS")]
    if not closed:
        print(f"\n  {DIM}No closed trades to analyse.{RESET}\n")
        return

    wins   = [s for s in closed if str(s.get("outcome", "")).upper() == "WIN"]
    losses = [s for s in closed if str(s.get("outcome", "")).upper() == "LOSS"]

    def _pnls(lst):
        out = []
        for s in lst:
            try: out.append(float(s["pnl"]))
            except (KeyError, TypeError, ValueError): pass
        return out

    wp = _pnls(wins); lp = _pnls(losses); ap = wp + lp
    wr       = len(wins) / len(closed) * 100
    avg_win  = sum(wp) / len(wp) if wp else 0
    avg_loss = sum(lp) / len(lp) if lp else 0
    gp       = sum(p for p in wp if p > 0)
    gl       = abs(sum(p for p in lp if p < 0))
    pf       = gp / gl if gl > 0 else float("inf")
    net      = sum(ap)
    best     = max(wp, default=0)
    worst    = min(lp, default=0)
    sw, sl   = _streaks(closed)

    wr_filled = round(wr / 100 * 40)
    wr_bar    = f"{GREEN}{'\u2588' * wr_filled}{RED}{'\u2591' * (40 - wr_filled)}{RESET}"

    _print_section("\U0001f4ca  Core Metrics")
    for k, v in [
        ("Closed Trades",   f"{len(closed)}  ({len(wins)}W / {len(losses)}L)"),
        ("Win Rate",        f"{GREEN if wr>=50 else RED}{wr:.1f}%{RESET}"),
        ("Win Rate Bar",    wr_bar),
        ("Avg Win  PnL",    _pnl_color(avg_win)),
        ("Avg Loss PnL",    _pnl_color(avg_loss)),
        ("Profit Factor",   f"{GREEN}{pf:.2f}{RESET}" if pf != float("inf") else f"{GREEN}\u221e{RESET}"),
        ("Net PnL (sum)",   _pnl_color(net)),
        ("Best Trade",      _pnl_color(best)),
        ("Worst Trade",     _pnl_color(worst)),
        ("Max Win Streak",  f"{GREEN}{sw}{RESET}"),
        ("Max Loss Streak", f"{RED}{sl}{RESET}"),
    ]:
        print(f"  {CYAN}{k:<18}{RESET} {v}")

    _print_section("\u21d5\ufe0f   By Direction")
    for side_label in ("LONG", "SHORT"):
        st   = [s for s in closed if str(s.get("side", "")).upper() == side_label]
        sw_  = [s for s in st     if str(s.get("outcome", "")).upper() == "WIN"]
        swr  = (len(sw_) / len(st) * 100) if st else 0
        col  = GREEN if swr >= 50 else RED
        em   = "\U0001f7e2" if side_label == "LONG" else "\U0001f534"
        print(f"  {em} {side_label:<6}  trades={len(st):>3}  wr={col}{swr:.1f}%{RESET}")

    setups: dict = {}
    for s in closed:
        st = s.get("setup_type") or s.get("pattern") or "unknown"
        setups.setdefault(st, {"total": 0, "wins": 0})
        setups[st]["total"] += 1
        if str(s.get("outcome", "")).upper() == "WIN":
            setups[st]["wins"] += 1

    if setups:
        _print_section("\U0001f527  By Setup Type")
        for st, data in sorted(setups.items(), key=lambda x: -x[1]["total"]):
            swr  = data["wins"] / data["total"] * 100
            col  = GREEN if swr >= 50 else RED
            print(f"  {CYAN}{st:<22}{RESET} n={data['total']:>3}  wr={col}{swr:.0f}%{RESET}  {_confidence_bar(swr, 8)}")
    print()


def cmd_lessons(n_arg: str = "10"):
    """Show lessons from lessons.json."""
    try:
        n = int(n_arg)
    except ValueError:
        n = 10

    data = _load_json(LESSONS_FILE, default=[])
    lessons = data.get("lessons", list(data.values())) if isinstance(data, dict) else data
    lessons = lessons[-n:]
    _print_header(f"\U0001f4da  LESSONS LEARNED (last {len(lessons)})")

    if not lessons:
        print(f"\n  {DIM}No lessons recorded yet.{RESET}\n")
        return

    for i, lesson in enumerate(lessons, 1):
        if isinstance(lesson, dict):
            ts       = _fmt_ts(lesson.get("timestamp", ""))
            sym      = lesson.get("symbol", "")
            category = lesson.get("category", "general")
            text     = lesson.get("lesson") or lesson.get("text") or lesson.get("content") or str(lesson)
            badge    = _outcome_badge(lesson.get("outcome", "")) if lesson.get("outcome") else ""
        else:
            ts = category = sym = badge = ""
            text = str(lesson)

        print(f"\n  {CYAN}#{i:<3}{RESET} {BOLD}{category.upper():<15}{RESET} {ts}  {sym}  {badge}")
        words = text.split()
        line  = "       "
        for w in words:
            if len(line) + len(w) + 1 > 72:
                print(line)
                line = "       " + w + " "
            else:
                line += w + " "
        if line.strip():
            print(line)
    print()


def cmd_weights():
    """Show signal_weights.json with visual bars."""
    data = _load_json(WEIGHTS_FILE, default={})
    _print_header("\u2696\ufe0f   SIGNAL WEIGHTS")

    if not data:
        print(f"\n  {DIM}signal_weights.json not found or empty.{RESET}\n")
        return

    def _render(obj, indent=0):
        pad = "  " * indent
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    print(f"{pad}  {CYAN}{k}{RESET}:")
                    _render(v, indent + 1)
                else:
                    extra = ""
                    try:
                        fv = float(v)
                        bw = min(int(abs(fv) * 20), 40)
                        col = GREEN if fv >= 0 else RED
                        extra = f"  {col}{'\u25b0' * bw}{RESET}"
                    except (TypeError, ValueError):
                        pass
                    print(f"{pad}  {CYAN}{k:<28}{RESET} {BOLD}{v}{RESET}{extra}")
        elif isinstance(obj, list):
            for item in obj:
                _render(item, indent)
        else:
            print(f"{pad}  {obj}")

    _render(data)
    print()


def cmd_blacklist(action: str = "list", symbol: str = ""):
    """Manage blacklist.json."""
    data = _load_json(BLACKLIST_FILE, default={"symbols": [], "updated": ""})
    if isinstance(data, list):
        data = {"symbols": data, "updated": ""}
    symbols = data.get("symbols", [])

    if action == "add":
        if not symbol:
            _error("Usage: cli.py blacklist add SYMBOL")
            return
        sym = symbol.upper().strip()
        if sym in symbols:
            _warn(f"{sym} is already in the blacklist.")
        else:
            symbols.append(sym)
            data["symbols"] = symbols
            data["updated"] = _now()
            _save_json(BLACKLIST_FILE, data)
            _ok(f"Added {sym} to blacklist ({len(symbols)} total).")

    elif action == "remove":
        sym = symbol.upper().strip()
        if sym not in symbols:
            _warn(f"{sym} not found in blacklist.")
        else:
            symbols.remove(sym)
            data["symbols"] = symbols
            data["updated"] = _now()
            _save_json(BLACKLIST_FILE, data)
            _ok(f"Removed {sym} from blacklist ({len(symbols)} remaining).")

    elif action == "list":
        _print_header("\U0001f6ab  BLACKLIST")
        if not symbols:
            print(f"\n  {DIM}Blacklist is empty.{RESET}\n")
            return
        print(f"\n  {DIM}Last updated: {data.get('updated','\u2014')} \u00b7 {len(symbols)} symbol(s){RESET}\n")
        for i, sym in enumerate(sorted(symbols), 1):
            end = "\n" if i % 4 == 0 else ""
            print(f"  {RED}\u26d4 {sym:<14}{RESET}", end=end)
        print("\n")
    else:
        _error(f"Unknown blacklist action: {action}. Use 'add', 'remove', or 'list'.")


def cmd_log(n_arg: str = "50"):
    """Tail last N lines of signal_bot.log."""
    try:
        n = int(n_arg)
    except ValueError:
        n = 50

    _print_header(f"\U0001f4c4  LOG \u2014 last {n} lines")
    if not LOG_FILE.exists():
        print(f"\n  {DIM}Log file not found: {LOG_FILE}{RESET}\n")
        return

    with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    lines = lines[-n:]
    lvl_colors = {"ERROR": RED, "CRITICAL": RED, "WARNING": YELLOW, "WARN": YELLOW, "INFO": WHITE, "DEBUG": DIM}
    print()
    for line in lines:
        line  = line.rstrip()
        color = DIM
        for lvl, col in lvl_colors.items():
            if f" {lvl} " in line or f"[{lvl}]" in line or f":{lvl}:" in line:
                color = col; break
        print(f"  {color}{line}{RESET}")
    print(f"\n  {DIM}\u2014 EOF \u00b7 {len(lines)} lines from {LOG_FILE.name} \u2014{RESET}\n")


def cmd_decisions(n_arg: str = "10"):
    """Show last N decisions from decision_log.json."""
    try:
        n = int(n_arg)
    except ValueError:
        n = 10

    data    = _load_json(DECISION_FILE, default=[])
    entries = data.get("decisions", []) if isinstance(data, dict) else data
    entries = entries[-n:]
    _print_header(f"\U0001f9e0  DECISION LOG (last {len(entries)})")

    if not entries:
        print(f"\n  {DIM}No decisions logged yet.{RESET}\n")
        return

    icons = {
        "SEND": f"{GREEN}\U0001f4e4 SEND{RESET}",
        "SKIP": f"{YELLOW}\u23ed  SKIP{RESET}",
        "HOLD": f"{BLUE}\u23f8  HOLD{RESET}",
    }
    _divider()
    for entry in entries:
        dtype  = str(entry.get("type", "")).upper()
        icon   = icons.get(dtype, f"{DIM}\u2754 {dtype}{RESET}")
        sym    = entry.get("symbol", "?")
        ts     = _fmt_ts(entry.get("timestamp", ""))
        conf   = entry.get("confidence", 0)
        phase  = entry.get("market_phase", "\u2014")
        setup  = entry.get("setup_type", "\u2014")
        reason = entry.get("reasoning", "") or entry.get("reason", "")
        reason = (reason[:80] + "\u2026") if len(reason) > 80 else reason
        kf     = entry.get("key_factors", [])
        kfs    = ", ".join(str(f) for f in kf[:4]) if kf else "\u2014"

        print(f"\n  {icon}  {BOLD}{sym:<12}{RESET} {ts}  conf={_confidence_bar(conf, 8)}")
        print(f"  {'':6}phase={MAGENTA}{phase:<12}{RESET}  setup={CYAN}{setup}{RESET}")
        if reason:
            print(f"  {'':6}{DIM}reason: {reason}{RESET}")
        if kf:
            print(f"  {'':6}{DIM}factors: {kfs}{RESET}")
        if entry.get("outcome"):
            print(f"  {'':6}outcome: {_outcome_badge(entry.get('outcome'))}  pnl: {_pnl_color(entry.get('pnl'))}")
        _divider()
    print()


# --------------------------------------------------------------------------- #
# Help & Dispatch
# --------------------------------------------------------------------------- #

USAGE = f"""
{CYAN}\u2554{'\u2550' * 70}\u2557
\u2551         \U0001f916  Binance Futures Signal Bot \u2014 CLI Control Panel          \u2551
\u255a{'\u2550' * 70}\u255d{RESET}

{BOLD}Usage:{RESET}  python cli.py {CYAN}<command>{RESET} [args...]

{BOLD}Commands:{RESET}

  {GREEN}status{RESET}
      Show bot state and signal summary dashboard.

  {GREEN}signals{RESET} [{CYAN}open{RESET}|{CYAN}closed{RESET}] [{CYAN}N{RESET}]
      List last N signals (default 20). Filter: open / closed.

  {GREEN}performance{RESET} [{CYAN}N{RESET}]
      Win rate, avg PnL, profit factor for last N closed trades.

  {GREEN}lessons{RESET} [{CYAN}N{RESET}]
      Show last N lessons from lessons.json (default 10).

  {GREEN}weights{RESET}
      Display signal_weights.json with visual bars.

  {GREEN}blacklist add{RESET} {CYAN}SYMBOL{RESET}
      Add a symbol to the blacklist.

  {GREEN}blacklist list{RESET}
      List all blacklisted symbols.

  {GREEN}blacklist remove{RESET} {CYAN}SYMBOL{RESET}
      Remove a symbol from the blacklist.

  {GREEN}log{RESET} [{CYAN}N{RESET}]
      Tail last N lines of signal_bot.log (default 50).

  {GREEN}decisions{RESET} [{CYAN}N{RESET}]
      Show last N AI decisions from decision_log.json (default 10).

{DIM}Bot directory: {BOT_DIR}{RESET}
"""


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return

    cmd = args[0].lower()

    if cmd == "status":
        cmd_status()
    elif cmd == "signals":
        filt = args[1] if len(args) > 1 else "all"
        n    = args[2] if len(args) > 2 else "20"
        if filt.isdigit():
            n, filt = filt, "all"
        cmd_signals(filt, n)
    elif cmd == "performance":
        cmd_performance(args[1] if len(args) > 1 else "all")
    elif cmd == "lessons":
        cmd_lessons(args[1] if len(args) > 1 else "10")
    elif cmd == "weights":
        cmd_weights()
    elif cmd == "blacklist":
        action = args[1].lower() if len(args) > 1 else "list"
        symbol = args[2].upper() if len(args) > 2 else ""
        cmd_blacklist(action, symbol)
    elif cmd == "log":
        cmd_log(args[1] if len(args) > 1 else "50")
    elif cmd == "decisions":
        cmd_decisions(args[1] if len(args) > 1 else "10")
    else:
        _error(f"Unknown command: '{cmd}'")
        print(USAGE)
        sys.exit(1)


if __name__ == "__main__":
    main()