import json
from pathlib import Path
from typing import Any

import chromadb
from fastapi import HTTPException, status

from app.core.config import Settings, settings
from app.schemas.report import (
    ReportIndexResponse,
    SearchResponse,
    SearchResultItem,
)
from app.services.embedding_service import (
    generate_embeddings,
    generate_query_embedding,
)
from app.services.file_service import validate_report_id

# Reuse PersistentClient instances keyed by resolved directory path
_clients: dict[str, chromadb.ClientAPI] = {}


def reset_chromadb_clients() -> None:
    """Clear cached ChromaDB client references (useful for isolated tests)."""
    _clients.clear()


def _get_client(config: Settings) -> chromadb.ClientAPI:
    """Return a cached PersistentClient anchored at config.resolved_chromadb_dir."""
    db_path = config.resolved_chromadb_dir.resolve()
    db_path.mkdir(parents=True, exist_ok=True)
    key = str(db_path)

    client = _clients.get(key)
    if client is None:
        try:
            client = chromadb.PersistentClient(path=key)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to initialize the vector database.",
            )
        _clients[key] = client
    return client


def get_collection(config: Settings | None = None) -> Any:
    """Return (or create) the persistent ChromaDB collection using cosine space."""
    cfg = config or settings
    client = _get_client(cfg)
    try:
        return client.get_or_create_collection(
            name=cfg.chromadb_collection_name,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to access the vector database collection.",
        )


def _serialize_page_numbers(page_numbers: list[int]) -> str:
    """Convert a list of page numbers into a ChromaDB-compatible scalar string."""
    return ",".join(str(int(page)) for page in page_numbers)


def _parse_page_numbers(raw_pages: Any) -> list[int]:
    """Convert stored comma-separated page string back into a list of integers."""
    if not raw_pages:
        return []
    result: list[int] = []
    for part in str(raw_pages).split(","):
        cleaned = part.strip()
        if cleaned.isdigit():
            result.append(int(cleaned))
    return result


def _load_chunks_json(report_id: str, config: Settings) -> dict[str, Any]:
    """Load and minimally validate Phase 5 chunk JSON for a report ID."""
    safe_id = validate_report_id(report_id)
    chunks_dir = config.resolved_chunks_dir.resolve()
    chunks_path = (chunks_dir / f"{safe_id}.json").resolve()

    if chunks_path.parent != chunks_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report ID.",
        )
    if not chunks_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chunked text not found for this report. Run chunking first.",
        )

    try:
        payload = json.loads(chunks_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("chunks"), list):
            raise ValueError("Missing chunks list")
        return payload
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Saved chunk data is invalid or corrupted.",
        )


def upsert_chunks(
    chunks: list[dict[str, Any]],
    embeddings: list[list[float]],
    config: Settings | None = None,
) -> int:
    """Insert or update chunks and their embeddings in ChromaDB.

    Uses each chunk's ``chunk_id`` so repeated indexing updates existing records
    in place rather than creating duplicates. Metadata values are strictly scalars.
    """
    if len(chunks) != len(embeddings):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Embedding count does not match chunk count.",
        )
    if not chunks:
        return 0

    collection = get_collection(config=config)
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict[str, Any]] = []

    for chunk in chunks:
        ids.append(str(chunk["chunk_id"]))
        documents.append(str(chunk["text"]))
        metadatas.append(
            {
                "report_id": str(chunk["report_id"]),
                "filename": str(chunk["filename"]),
                "chunk_index": int(chunk["chunk_index"]),
                "page_numbers": _serialize_page_numbers(chunk.get("page_numbers", [])),
                "character_count": int(chunk.get("character_count", len(chunk["text"]))),
            }
        )

    try:
        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store embeddings in the vector database.",
        )
    return len(ids)


def _remove_stale_report_chunks(
    report_id: str,
    valid_ids: set[str],
    config: Settings,
) -> None:
    """Delete any previously stored IDs for ``report_id`` not in ``valid_ids``."""
    collection = get_collection(config=config)
    try:
        existing = collection.get(where={"report_id": report_id}, include=[])
        existing_ids = set(existing.get("ids") or [])
        stale_ids = sorted(existing_ids - valid_ids)
        if stale_ids:
            collection.delete(ids=stale_ids)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to clean up outdated records in the vector database.",
        )


