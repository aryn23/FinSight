import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Play } from "lucide-react";
import Header from "../components/Header";
import FinancialMetric from "../components/FinancialMetric";
import FinancialChart from "../components/FinancialChart";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import {
  extractApiError,
  getFinancialAnalysis,
  listReports,
  runFinancialAnalysis,
} from "../services/api";
import {
  formatFinancialValue,
  formatMetricLabel,
  formatRatioValue,
} from "../utils/formatters";

const SUMMARY_RATIOS = [
  { key: "operating_profit_margin", label: "Operating Margin" },
  { key: "net_profit_margin", label: "Net Profit Margin" },
  { key: "debt_to_equity_ratio", label: "Debt-to-Equity" },
  { key: "current_ratio", label: "Current Ratio" },
  { key: "roe", label: "Return on Equity (ROE)" },
  { key: "roa", label: "Return on Assets (ROA)" },
];

export default function FinancialAnalysis() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [reports, setReports] = useState([]);
  const [selectedId, setSelectedId] = useState(searchParams.get("reportId") || "");
  const [analysis, setAnalysis] = useState(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const list = await listReports();
        setReports(list);
        if (!selectedId && list.length > 0) {
          const preferred = list.find((r) => r.is_analyzed) || list[0];
          setSelectedId(preferred.report_id);
        }
      } catch (err) {
        setError(extractApiError(err));
      }
    })();
  }, []);

  const loadAnalysis = useCallback(async (id) => {
    if (!id) {
      setAnalysis(null);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const data = await getFinancialAnalysis(id);
      setAnalysis(data);
    } catch (err) {
      setAnalysis(null);
      if (err?.response?.status !== 404) {
        setError(extractApiError(err));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAnalysis(selectedId);
  }, [selectedId, loadAnalysis]);

  async function handleRunAnalysis(reanalyze = false) {
    if (!selectedId) return;
    setRunning(true);
    setError("");
    try {
      const data = await runFinancialAnalysis(selectedId, { reanalyze });
      setAnalysis(data);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setRunning(false);
    }
  }

  const latestYear = analysis?.financial_years?.slice(-1)[0] || null;
  const latestMetric = (name) =>
    analysis?.metrics?.find(
      (m) => m.metric_name === name && (!latestYear || m.financial_year === latestYear)
    ) || analysis?.metrics?.find((m) => m.metric_name === name);

  const latestRatio = (name) =>
    analysis?.ratios?.find(
      (r) => r.ratio_name === name && (!latestYear || r.financial_year === latestYear)
    ) || analysis?.ratios?.find((r) => r.ratio_name === name);

  const findTrend = (key) => analysis?.trends?.find((t) => t.trend_key === key);

  const revTrend = findTrend("revenue");
  const profitTrend = findTrend("net_income");
  const opMarginTrend = findTrend("operating_profit_margin");
  const netMarginTrend = findTrend("net_profit_margin");
  const ocfTrend = findTrend("operating_cash_flow");
  const invTrend = findTrend("investing_cash_flow");
  const finTrend = findTrend("financing_cash_flow");

  const revMetric = latestMetric("revenue");
  const patMetric = latestMetric("net_income");

  return (
    <>
      <Header
        eyebrow="Financial Analysis Engine"
        title="Metrics, Ratios & Trends"
        subtitle="Deterministic extraction and Pandas/NumPy ratio calculations with full page provenance."
        actions={
          selectedId && (
            <button
              type="button"
              className="btn btn-forest"
              disabled={running}
              onClick={() => handleRunAnalysis(Boolean(analysis))}
            >
              <Play size={14} />
              {running ? "Analyzing…" : analysis ? "Re-run Analysis" : "Run Analysis"}
            </button>
          )
        }
      />

      <div className="page-content">
        <div className="panel" style={{ marginBottom: 20 }}>
          <div className="panel-body">
            <label htmlFor="analysis-report-select" className="field-label">
              Select Report
            </label>
            <select
              id="analysis-report-select"
              className="select"
              value={selectedId}
              onChange={(e) => {
                setSelectedId(e.target.value);
                setSearchParams(e.target.value ? { reportId: e.target.value } : {});
              }}
            >
              <option value="">Choose an uploaded report…</option>
              {reports.map((r) => (
                <option key={r.report_id} value={r.report_id}>
                  {r.filename} {r.is_analyzed ? "(Analyzed)" : r.is_extracted ? "(Extracted)" : "(Raw PDF)"}
                </option>
              ))}
            </select>
          </div>
        </div>

        {error && (
          <div style={{ marginBottom: 16 }}>
            <ErrorState message={error} />
          </div>
        )}

        {loading ? (
          <LoadingState message="Loading financial analysis…" />
        ) : !selectedId ? (
          <EmptyState
            title="Select a report"
            description="Choose an uploaded report above to inspect extracted financial metrics, ratios, and Plotly trend charts."
          />
        ) : !analysis ? (
          <EmptyState
            title="Financial analysis not generated yet"
            description="Run deterministic financial extraction on this report (requires text extraction to be completed first)."
            action={
              <button
                type="button"
                className="btn btn-primary"
                disabled={running}
                onClick={() => handleRunAnalysis(false)}
              >
                {running ? "Analyzing…" : "Run Financial Analysis"}
              </button>
            }
          />
        ) : (
          <>
            <div className="metrics-strip">
              <FinancialMetric
                label={`Revenue${latestYear ? ` (${latestYear})` : ""}`}
                unavailable={!revMetric}
                value={revMetric && formatFinancialValue(revMetric.value, revMetric.currency, revMetric.unit)}
                meta={revMetric ? `p.${revMetric.page_number} · ${revMetric.statement_scope}` : "Not extracted"}
              />
              <FinancialMetric
                label={`Profit After Tax${latestYear ? ` (${latestYear})` : ""}`}
                unavailable={!patMetric}
                value={patMetric && formatFinancialValue(patMetric.value, patMetric.currency, patMetric.unit)}
                tone={patMetric ? (patMetric.value < 0 ? "negative" : "positive") : undefined}
                meta={patMetric ? `p.${patMetric.page_number} · ${patMetric.statement_scope}` : "Not extracted"}
              />
              {SUMMARY_RATIOS.map(({ key, label }) => {
                const ratio = latestRatio(key);
                const unavailable = !ratio || ratio.status !== "calculated";
                return (
                  <FinancialMetric
                    key={key}
                    label={label}
                    unavailable={unavailable}
                    value={!unavailable ? formatRatioValue(ratio) : undefined}
                    tone={!unavailable && ratio.value < 0 ? "negative" : undefined}
                    meta={
                      unavailable
                        ? ratio?.reason?.slice(0, 38) || "Inputs missing"
                        : ratio.requires_average_balance
                        ? "Avg balance flag"
                        : latestYear || "Calculated"
                    }
                  />
                );
              })}
            </div>

            <div className="two-col-equal section-gap">
              {revTrend && (
                <FinancialChart
                  title="Revenue Trend"
                  subtitle={revTrend.summary}
                  data={[
                    {
                      type: "bar",
                      name: "Revenue",
                      x: revTrend.data_points.map((d) => d.financial_year),
                      y: revTrend.data_points.map((d) => d.value),
                      marker: { color: "#526C59" },
                    },
                  ]}
                  layout={{ yaxis: { title: revTrend.unit || "Value" } }}
                />
              )}

              {profitTrend && (
                <FinancialChart
                  title="Profit After Tax Trend"
                  subtitle={profitTrend.summary}
                  data={[
                    {
                      type: "bar",
                      name: "Net Income",
                      x: profitTrend.data_points.map((d) => d.financial_year),
                      y: profitTrend.data_points.map((d) => d.value),
                      marker: {
                        color: profitTrend.data_points.map((d) =>
                          d.value < 0 ? "#9E3E37" : "#202722"
                        ),
                      },
                    },
                  ]}
                  layout={{ yaxis: { title: profitTrend.unit || "Value" } }}
                />
              )}

              {(opMarginTrend || netMarginTrend) && (
                <FinancialChart
                  title="Margin Comparison"
                  subtitle="Operating profit margin vs. net profit margin (%)"
                  data={[
                    opMarginTrend && {
                      type: "scatter",
                      mode: "lines+markers",
                      name: "Operating Margin (%)",
                      x: opMarginTrend.data_points.map((d) => d.financial_year),
                      y: opMarginTrend.data_points.map((d) => d.value),
                      line: { color: "#526C59", width: 2.5 },
                      marker: { size: 7 },
                    },
                    netMarginTrend && {
                      type: "scatter",
                      mode: "lines+markers",
                      name: "Net Profit Margin (%)",
                      x: netMarginTrend.data_points.map((d) => d.financial_year),
                      y: netMarginTrend.data_points.map((d) => d.value),
                      line: { color: "#D7A75A", width: 2.5 },
                      marker: { size: 7 },
                    },
                  ].filter(Boolean)}
                  layout={{ yaxis: { title: "Percent (%)" } }}
                />
              )}

              {(ocfTrend || invTrend || finTrend) && (
                <FinancialChart
                  title="Cash Flow Analysis"
                  subtitle="Operating, investing, and financing cash flows"
                  data={[
                    ocfTrend && {
                      type: "bar",
                      name: "Operating",
                      x: ocfTrend.data_points.map((d) => d.financial_year),
                      y: ocfTrend.data_points.map((d) => d.value),
                      marker: { color: "#526C59" },
                    },
                    invTrend && {
                      type: "bar",
                      name: "Investing",
                      x: invTrend.data_points.map((d) => d.financial_year),
                      y: invTrend.data_points.map((d) => d.value),
                      marker: { color: "#D7A75A" },
                    },
                    finTrend && {
                      type: "bar",
                      name: "Financing",
                      x: finTrend.data_points.map((d) => d.financial_year),
                      y: finTrend.data_points.map((d) => d.value),
                      marker: { color: "#202722" },
                    },
                  ].filter(Boolean)}
                  layout={{ barmode: "group" }}
                />
              )}
            </div>

            <section className="panel section-gap">
              <div className="panel-header">
                <h3 className="panel-title">Extracted Financial Metrics & Provenance</h3>
                <span className="mono text-muted" style={{ fontSize: 11 }}>
                  {analysis.metrics.length} extracted · {analysis.missing_metrics.length} missing
                </span>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th>FY</th>
                      <th>Scope</th>
                      <th className="num">Value</th>
                      <th className="num">Page</th>
                      <th className="num">Conf.</th>
                      <th>Source Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analysis.metrics.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="text-muted">
                          No financial metrics could be deterministically extracted from this report.
                        </td>
                      </tr>
                    ) : (
                      analysis.metrics.map((m, idx) => (
                        <tr key={`${m.metric_name}-${m.financial_year}-${m.statement_scope}-${idx}`}>
                          <td><strong>{m.label}</strong></td>
                          <td className="mono">{m.financial_year || "—"}</td>
                          <td><span className="badge">{m.statement_scope}</span></td>
                          <td className={`num ${m.value < 0 ? "text-neg" : ""}`}>
                            {formatFinancialValue(m.value, m.currency, m.unit)}
                          </td>
                          <td className="num">{m.page_number}</td>
                          <td className="num">{Math.round(m.extraction_confidence * 100)}%</td>
                          <td className="mono text-muted" style={{ fontSize: 11, maxWidth: 320 }}>
                            {m.source_evidence}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel section-gap">
              <div className="panel-header">
                <h3 className="panel-title">Calculated Financial Ratios</h3>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Ratio</th>
                      <th>FY</th>
                      <th>Scope</th>
                      <th className="num">Value</th>
                      <th>Formula</th>
                      <th>Notes / Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analysis.ratios.map((r, idx) => (
                      <tr key={`${r.ratio_name}-${r.financial_year}-${r.statement_scope}-${idx}`}>
                        <td><strong>{r.label}</strong></td>
                        <td className="mono">{r.financial_year || "—"}</td>
                        <td><span className="badge">{r.statement_scope}</span></td>
                        <td className={`num ${r.value !== null && r.value < 0 ? "text-neg" : ""}`}>
                          {formatRatioValue(r)}
                        </td>
                        <td className="mono text-muted" style={{ fontSize: 11 }}>
                          {r.formula}
                        </td>
                        <td style={{ fontSize: 12 }}>
                          {r.status === "unavailable" ? (
                            <span className="text-muted">{r.reason}</span>
                          ) : (
                            <span>{r.average_balance_note || "Calculated"}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {(analysis.missing_metrics.length > 0 || analysis.ambiguous_findings.length > 0) && (
              <div className="two-col-equal section-gap">
                <div className="panel">
                  <div className="panel-header">
                    <h3 className="panel-title">Unavailable / Missing Metrics</h3>
                  </div>
                  <div className="panel-body">
                    <p className="text-muted" style={{ marginTop: 0, fontSize: 12.5 }}>
                      Missing values are never assumed to be zero.
                    </p>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {analysis.missing_metrics.map((k) => (
                        <span key={k} className="badge">{formatMetricLabel(k)}</span>
                      ))}
                    </div>
                  </div>
                </div>
                <div className="panel">
                  <div className="panel-header">
                    <h3 className="panel-title">Ambiguous / Flagged Lines</h3>
                  </div>
                  <div className="panel-body">
                    {analysis.ambiguous_findings.length === 0 ? (
                      <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                        No ambiguous or conflicting lines detected.
                      </p>
                    ) : (
                      <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5 }}>
                        {analysis.ambiguous_findings.map((note, idx) => (
                          <li key={idx} style={{ marginBottom: 6 }}>
                            {note}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </>
  );
}
