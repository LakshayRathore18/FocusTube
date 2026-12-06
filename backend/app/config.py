from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

QWEN_MODEL = "@cf/qwen/qwen3-embedding-0.6b"
QWEN_DIMENSIONS = 1024
QWEN_CONTEXT_TOKENS = 8192
QWEN_FORMAT_RESERVE = 16
RAG_TOP_K = 6
BGE_RERANK_MODEL = "@cf/baai/bge-reranker-base"
# Application cap. The Cloudflare model schema does not publish a contexts maximum.
RAG_RERANK_MAX_CANDIDATES = 15


class Settings(BaseSettings):
    # Resolve independently of the working directory. Never load Next.js .env.local.
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env", extra="ignore"
    )
    database_url: str = "postgresql+psycopg://focustube:focustube@localhost:5433/focustube_fastapi"
    frontend_origin: str = "http://localhost:3000"
    auth_secret: str = Field(min_length=32)
    cookie_secure: bool = False
    session_days: int = Field(default=7, ge=1, le=30)
    google_client_id: str = ""
    google_client_secret: str = ""
    youtube_api_key: str = ""
    supadata_api_key: str = ""
    apify_api_token: str = Field(default="", repr=False)
    apify_run_timeout_seconds: int = Field(default=90, ge=1, le=120)
    apify_max_total_charge_usd: float = Field(default=0.25, gt=0, allow_inf_nan=False)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-2.5-flash"
    rag_enabled: bool = False
    rag_hybrid_search_enabled: bool = True
    rag_dense_candidates: int = Field(default=20, ge=RAG_TOP_K)
    rag_bm25_candidates: int = Field(default=20, ge=1, le=65535)
    rag_rrf_k: int = Field(default=60, ge=1)
    rag_rerank_enabled: bool = False
    rag_rerank_model: str = Field(
        default=BGE_RERANK_MODEL, max_length=200, pattern=r"^@cf/[a-z0-9_-]+/[a-z0-9][a-z0-9_.-]*$"
    )
    rag_rerank_candidates: int = Field(default=15, ge=RAG_TOP_K, le=RAG_RERANK_MAX_CANDIDATES)
    rag_rerank_timeout_seconds: float = Field(default=5, gt=0, le=10, allow_inf_nan=False)
    cloudflare_account_id: str = Field(default="", repr=False)
    cloudflare_api_token: str = Field(default="", repr=False)
    rag_chunk_size_tokens: int = Field(
        default=512, ge=4, le=QWEN_CONTEXT_TOKENS - QWEN_FORMAT_RESERVE
    )
    rag_chunk_overlap_tokens: int = Field(default=64, ge=0)

    @property
    def transcription_time_allowance(self) -> int:
        return self.apify_run_timeout_seconds + 5 if self.apify_api_token.strip() else 0

    @property
    def ai_claim_seconds(self) -> int:
        return 120 + self.transcription_time_allowance

    @model_validator(mode="after")
    def validate_chunk_overlap(self):
        if self.rag_chunk_overlap_tokens >= self.rag_chunk_size_tokens:
            raise ValueError("RAG_CHUNK_OVERLAP_TOKENS must be smaller than RAG_CHUNK_SIZE_TOKENS")
        return self

    @model_validator(mode="after")
    def validate_origin(self):
        from urllib.parse import urlsplit

        self.frontend_origin = self.frontend_origin.rstrip("/")
        origin = urlsplit(self.frontend_origin)
        if origin.scheme not in {"http", "https"} or not origin.netloc or origin.path:
            raise ValueError("FRONTEND_ORIGIN must be an HTTP(S) origin without a path")
        if origin.scheme != "https" and origin.hostname not in {"localhost", "127.0.0.1"}:
            raise ValueError("Non-local FRONTEND_ORIGIN requires HTTPS")
        if origin.scheme == "https" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true with HTTPS")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
