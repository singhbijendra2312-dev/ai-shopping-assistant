"""
app/routers/catalog.py
-----------------------
POST /api/v1/upload-catalog  — ingest a product catalog for a client.

Supports two input modes:
  1. JSON body  (application/json)  — standard API call
  2. CSV file   (multipart/form-data) — for non-technical operators who export from Excel

The router is intentionally thin: validation logic lives in schemas,
business logic lives in services.
"""

import csv
import io
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from fastapi.responses import JSONResponse

from app.core.dependencies import require_api_key
from app.models.schemas import (
    CatalogUploadRequest,
    CatalogUploadResponse,
    ProductIn,
    ErrorResponse,
)
from app.services import catalog_service, search_service

logger = logging.getLogger(__name__)
router = APIRouter()


# ─────────────────────────────────────────────────────────────────────────────
# POST /upload-catalog  (JSON)
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/upload-catalog",
    response_model=CatalogUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload a product catalog (JSON)",
    description=(
        "Accepts a list of products. client_id is derived from your API key — "
        "you cannot upload to another client's catalog. "
        "Existing products with the same ID are replaced (upsert)."
    ),
)
async def upload_catalog_json(
    payload: CatalogUploadRequest,
    client_id: str = Depends(require_api_key),   # derived from X-API-Key header
) -> CatalogUploadResponse:
    """Ingest a catalog sent as JSON."""
    return await _process_upload(client_id, payload.products)


# ─────────────────────────────────────────────────────────────────────────────
# POST /upload-catalog/csv  (CSV file)
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/upload-catalog/csv",
    response_model=CatalogUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload a product catalog (CSV file)",
    description=(
        "Accepts a CSV file. Required columns: id, name, price. "
        "Optional: description, category, brand, tags (comma-separated), image_url, in_stock."
    ),
)
async def upload_catalog_csv(
    file: UploadFile = File(...),
    client_id: str = Depends(require_api_key),
) -> CatalogUploadResponse:
    """Ingest a catalog uploaded as a CSV file."""
    if not file.filename.endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are accepted on this endpoint.",
        )

    content = await file.read()
    try:
        text = content.decode("utf-8-sig")  # handle BOM from Excel
        reader = csv.DictReader(io.StringIO(text))
        products = [_csv_row_to_product(row, i) for i, row in enumerate(reader, 1)]
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"CSV parse error: {exc}",
        ) from exc

    if not products:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file contains no data rows.",
        )

    return await _process_upload(client_id, products)


# ─────────────────────────────────────────────────────────────────────────────
# GET /catalog  — list my products (scoped to API key)
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/catalog",
    summary="List all products in my catalog",
)
async def list_catalog(client_id: str = Depends(require_api_key)):
    if not catalog_service.client_exists(client_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No catalog found. Upload one first via POST /upload-catalog",
        )
    rows = catalog_service.get_products(client_id)
    clean = [{k: v for k, v in r.items() if k != "embedding"} for r in rows]
    return {"client_id": client_id, "product_count": len(clean), "products": clean}


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

async def _process_upload(client_id: str, products: list[ProductIn]) -> CatalogUploadResponse:
    """Shared logic: embed → store → index."""
    logger.info("Uploading catalog for client=%s (%d products)", client_id, len(products))
    try:
        search_service.embed_and_store(client_id, products)
    except Exception as exc:
        logger.exception("Failed to embed/store catalog for %s", client_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Catalog indexing failed: {exc}",
        ) from exc

    count = catalog_service.count_products(client_id)
    return CatalogUploadResponse(
        client_id=client_id,
        products_indexed=count,
        message=f"Successfully indexed {len(products)} products. "
                f"Total catalog size: {count} products.",
    )


def _csv_row_to_product(row: dict, line_number: int) -> ProductIn:
    """Convert a CSV row dict to ProductIn, with friendly error messages."""
    try:
        return ProductIn(
            id=row.get("id", f"auto-{line_number}").strip(),
            name=row["name"].strip(),
            description=row.get("description", "").strip(),
            price=float(row.get("price", 0)),
            category=row.get("category", "general").strip(),
            brand=row.get("brand", "").strip(),
            tags=row.get("tags", ""),  # validator handles "tag1,tag2" strings
            image_url=row.get("image_url", "").strip(),
            in_stock=str(row.get("in_stock", "true")).lower() not in ("false", "0", "no"),
            metadata={},
        )
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Row {line_number}: {exc}") from exc