def get_report_chunks(
    report_id: str,
    config: Settings | None = None,
) -> list[dict[str, Any]]:
    """Retrieve stored chunks and parsed metadata for a given report ID."""
    cfg = config or settings
    safe_id = validate_report_id(report_id)
    collection = get_collection(config=cfg)
    try:
        data = collection.get(
            where={"report_id": safe_id},
            include=["documents", "metadatas"],
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve stored chunks from the vector database.",
        )

    ids = data.get("ids") or []
    documents = data.get("documents") or []
    metadatas = data.get("metadatas") or []

    records: list[dict[str, Any]] = []
    for chunk_id, doc, meta in zip(ids, documents, metadatas):
        meta = meta or {}
        records.append(
            {
                "chunk_id": chunk_id,
                "report_id": str(meta.get("report_id", "")),
                "filename": str(meta.get("filename", "")),
                "chunk_index": int(meta.get("chunk_index", 0)),
                "text": str(doc or ""),
                "page_numbers": _parse_page_numbers(meta.get("page_numbers", "")),
                "character_count": int(meta.get("character_count", len(doc or ""))),
            }
        )
    records.sort(key=lambda item: item["chunk_index"])
    return records


def count_indexed_chunks(
    report_id: str | None = None,
    config: Settings | None = None,
) -> int:
    """Count total indexed chunks, optionally filtered to one report ID."""
    cfg = config or settings
    collection = get_collection(config=cfg)
    try:
        if report_id is None:
            return int(collection.count())
        existing = collection.get(where={"report_id": report_id}, include=[])
        return len(existing.get("ids") or [])
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to inspect the vector database.",
        )


def index_report(
    report_id: str,
    config: Settings | None = None,
) -> ReportIndexResponse:
    """Load chunk JSON, compute local embeddings in batches, and upsert into ChromaDB."""
    cfg = config or settings
    payload = _load_chunks_json(report_id, config=cfg)
    chunks = payload["chunks"]

    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No chunks are available to index for this report.",
        )

    texts = [str(chunk.get("text", "")) for chunk in chunks]
    embeddings = generate_embeddings(
        texts=texts,
        model_name=cfg.embedding_model_name,
        batch_size=cfg.embedding_batch_size,
        normalize=cfg.embedding_normalize,
        config=cfg,
    )

    indexed_count = upsert_chunks(chunks=chunks, embeddings=embeddings, config=cfg)
    valid_ids = {str(chunk["chunk_id"]) for chunk in chunks}
    _remove_stale_report_chunks(report_id=validate_report_id(report_id), valid_ids=valid_ids, config=cfg)

    return ReportIndexResponse(
        success=True,
        report_id=str(payload.get("report_id", report_id)),
        total_chunks=len(chunks),
        indexed_chunks=indexed_count,
        collection=cfg.chromadb_collection_name,
        embedding_model=cfg.embedding_model_name,
        embedding_dimension=len(embeddings[0]) if embeddings else 0,
        status="indexed",
    )


def semantic_search(
    query: str,
    report_id: str | None = None,
    top_k: int = 5,
    config: Settings | None = None,
) -> SearchResponse:
    """Perform vector similarity search over indexed chunks (retrieval only, no LLM)."""
    cfg = config or settings
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Search query cannot be empty.",
        )

    safe_report_id: str | None = None
    if report_id is not None and report_id.strip():
        safe_report_id = validate_report_id(report_id.strip())

    available = count_indexed_chunks(report_id=safe_report_id, config=cfg)
    if available == 0:
        detail = (
            "No indexed chunks found for the specified report_id."
            if safe_report_id
            else "No indexed chunks are available yet. Index a report first."
        )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

    query_embedding = generate_query_embedding(
        query=cleaned_query,
        model_name=cfg.embedding_model_name,
        normalize=cfg.embedding_normalize,
        config=cfg,
    )

    collection = get_collection(config=cfg)
    n_results = min(top_k, available)
    query_kwargs: dict[str, Any] = {
        "query_embeddings": [query_embedding],
        "n_results": n_results,
        "include": ["documents", "metadatas", "distances"],
    }
    if safe_report_id:
        query_kwargs["where"] = {"report_id": safe_report_id}

    try:
        raw_results = collection.query(**query_kwargs)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute semantic search.",
        )

    ids = (raw_results.get("ids") or [[]])[0]
    documents = (raw_results.get("documents") or [[]])[0]
    metadatas = (raw_results.get("metadatas") or [[]])[0]
    distances = (raw_results.get("distances") or [[]])[0]

    items: list[SearchResultItem] = []
    for chunk_id, doc, meta, dist in zip(ids, documents, metadatas, distances):
        meta = meta or {}
        distance_val = round(float(dist), 6)
        similarity_val = round(max(-1.0, min(1.0, 1.0 - float(dist))), 6)
        items.append(
            SearchResultItem(
                chunk_id=str(chunk_id),
                report_id=str(meta.get("report_id", "")),
                filename=str(meta.get("filename", "")),
                chunk_index=int(meta.get("chunk_index", 0)),
                text=str(doc or ""),
                page_numbers=_parse_page_numbers(meta.get("page_numbers", "")),
                similarity_score=similarity_val,
                distance=distance_val,
            )
        )

    return SearchResponse(
        success=True,
        query=cleaned_query,
        report_id=safe_report_id,
        top_k=top_k,
        total_results=len(items),
        collection=cfg.chromadb_collection_name,
        results=items,
    )
