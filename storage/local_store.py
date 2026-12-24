"""
Local JSON Store - file-backed storage fallback.
Corresponds to LocalJsonStore.java in the Java project.
Provides offline persistence when Supabase is unavailable.
"""

import os
import json
import threading
from typing import List, Dict, Any, Optional

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
_lock = threading.RLock()


def ensure_data_dir():
    if not os.path.exists(DATA_DIR):
        os.makedirs(DATA_DIR, exist_ok=True)


def _get_table_path(table: str) -> str:
    ensure_data_dir()
    return os.path.join(DATA_DIR, f"{table}.json")


def load_table(table: str) -> List[Dict[str, Any]]:
    path = _get_table_path(table)
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_table(table: str, data: List[Dict[str, Any]]) -> bool:
    path = _get_table_path(table)
    with _lock:
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            return True
        except Exception:
            return False


def insert_row(table: str, row: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        data = load_table(table)
        max_id = max([r.get("id", 0) for r in data], default=0)
        row_copy = dict(row)
        if "id" not in row_copy or not row_copy["id"]:
            row_copy["id"] = max_id + 1
        data.append(row_copy)
        save_table(table, data)
        return row_copy


def find_one(table: str, key: str, value: Any) -> Optional[Dict[str, Any]]:
    data = load_table(table)
    val_str = str(value).lower()
    for row in data:
        if str(row.get(key, "")).lower() == val_str:
            return row
    return None
