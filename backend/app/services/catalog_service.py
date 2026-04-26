"""
app/services/catalog_service.py
--------------------------------
Handles storing and retrieving product catalogs.

Storage: SQLite via Python's built-in sqlite3 (zero dependencies, persists across restarts).
Embeddings are stored as BLOBs so the FAISS index can be rebuilt on startup
without re-running the embedding model.

Design note: each client_id is isolated — one client never sees another's products.
This is the multi-tenancy hook that Phase 4 will build on top of.
"""

import sqlite3
import json
import pickle
import logging
from pathlib import Path
from typing import Optional

import numpy as np

from app.models.schemas import ProductIn, ProductOut
from app.core.config import settings

logger = logging.getLogger(__name__)

# ── DB path ───────────────────────────────────────────────────────────────────
# Strip the sqlite:/// prefix so we get a plain filesystem path.
_DB_PATH = settings.DATABASE_URL.replace("sqlite:///", "")


def _get_conn() -> sqlite3.Connection:
    """Return a new SQLite connection with Row factory enabled."""
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create tables if they don't already exist. Called once at app startup."""
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                client_id   TEXT NOT NULL,
                product_id  TEXT NOT NULL,
                name        TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                price       REAL NOT NULL,
                category    TEXT NOT NULL DEFAULT 'general',
                brand       TEXT NOT NULL DEFAULT '',
                tags        TEXT NOT NULL DEFAULT '[]',   -- JSON array
                image_url   TEXT NOT NULL DEFAULT '',
                in_stock    INTEGER NOT NULL DEFAULT 1,
                metadata    TEXT NOT NULL DEFAULT '{}',   -- JSON object
                embedding   BLOB,                         -- pickled np.ndarray
                PRIMARY KEY (client_id, product_id)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_products_client
            ON products (client_id)
        """)
        conn.commit()
    logger.info("Database initialised at %s", _DB_PATH)


# ─────────────────────────────────────────────────────────────────────────────
# Write
# ─────────────────────────────────────────────────────────────────────────────

def upsert_products(
    client_id: str,
    products: list[ProductIn],
    embeddings: Optional[list[np.ndarray]] = None,
) -> int:
    """
    Insert or replace products for a client.

    Args:
        client_id:  Tenant identifier.
        products:   List of ProductIn objects.
        embeddings: Optional parallel list of embedding vectors (one per product).
                    Pass None when indexing before embeddings are ready.

    Returns:
        Number of rows written.
    """
    if embeddings is None:
        embeddings = [None] * len(products)

    rows = []
    for product, emb in zip(products, embeddings):
        emb_blob = pickle.dumps(emb) if emb is not None else None
        rows.append((
            client_id,
            product.id,
            product.name,
            product.description,
            product.price,
            product.category,
            product.brand,
            json.dumps(product.tags),
            product.image_url,
            int(product.in_stock),
            json.dumps(product.metadata),
            emb_blob,
        ))

    with _get_conn() as conn:
        conn.executemany("""
            INSERT OR REPLACE INTO products
              (client_id, product_id, name, description, price, category,
               brand, tags, image_url, in_stock, metadata, embedding)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, rows)
        conn.commit()

    return len(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Read
# ─────────────────────────────────────────────────────────────────────────────

def get_products(client_id: str) -> list[dict]:
    """Return all products for a client as plain dicts (includes embedding blobs)."""
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM products WHERE client_id = ?", (client_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def get_products_by_ids(client_id: str, product_ids: list[str]) -> list[ProductOut]:
    """Fetch specific products by ID, returning ProductOut objects (score=0)."""
    if not product_ids:
        return []
    placeholders = ",".join("?" * len(product_ids))
    with _get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM products WHERE client_id = ? AND product_id IN ({placeholders})",
            [client_id] + product_ids,
        ).fetchall()

    result = []
    for row in rows:
        result.append(_row_to_product_out(dict(row)))
    return result


def count_products(client_id: str) -> int:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM products WHERE client_id = ?", (client_id,)
        ).fetchone()
    return row["cnt"] if row else 0


def client_exists(client_id: str) -> bool:
    return count_products(client_id) > 0


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _row_to_product_out(row: dict, score: float = 0.0) -> ProductOut:
    return ProductOut(
        id=row["product_id"],
        name=row["name"],
        description=row["description"],
        price=row["price"],
        category=row["category"],
        brand=row["brand"],
        tags=json.loads(row["tags"]),
        image_url=row["image_url"],
        in_stock=bool(row["in_stock"]),
        score=score,
    )
