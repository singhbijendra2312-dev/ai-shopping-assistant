"""
app/main.py
-----------
FastAPI application entry point.

Startup sequence:
  1. Initialize SQLite database (create tables if not exist).
  2. Rebuild FAISS indexes for any clients already in the DB
     (so the app is search-ready after a restart without re-uploading catalogs).
  3. Mount routers.
"""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.routers import admin, catalog, chat
from app.services import auth_service, catalog_service, search_service

STATIC_DIR = Path(__file__).parent / "static"

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


# ── App factory ───────────────────────────────────────────────────────────────
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "AI Shopping Assistant — B2B SaaS backend. "
        "Embed this as a chat widget into any eCommerce site."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Global error handler ──────────────────────────────────────────────────────
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception on %s %s", request.method, request.url)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "detail": str(exc)},
    )


# ── Lifecycle ─────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def on_startup():
    logger.info("Starting %s v%s", settings.APP_NAME, settings.APP_VERSION)

    # 1. Init DB (products + auth tables)
    catalog_service.init_db()
    auth_service.init_auth_tables()

    # 2. Rebuild FAISS indexes for existing clients
    #    This is a lightweight pass — embeddings are already in SQLite.
    try:
        with catalog_service._get_conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT client_id FROM products"
            ).fetchall()
        client_ids = [r["client_id"] for r in rows]
        for cid in client_ids:
            n = search_service.build_index_for_client(cid)
            logger.info("Rebuilt index for client=%s (%d products)", cid, n)
    except Exception:
        logger.exception("Failed to rebuild indexes on startup (non-fatal)")

    logger.info("Startup complete. API docs at http://localhost:8000/docs")


# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(catalog.router, prefix="/api/v1", tags=["Catalog"])
app.include_router(chat.router,    prefix="/api/v1", tags=["Chat"])
app.include_router(admin.router,   prefix="/api/v1", tags=["Admin"])

# ── Static files (widget.js, demo page) ───────────────────────────────────────
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/demo", tags=["Widget"], include_in_schema=False)
async def demo():
    """Serve the widget demo page."""
    return FileResponse(STATIC_DIR / "demo.html")


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health", tags=["System"])
async def health():
    return {"status": "ok", "version": settings.APP_VERSION}
