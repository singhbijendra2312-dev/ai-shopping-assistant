"""
app/routers/chat.py
--------------------
POST /api/v1/chat  — the main conversational endpoint.

Phase 2: LLM-powered responses via Groq (free tier) or OpenAI.
  • Products are retrieved via FAISS semantic search (unchanged from Phase 1).
  • Top-K products are injected as context into the LLM prompt (RAG pattern).
  • The LLM writes a natural, conversational reply grounded in real catalog data.
  • Conversation history is kept in memory per session for follow-up awareness.
  • Falls back to rule-based response if LLM_PROVIDER=none or call fails.

RAG flow:
  User query → FAISS retrieval → top-K products as JSON context → LLM → reply
"""

import json
import logging
import re
import time
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import settings
from app.core.dependencies import require_api_key
from app.models.schemas import ChatRequest, ChatResponse, ProductOut
from app.services import auth_service, catalog_service, search_service

logger = logging.getLogger(__name__)
router = APIRouter()

# ── In-memory session store ───────────────────────────────────────────────────
# Structure:
# {
#   (client_id, session_id): {
#     "last_products": [...],
#     "last_query": str,
#     "price_ceiling": float|None,
#     "history": [{"role": "user"|"assistant", "content": str}, ...]
#   }
# }
_sessions: dict[tuple, dict] = defaultdict(lambda: {
    "last_products": [],
    "last_query": "",
    "price_ceiling": None,
    "history": [],          # Phase 2: full conversation history for LLM context
})


