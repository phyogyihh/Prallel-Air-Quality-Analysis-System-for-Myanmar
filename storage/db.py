"""
Unified database gateway for Supabase PostgREST with transparent LocalJsonStore fallback.
Corresponds to SupabaseClient.java and LocalJsonStore.java.
"""

import os
import requests
from typing import List, Dict, Any, Optional
from storage import local_store

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")

_use_local_fallback = False
_tested_connection = False


def _get_headers() -> Dict[str, str]:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json"
    }


def is_supabase_enabled() -> bool:
    global _use_local_fallback, _tested_connection
    if not SUPABASE_URL or not SUPABASE_KEY:
        return False
    if _use_local_fallback:
        return False
    if not _tested_connection:
        try:
            # Quick probe
            res = requests.get(f"{SUPABASE_URL}/rest/v1/datasets?select=id&limit=1",
                               headers=_get_headers(), timeout=3)
            if res.status_code not in (200, 206):
                _use_local_fallback = True
            _tested_connection = True
        except Exception:
            _use_local_fallback = True
            _tested_connection = True
    return not _use_local_fallback


def select_rows(table: str, query_params: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """Select rows from table (Supabase or Local JSON fallback)."""
    if is_supabase_enabled():
        try:
            url = f"{SUPABASE_URL}/rest/v1/{table}"
            resp = requests.get(url, headers=_get_headers(), params=query_params or {}, timeout=6)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
    # Fallback
    return local_store.load_table(table)


def insert_row(table: str, row: Dict[str, Any]) -> Dict[str, Any]:
    """Insert a single row into table (Supabase or Local JSON fallback)."""
    if is_supabase_enabled():
        try:
            url = f"{SUPABASE_URL}/rest/v1/{table}"
            headers = _get_headers()
            headers["Prefer"] = "return=representation"
            resp = requests.post(url, json=row, headers=headers, timeout=6)
            if resp.status_code in (200, 201):
                data = resp.json()
                if isinstance(data, list) and len(data) > 0:
                    return data[0]
                return row
        except Exception:
            pass
    # Fallback
    return local_store.insert_row(table, row)


def insert_rows(table: str, rows: List[Dict[str, Any]]) -> bool:
    """Insert multiple rows into table."""
    if is_supabase_enabled():
        try:
            url = f"{SUPABASE_URL}/rest/v1/{table}"
            resp = requests.post(url, json=rows, headers=_get_headers(), timeout=10)
            if resp.status_code in (200, 201):
                return True
        except Exception:
            pass
    # Fallback
    for r in rows:
        local_store.insert_row(table, r)
    return True


def find_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Lookup user by email (case-insensitive)."""
    clean_email = email.strip().lower()
    if is_supabase_enabled():
        try:
            url = f"{SUPABASE_URL}/rest/v1/users?email=ilike.{clean_email}&limit=1"
            resp = requests.get(url, headers=_get_headers(), timeout=5)
            if resp.status_code == 200:
                users = resp.json()
                if users:
                    return users[0]
        except Exception:
            pass
    return local_store.find_one("users", "email", clean_email)
