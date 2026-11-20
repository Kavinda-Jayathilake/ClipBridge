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

def verify_token(token):
    """Return the device_id for a valid token, else None. Also records last_seen."""
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    with closing(_connect()) as conn, conn:
        row = conn.execute(
            "SELECT device_id, last_seen FROM devices WHERE token_hash = ?",
            (_hash(token),),
        ).fetchone()
        if row is None:
            return None
        now = _iso_now()
        if row["last_seen"] is None or row["last_seen"][:16] != now[:16]:
            conn.execute(
                "UPDATE devices SET last_seen = ? WHERE device_id = ?",
                (now, row["device_id"]),
            )   # at most one write per minute per device
        return row["device_id"]

def device_exists(device_id) -> bool:
    with closing(_connect()) as conn:
        return conn.execute(
            "SELECT 1 FROM devices WHERE device_id = ?", (device_id,)
        ).fetchone() is not None


def delete_device(device_id) -> bool:
    with closing(_connect()) as conn, conn:
        cur = conn.execute("DELETE FROM devices WHERE device_id = ?", (device_id,))
        return cur.rowcount > 0


def list_devices():
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT device_id, device_name, created_at, last_seen "
            "FROM devices ORDER BY created_at"
        ).fetchall()
    return [dict(r) for r in rows]
