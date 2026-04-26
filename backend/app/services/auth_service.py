"""
app/services/auth_service.py
─────────────────────────────
Phase 4: API key authentication + usage tracking.

Design:
  • Each B2B client gets one API key in the format: sk-<client_id>-<32-char-token>
  • Keys are stored as SHA-256 hashes in SQLite (never in plaintext)
  • The raw key is shown ONCE at creation — client must save it
  • Usage is logged asynchronously after each /chat request

Tables (created alongside existing products table):
  clients    — tenant registry
  usage_logs — per-query audit trail
"""

import hashlib
import logging
import secrets
import sqlite3
import time
from datetime import datetime
from typing import Optional

from app.services.catalog_service import _DB_PATH, _get_conn

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# DB setup  (called from init_db in catalog_service)
# ─────────────────────────────────────────────────────────────────────────────

def init_auth_tables() -> None:
    """Create auth tables if they don't exist."""
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clients (
                client_id   TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                api_key_hash TEXT NOT NULL UNIQUE,  -- SHA-256 of the raw key
                is_active   INTEGER NOT NULL DEFAULT 1,
                created_at  TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS usage_logs (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id        TEXT NOT NULL,
                query            TEXT NOT NULL,
                products_returned INTEGER NOT NULL DEFAULT 0,
                response_ms      INTEGER NOT NULL DEFAULT 0,
                created_at       TEXT NOT NULL,
                FOREIGN KEY (client_id) REFERENCES clients(client_id)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_usage_client
            ON usage_logs (client_id)
        """)
        conn.commit()
    logger.info("Auth tables initialised")


# ─────────────────────────────────────────────────────────────────────────────
# Client management
# ─────────────────────────────────────────────────────────────────────────────

def create_client(client_id: str, name: str) -> dict:
    """
    Register a new client and generate an API key.

    Returns a dict with the raw API key — this is the ONLY time it's visible.
    Store it securely; it cannot be recovered later.
    """
    if get_client(client_id):
        raise ValueError(f"Client '{client_id}' already exists.")

    raw_key  = _generate_key(client_id)
    key_hash = _hash_key(raw_key)
    now      = datetime.utcnow().isoformat()

    with _get_conn() as conn:
        conn.execute(
            "INSERT INTO clients (client_id, name, api_key_hash, is_active, created_at) VALUES (?,?,?,1,?)",
            (client_id, name, key_hash, now),
        )
        conn.commit()

    logger.info("Created client: %s (%s)", client_id, name)
    return {
        "client_id":  client_id,
        "name":       name,
        "api_key":    raw_key,          # shown once — never stored in plaintext
        "created_at": now,
        "warning":    "Save this API key now. It will not be shown again.",
    }


def get_client(client_id: str) -> Optional[dict]:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT client_id, name, is_active, created_at FROM clients WHERE client_id = ?",
            (client_id,),
        ).fetchone()
    return dict(row) if row else None


def list_clients() -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT client_id, name, is_active, created_at FROM clients ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def deactivate_client(client_id: str) -> bool:
    with _get_conn() as conn:
        cur = conn.execute(
            "UPDATE clients SET is_active = 0 WHERE client_id = ?", (client_id,)
        )
        conn.commit()
    return cur.rowcount > 0


# ─────────────────────────────────────────────────────────────────────────────
# API key validation  (called on every request)
# ─────────────────────────────────────────────────────────────────────────────

def validate_api_key(raw_key: str) -> Optional[str]:
    """
    Validate an API key and return the client_id if valid and active.
    Returns None if the key is invalid or the client is inactive.
    """
    if not raw_key or not raw_key.startswith("sk-"):
        return None

    key_hash = _hash_key(raw_key)

    with _get_conn() as conn:
        row = conn.execute(
            "SELECT client_id, is_active FROM clients WHERE api_key_hash = ?",
            (key_hash,),
        ).fetchone()

    if not row:
        return None
    if not row["is_active"]:
        logger.warning("Attempt to use deactivated API key for client: %s", row["client_id"])
        return None

    return row["client_id"]


# ─────────────────────────────────────────────────────────────────────────────
# Usage logging  (fire-and-forget — never blocks the response)
# ─────────────────────────────────────────────────────────────────────────────

def log_usage(
    client_id: str,
    query: str,
    products_returned: int,
    response_ms: int,
) -> None:
    """Write one usage record. Silently ignores errors so it never breaks requests."""
    try:
        with _get_conn() as conn:
            conn.execute(
                """INSERT INTO usage_logs
                   (client_id, query, products_returned, response_ms, created_at)
                   VALUES (?,?,?,?,?)""",
                (client_id, query[:500], products_returned, response_ms,
                 datetime.utcnow().isoformat()),
            )
            conn.commit()
    except Exception as exc:
        logger.warning("Failed to log usage for %s: %s", client_id, exc)


def get_usage_stats(client_id: Optional[str] = None) -> list[dict]:
    """
    Return aggregated usage stats.
    If client_id is provided, filter to that client only.
    """
    where = "WHERE client_id = ?" if client_id else ""
    params = (client_id,) if client_id else ()

    with _get_conn() as conn:
        rows = conn.execute(f"""
            SELECT
                client_id,
                COUNT(*)              AS total_queries,
                AVG(products_returned) AS avg_products,
                AVG(response_ms)       AS avg_response_ms,
                MIN(created_at)        AS first_query,
                MAX(created_at)        AS last_query
            FROM usage_logs
            {where}
            GROUP BY client_id
            ORDER BY total_queries DESC
        """, params).fetchall()

    return [dict(r) for r in rows]


def get_recent_queries(client_id: str, limit: int = 20) -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute(
            """SELECT query, products_returned, response_ms, created_at
               FROM usage_logs WHERE client_id = ?
               ORDER BY created_at DESC LIMIT ?""",
            (client_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _generate_key(client_id: str) -> str:
    """Generate a human-readable API key: sk-<client_id>-<32 random hex chars>"""
    token = secrets.token_hex(16)           # 32 hex chars = 128 bits of entropy
    safe_id = client_id.replace(" ", "-")   # ensure no spaces in key
    return f"sk-{safe_id}-{token}"


def _hash_key(raw_key: str) -> str:
    """SHA-256 hash of the raw API key for safe storage."""
    return hashlib.sha256(raw_key.encode()).hexdigest()
