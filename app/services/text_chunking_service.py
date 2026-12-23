import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status

from app.core.config import Settings, settings
from app.schemas.report import (
    ChunkingStatistics,
    ReportChunkingResponse,
    TextChunk,
)
from app.services.file_service import validate_report_id
from app.services.text_preprocessing_service import preprocess_pages

# Common abbreviations that should not trigger sentence splits
COMMON_ABBREVIATIONS = {
    "mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.",
    "inc.", "ltd.", "corp.", "co.", "plc.", "llc.", "vs.",
    "no.", "fig.", "e.g.", "i.e.", "etc.", "approx.",
}

# Candidate sentence boundary: punctuation followed by whitespace and start of next sentence
SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'\u20b9$\u20ac\u00a3])")


def _validate_chunk_params(
    chunk_size: int,
    chunk_overlap: int,
    min_chunk_size: int,
) -> None:
    """Validate chunking configuration values."""
    if chunk_size <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="chunk_size must be greater than 0.",
        )
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="chunk_overlap must be >= 0 and less than chunk_size.",
        )
    if min_chunk_size < 0 or min_chunk_size > chunk_size:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_chunk_size must be >= 0 and <= chunk_size.",
        )


def _split_into_sentences(paragraph: str) -> list[str]:
    """Split a paragraph into sentences while avoiding common abbreviation splits."""
    parts = SENTENCE_SPLIT_PATTERN.split(paragraph)
    sentences: list[str] = []
    for part in parts:
        cleaned = part.strip()
        if not cleaned:
            continue
        if sentences:
            last_word = sentences[-1].rsplit(None, 1)[-1].lower()
            if last_word in COMMON_ABBREVIATIONS:
                sentences[-1] = f"{sentences[-1]} {cleaned}"
                continue
        sentences.append(cleaned)
    return sentences


def _split_oversized_text(text: str, max_length: int) -> list[str]:
    """Fallback splitter on word boundaries (or hard slice) for giant single sentences."""
    words = text.split()
    pieces: list[str] = []
    current = ""

    for word in words:
        if len(word) > max_length:
            if current:
                pieces.append(current)
                current = ""
            for start in range(0, len(word), max_length):
                pieces.append(word[start : start + max_length])
            continue

        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_length:
            current = candidate
        else:
            if current:
                pieces.append(current)
            current = word

    if current:
        pieces.append(current)
    return pieces


def _build_text_units(
    preprocessed_pages: list[tuple[int, str]],
    chunk_size: int,
) -> list[tuple[str, int, str]]:
    """Split page texts into ordered ``(text, page_number, separator)`` units.

    Prefers paragraph boundaries first, then sentence boundaries for paragraphs
    exceeding ``chunk_size``, then word boundaries if a single sentence is too long.
    """
    units: list[tuple[str, int, str]] = []

    for page_number, page_text in preprocessed_pages:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", page_text) if p.strip()]
        for paragraph in paragraphs:
            if len(paragraph) <= chunk_size:
                units.append((paragraph, page_number, "\n\n"))
            else:
                sentences = _split_into_sentences(paragraph)
                for idx, sentence in enumerate(sentences):
                    sep = "\n\n" if idx == 0 else " "
                    if len(sentence) <= chunk_size:
                        units.append((sentence, page_number, sep))
                    else:
                        sub_parts = _split_oversized_text(sentence, chunk_size)
                        for sub_idx, part in enumerate(sub_parts):
                            part_sep = sep if sub_idx == 0 else " "
                            units.append((part, page_number, part_sep))

    return units


def _join_units(units: list[tuple[str, int, str]]) -> str:
    """Join a sequence of text units using their preserved boundary separators."""
    if not units:
        return ""
    parts = [units[0][0]]
    for text, _page_num, separator in units[1:]:
        parts.append(separator)
        parts.append(text)
    return "".join(parts).strip()


def _extract_overlap_units(
    units: list[tuple[str, int, str]],
    overlap_chars: int,
) -> list[tuple[str, int, str]]:
    """Select trailing units up to ``overlap_chars`` for context continuity.

    Never returns all units from the previous chunk so chunks keep advancing.
    """
    if overlap_chars <= 0 or not units:
        return []

    overlap: list[tuple[str, int, str]] = []
    total_len = 0

    for unit in reversed(units):
        unit_text, page_num, sep = unit
        unit_len = len(unit_text) + (len(sep) if overlap else 0)
        if total_len + unit_len <= overlap_chars:
            overlap.insert(0, unit)
            total_len += unit_len
        else:
            break

    # If the trailing unit alone exceeded overlap_chars, keep a word-aligned tail
    if not overlap:
        last_text, last_page, _sep = units[-1]
        if len(last_text) > overlap_chars:
            tail = last_text[-overlap_chars:]
            first_space = tail.find(" ")
            if first_space != -1 and first_space < len(tail) - 1:
                tail = tail[first_space + 1 :]
            tail = tail.strip()
            if tail:
                overlap = [(tail, last_page, " ")]

    # Ensure we never carry over the entire previous chunk
    if len(overlap) == len(units):
        return []

    return overlap


