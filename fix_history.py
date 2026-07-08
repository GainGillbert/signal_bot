import json
import re
from bs4 import BeautifulSoup

def fix_history():
    with open('messages.html', 'r', encoding='utf-8') as f:
        html = f.read()

    soup = BeautifulSoup(html, 'html.parser')
    messages = soup.find_all('div', class_='message')

    with open('signal_history.json', 'r', encoding='utf-8') as f:
        signals = json.load(f)

    # First, let's grab all closing events
    closing_events = []
    for msg in messages:
        text_div = msg.find('div', class_='text')
        if not text_div: continue
        text = text_div.get_text(separator='\n')
        
        if "[SIGNAL CLOSED]" in text:
            # ✅ [SIGNAL CLOSED] VANRYUSDT
            symbol_match = re.search(r'\[SIGNAL CLOSED\]\s*([A-Z0-9]+)', text)
            status_match = re.search(r'Status\s*:\s*([A-Z_]+)', text)
            outcome_match = re.search(r'Outcome\s*:\s*([A-Z]+)', text)
            pnl_match = re.search(r'P&L\s*:\s*([\+\-\d\.]+)', text)
            
            if symbol_match and outcome_match and pnl_match:
                closing_events.append({
                    "symbol": symbol_match.group(1),
                    "status": status_match.group(1) if status_match else "CLOSED",
                    "outcome": outcome_match.group(1),
                    "pnl_pct": float(pnl_match.group(1))
                })

    signals_reversed = list(reversed(signals))
    
    for event in reversed(closing_events):
        for s in signals_reversed:
            if s['symbol'] == event['symbol'] and s['outcome'] == 'UNKNOWN':
                s['status'] = event['status']
                s['outcome'] = event['outcome']
                s['pnl_pct'] = event['pnl_pct']
                break
                
    signals = list(reversed(signals_reversed))
    
    with open('signal_history.json', 'w', encoding='utf-8') as f:
        json.dump(signals, f, indent=2)
        
    print(f"Fixed {len(closing_events)} signals with actual PnL!")

if __name__ == '__main__':
    fix_history()