# ─────────────────────────────────────────────────────────────────────────────
# POST /chat
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/chat",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Send a message to the shopping assistant",
)
async def chat(
    request: ChatRequest,
    client_id: str = Depends(require_api_key),   # authenticated client_id from API key
) -> ChatResponse:
    # client_id comes from the API key — ignore any client_id in the request body
    session_id = request.session_id
    t_start = time.monotonic()
    raw_query = request.message.strip()
    top_k = request.top_k or settings.TOP_K_RESULTS

    # ── Guard: catalog must exist ────────────────────────────────────────
    if not catalog_service.client_exists(client_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"No catalog found for client_id '{client_id}'. "
                "Please upload a catalog first via POST /api/v1/upload-catalog"
            ),
        )

    session = _sessions[(client_id, session_id)]

    # ── Resolve follow-up queries ────────────────────────────────────────
    resolved_query, session = _resolve_followup(raw_query, session)

    # ── Search ───────────────────────────────────────────────────────────
    products = search_service.search(client_id, resolved_query, top_k)

    # Apply any in-session price ceiling (e.g., from a previous "under ₹5000")
    if session["price_ceiling"] is not None:
        products = [p for p in products if p.price <= session["price_ceiling"]]

    # ── Build response (LLM or rule-based fallback) ───────────────────────
    message = await _build_response(resolved_query, products, raw_query, session["history"])
    query_understood = _summarise_query(resolved_query, session["price_ceiling"])

    # ── Persist session state ─────────────────────────────────────────────
    session["last_products"] = products
    session["last_query"] = resolved_query
    # Keep conversation history for LLM context (cap at last 10 turns = 20 messages)
    session["history"].append({"role": "user", "content": raw_query})
    session["history"].append({"role": "assistant", "content": message})
    session["history"] = session["history"][-20:]
    _sessions[(client_id, session_id)] = session

    # Log usage asynchronously (never blocks the response)
    response_ms = int((time.monotonic() - t_start) * 1000)
    auth_service.log_usage(client_id, raw_query, len(products), response_ms)

    return ChatResponse(
        session_id=session_id,
        message=message,
        products=products,
        query_understood=query_understood,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Follow-up resolution
# ─────────────────────────────────────────────────────────────────────────────

_CHEAPER_PATTERNS = re.compile(
    r"\b(cheaper|lower price|less expensive|budget|affordable|under|below)\b", re.IGNORECASE
)
_SHOW_MORE_PATTERNS = re.compile(
    r"\b(more|show more|next|other options)\b", re.IGNORECASE
)
_COLOR_PATTERN = re.compile(r"\b(red|blue|black|white|green|grey|gray|pink|yellow|navy)\b", re.IGNORECASE)


def _resolve_followup(raw_query: str, session: dict) -> tuple[str, dict]:
    """
    Detect follow-up intent and augment the query with session context.

    Examples:
      "show cheaper options"  →  prepend last category/product type
      "only black ones"       →  add colour filter to last query
      "show more"             →  re-run last query
    """
    last_query = session.get("last_query", "")

    # "Show me cheaper options" — keep last query, tighten price ceiling
    if _CHEAPER_PATTERNS.search(raw_query) and last_query:
        price_limit = search_service._extract_price_limit(raw_query)
        if price_limit:
            session["price_ceiling"] = price_limit
        elif session.get("last_products"):
            # Set ceiling at the lowest price in last results
            min_price = min(p.price for p in session["last_products"])
            session["price_ceiling"] = min_price * 0.9  # 10% lower
        return last_query, session

    # "Show more" — repeat last query
    if _SHOW_MORE_PATTERNS.search(raw_query) and last_query:
        return last_query, session

    # "Only black ones" — add colour to last query
    colour_match = _COLOR_PATTERN.search(raw_query)
    if colour_match and last_query:
        return f"{last_query} {colour_match.group(0)}", session

    # Fresh query — reset session price ceiling
    new_ceiling = search_service._extract_price_limit(raw_query)
    session["price_ceiling"] = new_ceiling
    return raw_query, session


# ─────────────────────────────────────────────────────────────────────────────
# Response builder — Phase 2: LLM-powered via Groq / OpenAI, with rule-based fallback
# ─────────────────────────────────────────────────────────────────────────────

# System prompt: defines the assistant's persona and strict grounding rules.
_SYSTEM_PROMPT = """You are a helpful AI shopping assistant embedded on an eCommerce website.
Your job is to help customers find the right products from the catalog provided to you.

Rules:
- Only recommend products from the CATALOG DATA provided. Never invent products.
- Be conversational, friendly, and concise (2-4 sentences max).
- CRITICAL: Always copy the price EXACTLY as written in the catalog data. Never round, modify, or guess prices.
- If the catalog says price_inr is 1499, you must say Rs. 1499 — not 14999, not 1500.
- If no products match, say so honestly and suggest the user try different keywords.
- Do not use markdown bold (**) — plain text only.
- If the user asks a follow-up ("cheaper?", "in black?"), use the conversation history to understand context."""


async def _build_response(
    query: str,
    products: list[ProductOut],
    original_query: str,
    history: list[dict],
) -> str:
    """
    Generate a reply using the configured LLM provider.
    Falls back to rule-based if LLM_PROVIDER=none or if the LLM call fails.
    """
    if settings.LLM_PROVIDER == "ollama":
        try:
            return await _call_ollama(query, products, history)
        except Exception as exc:
            logger.warning("Ollama call failed, falling back to rule-based: %s", exc)

    elif settings.LLM_PROVIDER == "groq":
        try:
            return await _call_groq(query, products, history)
        except Exception as exc:
            logger.warning("Groq call failed, falling back to rule-based: %s", exc)

    elif settings.LLM_PROVIDER == "openai":
        try:
            return await _call_openai(query, products, history)
        except Exception as exc:
            logger.warning("OpenAI call failed, falling back to rule-based: %s", exc)

    return _rule_based_response(query, products)


async def _call_ollama(query: str, products: list[ProductOut], history: list[dict]) -> str:
    """
    Call a locally running Ollama model directly via httpx (already in requirements).
    No extra packages needed — Ollama exposes a plain REST API.

    Prerequisites:
      1. Ollama running:  ollama serve
      2. Model pulled:   ollama pull llama3.1
    """
    import httpx

    user_message = _build_user_message(query, products)
    messages = [{"role": "system", "content": _SYSTEM_PROMPT}]
    messages.extend(history[-6:])
    messages.append({"role": "user", "content": user_message})

    # Ollama's native /api/chat endpoint — no openai package needed
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{settings.OLLAMA_BASE_URL.rstrip('/v1').rstrip('/')}/api/chat",
            json={
                "model": settings.OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.5, "num_predict": 350},
            },
        )
        response.raise_for_status()
        return response.json()["message"]["content"].strip()


