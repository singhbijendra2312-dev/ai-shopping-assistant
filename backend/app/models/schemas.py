"""
app/models/schemas.py
---------------------
All Pydantic request/response schemas.
Keeping them in one place makes it easy to generate an OpenAPI spec later.
"""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field, field_validator


# ─────────────────────────────────────────────────────────────────────────────
# Product
# ─────────────────────────────────────────────────────────────────────────────

class ProductIn(BaseModel):
    """A single product as supplied by the client."""
    id: str = Field(..., description="Client-assigned product ID (SKU, UUID, etc.)")
    name: str = Field(..., min_length=1)
    description: str = Field(default="", description="Rich text description shown to shoppers")
    price: float = Field(..., ge=0, description="Price in the client's currency")
    category: str = Field(default="general")
    brand: str = Field(default="")
    tags: list[str] = Field(default_factory=list, description="Free-form tags for keyword search")
    image_url: str = Field(default="")
    in_stock: bool = Field(default=True)
    metadata: dict = Field(default_factory=dict, description="Any extra fields the client wants to pass")

    @field_validator("tags", mode="before")
    @classmethod
    def coerce_tags(cls, v):
        # Accept "tag1,tag2" strings from CSV imports
        if isinstance(v, str):
            return [t.strip() for t in v.split(",") if t.strip()]
        return v


class ProductOut(BaseModel):
    """A product as returned in API responses — adds score."""
    id: str
    name: str
    description: str
    price: float
    category: str
    brand: str
    tags: list[str]
    image_url: str
    in_stock: bool
    score: float = Field(default=0.0, description="Relevance score (0–1)")


# ─────────────────────────────────────────────────────────────────────────────
# Catalog Upload
# ─────────────────────────────────────────────────────────────────────────────

class CatalogUploadRequest(BaseModel):
    """POST /upload-catalog body."""
    # client_id is derived from X-API-Key header — optional here for backward compat
    client_id: Optional[str] = Field(default=None, description="Ignored when using API key auth")
    products: list[ProductIn] = Field(..., min_length=1)


class CatalogUploadResponse(BaseModel):
    client_id: str
    products_indexed: int
    message: str


# ─────────────────────────────────────────────────────────────────────────────
# Chat
# ─────────────────────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str = Field(..., description="'user' or 'assistant'")
    content: str


class ChatRequest(BaseModel):
    """POST /chat body."""
    # client_id is now derived from the X-API-Key header — no longer required in body
    client_id: Optional[str] = Field(default=None, description="Ignored when using API key auth")
    session_id: str = Field(
        default="default",
        description="Identifies a conversation thread. Used for follow-up memory in Phase 2.",
    )
    message: str = Field(..., min_length=1, description="The user's natural-language query")
    top_k: Optional[int] = Field(default=None, ge=1, le=20, description="Override default result count")


class ChatResponse(BaseModel):
    session_id: str
    message: str = Field(..., description="Natural-language reply from the assistant")
    products: list[ProductOut] = Field(default_factory=list)
    query_understood: str = Field(default="", description="How the system interpreted the query")


# ─────────────────────────────────────────────────────────────────────────────
# Error
# ─────────────────────────────────────────────────────────────────────────────

class ErrorResponse(BaseModel):
    error: str
    detail: str = ""
