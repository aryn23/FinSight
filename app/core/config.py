import json
from pathlib import Path
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root directory (FinSight/)
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FinSight"
    app_description: str = "AI-Powered Annual Report Analyzer"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"

    # Base persistent data directory (mount a persistent disk here in production)
    data_dir: Path = Path("data")

    # File upload settings
    max_upload_size_mb: int = 50
    allowed_extension: str = ".pdf"
    upload_dir: Path | None = None
    metadata_dir: Path | None = None

    # PDF text extraction settings
    extracted_text_dir: Path | None = None
    min_usable_chars_per_page: int = 20
    low_text_ratio_threshold: float = 50.0  # percentage of pages with usable text

    # Text chunking settings
    chunks_dir: Path | None = None
    chunk_size: int = 1000
    chunk_overlap: int = 150
    min_chunk_size: int = 200

    # Embedding & vector database settings
    embedding_model_name: str = "all-MiniLM-L6-v2"
    embedding_batch_size: int = 32
    embedding_normalize: bool = True
    chromadb_dir: Path | None = None
    chromadb_collection_name: str = "finsight_reports"

    # External service credentials (never hardcode real secrets)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash"
    gemini_temperature: float = 0.1
    gemini_max_output_tokens: int = 1024
    gemini_timeout_seconds: float = 30.0

    # RAG grounding settings
    rag_relevance_threshold: float = 0.25
    rag_default_top_k: int = 5

    # Financial analysis settings
    financial_analysis_dir: Path | None = None

    # CORS origins (accepts JSON array or comma-separated string via CORS_ORIGINS)
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    def _resolve_storage_dir(self, override: Path | None, default_subdir: str) -> Path:
        if override is not None:
            return override if override.is_absolute() else BASE_DIR / override
        base = self.data_dir if self.data_dir.is_absolute() else BASE_DIR / self.data_dir
        return base / default_subdir

    @property
    def max_upload_size_bytes(self) -> int:
        """Maximum allowed upload size in bytes."""
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def resolved_upload_dir(self) -> Path:
        """Return an absolute upload directory path anchored to DATA_DIR."""
        return self._resolve_storage_dir(self.upload_dir, "annual_reports")

    @property
    def resolved_metadata_dir(self) -> Path:
        """Return an absolute report metadata directory path."""
        return self._resolve_storage_dir(self.metadata_dir, "report_metadata")

    @property
    def resolved_extracted_text_dir(self) -> Path:
        """Return an absolute extracted text JSON directory path."""
        return self._resolve_storage_dir(self.extracted_text_dir, "extracted_text")

    @property
    def resolved_chunks_dir(self) -> Path:
        """Return an absolute text chunks JSON directory path."""
        return self._resolve_storage_dir(self.chunks_dir, "chunks")

    @property
    def resolved_chromadb_dir(self) -> Path:
        """Return an absolute ChromaDB persistence directory path."""
        return self._resolve_storage_dir(self.chromadb_dir, "chromadb")

    @property
    def resolved_financial_analysis_dir(self) -> Path:
        """Return an absolute financial analysis JSON directory path."""
        return self._resolve_storage_dir(self.financial_analysis_dir, "financial_analysis")


settings = Settings()
