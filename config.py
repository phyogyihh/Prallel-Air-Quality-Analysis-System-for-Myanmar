"""
Configuration loader.
Loads environment variables from .env or DB_URl.env.
"""

import os

def load_env():
    candidates = [".env", "DB_URl.env", "../DB_URl.env"]
    for c in candidates:
        if os.path.exists(c):
            try:
                with open(c, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k = k.strip()
                            v = v.strip().strip('"').strip("'")
                            if k not in os.environ:
                                os.environ[k] = v
            except Exception:
                pass
            break

load_env()

SECRET_KEY = os.environ.get("SECRET_KEY", "airindx-flask-secret-key-senior-project-2026")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
WAQI_API_KEY = os.environ.get("WAQI_API_KEY", "")
