"""Session-scoped authentication helpers for the Streamlit prototype."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path

import streamlit as st

AUTH_USERS_KEY = "_auth_users"
AUTH_USER_KEY = "_auth_user"
AUTH_REMEMBERED_EMAIL_KEY = "_auth_remembered_email"
BASE_DIR = Path(__file__).resolve().parent
AUTH_STORE_PATH = Path(os.getenv("AUTH_USERS_PATH", str(BASE_DIR / "auth_users.json")))
PASSWORD_ITERATIONS = 240_000
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
ROLES = ("Teacher", "Staff", "Administrator", "Analyst")


@dataclass(frozen=True)
class AuthUser:
    """Minimal identity used by the application after sign-in."""

    full_name: str
    email: str
    role: str


def normalize_email(email: str) -> str:
    """Normalize user emails for case-insensitive lookup."""
    return email.strip().lower()


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    """Return a salted PBKDF2 password digest and its encoded salt."""
    salt_bytes = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        PASSWORD_ITERATIONS,
    )
    return (
        base64.urlsafe_b64encode(digest).decode("ascii"),
        base64.urlsafe_b64encode(salt_bytes).decode("ascii"),
    )


def verify_password(password: str, encoded_digest: str, encoded_salt: str) -> bool:
    """Verify a password using a constant-time comparison."""
    try:
        salt = base64.urlsafe_b64decode(encoded_salt.encode("ascii"))
    except (ValueError, TypeError, binascii.Error):
        return False
    digest, _ = hash_password(password, salt=salt)
    return hmac.compare_digest(digest, encoded_digest)


def _load_persisted_users() -> dict[str, dict[str, str]]:
    """Load hashed accounts from the separate local auth store, if present."""
    try:
        if not AUTH_STORE_PATH.exists():
            return {}
        payload = json.loads(AUTH_STORE_PATH.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save_persisted_users(users: dict[str, dict[str, str]]) -> None:
    """Atomically persist account hashes without ever writing plaintext passwords."""
    AUTH_STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="auth_users_", suffix=".tmp", dir=AUTH_STORE_PATH.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(users, handle, ensure_ascii=True, indent=2)
            handle.write("\n")
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, AUTH_STORE_PATH)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def init_auth_state() -> None:
    """Initialize session identity and load persistent hashed accounts."""
    if AUTH_USERS_KEY not in st.session_state:
        st.session_state[AUTH_USERS_KEY] = _load_persisted_users()
    if AUTH_USER_KEY not in st.session_state:
        st.session_state[AUTH_USER_KEY] = None
    if AUTH_REMEMBERED_EMAIL_KEY not in st.session_state:
        st.session_state[AUTH_REMEMBERED_EMAIL_KEY] = ""


def current_user() -> AuthUser | None:
    """Return the signed-in identity, if this browser session has one."""
    identity = st.session_state.get(AUTH_USER_KEY)
    if not identity:
        return None
    return AuthUser(
        full_name=str(identity.get("full_name", "")),
        email=str(identity.get("email", "")),
        role=str(identity.get("role", "Analyst")),
    )


def register_user(full_name: str, email: str, password: str, role: str) -> tuple[bool, str]:
    """Create a session-scoped account and sign it in."""
    init_auth_state()
    clean_name = " ".join(full_name.split())
    clean_email = normalize_email(email)
    if len(clean_name) < 2:
        return False, "Enter your full name."
    if not EMAIL_PATTERN.fullmatch(clean_email):
        return False, "Enter a valid email address."
    if len(password) < 8:
        return False, "Use a password with at least 8 characters."
    if role not in ROLES:
        return False, "Choose a valid role."
    if clean_email in st.session_state[AUTH_USERS_KEY]:
        return False, "An account with this email already exists in this session."

    digest, salt = hash_password(password)
    record = {
        "full_name": clean_name,
        "email": clean_email,
        "role": role,
        "password_digest": digest,
        "password_salt": salt,
    }
    st.session_state[AUTH_USERS_KEY][clean_email] = record
    try:
        _save_persisted_users(st.session_state[AUTH_USERS_KEY])
    except OSError:
        return False, "Account could not be saved. Check the auth store permissions."
    st.session_state[AUTH_USER_KEY] = {
        "full_name": clean_name,
        "email": clean_email,
        "role": role,
    }
    return True, "Account created."


def authenticate(email: str, password: str) -> tuple[bool, str]:
    """Authenticate a persisted hashed account without exposing password details."""
    init_auth_state()
    clean_email = normalize_email(email)
    record = st.session_state[AUTH_USERS_KEY].get(clean_email)
    if not record or not verify_password(
        password,
        str(record.get("password_digest", "")),
        str(record.get("password_salt", "")),
    ):
        return False, "Email or password is incorrect."

    st.session_state[AUTH_USER_KEY] = {
        "full_name": record["full_name"],
        "email": record["email"],
        "role": record["role"],
    }
    return True, "Signed in."


def sign_out() -> None:
    """End the current signed-in session and clear conversational state."""
    st.session_state[AUTH_USER_KEY] = None
    st.session_state.pop("chat_history", None)
    st.session_state.pop("query_history", None)
    st.session_state.pop("context_manager", None)
