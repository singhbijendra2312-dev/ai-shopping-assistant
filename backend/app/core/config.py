"""
app/core/config.py
------------------
Central configuration loaded from environment variables (or .env file).
All magic constants live here — never scattered across files.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    # ── App ────────────────────────────────────────────────────────────────
    APP_NAME: str = "AI Shopping Assistant"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False

    # ── Database ───────────────────────────────────────────────────────────
    # SQLite path. Use ":memory:" for tests.
    DATABASE_URL: str = "sqlite:///./shopping_assistant.db"

    # ── Embeddings ─────────────────────────────────────────────────────────
    # Free, local, ~80 MB download on first run. No API key needed.
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    EMBEDDING_DIM: int = 384          # all-MiniLM-L6-v2 output dimension

    # ── Search ────────────────────────────────────────────────────────────
    TOP_K_RESULTS: int = 5            # how many products to return per query
    SIMILARITY_THRESHOLD: float = 0.25  # cosine similarity floor (0–1)

    # ── LLM (Phase 2) ─────────────────────────────────────────────────────
    # Leave blank in Phase 1; the chat endpoint works without it.
    OPENAI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    LLM_PROVIDER: str = "none"        # "none" | "openai" | "groq" | "ollama"
    LLM_MODEL: str = "llama3-8b-8192" # groq default; ollama ignores this, uses OLLAMA_MODEL

    # ── Ollama (local, free — no API key needed) ───────────────────────────
    OLLAMA_BASE_URL: str = "http://localhost:11434/v1"
    OLLAMA_MODEL: str = "llama3.1"    # must match what you pulled: `ollama pull llama3.1`

    # ── Admin ─────────────────────────────────────────────────────────────
    # Set this to enable POST /admin/clients and GET /admin/usage endpoints.
    # Keep this secret — it grants full control over all tenants.
    ADMIN_SECRET: str = ""

    # ── CORS ──────────────────────────────────────────────────────────────
    ALLOWED_ORIGINS: list[str] = ["*"]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )


@lru_cache()
def get_settings() -> Settings:
    """Return cached Settings singleton. Use as a FastAPI dependency."""
    return Settings()


# Module-level convenience alias
settings = get_settings()
