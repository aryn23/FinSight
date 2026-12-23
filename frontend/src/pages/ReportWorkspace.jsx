import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MessageSquareText, TrendingUp, Play, RefreshCw } from "lucide-react";
import Header from "../components/Header";
import ProcessingStatus from "../components/ProcessingStatus";
import { ErrorState, LoadingState } from "../components/StateViews";
import {
  chunkReport,
  extractApiError,
  extractReport,
  getExtractedText,
  getReportSummary,
  indexReport,
  runFinancialAnalysis,
} from "../services/api";
import { formatDate, formatFileSize } from "../utils/formatters";

export default function ReportWorkspace() {
  const { reportId } = useParams();
  const [report, setReport] = useState(null);
  const [extraction, setExtraction] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyStage, setBusyStage] = useState("");
  const [notice, setNotice] = useState("");
  const [activeTab, setActiveTab] = useState("overview");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const summary = await getReportSummary(reportId);
      setReport(summary);
      if (summary.is_extracted) {
        try {
          const ext = await getExtractedText(reportId);
          setExtraction(ext);
        } catch {
          setExtraction(null);
        }
      }
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setLoading(false);
    }
  }, [reportId]);

  useEffect(() => {
    load();
  }, [load]);

  async function runStage(stage, fn, successMsg) {
    setBusyStage(stage);
    setError("");
    setNotice("");
    try {
      await fn();
      setNotice(successMsg);
      await load();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setBusyStage("");
    }
  }

  if (loading) {
    return (
      <>
        <Header eyebrow="Report Workspace" title="Loading report…" />
        <div className="page-content">
          <LoadingState />
        </div>
      </>
    );
  }

  if (!report) {
    return (
      <>
        <Header eyebrow="Report Workspace" title="Report Unavailable" />
        <div className="page-content">
          <ErrorState message={error || "Report not found."} onRetry={load} />
        </div>
      </>
    );
  }

  return (
    <>
      <Header
        eyebrow="Report Workspace"
        title={report.filename}
        subtitle={`ID: ${report.report_id} · ${formatFileSize(report.file_size_bytes)} · Uploaded ${formatDate(report.uploaded_at)}`}
        actions={
          <>
            <Link
              to={`/chat?reportId=${encodeURIComponent(report.report_id)}`}
              className="btn"
            >
              <MessageSquareText size={14} /> Ask Questions
            </Link>
            <Link
              to={`/analysis?reportId=${encodeURIComponent(report.report_id)}`}
              className="btn btn-primary"
            >
              <TrendingUp size={14} /> Financial Analysis
            </Link>
          </>
        }
      />

      <div className="page-content">
        {error && (
          <div style={{ marginBottom: 16 }}>
            <ErrorState message={error} />
          </div>
        )}
        {notice && (
          <div className="state-box warning" style={{ marginBottom: 16 }}>
            {notice}
          </div>
        )}

        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Processing Pipeline</h3>
            <button
              type="button"
              className="btn btn-sm"
              onClick={load}
              disabled={Boolean(busyStage)}
            >
              <RefreshCw size={12} /> Refresh
            </button>
          </div>
          <ProcessingStatus report={report} />
          <div
            style={{
              padding: "14px 16px",
              borderTop: "1px solid var(--border)",
              display: "flex",
              gap: 10,
              flexWrap: "wrap",
              background: "#faf9f6",
            }}
          >
            <button
              type="button"
              className="btn btn-sm"
              disabled={Boolean(busyStage)}
              onClick={() =>
                runStage(
                  "extract",
                  () => extractReport(report.report_id, report.is_extracted),
                  "Text extraction completed."
                )
              }
            >
              <Play size={12} />
              {busyStage === "extract"
                ? "Extracting…"
                : report.is_extracted
                ? "Re-extract Text"
                : "Run Extraction"}
            </button>

            <button
              type="button"
              className="btn btn-sm"
              disabled={Boolean(busyStage) || !report.is_extracted}
              onClick={() =>
                runStage(
                  "chunk",
                  () => chunkReport(report.report_id, { rechunk: report.is_chunked }),
                  "Text preprocessing and chunking completed."
                )
              }
            >
              <Play size={12} />
              {busyStage === "chunk"
                ? "Chunking…"
                : report.is_chunked
                ? "Re-chunk Text"
                : "Run Chunking"}
            </button>

            <button
              type="button"
              className="btn btn-sm"
              disabled={Boolean(busyStage) || !report.is_chunked}
              onClick={() =>
                runStage(
                  "index",
                  () => indexReport(report.report_id),
                  "Embeddings generated and indexed in ChromaDB."
                )
              }
            >
              <Play size={12} />
              {busyStage === "index"
                ? "Indexing…"
                : report.is_indexed
                ? "Re-index Vectors"
                : "Index in ChromaDB"}
            </button>

            <button
              type="button"
              className="btn btn-sm btn-forest"
              disabled={Boolean(busyStage) || !report.is_extracted}
              onClick={() =>
                runStage(
                  "analyze",
                  () => runFinancialAnalysis(report.report_id, { reanalyze: report.is_analyzed }),
                  "Financial analysis completed."
                )
              }
            >
              <Play size={12} />
              {busyStage === "analyze"
                ? "Analyzing…"
                : report.is_analyzed
                ? "Re-run Analysis"
                : "Run Financial Analysis"}
            </button>
          </div>
        </div>

        <div className="panel section-gap" style={{ overflow: "hidden" }}>
          <div className="tabs">
            <button
              type="button"
              className={`tab-btn ${activeTab === "overview" ? "active" : ""}`}
              onClick={() => setActiveTab("overview")}
            >
              Report Metadata
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "extracted" ? "active" : ""}`}
              onClick={() => setActiveTab("extracted")}
            >
              Extracted Text ({extraction?.total_pages ?? 0} pages)
            </button>
          </div>

          <div className="panel-body">
            {activeTab === "overview" ? (
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "200px 1fr",
                  rowGap: 10,
                  fontSize: 13.5,
                }}
              >
                <span className="text-muted">Company</span>
                <span>{report.company_name || "Not detected yet"}</span>
                <span className="text-muted">Financial Years</span>
                <span className="mono">
                  {report.financial_years?.length ? report.financial_years.join(", ") : "—"}
                </span>
                <span className="text-muted">Statement Scope</span>
                <span className="mono">{report.statement_scope}</span>
                <span className="text-muted">Period Type</span>
                <span className="mono">{report.period_type}</span>
                <span className="text-muted">Extraction Status</span>
                <span className="mono">{report.extraction_status || "Not run"}</span>
                <span className="text-muted">Usable Text Coverage</span>
                <span className="mono">
                  {extraction ? `${extraction.usable_text_percentage}%` : "—"}
                </span>
                <span className="text-muted">Total Characters</span>
                <span className="mono">
                  {extraction ? extraction.total_characters.toLocaleString() : "—"}
                </span>
                <span className="text-muted">PDF Title Metadata</span>
                <span>{extraction?.pdf_metadata?.title || "—"}</span>
              </div>
            ) : !extraction ? (
              <p className="text-muted" style={{ margin: 0 }}>
                Run text extraction above to inspect extracted page-wise content.
              </p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                {extraction.is_potentially_scanned && (
                  <div className="state-box warning">
                    Low extractable text detected. This PDF may contain scanned or
                    image-based pages. OCR is not currently enabled.
                  </div>
                )}
                {extraction.page_details.map((page) => (
                  <div
                    key={page.page_number}
                    style={{
                      border: "1px solid var(--border)",
                      borderRadius: "var(--radius)",
                      background: "#fcfbf8",
                    }}
                  >
                    <div
                      style={{
                        padding: "8px 12px",
                        borderBottom: "1px solid var(--border)",
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: 11.5,
                      }}
                      className="mono"
                    >
                      <strong>Page {page.page_number}</strong>
                      <span className="text-muted">
                        {page.character_count.toLocaleString()} chars
                        {page.has_very_little_text ? " · Low text" : ""}
                        {!page.has_text ? " · Empty" : ""}
                      </span>
                    </div>
                    <pre
                      style={{
                        margin: 0,
                        padding: 12,
                        whiteSpace: "pre-wrap",
                        fontFamily: "var(--font-mono)",
                        fontSize: 12,
                        maxHeight: 220,
                        overflowY: "auto",
                        color: page.has_text ? "var(--charcoal)" : "var(--ink-subtle)",
                      }}
                    >
                      {page.has_text
                        ? page.extracted_text
                        : "(No extractable text on this page)"}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
