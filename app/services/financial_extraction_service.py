import re
from typing import Any

from app.schemas.report import FinancialMetric, PeriodType, StatementScope

# Ordered canonical metric definitions: (canonical_key, display_label, compiled label regex)
# More specific labels MUST appear before broader ones (e.g. operating_profit before revenue).
METRIC_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "operating_cash_flow",
        "Operating Cash Flow",
        re.compile(
            r"\b(?:net\s+cash\s+(?:from|generated\s+from|provided\s+by)\s+operating\s+activities"
            r"|cash\s+flows?\s+from\s+operating\s+activities"
            r"|operating\s+cash\s+flow)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "investing_cash_flow",
        "Investing Cash Flow",
        re.compile(
            r"\b(?:net\s+cash\s+(?:used\s+in|from|generated\s+from)\s+investing\s+activities"
            r"|cash\s+flows?\s+from\s+investing\s+activities"
            r"|investing\s+cash\s+flow)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "financing_cash_flow",
        "Financing Cash Flow",
        re.compile(
            r"\b(?:net\s+cash\s+(?:used\s+in|from|generated\s+from)\s+financing\s+activities"
            r"|cash\s+flows?\s+from\s+financing\s+activities"
            r"|financing\s+cash\s+flow)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "profit_before_tax",
        "Profit Before Tax",
        re.compile(r"\b(?:profit\s+before\s+tax|income\s+before\s+tax|pbt)\b", re.IGNORECASE),
    ),
    (
        "net_income",
        "Profit After Tax / Net Income",
        re.compile(
            r"\b(?:profit\s+after\s+tax|net\s+profit|net\s+income"
            r"|profit\s+for\s+the\s+(?:year|period)|pat)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ebitda",
        "EBITDA",
        re.compile(r"\b(?:ebitda|operating\s+profit\s+before\s+depreciation)\b", re.IGNORECASE),
    ),
    (
        "operating_profit",
        "Operating Profit / EBIT",
        re.compile(
            r"\b(?:operating\s+profit|operating\s+income|profit\s+before\s+interest\s+and\s+tax|ebit)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "operating_expenses",
        "Operating Expenses",
        re.compile(
            r"\b(?:operating\s+expenses?|total\s+expenses?|cost\s+of\s+operations)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "revenue",
        "Revenue / Total Income",
        re.compile(
            r"\b(?:revenue\s+from\s+operations|total\s+revenue|total\s+income"
            r"|net\s+sales|consolidated\s+revenue|revenue|turnover)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "current_assets",
        "Current Assets",
        re.compile(r"\b(?:total\s+)?current\s+assets\b", re.IGNORECASE),
    ),
    (
        "current_liabilities",
        "Current Liabilities",
        re.compile(r"\b(?:total\s+)?current\s+liabilities\b", re.IGNORECASE),
    ),
    (
        "total_assets",
        "Total Assets",
        re.compile(r"\btotal\s+assets\b", re.IGNORECASE),
    ),
    (
        "total_liabilities",
        "Total Liabilities",
        re.compile(r"\btotal\s+liabilities\b", re.IGNORECASE),
    ),
    (
        "total_equity",
        "Total Equity",
        re.compile(
            r"\b(?:total\s+(?:shareholders['’]?\s+|stockholders['’]?\s+)?equity"
            r"|shareholders['’]?\s+equity|net\s+worth)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "cash_and_equivalents",
        "Cash and Cash Equivalents",
        re.compile(r"\bcash\s+and\s+cash\s+equivalents\b", re.IGNORECASE),
    ),
    (
        "total_borrowings",
        "Total Borrowings / Debt",
        re.compile(r"\b(?:total\s+borrowings|total\s+debt|borrowings)\b", re.IGNORECASE),
    ),
]

ALL_METRIC_KEYS = [key for key, _label, _pat in METRIC_PATTERNS]

# Matches financial figures including Indian (1,23,456.78) and international (1,234,567.89)
# formats, optional currency prefix, optional negative sign or accounting parentheses.
# Negative lookahead avoids capturing percentages (e.g. "18.5%") as monetary totals.
NUMBER_TOKEN_PATTERN = re.compile(
    r"(?P<neg_paren>\()?"
    r"(?P<currency>₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)?\s*"
    r"(?P<sign>[-−])?\s*"
    r"(?P<number>(?:\d{1,2}(?:,\d{2})+,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?P<close_paren>\))?"
    r"(?![\d.]|\s*%)",
    re.IGNORECASE,
)

# Financial year patterns: FY2025-26, FY 2026, 2025-26, or year-end date like March 31, 2026
FY_PATTERN = re.compile(
    r"\b(FY\s*20\d{2}\s*[-–]\s*(?:20)?\d{2}|FY\s*20\d{2}|20\d{2}\s*[-–]\s*\d{2})\b",
    re.IGNORECASE,
)
YEAR_ENDED_PATTERN = re.compile(
    r"(?:year\s+ended|as\s+(?:at|of)|ended)\s+[A-Za-z0-9 ,\-]*?\b(20\d{2})\b",
    re.IGNORECASE,
)
STANDALONE_YEAR_PATTERN = re.compile(r"\b(20[1-3]\d)\b")

CURRENCY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("INR", re.compile(r"(?:₹|\bINR\b|\bRs\.?\b)", re.IGNORECASE)),
    ("USD", re.compile(r"(?:\$|\bUSD\b|\bUS\s+Dollars?\b)", re.IGNORECASE)),
    ("EUR", re.compile(r"(?:€|\bEUR\b|\bEuros?\b)", re.IGNORECASE)),
    ("GBP", re.compile(r"(?:£|\bGBP\b|\bPounds?\b)", re.IGNORECASE)),
]

UNIT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("crores", re.compile(r"\b(?:crores?|cr\.?)\b", re.IGNORECASE)),
    ("lakhs", re.compile(r"\b(?:lakhs?|lacs?)\b", re.IGNORECASE)),
    ("billions", re.compile(r"\b(?:billions?|bn)\b", re.IGNORECASE)),
    ("millions", re.compile(r"\b(?:millions?|mn)\b", re.IGNORECASE)),
    ("thousands", re.compile(r"\b(?:thousands?|k)\b", re.IGNORECASE)),
]

COMPANY_NAME_PATTERNS = [
    re.compile(
        r"^\s*([A-Z][A-Za-z0-9&.,'()\- ]{2,60}?\s+(?:Limited|Ltd\.?|Inc\.?|Corp\.?|Corporation|PLC|LLC))\s*(?:[-–|]\s*)?(?:Annual\s+Report|Consolidated|Standalone|$)",
        re.IGNORECASE | re.MULTILINE,
    ),
]


def _normalize_fy(raw: str) -> str:
    """Normalize financial year labels such as 'FY 2025-26' -> 'FY2025-26'."""
    cleaned = re.sub(r"\s+", "", raw.upper()).replace("–", "-")
    if not cleaned.startswith("FY"):
        if re.fullmatch(r"20\d{2}-\d{2}", cleaned):
            return f"FY{cleaned}"
        if re.fullmatch(r"20\d{2}", cleaned):
            return f"FY{cleaned}"
    return cleaned


def financial_year_sort_key(fy: str | None) -> tuple[int, str]:
    """Extract ending year for chronological sorting of FY labels."""
    if not fy:
        return (0, "")
    match_range = re.fullmatch(r"FY(20\d{2})-(\d{2,4})", fy)
    if match_range:
        start_year = int(match_range.group(1))
        end_part = match_range.group(2)
        end_year = int(end_part) if len(end_part) == 4 else (start_year // 100) * 100 + int(end_part)
        return (end_year, fy)
    match_single = re.search(r"(20\d{2})", fy)
    if match_single:
        return (int(match_single.group(1)), fy)
    return (0, fy)


def normalize_currency_token(raw: str | None) -> str | None:
    """Map currency symbol or text token to ISO code."""
    if not raw:
        return None
    for code, pattern in CURRENCY_PATTERNS:
        if pattern.search(raw):
            return code
    return None


def detect_currency(text: str) -> str | None:
    """Detect the dominant currency indicator in a line or page header."""
    for code, pattern in CURRENCY_PATTERNS:
        if pattern.search(text):
            return code
    return None


def detect_unit(text: str) -> str | None:
    """Detect scale units such as crores, lakhs, millions, billions, thousands."""
    for unit_name, pattern in UNIT_PATTERNS:
        if pattern.search(text):
            return unit_name
    return None


def detect_statement_scope(text: str) -> StatementScope:
    """Identify whether text refers to consolidated or standalone statements."""
    has_consolidated = bool(re.search(r"\bconsolidated\b", text, re.IGNORECASE))
    has_standalone = bool(re.search(r"\bstandalone\b", text, re.IGNORECASE))
    if has_consolidated and not has_standalone:
        return "consolidated"
    if has_standalone and not has_consolidated:
        return "standalone"
    return "unspecified"


def detect_period_type(text: str) -> PeriodType:
    """Distinguish annual versus quarterly financial figures."""
    has_quarterly = bool(
        re.search(
            r"\b(?:quarterly|quarter\s+ended|three\s+months\s+ended|q[1-4]\s*fy|q[1-4]\s*20\d{2})\b",
            text,
            re.IGNORECASE,
        )
    )
    has_annual = bool(
        re.search(
            r"\b(?:annual\s+report|for\s+the\s+year\s+ended|twelve\s+months\s+ended|full\s+year|fy\s*20\d{2}\s*[-–]\s*\d{2})\b",
            text,
            re.IGNORECASE,
        )
    )
    if has_quarterly and not has_annual:
        return "quarterly"
    if has_annual and not has_quarterly:
        return "annual"
    if has_quarterly and has_annual:
        return "quarterly"
    return "unspecified"


def detect_company_name(pages: list[dict[str, Any]], pdf_metadata: dict[str, Any] | None = None) -> str | None:
    """Best-effort company name detection from PDF metadata or opening pages."""
    if pdf_metadata:
        author = str(pdf_metadata.get("author", "")).strip()
        if author and not re.search(r"(?:microsoft|adobe|python|pymupdf|writer)", author, re.IGNORECASE):
            return author

    for page in pages[:2]:
        text = str(page.get("extracted_text") or "")
        for pattern in COMPANY_NAME_PATTERNS:
            match = pattern.search(text)
            if match:
                return " ".join(match.group(1).split())
    return None


def parse_financial_number(raw_number: str, is_negative: bool = False) -> float | None:
    """Parse an Indian or international numeric string into a float.

    Examples:
      - "1,23,456.78" -> 123456.78
      - "1,234,567.89" -> 1234567.89
      - "450.25" with is_negative=True -> -450.25
    """
    cleaned = raw_number.strip().replace(",", "").replace(" ", "")
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return -abs(value) if is_negative else value


def _extract_column_years(text: str) -> list[str]:
    """Detect ordered unique financial years mentioned in a header or line."""
    years: list[str] = []
    seen: set[str] = set()

    for match in FY_PATTERN.finditer(text):
        norm = _normalize_fy(match.group(1))
        if norm not in seen:
            seen.add(norm)
            years.append(norm)

    if years:
        return years

    for match in YEAR_ENDED_PATTERN.finditer(text):
        norm = _normalize_fy(match.group(1))
        if norm not in seen:
            seen.add(norm)
            years.append(norm)

    if years:
        return years

    # Fallback: header line with multiple 4-digit years (e.g. "2026   2025")
    for line in text.splitlines()[:10]:
        line_years = [_normalize_fy(m.group(1)) for m in STANDALONE_YEAR_PATTERN.finditer(line)]
        unique_line_years = list(dict.fromkeys(line_years))
        if len(unique_line_years) >= 2:
            return unique_line_years
        if len(unique_line_years) == 1 and re.search(r"(?:year|fy|period|ended)", line, re.IGNORECASE):
            return unique_line_years

    return []


def _extract_numbers_after_label(segment: str) -> list[tuple[float, str, str | None]]:
    """Extract numeric candidates from the portion of a line after a metric label.

    Returns list of ``(parsed_value, raw_token, inline_currency_code)``.
    Filters out standalone 4-digit years (like 2025, 2026) and footnote numbers
    immediately preceded by 'note'.
    """
    results: list[tuple[float, str, str | None]] = []
    # Remove trailing/inline footnote references such as "Note 4" or "note 12"
    cleaned = re.sub(r"\bnote\s+\d+\b", "", segment, flags=re.IGNORECASE)

    for match in NUMBER_TOKEN_PATTERN.finditer(cleaned):
        num_str = match.group("number")
        raw_curr = match.group("currency")
        has_open = bool(match.group("neg_paren"))
        has_close = bool(match.group("close_paren"))
        has_sign = bool(match.group("sign"))

        # Reject mismatched parentheses like "(123"
        if has_open != has_close:
            continue

        # Skip standalone years like 2025 or 2026 with no currency/decimal/comma
        if (
            not raw_curr
            and "." not in num_str
            and "," not in num_str
            and re.fullmatch(r"20[1-3]\d", num_str)
        ):
            continue

        is_negative = (has_open and has_close) or has_sign
        value = parse_financial_number(num_str, is_negative=is_negative)
        if value is None:
            continue

        # Preserve exact raw textual token for provenance
        raw_token = match.group(0).strip()
        results.append((value, raw_token, normalize_currency_token(raw_curr)))

    return results


def _is_ambiguous_narrative_line(line: str) -> bool:
    """Detect narrative ranges/approximations that should not be parsed as exact figures."""
    return bool(
        re.search(
            r"\b(?:between\s+.+\s+and\s+|approximately|around|roughly|estimated\s+at|range\s+of|either)\b",
            line,
            re.IGNORECASE,
        )
    )


def extract_financial_metrics_from_pages(
    pages: list[dict[str, Any]],
    pdf_metadata: dict[str, Any] | None = None,
    company_name_override: str | None = None,
) -> tuple[list[FinancialMetric], list[str], list[str], str | None, StatementScope, PeriodType]:
    """Deterministically extract financial metrics with full provenance from page text.

    Returns:
      ``(metrics, missing_metrics, ambiguous_findings, company_name, doc_scope, doc_period)``
    """
    full_preview = "\n".join(str(p.get("extracted_text") or "") for p in pages[:3])
    doc_company = company_name_override or detect_company_name(pages, pdf_metadata)
    doc_scope = detect_statement_scope(full_preview)
    doc_period = detect_period_type(full_preview)
    doc_currency = detect_currency(full_preview)
    doc_unit = detect_unit(full_preview)
    doc_years = _extract_column_years(full_preview)

    extracted_map: dict[tuple[str, str | None, StatementScope, PeriodType], FinancialMetric] = {}
    ambiguous_findings: list[str] = []

    for page in pages:
        page_number = int(page["page_number"])
        page_text = str(page.get("extracted_text") or "")
        if not page_text.strip():
            continue

        page_scope = detect_statement_scope(page_text)
        if page_scope == "unspecified":
            page_scope = doc_scope

        page_period = detect_period_type(page_text)
        if page_period == "unspecified":
            page_period = doc_period

        page_currency = detect_currency(page_text) or doc_currency
        page_unit = detect_unit(page_text) or doc_unit
        page_years = _extract_column_years(page_text) or doc_years

        for raw_line in page_text.splitlines():
            line = " ".join(raw_line.split())
            if not line or len(line) < 4:
                continue

            # Skip lines mentioning pure growth percentages if they contain no absolute currency/table value
            matched_metric: tuple[str, str, re.Match[str]] | None = None
            for key, label, pattern in METRIC_PATTERNS:
                m = pattern.search(line)
                if m:
                    matched_metric = (key, label, m)
                    break
            if matched_metric is None:
                continue

            metric_key, metric_label, label_match = matched_metric
            after_label = line[label_match.end() :]
            # Strip trailing parenthetical qualifiers like "(Net)" or ":"
            after_label = re.sub(r"^[\s:–\-]+", "", after_label)

            # Avoid matching lines that clearly discuss growth rates/ratios rather than metric amounts
            if re.search(r"\b(?:growth|margin|ratio|percentage|change\s+in|increase\s+of|decrease\s+of)\b", line[: label_match.end() + 12], re.IGNORECASE):
                continue

            candidates = _extract_numbers_after_label(after_label)
            if not candidates:
                continue

            if _is_ambiguous_narrative_line(line):
                ambiguous_findings.append(
                    f"Page {page_number}: Skipped ambiguous/approximate '{metric_label}' line: {line[:140]}"
                )
                continue

            line_scope = detect_statement_scope(line)
            scope: StatementScope = line_scope if line_scope != "unspecified" else page_scope
            line_period = detect_period_type(line)
            period: PeriodType = line_period if line_period != "unspecified" else page_period
            line_unit = detect_unit(line) or page_unit
            line_years = _extract_column_years(line) or page_years

            # Map extracted numbers to financial years without guessing misaligned columns
            if len(candidates) == 1:
                year_assignments: list[tuple[str | None, tuple[float, str, str | None], float]] = [
                    (line_years[0] if line_years else None, candidates[0], 0.90)
                ]
            elif len(candidates) == len(line_years):
                year_assignments = [
                    (fy, cand, 0.88) for fy, cand in zip(line_years, candidates)
                ]
            else:
                ambiguous_findings.append(
                    f"Page {page_number}: Found {len(candidates)} values for '{metric_label}' "
                    f"but {len(line_years)} year column(s); skipped to avoid guessing: {line[:140]}"
                )
                continue

            for fy, (val, raw_tok, inline_curr), base_conf in year_assignments:
                currency = inline_curr or detect_currency(line) or page_currency
                confidence = base_conf
                if currency and line_unit:
                    confidence += 0.05
                if fy is None:
                    confidence -= 0.15
                if scope == "unspecified":
                    confidence -= 0.10
                if period == "unspecified":
                    confidence -= 0.05
                confidence = round(max(0.1, min(0.99, confidence)), 2)

                metric = FinancialMetric(
                    metric_name=metric_key,
                    label=metric_label,
                    value=val,
                    raw_value=raw_tok,
                    currency=currency,
                    unit=line_unit,
                    financial_year=fy,
                    page_number=page_number,
                    statement_scope=scope,
                    period_type=period,
                    extraction_confidence=confidence,
                    source_evidence=line[:280],
                    method="deterministic",
                )

                dedup_key = (metric_key, fy, scope, period)
                existing = extracted_map.get(dedup_key)
                if existing is None:
                    extracted_map[dedup_key] = metric
                elif abs(existing.value - metric.value) > 1e-6:
                    # Keep higher-confidence figure and explicitly flag conflict
                    ambiguous_findings.append(
                        f"Conflicting values for '{metric_label}' ({fy or 'unknown FY'}, {scope}): "
                        f"{existing.raw_value} (p.{existing.page_number}) vs {metric.raw_value} (p.{metric.page_number})."
                    )
                    if metric.extraction_confidence > existing.extraction_confidence:
                        extracted_map[dedup_key] = metric

    metrics = sorted(
        extracted_map.values(),
        key=lambda m: (
            m.statement_scope,
            m.period_type,
            financial_year_sort_key(m.financial_year),
            ALL_METRIC_KEYS.index(m.metric_name),
        ),
    )
    found_keys = {m.metric_name for m in metrics}
    missing_metrics = [key for key in ALL_METRIC_KEYS if key not in found_keys]

    return metrics, missing_metrics, ambiguous_findings, doc_company, doc_scope, doc_period
