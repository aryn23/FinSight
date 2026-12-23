import json
import re
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status

from app.core.config import Settings, settings

# Standard PDF file header signature (magic bytes)
PDF_MAGIC_BYTES = b"%PDF-"

# Read uploads in 1 MB chunks to avoid loading oversized files into memory
CHUNK_SIZE = 1024 * 1024

# Safe characters permitted in a report ID when resolving stored files
REPORT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def sanitize_filename(raw_filename: str | None) -> str:
    """Strip directory paths and reject unsafe or empty filenames."""
    if not raw_filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is missing.",
        )

    # Normalize Windows backslashes so traversal patterns are stripped on all OSes
    normalized = raw_filename.replace("\\", "/")
    safe_name = Path(normalized).name.strip()

    if not safe_name or safe_name in {".", ".."} or "\x00" in safe_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename.",
        )

    return safe_name


def validate_pdf_extension(filename: str, allowed_extension: str) -> None:
    """Ensure the uploaded file has the allowed extension (case-insensitive)."""
    extension = Path(filename).suffix.lower()
    if extension != allowed_extension.lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file extension. Only {allowed_extension} files are allowed.",
        )


def validate_pdf_signature(header: bytes) -> None:
    """Verify the file begins with the PDF magic-byte signature (%PDF-)."""
    if not header.startswith(PDF_MAGIC_BYTES):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file content. Uploaded file is not a valid PDF.",
        )


def _remove_file_quietly(path: Path) -> None:
    """Remove a partially written file if it exists."""
    if path.exists():
        path.unlink()


def validate_report_id(report_id: str) -> str:
    """Ensure a report ID contains only safe filename characters."""
    if not report_id or not REPORT_ID_PATTERN.fullmatch(report_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report ID.",
        )
    return report_id


def save_report_metadata(
    report_id: str,
    original_filename: str,
    config: Settings | None = None,
) -> None:
    """Store lightweight upload metadata (such as original filename) by report ID."""
    cfg = config or settings
    metadata_dir = cfg.resolved_metadata_dir.resolve()
    metadata_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = (metadata_dir / f"{report_id}.json").resolve()
    if metadata_path.parent != metadata_dir:
        return
    metadata_path.write_text(
        json.dumps({"report_id": report_id, "filename": original_filename}, indent=2),
        encoding="utf-8",
    )


def get_report_filename(
    report_id: str,
    config: Settings | None = None,
) -> str:
    """Return the original uploaded filename for a report ID, or a safe fallback."""
    cfg = config or settings
    safe_id = validate_report_id(report_id)
    metadata_dir = cfg.resolved_metadata_dir.resolve()
    metadata_path = (metadata_dir / f"{safe_id}.json").resolve()
    if metadata_path.parent == metadata_dir and metadata_path.is_file():
        try:
            data = json.loads(metadata_path.read_text(encoding="utf-8"))
            filename = data.get("filename")
            if isinstance(filename, str) and filename.strip():
                return filename.strip()
        except Exception:
            pass
    return f"{safe_id}{cfg.allowed_extension.lower()}"


def get_report_pdf_path(
    report_id: str,
    config: Settings | None = None,
) -> Path:
    """Locate the stored PDF file for a report ID, returning 404 if missing."""
    cfg = config or settings
    safe_id = validate_report_id(report_id)
    upload_dir = cfg.resolved_upload_dir.resolve()
    target_path = (upload_dir / f"{safe_id}{cfg.allowed_extension.lower()}").resolve()

    if target_path.parent != upload_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report ID.",
        )
    if not target_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not found.",
        )
    return target_path


async def save_annual_report(
    file: UploadFile,
    config: Settings | None = None,
) -> tuple[str, str]:
    """Validate and store an uploaded PDF annual report on disk.

    Returns a tuple of ``(report_id, sanitized_original_filename)``.
    Files are stored using a generated UUID filename so uploads never collide
    and user-supplied names cannot cause path traversal.
    """
    cfg = config or settings
    sanitized_name = sanitize_filename(file.filename)
    validate_pdf_extension(sanitized_name, cfg.allowed_extension)

    upload_dir = cfg.resolved_upload_dir.resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    report_id = str(uuid4())
    stored_filename = f"{report_id}{cfg.allowed_extension.lower()}"
    target_path = (upload_dir / stored_filename).resolve()

    # Defense-in-depth check to ensure the target stays inside upload_dir
    if target_path.parent != upload_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid destination path.",
        )

    max_bytes = cfg.max_upload_size_bytes
    total_bytes = 0
    is_first_chunk = True

    try:
        with target_path.open("wb") as buffer:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break

                if is_first_chunk:
                    is_first_chunk = False
                    validate_pdf_signature(chunk)

                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=(
                            f"File exceeds the maximum allowed size of "
                            f"{cfg.max_upload_size_mb} MB."
                        ),
                    )

                buffer.write(chunk)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )
    except HTTPException:
        _remove_file_quietly(target_path)
        raise
    except Exception:
        _remove_file_quietly(target_path)
        raise
    finally:
        await file.close()

    save_report_metadata(report_id, sanitized_name, config=cfg)
    return report_id, sanitized_name
