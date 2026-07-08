import os
import json
from db_handler import DBHandler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def load_json(filename):
    path = os.path.join(BASE_DIR, filename)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except:
                pass
    return None

def migrate():
    db = DBHandler()
    print("Starting migration to SQLite...")

    # 1. Migrate bot_state.json
    state = load_json("bot_state.json")
    if state:
        print("Migrating bot_state...")
        for k, v in state.items():
            db.set_state(k, v)

    # 2. Migrate signal_history.json
    signals = load_json("signal_history.json")
    if signals:
        print(f"Migrating {len(signals)} signals...")
        for sig in signals:
            db.insert_signal(sig)

    # 3. Migrate decision_log.json
    dlog = load_json("decision_log.json")
    if dlog and isinstance(dlog, list):
        print(f"Migrating {len(dlog)} decision logs...")
        for log in dlog:
            db.insert_log(log)

    print("Migration complete!")

if __name__ == "__main__":
    migrate()
