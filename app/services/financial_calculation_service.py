import numpy as np
import pandas as pd

from app.schemas.report import (
    FinancialMetric,
    FinancialRatio,
    MetricProvenance,
    PeriodType,
    StatementScope,
)
from app.services.financial_extraction_service import financial_year_sort_key


def _to_provenance(metric: FinancialMetric) -> MetricProvenance:
    """Convert an extracted FinancialMetric into a compact provenance record."""
    return MetricProvenance(
        metric_name=metric.metric_name,
        value=metric.value,
        currency=metric.currency,
        unit=metric.unit,
        financial_year=metric.financial_year,
        page_number=metric.page_number,
        extraction_confidence=metric.extraction_confidence,
        source_evidence=metric.source_evidence,
        statement_scope=metric.statement_scope,
        period_type=metric.period_type,
    )


def _compatible_units(a: FinancialMetric, b: FinancialMetric) -> bool:
    """Check whether two metrics share compatible currency and unit scales."""
    if a.currency and b.currency and a.currency != b.currency:
        return False
    if a.unit and b.unit and a.unit != b.unit:
        return False
    return True


def _safe_divide(numerator: float, denominator: float) -> float | None:
    """Perform finite division using NumPy, returning None on zero or non-finite results."""
    if not np.isfinite(numerator) or not np.isfinite(denominator) or denominator == 0.0:
        return None
    result = float(np.divide(numerator, denominator))
    return result if np.isfinite(result) else None


def _round_display(value: float, unit: str) -> float:
    """Round display value only; raw_value stays unrounded internally."""
    return round(value, 2 if unit == "percent" else 4)


def _make_ratio(
    ratio_name: str,
    label: str,
    unit: str,
    formula: str,
    financial_year: str | None,
    scope: StatementScope,
    period_type: PeriodType,
    raw_value: float | None,
    inputs: list[FinancialMetric],
    reason: str | None = None,
    requires_average_balance: bool = False,
    average_balance_note: str | None = None,
) -> FinancialRatio:
    """Build a standardized FinancialRatio object."""
    if raw_value is None:
        return FinancialRatio(
            ratio_name=ratio_name,
            label=label,
            value=None,
            raw_value=None,
            unit=unit,  # type: ignore[arg-type]
            formula=formula,
            financial_year=financial_year,
            statement_scope=scope,
            period_type=period_type,
            status="unavailable",
            reason=reason or "Required input metric(s) unavailable.",
            requires_average_balance=requires_average_balance,
            average_balance_note=average_balance_note,
            inputs=[_to_provenance(m) for m in inputs],
        )

    return FinancialRatio(
        ratio_name=ratio_name,
        label=label,
        value=_round_display(raw_value, unit),
        raw_value=raw_value,
        unit=unit,  # type: ignore[arg-type]
        formula=formula,
        financial_year=financial_year,
        statement_scope=scope,
        period_type=period_type,
        status="calculated",
        reason=None,
        requires_average_balance=requires_average_balance,
        average_balance_note=average_balance_note,
        inputs=[_to_provenance(m) for m in inputs],
    )


def _compute_growth_ratio(
    ratio_name: str,
    label: str,
    formula: str,
    current: FinancialMetric | None,
    previous: FinancialMetric | None,
    financial_year: str | None,
    scope: StatementScope,
    period_type: PeriodType,
) -> FinancialRatio:
    if current is None or previous is None:
        missing = "current year" if current is None else "prior year"
        return _make_ratio(
            ratio_name, label, "percent", formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[m for m in (previous, current) if m is not None],
            reason=f"Missing {missing} value required for growth calculation.",
        )
    if not _compatible_units(current, previous):
        return _make_ratio(
            ratio_name, label, "percent", formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[previous, current],
            reason="Incompatible currency or unit between current and prior year values.",
        )
    quotient = _safe_divide(current.value - previous.value, abs(previous.value))
    if quotient is None:
        return _make_ratio(
            ratio_name, label, "percent", formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[previous, current],
            reason="Division by zero: prior year value is 0.",
        )
    return _make_ratio(
        ratio_name, label, "percent", formula, financial_year, scope, period_type,
        raw_value=quotient * 100.0,
        inputs=[previous, current],
    )


