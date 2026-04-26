"""
app/routers/admin.py
─────────────────────
Admin-only endpoints for managing clients and viewing usage.
All routes require X-Admin-Secret header matching ADMIN_SECRET in .env.

Routes:
  POST /admin/clients           — register a new client, get their API key
  GET  /admin/clients           — list all clients
  DELETE /admin/clients/{id}    — deactivate a client
  GET  /admin/usage             — usage stats for all clients
  GET  /admin/usage/{client_id} — usage stats + recent queries for one client
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.dependencies import require_admin
from app.services import auth_service, catalog_service

router = APIRouter(prefix="/admin", tags=["Admin"])


# ── Schemas ──────────────────────────────────────────────────────────────────

class CreateClientRequest(BaseModel):
    client_id: str = Field(
        ...,
        min_length=3, max_length=64,
        pattern=r"^[a-z0-9\-]+$",
        description="Unique slug for the client. Lowercase letters, numbers, hyphens only.",
        examples=["acme-shoes", "techbazaar"],
    )
    name: str = Field(..., min_length=1, description="Human-readable display name")


class CreateClientResponse(BaseModel):
    client_id:  str
    name:       str
    api_key:    str
    created_at: str
    warning:    str


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post(
    "/clients",
    response_model=CreateClientResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new client (returns API key — save it!)",
    dependencies=[Depends(require_admin)],
)
async def create_client(payload: CreateClientRequest):
    try:
        result = auth_service.create_client(payload.client_id, payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return result


@router.get(
    "/clients",
    summary="List all registered clients",
    dependencies=[Depends(require_admin)],
)
async def list_clients():
    clients = auth_service.list_clients()
    # Enrich with catalog size
    enriched = []
    for c in clients:
        c["catalog_size"] = catalog_service.count_products(c["client_id"])
        enriched.append(c)
    return {"clients": enriched, "total": len(enriched)}


@router.delete(
    "/clients/{client_id}",
    summary="Deactivate a client (their API key stops working)",
    dependencies=[Depends(require_admin)],
)
async def deactivate_client(client_id: str):
    ok = auth_service.deactivate_client(client_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Client '{client_id}' not found.")
    return {"message": f"Client '{client_id}' has been deactivated."}


@router.get(
    "/usage",
    summary="Aggregated usage stats for all clients",
    dependencies=[Depends(require_admin)],
)
async def all_usage():
    stats = auth_service.get_usage_stats()
    return {"usage": stats}


@router.get(
    "/usage/{client_id}",
    summary="Usage stats + recent queries for one client",
    dependencies=[Depends(require_admin)],
)
async def client_usage(client_id: str):
    client = auth_service.get_client(client_id)
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Client '{client_id}' not found.")
    stats   = auth_service.get_usage_stats(client_id)
    recent  = auth_service.get_recent_queries(client_id, limit=20)
    return {
        "client":         client,
        "stats":          stats[0] if stats else {},
        "recent_queries": recent,
    }
