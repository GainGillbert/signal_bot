import json
import re
from bs4 import BeautifulSoup
from datetime import datetime, timezone
import time

def parse_price(val):
    if not val: return None
    # If it's a range like 61000-61500, we'll just take the average or just store the range in entry_zone
    val = val.replace(',', '').replace('$', '').strip()
    if '-' in val:
        parts = val.split('-')
        try:
            return (float(parts[0]) + float(parts[1])) / 2.0
        except:
            return None
    try:
        return float(val)
    except:
        return None

def parse_html():
    with open('messages.html', 'r', encoding='utf-8') as f:
        html = f.read()

    soup = BeautifulSoup(html, 'html.parser')
    messages = soup.find_all('div', class_='message')

    signals = []
    
    for msg in messages:
        text_div = msg.find('div', class_='text')
        if not text_div:
            continue
            
        text = text_div.get_text(separator='\n')
        
        # Check if it's a signal
        if ("MERIDIAN HIVEMIND SIGNAL" in text or ("LONG" in text and "Stop Loss" in text) or ("SHORT" in text and "Stop Loss" in text)):
            # Parse Date
            date_div = msg.find('div', class_='date')
            timestamp = datetime.now(timezone.utc).isoformat()
            if date_div and 'title' in date_div.attrs:
                date_str = date_div['title']
                try:
                    dt = datetime.strptime(date_str[:19], "%d.%m.%Y %H:%M:%S")
                    timestamp = dt.replace(tzinfo=timezone.utc).isoformat()
                except:
                    pass

            signal = {
                "id": f"recover_{int(time.time())}_{len(signals)}",
                "timestamp": timestamp,
                "status": "CLOSED",
                "outcome": "UNKNOWN",
                "pnl_pct": 0,
                "trailing_stop_active": False,
                "candles_held": 0
            }

            # Format 1: 🟢 LONG  [BUY]\nPair    : BTC/USDT
            action_match_1 = re.search(r'(LONG|SHORT)\s+\[.*?\]\nPair\s+:\s+([A-Z0-9/]+)', text)
            if action_match_1:
                signal['action'] = action_match_1.group(1)
                signal['symbol'] = action_match_1.group(2).replace('/', '')
                setup_match = re.search(r'Mode\s+:\s+.*?\s+(.*?)\s+\(Score', text)
                if setup_match: signal['setup_type'] = setup_match.group(1).strip()
                
                entry_match = re.search(r'Entry\s+:\s+([\d,\.]+)', text)
                if entry_match:
                    signal['entry_zone'] = entry_match.group(1)
                    signal['entry_price'] = parse_price(entry_match.group(1))

                sl_match = re.search(r'Stop Loss\s+:\s+([$\d,\.]+)', text)
                if sl_match: signal['stop_loss'] = parse_price(sl_match.group(1))
                tp1_match = re.search(r'TP1\s+:\s+([$\d,\.]+)', text)
                if tp1_match: signal['tp1'] = parse_price(tp1_match.group(1))
                tp2_match = re.search(r'TP2\s+:\s+([$\d,\.]+)', text)
                if tp2_match: signal['tp2'] = parse_price(tp2_match.group(1))
                conf_match = re.search(r'CONFIDENCE:\s+(\d+)%', text)
                if conf_match: signal['confidence'] = int(conf_match.group(1))

            else:
                # Format 2: 🟢 LONG BTCUSDT
                action_match_2 = re.search(r'(LONG|SHORT)\s+([A-Z0-9]+)', text)
                if action_match_2:
                    signal['action'] = action_match_2.group(1)
                    signal['symbol'] = action_match_2.group(2)

                    setup_match = re.search(r'Setup:\s+([A-Z_]+)', text)
                    if setup_match: signal['setup_type'] = setup_match.group(1)

                    conf_match = re.search(r'Confidence:\s+.*?(\d+)/100', text)
                    if conf_match: signal['confidence'] = int(conf_match.group(1))

                    entry_match = re.search(r'Entry Zone\s+:\s+([\d,\.-]+)', text)
                    if entry_match:
                        signal['entry_zone'] = entry_match.group(1)
                        signal['entry_price'] = parse_price(entry_match.group(1))

                    sl_match = re.search(r'Stop Loss\s+:\s+([$\d,\.]+)', text)
                    if sl_match: signal['stop_loss'] = parse_price(sl_match.group(1))
                    
                    tp1_match = re.search(r'Take Profit 1\s+:\s+([$\d,\.]+)', text)
                    if tp1_match: signal['tp1'] = parse_price(tp1_match.group(1))
                    tp2_match = re.search(r'Take Profit 2\s+:\s+([$\d,\.]+)', text)
                    if tp2_match: signal['tp2'] = parse_price(tp2_match.group(1))
                    tp3_match = re.search(r'Take Profit 3\s+:\s+([$\d,\.]+)', text)
                    if tp3_match: signal['tp3'] = parse_price(tp3_match.group(1))

            if 'symbol' in signal:
                signals.append(signal)

    with open('signal_history.json', 'w', encoding='utf-8') as f:
        json.dump(signals, f, indent=2, ensure_ascii=False)
        
    print(f"Recovered {len(signals)} signals!")

if __name__ == '__main__':
    parse_html()
