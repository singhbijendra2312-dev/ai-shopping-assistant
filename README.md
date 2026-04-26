# AI Shopping Assistant — Backend

B2B SaaS AI shopping assistant that embeds into any eCommerce site as a chat widget.

---

## Quick Start (5 minutes)

### 1. Prerequisites
- Python 3.10+
- ~500 MB disk space (for the embedding model, downloaded once)

### 2. Install dependencies
```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure environment
```bash
cp .env.example .env
# Phase 1 needs no changes — all defaults work
```

### 4. Start the server
```bash
uvicorn app.main:app --reload --port 8000
```

Open **http://localhost:8000/docs** for the interactive API explorer.

---

## Project Structure

```
backend/
├── app/
│   ├── main.py                  # FastAPI app, startup, CORS
│   ├── core/
│   │   └── config.py            # All settings (env vars / .env)
│   ├── models/
│   │   └── schemas.py           # Pydantic request/response schemas
│   ├── routers/
│   │   ├── catalog.py           # POST /upload-catalog, GET /catalog/{id}
│   │   └── chat.py              # POST /chat
│   └── services/
│       ├── catalog_service.py   # SQLite CRUD
│       └── search_service.py    # FAISS semantic search + keyword fallback
├── data/
│   └── sample_catalog.json      # 20-product demo catalog
├── tests/
│   └── test_api.py
├── .env.example
└── requirements.txt
```

---

## API Reference

### Upload a catalog

```bash
curl -X POST http://localhost:8000/api/v1/upload-catalog \
  -H "Content-Type: application/json" \
  -d @data/sample_catalog.json
```

**Response:**
```json
{
  "client_id": "demo-store",
  "products_indexed": 20,
  "message": "Successfully indexed 20 products. Total catalog size: 20 products."
}
```

---

### Chat — basic query

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "client_id": "demo-store",
    "session_id": "user-abc",
    "message": "I need running shoes under 5000"
  }'
```

**Response:**
```json
{
  "session_id": "user-abc",
  "message": "Here are 3 products that match your request:\n\nMy top pick is **Nike Air Zoom Pegasus 40** (₹4,999) — It's by **Nike**, and it's a solid mid-range option, currently in stock.\n\nLet me know if you'd like cheaper options...",
  "products": [
    {
      "id": "SHOE-001",
      "name": "Nike Air Zoom Pegasus 40 Running Shoes",
      "price": 4999,
      "description": "Lightweight daily trainer...",
      "category": "footwear",
      "brand": "Nike",
      "tags": ["running", "shoes", "sports"],
      "image_url": "...",
      "in_stock": true,
      "score": 0.8412
    }
  ],
  "query_understood": "Searching for: \"I need running shoes under 5000\" | Price filter: under ₹5,000"
}
```

---

### Chat — follow-up queries

```bash
# After the first query, ask for cheaper options
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "client_id": "demo-store",
    "session_id": "user-abc",
    "message": "show me cheaper options"
  }'
```

---

### Upload via CSV

```bash
curl -X POST http://localhost:8000/api/v1/upload-catalog/csv \
  -F "client_id=my-store" \
  -F "file=@/path/to/products.csv"
```

CSV must have columns: `id, name, price` (required) + `description, category, brand, tags, image_url, in_stock` (optional).

---

### List catalog

```bash
curl http://localhost:8000/api/v1/catalog/demo-store
```

---

## How It Works

```
User query
    │
    ▼
[Query Parser]  ──── extracts price ceiling, follow-up intent
    │
    ▼
[Semantic Search]  ── sentence-transformers encodes query
    │               ── FAISS cosine similarity against catalog vectors
    │               ── returns products above threshold (default 0.25)
    │
    ├─ (if no confident results)
    │
    ▼
[Keyword Fallback]  ─ token overlap + price filter
    │
    ▼
[Response Builder]  ─ rule-based (Phase 1) / LLM (Phase 2)
    │
    ▼
JSON response → frontend widget
```

---

## Running Tests

```bash
pytest tests/ -v
```

---

## Phase Roadmap

| Phase | Status | Description |
|-------|--------|-------------|
| 0 | ✅ Done | Project structure, config, schemas, sample data |
| 1 | ✅ Done | FastAPI + SQLite + FAISS semantic search |
| 2 | 🔜 Next | LLM integration (Groq free tier or OpenAI) + conversation memory |
| 3 | 🔜 | React chat widget |
| 4 | 🔜 | API key auth + multi-tenant SaaS features |
| 5 | 🔜 | Redis sessions, scaling, advanced recommendations |

---

## Phase 2 Preview — Add Groq LLM (free)

1. Get a free API key at https://console.groq.com
2. Set in `.env`:
   ```
   LLM_PROVIDER=groq
   GROQ_API_KEY=your_key_here
   LLM_MODEL=llama3-8b-8192
   ```
3. The `_build_response()` function in `routers/chat.py` is the only thing that needs to change — swap the rule-based string for a Groq API call with products injected as context.

---

## Cost Analysis

| Component | Phase 1 | Phase 2 (Groq) | Phase 2 (OpenAI) |
|-----------|---------|----------------|------------------|
| Embeddings | $0 (local) | $0 (local) | ~$0.02/1M tokens |
| Search | $0 (FAISS) | $0 (FAISS) | $0 (FAISS) |
| LLM | $0 (none) | $0 (free tier) | ~$0.50/1M tokens |
| Storage | $0 (SQLite) | $0 (SQLite) | $0 (SQLite) |
| **Total** | **$0** | **$0** | **~$0.50/1M tokens** |