def chunk_preprocessed_pages(
    preprocessed_pages: list[tuple[int, str]],
    report_id: str,
    filename: str,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
    min_chunk_size: int = 200,
) -> list[TextChunk]:
    """Divide preprocessed page-wise text into ordered, overlapping chunks."""
    _validate_chunk_params(chunk_size, chunk_overlap, min_chunk_size)

    units = _build_text_units(preprocessed_pages, chunk_size=chunk_size)
    if not units:
        return []

    raw_chunks: list[tuple[str, list[int]]] = []
    current_units: list[tuple[str, int, str]] = []

    for unit in units:
        candidate_text = _join_units([*current_units, unit])
        if current_units and len(candidate_text) > chunk_size:
            chunk_text = _join_units(current_units)
            page_numbers = sorted({u[1] for u in current_units})
            if chunk_text:
                raw_chunks.append((chunk_text, page_numbers))

            overlap_units = _extract_overlap_units(current_units, chunk_overlap)
            # Only keep overlap if adding the next unit still fits inside chunk_size
            if overlap_units and len(_join_units([*overlap_units, unit])) <= chunk_size:
                current_units = [*overlap_units, unit]
            else:
                current_units = [unit]
        else:
            current_units.append(unit)

    # Flush final buffer
    if current_units:
        final_text = _join_units(current_units)
        final_pages = sorted({u[1] for u in current_units})
        if final_text:
            raw_chunks.append((final_text, final_pages))

    # Merge an undersized trailing chunk into the previous one when practical
    if (
        len(raw_chunks) >= 2
        and len(raw_chunks[-1][0]) < min_chunk_size
        and len(raw_chunks[-2][0]) + 2 + len(raw_chunks[-1][0]) <= chunk_size + min_chunk_size
    ):
        prev_text, prev_pages = raw_chunks[-2]
        last_text, last_pages = raw_chunks[-1]
        merged_text = f"{prev_text}\n\n{last_text}".strip()
        merged_pages = sorted(set(prev_pages) | set(last_pages))
        raw_chunks[-2] = (merged_text, merged_pages)
        raw_chunks.pop()

    # Deduplicate and build final structured TextChunk objects
    seen_texts: set[str] = set()
    final_chunks: list[TextChunk] = []

    for text, page_numbers in raw_chunks:
        cleaned = text.strip()
        if not cleaned or cleaned in seen_texts:
            continue
        seen_texts.add(cleaned)
        chunk_index = len(final_chunks)
        final_chunks.append(
            TextChunk(
                chunk_id=str(uuid4()),
                report_id=report_id,
                filename=filename,
                chunk_index=chunk_index,
                text=cleaned,
                page_numbers=page_numbers,
                character_count=len(cleaned),
            )
        )

    return final_chunks


def _compute_statistics(chunks: list[TextChunk]) -> ChunkingStatistics:
    """Calculate summary character and count statistics across chunks."""
    if not chunks:
        return ChunkingStatistics(
            total_chunks=0,
            total_characters=0,
            average_chunk_size=0.0,
            min_chunk_characters=0,
            max_chunk_characters=0,
        )
    lengths = [chunk.character_count for chunk in chunks]
    total_chars = sum(lengths)
    return ChunkingStatistics(
        total_chunks=len(chunks),
        total_characters=total_chars,
        average_chunk_size=round(total_chars / len(chunks), 2),
        min_chunk_characters=min(lengths),
        max_chunk_characters=max(lengths),
    )


def _resolve_json_path(directory: Path, report_id: str) -> Path:
    """Return a path-traversal-safe ``<report_id>.json`` path inside ``directory``."""
    safe_id = validate_report_id(report_id)
    resolved_dir = directory.resolve()
    resolved_dir.mkdir(parents=True, exist_ok=True)
    target = (resolved_dir / f"{safe_id}.json").resolve()
    if target.parent != resolved_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report ID.",
        )
    return target


def _load_extraction_json(extraction_path: Path) -> dict[str, Any]:
    """Load and minimally validate saved extraction JSON from Phase 4."""
    if not extraction_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Extracted text not found for this report. Run extraction first.",
        )
    try:
        payload = json.loads(extraction_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("pages"), list):
            raise ValueError("Missing pages list")
        if "report_id" not in payload or "filename" not in payload:
            raise ValueError("Missing report identifiers")
        return payload
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Saved extraction data is invalid or corrupted.",
        )


