import re

with open("decision_log.py", "r", encoding="utf-8") as f:
    code = f.read()

# Add DBHandler import
code = re.sub(
    r"from typing import Any, Dict, List, Optional\nimport os",
    "from typing import Any, Dict, List, Optional\nimport os\nfrom db_handler import DBHandler",
    code
)

# Update __init__
code = re.sub(
    r"def __init__\(self, log_path: \"str \| Path\" = \"decision_log\.json\"\):\n\s+self\.path = Path\(log_path\)\n\s+self\._entries: List\[Dict\[str, Any\]\] = \[\]\n\s+self\._load\(\)",
    "def __init__(self, db: DBHandler = None):\n        self.db = db if db else DBHandler()",
    code
)

# Remove _load, _save, _rotate, _find methods
code = re.sub(
    r"def _load\(self\) -> None:.*?def _utc_now",
    "def _utc_now",
    code, flags=re.DOTALL
)
code = re.sub(
    r"def _rotate\(self\) -> None:.*?def _find.*?return None",
    "",
    code, flags=re.DOTALL
)

# Update log_signal
code = re.sub(
    r"self\._entries\.append\(entry\)\n\s+self\._rotate\(\)\n\s+self\._save\(\)",
    "self.db.insert_log(entry)",
    code
)

# Update log_skip
code = re.sub(
    r"self\._entries\.append\(entry\)\n\s+self\._rotate\(\)\n\s+self\._save\(\)",
    "self.db.insert_log(entry)",
    code
)

# Update log_hold
code = re.sub(
    r"self\._entries\.append\(entry\)\n\s+self\._rotate\(\)\n\s+self\._save\(\)",
    "self.db.insert_log(entry)",
    code
)

with open("decision_log.py", "w", encoding="utf-8") as f:
    f.write(code)
