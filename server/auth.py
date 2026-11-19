import hashlib
import os
import secrets
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent / "clipbridge.db"
CODE_LIFETIME = timedelta(minutes=2)
MAX_FAILED_ATTEMPTS = 5

_lock = threading.Lock()
_failed = 0


class PairingError(Exception):
    pass


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_auth_tables():
    with closing(_connect()) as conn, conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS devices (
                   device_id   TEXT PRIMARY KEY,
                   device_name TEXT NOT NULL,
                   token_hash  TEXT NOT NULL UNIQUE,
                   created_at  TEXT NOT NULL,
                   last_seen   TEXT
               )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS pairing_codes (
                   code_hash  TEXT PRIMARY KEY,
                   expires_at TEXT NOT NULL
               )"""
        )
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass


def create_pairing_code() -> str:
    """Create a new 6-digit code. Any older outstanding code is discarded."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires = (datetime.now(timezone.utc) + CODE_LIFETIME).isoformat(timespec="seconds")
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM pairing_codes")
        conn.execute(
            "INSERT INTO pairing_codes (code_hash, expires_at) VALUES (?, ?)",
            (_hash(code), expires),
        )
    return code


def redeem_pairing_code(code: str, device_name: str) -> dict:
    """Exchange a valid code for a new device token (shown only once)."""
    global _failed
    token = None
    with _lock:
        with closing(_connect()) as conn, conn:
            conn.execute("DELETE FROM pairing_codes WHERE expires_at <= ?", (_iso_now(),))
            row = conn.execute(
                "SELECT 1 FROM pairing_codes WHERE code_hash = ?", (_hash(code),)
            ).fetchone()
            if row is None:
                _failed += 1
                if _failed >= MAX_FAILED_ATTEMPTS:
                    conn.execute("DELETE FROM pairing_codes")   # too many guesses
                    _failed = 0
            else:
                _failed = 0
                conn.execute("DELETE FROM pairing_codes")       # single use
                device_id = str(uuid.uuid4())
                token = secrets.token_urlsafe(32)
                conn.execute(
                    "INSERT INTO devices (device_id, device_name, token_hash, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (device_id, device_name, _hash(token), _iso_now()),
                )
    # Raised after the transaction above has been committed, so the failed-attempt
    # cleanup is kept.
    if token is None:
        raise PairingError("Invalid or expired pairing code")
    return {"device_id": device_id, "token": token}