def _load_cached_chunks(
    chunks_path: Path,
    expected_chunk_size: int,
    expected_overlap: int,
    expected_min_size: int,
) -> ReportChunkingResponse | None:
    """Return saved chunking results if valid and matching requested config."""
    if not chunks_path.is_file():
        return None
    try:
        payload = json.loads(chunks_path.read_text(encoding="utf-8"))
        cfg = payload["chunking_config"]
        if (
            cfg["chunk_size"] != expected_chunk_size
            or cfg["chunk_overlap"] != expected_overlap
            or cfg["min_chunk_size"] != expected_min_size
        ):
            return None

        chunks = [TextChunk(**chunk) for chunk in payload["chunks"]]
        stats = ChunkingStatistics(**payload["statistics"])
        return ReportChunkingResponse(
            success=True,
            report_id=payload["report_id"],
            filename=payload["filename"],
            extraction_status=payload["extraction_status"],
            total_chunks=stats.total_chunks,
            total_characters=stats.total_characters,
            average_chunk_size=stats.average_chunk_size,
            chunk_size=cfg["chunk_size"],
            chunk_overlap=cfg["chunk_overlap"],
            min_chunk_size=cfg["min_chunk_size"],
            statistics=stats,
            chunked_at=payload["chunked_at"],
            cached=True,
            chunks=chunks,
        )
    except Exception:
        return None


def _save_chunks_json(chunks_path: Path, response: ReportChunkingResponse) -> None:
    """Save generated chunks and metadata to disk as structured JSON."""
    payload = {
        "report_id": response.report_id,
        "filename": response.filename,
        "extraction_status": response.extraction_status,
        "chunked_at": response.chunked_at,
        "chunking_config": {
            "chunk_size": response.chunk_size,
            "chunk_overlap": response.chunk_overlap,
            "min_chunk_size": response.min_chunk_size,
        },
        "statistics": response.statistics.model_dump(),
        "chunks": [chunk.model_dump() for chunk in response.chunks],
    }
    chunks_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def chunk_and_save_report(
    report_id: str,
    rechunk: bool = False,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
    min_chunk_size: int | None = None,
    config: Settings | None = None,
) -> ReportChunkingResponse:
    """Preprocess extracted text for a report, generate chunks, and save JSON."""
    cfg = config or settings
    target_chunk_size = cfg.chunk_size if chunk_size is None else chunk_size
    target_overlap = cfg.chunk_overlap if chunk_overlap is None else chunk_overlap
    target_min_size = cfg.min_chunk_size if min_chunk_size is None else min_chunk_size

    _validate_chunk_params(target_chunk_size, target_overlap, target_min_size)

    extraction_path = _resolve_json_path(cfg.resolved_extracted_text_dir, report_id)
    extraction_payload = _load_extraction_json(extraction_path)

    extraction_status = extraction_payload.get("extraction_status", "completed")
    if extraction_status == "extraction_failed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cannot chunk a report whose extraction failed.",
        )

    chunks_path = _resolve_json_path(cfg.resolved_chunks_dir, report_id)
    if not rechunk:
        cached = _load_cached_chunks(
            chunks_path=chunks_path,
            expected_chunk_size=target_chunk_size,
            expected_overlap=target_overlap,
            expected_min_size=target_min_size,
        )
        if cached is not None:
            return cached

    try:
        preprocessed_pages = preprocess_pages(extraction_payload["pages"])
        if not preprocessed_pages:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="No usable extracted text is available to chunk.",
            )

        chunks = chunk_preprocessed_pages(
            preprocessed_pages=preprocessed_pages,
            report_id=extraction_payload["report_id"],
            filename=extraction_payload["filename"],
            chunk_size=target_chunk_size,
            chunk_overlap=target_overlap,
            min_chunk_size=target_min_size,
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while preprocessing and chunking the report.",
        )

    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No usable text chunks could be generated for this report.",
        )

    stats = _compute_statistics(chunks)
    response = ReportChunkingResponse(
        success=True,
        report_id=extraction_payload["report_id"],
        filename=extraction_payload["filename"],
        extraction_status=extraction_status,
        total_chunks=stats.total_chunks,
        total_characters=stats.total_characters,
        average_chunk_size=stats.average_chunk_size,
        chunk_size=target_chunk_size,
        chunk_overlap=target_overlap,
        min_chunk_size=target_min_size,
        statistics=stats,
        chunked_at=datetime.now(timezone.utc).isoformat(),
        cached=False,
        chunks=chunks,
    )

    _save_chunks_json(chunks_path, response)
    return response
