import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, '.')

from signal_tracker import SignalTracker
from signal_weights import SignalWeightEngine
from lesson_engine import LessonEngine
from strategy_library import get_applicable_strategies
from state_manager import StateManager

print('[1] SignalTracker...')
t = SignalTracker()
open_c = len(t.get_open_signals())
print(f'  OK. Open signals: {open_c}')

print('[2] SignalWeightEngine...')
w = SignalWeightEngine()
sw_keys = list(w.weights['setup_weights'].keys())
print(f'  OK. Setups tracked: {sw_keys}')

print('[3] LessonEngine...')
l = LessonEngine()
ls = l.get_lessons_for_prompt()
print(f'  OK. Lessons tersimpan: {ls["count"]}')

print('[4] StrategyLibrary...')
strats = get_applicable_strategies('TRENDING_BULL', 'BULL_MARKET_STRONG', 30)
names = [s.name for s in strats]
print(f'  OK. Strategi applicable: {names}')

print('[5] StateManager...')
sm = StateManager()
sc = sm.get('scan_count', 0)
print(f'  OK. Scan sebelumnya: {sc}')

print()
print('ALL SYSTEMS OK — Bot sepenuhnya siap!')