def _compute_simple_ratio(
    ratio_name: str,
    label: str,
    unit: str,
    formula: str,
    numerator: FinancialMetric | None,
    denominator: FinancialMetric | None,
    financial_year: str | None,
    scope: StatementScope,
    period_type: PeriodType,
    multiplier: float = 1.0,
) -> FinancialRatio:
    if numerator is None or denominator is None:
        return _make_ratio(
            ratio_name, label, unit, formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[m for m in (numerator, denominator) if m is not None],
            reason="Required numerator or denominator metric is unavailable.",
        )
    if not _compatible_units(numerator, denominator):
        return _make_ratio(
            ratio_name, label, unit, formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[numerator, denominator],
            reason="Incompatible currency or unit between numerator and denominator.",
        )
    quotient = _safe_divide(numerator.value, denominator.value)
    if quotient is None:
        return _make_ratio(
            ratio_name, label, unit, formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[numerator, denominator],
            reason=f"Division by zero: {denominator.label} is 0.",
        )
    return _make_ratio(
        ratio_name, label, unit, formula, financial_year, scope, period_type,
        raw_value=quotient * multiplier,
        inputs=[numerator, denominator],
    )


def _compute_average_balance_ratio(
    ratio_name: str,
    label: str,
    unit: str,
    base_formula: str,
    numerator: FinancialMetric | None,
    current_balance: FinancialMetric | None,
    prior_balance: FinancialMetric | None,
    financial_year: str | None,
    scope: StatementScope,
    period_type: PeriodType,
    multiplier: float = 1.0,
) -> FinancialRatio:
    if numerator is None or current_balance is None:
        return _make_ratio(
            ratio_name, label, unit, base_formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[m for m in (numerator, prior_balance, current_balance) if m is not None],
            reason="Required numerator or balance-sheet metric is unavailable.",
            requires_average_balance=True,
            average_balance_note="Conventionally requires average of opening and closing balances.",
        )

    if prior_balance is not None and _compatible_units(current_balance, prior_balance):
        avg_balance = float(np.mean([prior_balance.value, current_balance.value]))
        used_inputs = [numerator, prior_balance, current_balance]
        note = "Calculated using average balance of prior and current financial year."
        if not _compatible_units(numerator, current_balance):
            return _make_ratio(
                ratio_name, label, unit, base_formula, financial_year, scope, period_type,
                raw_value=None,
                inputs=used_inputs,
                reason="Incompatible currency or unit between numerator and balance.",
                requires_average_balance=True,
                average_balance_note=note,
            )
        quotient = _safe_divide(numerator.value, avg_balance)
        if quotient is None:
            return _make_ratio(
                ratio_name, label, unit, base_formula, financial_year, scope, period_type,
                raw_value=None,
                inputs=used_inputs,
                reason="Division by zero: average balance is 0.",
                requires_average_balance=True,
                average_balance_note=note,
            )
        return _make_ratio(
            ratio_name, label, unit, base_formula, financial_year, scope, period_type,
            raw_value=quotient * multiplier,
            inputs=used_inputs,
            requires_average_balance=True,
            average_balance_note=note,
        )

    # Prior year balance unavailable: fall back explicitly to ending balance with clear caveat
    if not _compatible_units(numerator, current_balance):
        return _make_ratio(
            ratio_name, label, unit, base_formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[numerator, current_balance],
            reason="Incompatible currency or unit between numerator and ending balance.",
            requires_average_balance=True,
            average_balance_note="Prior-year balance unavailable; ratio conventionally requires average balance.",
        )
    quotient = _safe_divide(numerator.value, current_balance.value)
    ending_note = (
        "Calculated using ending balance because prior-year balance was unavailable; "
        "this ratio conventionally requires average balance."
    )
    if quotient is None:
        return _make_ratio(
            ratio_name, label, unit, base_formula, financial_year, scope, period_type,
            raw_value=None,
            inputs=[numerator, current_balance],
            reason="Division by zero: ending balance is 0.",
            requires_average_balance=True,
            average_balance_note=ending_note,
        )
    return _make_ratio(
        ratio_name, label, unit, base_formula, financial_year, scope, period_type,
        raw_value=quotient * multiplier,
        inputs=[numerator, current_balance],
        requires_average_balance=True,
        average_balance_note=ending_note,
    )


