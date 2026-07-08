import json

def filter_history():
    with open('signal_history.json', 'r', encoding='utf-8') as f:
        signals = json.load(f)
        
    filtered_signals = [s for s in signals if not s.get('id', '').startswith('recover_')]
    
    with open('signal_history.json', 'w', encoding='utf-8') as f:
        json.dump(filtered_signals, f, indent=2)
        
    print(f"Kept {len(filtered_signals)} live signals, removed recovery history.")

if __name__ == '__main__':
    filter_history()
