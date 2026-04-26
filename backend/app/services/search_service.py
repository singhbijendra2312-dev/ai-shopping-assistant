"""
app/services/search_service.py
--------------------------------
Two-layer search pipeline:

  Layer 1 — Semantic search (FAISS + sentence-transformers)
  Layer 2 — Keyword fallback (used when semantic score is too low or index empty)

Why two layers?
  Semantic handles "I need shoes for marathon" → finds running shoes even if
  the word "marathon" isn't in the product name.
  Keyword fallback ensures exact brand/SKU lookups still work.

FAISS index is kept in memory per client_id.
On startup, indexes are rebuilt from the embeddings stored in SQLite
(so no re-embedding is needed after a restart).
"""

from __future__ import annotations

import json
import logging
import pickle
import re
from typing import Optional

import numpy as np
from sentence_transformers import SentenceTransformer

from app.core.config import settings
from app.models.schemas import ProductOut
from app.services import catalog_service

logger = logging.getLogger(__name__)

# ── Lazy-loaded embedding model (downloaded once ~80 MB) ─────────────────────
_embedding_model: Optional[SentenceTransformer] = None


def get_embedding_model() -> SentenceTransformer:
    global _embedding_model
    if _embedding_model is None:
        logger.info("Loading embedding model: %s", settings.EMBEDDING_MODEL)
        _embedding_model = SentenceTransformer(settings.EMBEDDING_MODEL)
    return _embedding_model


# ── Per-client FAISS indexes ──────────────────────────────────────────────────
# Structure: { client_id: {"index": faiss.Index, "ids": [product_id, ...]} }
_faiss_indexes: dict[str, dict] = {}


# ─────────────────────────────────────────────────────────────────────────────
# Index Management
# ─────────────────────────────────────────────────────────────────────────────

def build_index_for_client(client_id: str) -> int:
    """
    Build (or rebuild) the FAISS index for a client from embeddings in SQLite.
    Returns the number of vectors indexed.
    """
    import faiss  # imported here so the app starts even if faiss isn't installed

    rows = catalog_service.get_products(client_id)
    if not rows:
        logger.warning("build_index_for_client: no products found for %s", client_id)
        return 0

    model = get_embedding_model()
    vectors = []
    ids = []

    for row in rows:
        if row["embedding"] is not None:
            # Re-use stored embedding — no model call needed
            emb = pickle.loads(row["embedding"])
        else:
            # Fallback: embed now (happens when products were inserted without embeddings)
            text = _product_text(row)
            emb = model.encode(text, normalize_embeddings=True)
        vectors.append(emb)
        ids.append(row["product_id"])

    matrix = np.array(vectors, dtype="float32")

    # IndexFlatIP = exact inner-product search on L2-normalised vectors ≡ cosine similarity
    index = faiss.IndexFlatIP(settings.EMBEDDING_DIM)
    index.add(matrix)

    _faiss_indexes[client_id] = {"index": index, "ids": ids}
    logger.info("Built FAISS index for %s: %d vectors", client_id, len(ids))
    return len(ids)


def embed_and_store(client_id: str, products) -> list[np.ndarray]:
    """
    Embed a list of ProductIn objects, persist embeddings to SQLite,
    then rebuild the FAISS index.
    Returns the list of embedding vectors.
    """
    model = get_embedding_model()
    texts = [_product_text_from_product_in(p) for p in products]
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    # Persist
    catalog_service.upsert_products(client_id, products, list(embeddings))

    # Rebuild index
    build_index_for_client(client_id)

    return list(embeddings)


# ─────────────────────────────────────────────────────────────────────────────
# Search
# ─────────────────────────────────────────────────────────────────────────────

def search(client_id: str, query: str, top_k: Optional[int] = None) -> list[ProductOut]:
    """
    Main search entry point.

    1. Try semantic search via FAISS.
    2. If no results meet the similarity threshold, fall back to keyword search.
    3. Merge and return top_k results.
    """
    k = top_k or settings.TOP_K_RESULTS

    semantic_results = _semantic_search(client_id, query, k)
    if semantic_results:
        return semantic_results

    # Fallback
    logger.info("Semantic search returned no confident results, using keyword fallback")
    return _keyword_search(client_id, query, k)


def _semantic_search(client_id: str, query: str, k: int) -> list[ProductOut]:
    """Return products whose cosine similarity to the query exceeds the threshold."""
    if client_id not in _faiss_indexes:
        # Attempt lazy rebuild from DB
        built = build_index_for_client(client_id)
        if not built:
            return []

    model = get_embedding_model()
    query_vec = model.encode(query, normalize_embeddings=True).reshape(1, -1).astype("float32")

    index_data = _faiss_indexes[client_id]
    faiss_index = index_data["index"]
    product_ids = index_data["ids"]

    n = min(k, faiss_index.ntotal)
    scores, indices = faiss_index.search(query_vec, n)

    results: list[ProductOut] = []
    rows_map = {r["product_id"]: r for r in catalog_service.get_products(client_id)}

    for score, idx in zip(scores[0], indices[0]):
        if idx == -1:
            continue
        if score < settings.SIMILARITY_THRESHOLD:
            continue
        pid = product_ids[idx]
        if pid in rows_map:
            results.append(_row_to_product_out(rows_map[pid], float(score)))

    # Sort descending by score
    results.sort(key=lambda x: x.score, reverse=True)
    return results


def _keyword_search(client_id: str, query: str, k: int) -> list[ProductOut]:
    """
    Simple keyword search: score = number of query tokens found in product text.
    Handles basic filters like 'under 5000' or 'below ₹3000'.
    """
    tokens = set(re.findall(r"\w+", query.lower()))
    price_limit = _extract_price_limit(query)

    rows = catalog_service.get_products(client_id)
    scored: list[tuple[float, dict]] = []

    for row in rows:
        # Price filter
        if price_limit is not None and row["price"] > price_limit:
            continue

        text = _product_text(row).lower()
        tags = " ".join(json.loads(row["tags"])).lower()
        combined = f"{text} {tags}"

        hits = sum(1 for token in tokens if token in combined)
        if hits > 0:
            scored.append((hits, row))

    scored.sort(key=lambda x: x[0], reverse=True)

    results = []
    for score, row in scored[:k]:
        results.append(_row_to_product_out(row, score / max(len(tokens), 1)))
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _extract_price_limit(query: str) -> Optional[float]:
    """
    Extract a price ceiling from phrases like:
      'under 5000', 'below ₹3000', 'less than 2500', 'upto 1500'
    """
    pattern = r"(?:under|below|less\s+than|upto|up\s+to)\s*[₹\$]?\s*(\d[\d,]*)"
    match = re.search(pattern, query, re.IGNORECASE)
    if match:
        return float(match.group(1).replace(",", ""))
    return None


def _product_text(row: dict) -> str:
    """Concatenate fields used for embedding (same format used during indexing)."""
    tags = " ".join(json.loads(row.get("tags", "[]")))
    return f"{row['name']} {row['description']} {row['category']} {row['brand']} {tags}"


def _product_text_from_product_in(p) -> str:
    tags = " ".join(p.tags)
    return f"{p.name} {p.description} {p.category} {p.brand} {tags}"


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
        score=round(score, 4),
    )