async def _call_groq(query: str, products: list[ProductOut], history: list[dict]) -> str:
    """Call Groq API (llama3 free tier) with products as RAG context."""
    from groq import Groq

    client = Groq(api_key=settings.GROQ_API_KEY)

    # Build the user message: query + retrieved product context
    user_message = _build_user_message(query, products)

    # Build message list: system + trimmed history + current user message
    messages = [{"role": "system", "content": _SYSTEM_PROMPT}]
    messages.extend(history[-6:])   # last 3 turns for context
    messages.append({"role": "user", "content": user_message})

    response = client.chat.completions.create(
        model=settings.LLM_MODEL,
        messages=messages,
        max_tokens=300,
        temperature=0.5,
    )
    return response.choices[0].message.content.strip()


async def _call_openai(query: str, products: list[ProductOut], history: list[dict]) -> str:
    """Call OpenAI API with products as RAG context."""
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

    user_message = _build_user_message(query, products)
    messages = [{"role": "system", "content": _SYSTEM_PROMPT}]
    messages.extend(history[-6:])
    messages.append({"role": "user", "content": user_message})

    response = await client.chat.completions.create(
        model="gpt-4o-mini",    # cheapest OpenAI model, very capable
        messages=messages,
        max_tokens=300,
        temperature=0.5,
    )
    return response.choices[0].message.content.strip()


def _build_user_message(query: str, products: list[ProductOut]) -> str:
    """
    Construct the user message sent to the LLM.
    Products are injected as structured context — this is the RAG step.
    """
    if not products:
        return f'Customer query: "{query}"\n\nNo matching products found in the catalog.'

    # Use a simple numbered list — easier for smaller LLMs to parse than nested JSON
    lines = []
    for i, p in enumerate(products, 1):
        stock = "in stock" if p.in_stock else "out of stock"
        lines.append(
            f"{i}. {p.name} | brand: {p.brand} | price_inr: {int(p.price)} | {stock}\n"
            f"   {p.description[:120]}"
        )
    catalog_context = "\n".join(lines)

    return (
        f'Customer query: "{query}"\n\n'
        f"CATALOG DATA — use ONLY these products and copy prices EXACTLY:\n"
        f"{catalog_context}"
    )


def _rule_based_response(query: str, products: list[ProductOut]) -> str:
    """Plain rule-based fallback — no LLM needed."""
    if not products:
        return (
            "I couldn't find any products matching your request. "
            "Try different keywords, or let me know your budget and category!"
        )
    top = products[0]
    count = len(products)
    intro = f"I found {count} product{'s' if count > 1 else ''} for you." if count > 1 else f"Here's a great match:"
    stock = "In stock." if top.in_stock else "Note: currently out of stock."
    return (
        f"{intro} Top pick: {top.name} by {top.brand} at ₹{top.price:,.0f}. "
        f"{top.description[:100]}... {stock} "
        f"Let me know if you'd like cheaper options or more details!"
    )


def _summarise_query(query: str, price_ceiling: Optional[float]) -> str:
    """Human-readable summary of how the query was interpreted."""
    parts = [f'Searching for: "{query}"']
    if price_ceiling:
        parts.append(f"Price filter: under ₹{price_ceiling:,.0f}")
    return " | ".join(parts)