def calculate_financial_ratios(metrics: list[FinancialMetric]) -> list[FinancialRatio]:
    """Calculate the 10 standard FinSight ratios grouped by scope and period type.

    Uses Python, Pandas, and NumPy strictly deterministically (no LLM calls).
    Never mixes consolidated with standalone or annual with quarterly figures.
    """
    if not metrics:
        return []

    # Organize extracted metrics via a Pandas DataFrame for clean grouping by scope & period
    df = pd.DataFrame(
        [
            {
                "metric_name": m.metric_name,
                "financial_year": m.financial_year or "unspecified",
                "statement_scope": m.statement_scope,
                "period_type": m.period_type,
                "obj": m,
            }
            for m in metrics
        ]
    )

    ratios: list[FinancialRatio] = []

    for (scope, period_type), group_df in df.groupby(["statement_scope", "period_type"], sort=True):
        sorted_years = sorted(
            group_df["financial_year"].unique().tolist(),
            key=lambda y: financial_year_sort_key(None if y == "unspecified" else y),
        )

        # Lookup table: year -> metric_name -> FinancialMetric
        by_year: dict[str, dict[str, FinancialMetric]] = {}
        for _, row in group_df.iterrows():
            by_year.setdefault(row["financial_year"], {})[row["metric_name"]] = row["obj"]

        for idx, year_key in enumerate(sorted_years):
            display_year = None if year_key == "unspecified" else year_key
            cur = by_year[year_key]
            prev = by_year[sorted_years[idx - 1]] if idx > 0 else {}

            ratios.extend(
                [
                    _compute_growth_ratio(
                        "revenue_growth",
                        "Revenue Growth",
                        "((Revenue_t - Revenue_{t-1}) / |Revenue_{t-1}|) * 100",
                        cur.get("revenue"),
                        prev.get("revenue"),
                        display_year, scope, period_type,
                    ),
                    _compute_growth_ratio(
                        "net_profit_growth",
                        "Net Profit Growth",
                        "((NetIncome_t - NetIncome_{t-1}) / |NetIncome_{t-1}|) * 100",
                        cur.get("net_income"),
                        prev.get("net_income"),
                        display_year, scope, period_type,
                    ),
                    _compute_simple_ratio(
                        "operating_profit_margin",
                        "Operating Profit Margin",
                        "percent",
                        "(OperatingProfit / Revenue) * 100",
                        cur.get("operating_profit"),
                        cur.get("revenue"),
                        display_year, scope, period_type,
                        multiplier=100.0,
                    ),
                    _compute_simple_ratio(
                        "net_profit_margin",
                        "Net Profit Margin",
                        "percent",
                        "(NetIncome / Revenue) * 100",
                        cur.get("net_income"),
                        cur.get("revenue"),
                        display_year, scope, period_type,
                        multiplier=100.0,
                    ),
                    _compute_simple_ratio(
                        "current_ratio",
                        "Current Ratio",
                        "ratio",
                        "CurrentAssets / CurrentLiabilities",
                        cur.get("current_assets"),
                        cur.get("current_liabilities"),
                        display_year, scope, period_type,
                    ),
                    _compute_simple_ratio(
                        "debt_to_equity_ratio",
                        "Debt-to-Equity Ratio",
                        "ratio",
                        "TotalBorrowings / TotalEquity",
                        cur.get("total_borrowings"),
                        cur.get("total_equity"),
                        display_year, scope, period_type,
                    ),
                    _compute_average_balance_ratio(
                        "roe",
                        "Return on Equity (ROE)",
                        "percent",
                        "(NetIncome / AverageTotalEquity) * 100",
                        cur.get("net_income"),
                        cur.get("total_equity"),
                        prev.get("total_equity"),
                        display_year, scope, period_type,
                        multiplier=100.0,
                    ),
                    _compute_average_balance_ratio(
                        "roa",
                        "Return on Assets (ROA)",
                        "percent",
                        "(NetIncome / AverageTotalAssets) * 100",
                        cur.get("net_income"),
                        cur.get("total_assets"),
                        prev.get("total_assets"),
                        display_year, scope, period_type,
                        multiplier=100.0,
                    ),
                    _compute_average_balance_ratio(
                        "asset_turnover",
                        "Asset Turnover",
                        "times",
                        "Revenue / AverageTotalAssets",
                        cur.get("revenue"),
                        cur.get("total_assets"),
                        prev.get("total_assets"),
                        display_year, scope, period_type,
                    ),
                    _compute_simple_ratio(
                        "ocf_to_net_income",
                        "Operating Cash Flow to Net Income",
                        "ratio",
                        "OperatingCashFlow / NetIncome",
                        cur.get("operating_cash_flow"),
                        cur.get("net_income"),
                        display_year, scope, period_type,
                    ),
                ]
            )

    return ratios
