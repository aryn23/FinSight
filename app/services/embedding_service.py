from functools import lru_cache
from typing import Any

from fastapi import HTTPException, status

from app.core.config import Settings, settings


@lru_cache(maxsize=4)
def load_embedding_model(model_name: str) -> Any:
    """Load and cache a local Sentence Transformers model by name.

    Caching avoids reloading model weights on every API request. The import is
    done lazily so app startup and mocked tests stay fast.
    """
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(model_name)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to load the local embedding model.",
        )


def clear_embedding_model_cache() -> None:
    """Clear the cached embedding model instances (useful in tests)."""
    load_embedding_model.cache_clear()


def generate_embeddings(
    texts: list[str],
    model_name: str | None = None,
    batch_size: int | None = None,
    normalize: bool | None = None,
    config: Settings | None = None,
) -> list[list[float]]:
    """Generate normalized numerical embedding vectors for a list of texts.

    Runs strictly locally using Sentence Transformers without calling any
    external embedding API.
    """
    if not texts:
        return []

    cfg = config or settings
    cleaned_texts: list[str] = []
    for text in texts:
        stripped = (text or "").strip()
        if not stripped:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot generate embeddings for empty text.",
            )
        cleaned_texts.append(stripped)

    chosen_model = model_name or cfg.embedding_model_name
    chosen_batch_size = batch_size or cfg.embedding_batch_size
    should_normalize = cfg.embedding_normalize if normalize is None else normalize

    model = load_embedding_model(chosen_model)
    try:
        raw_vectors = model.encode(
            cleaned_texts,
            batch_size=chosen_batch_size,
            normalize_embeddings=should_normalize,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [
            [float(value) for value in vector]
            for vector in raw_vectors
        ]
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate text embeddings.",
        )


def generate_query_embedding(
    query: str,
    model_name: str | None = None,
    normalize: bool | None = None,
    config: Settings | None = None,
) -> list[float]:
    """Generate an embedding vector for a single search query."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Search query cannot be empty.",
        )
    embeddings = generate_embeddings(
        texts=[cleaned_query],
        model_name=model_name,
        batch_size=1,
        normalize=normalize,
        config=config,
    )
    return embeddings[0]
