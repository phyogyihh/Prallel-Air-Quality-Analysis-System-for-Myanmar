"""
Authentication and Role-Based Access Control.
Corresponds to AuthService.java in the Java project.
Compatible with SHA-256 salted hashes used in the original database.
"""

import os
import hashlib
import secrets
from typing import Dict, Any, Optional
from storage import db


def hash_password(password: str, salt: str) -> str:
    """Computes SHA-256(salt + password) matching Java's AuthService.hashPassword()."""
    md = hashlib.sha256()
    md.update(salt.encode("utf-8"))
    md.update(password.encode("utf-8"))
    return md.hexdigest()


def generate_salt() -> str:
    """Generates 16-byte random hex salt matching Java's SecureRandom."""
    return secrets.token_hex(16)


def register_user(username: str, email: str, password: str, role: str = "user") -> Dict[str, Any]:
    """Register a new user account."""
    if not username or not username.strip():
        return {"ok": False, "error": "Username is required"}
    if not email or "@" not in email:
        return {"ok": False, "error": "Valid email is required"}
    if not password or len(password) < 6:
        return {"ok": False, "error": "Password must be at least 6 characters"}

    clean_email = email.strip().lower()
    existing = db.find_user_by_email(clean_email)
    if existing:
        return {"ok": False, "error": "An account with this email already exists"}

    salt = generate_salt()
    pwd_hash = hash_password(password, salt)

    user_data = {
        "username": username.strip(),
        "email": clean_email,
        "password_hash": pwd_hash,
        "salt": salt,
        "role": role
    }

    inserted = db.insert_row("users", user_data)
    return {"ok": True, "user": inserted}


def authenticate_user(email: str, password: str) -> Dict[str, Any]:
    """Authenticates user with email and password."""
    if not email or not password:
        return {"ok": False, "error": "Email and password are required"}

    clean_email = email.strip().lower()
    user = db.find_user_by_email(clean_email)
    if not user:
        return {"ok": False, "error": "No account found with this email"}

    stored_hash = user.get("password_hash")
    salt = user.get("salt", "")

    if hash_password(password, salt) != stored_hash:
        return {"ok": False, "error": "Incorrect password"}

    return {
        "ok": True,
        "username": user.get("username", "User"),
        "email": user.get("email"),
        "role": user.get("role", "user")
    }
