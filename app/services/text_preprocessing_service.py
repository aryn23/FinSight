import re
from typing import Any

# Unwanted ASCII control characters (excluding \n) and invisible Unicode marks
CONTROL_CHAR_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\u200c\u200d\ufeff\u00ad]")

# Repeated horizontal whitespace (spaces or tabs) within a single line
HORIZONTAL_WHITESPACE_PATTERN = re.compile(r"[ \t]+")

# Three or more consecutive newlines collapsed to a single blank line
EXCESS_NEWLINES_PATTERN = re.compile(r"\n{3,}")


def preprocess_text(text: str) -> str:
    """Conservatively clean extracted annual report text.

    Normalizes whitespace, line endings, blank lines, and removes unwanted
    control characters while preserving punctuation, financial symbols
    (₹, $, €, £, %, commas, decimal points), negative values, dates,
    company names, and numerical figures.
    """
    if not text:
        return ""

    # 1. Normalize line endings (\r\n and \r -> \n)
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")

    # 2. Remove non-printable control and zero-width characters
    cleaned = CONTROL_CHAR_PATTERN.sub("", cleaned)

    # 3. Normalize horizontal whitespace on each line without collapsing paragraphs
    normalized_lines = [
        HORIZONTAL_WHITESPACE_PATTERN.sub(" ", line).strip()
        for line in cleaned.split("\n")
    ]
    cleaned = "\n".join(normalized_lines)

    # 4. Collapse 3+ consecutive newlines down to a single paragraph break
    cleaned = EXCESS_NEWLINES_PATTERN.sub("\n\n", cleaned)

    return cleaned.strip()


def preprocess_pages(pages: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """Preprocess page-wise extraction records while preserving page numbers.

    Returns an ordered list of ``(page_number, cleaned_text)`` tuples containing
    only pages that still have non-empty text after preprocessing.
    """
    preprocessed: list[tuple[int, str]] = []
    for page in pages:
        page_number = int(page["page_number"])
        raw_text = str(page.get("extracted_text") or "")
        cleaned = preprocess_text(raw_text)
        if cleaned:
            preprocessed.append((page_number, cleaned))
    return preprocessed
