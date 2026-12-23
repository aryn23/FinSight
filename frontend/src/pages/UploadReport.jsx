import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { CheckCircle2, ArrowRight } from "lucide-react";
import Header from "../components/Header";
import ReportUpload from "../components/ReportUpload";
import {
  chunkReport,
  extractApiError,
  extractReport,
  indexReport,
  runFinancialAnalysis,
  uploadReport,
} from "../services/api";

export default function UploadReport() {
  const navigate = useNavigate();
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const [uploaded, setUploaded] = useState(null);
  const [pipelineLog, setPipelineLog] = useState([]);
  const [processing, setProcessing] = useState(false);

  async function handleUpload(file) {
    setUploading(true);
    setProgress(0);
    setError("");
    setUploaded(null);
    setPipelineLog([]);

    try {
      const result = await uploadReport(file, setProgress);
      setUploaded(result);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setUploading(false);
    }
  }

  async function handleRunPipeline() {
    if (!uploaded?.report_id || processing) return;
    setProcessing(true);
    setError("");
    const log = [];
    const push = (stage, status, detail) => {
      log.push({ stage, status, detail });
      setPipelineLog([...log]);
    };

    try {
      const ext = await extractReport(uploaded.report_id);
      push("Extract Text", "done", `${ext.total_pages} pages · ${ext.extraction_status}`);

      const chk = await chunkReport(uploaded.report_id);
      push("Preprocess & Chunk", "done", `${chk.total_chunks} chunks created`);

      const idx = await indexReport(uploaded.report_id);
      push("Embed & Index", "done", `${idx.indexed_chunks} vectors in ${idx.collection}`);

      try {
        const fin = await runFinancialAnalysis(uploaded.report_id);
        push(
          "Financial Analysis",
          "done",
          `${fin.metrics.length} metrics · ${fin.ratios.filter((r) => r.status === "calculated").length} ratios`
        );
      } catch (finErr) {
        push("Financial Analysis", "warn", extractApiError(finErr));
      }
    } catch (err) {
      setError(extractApiError(err));
      push("Pipeline Stopped", "error", extractApiError(err));
    } finally {
      setProcessing(false);
    }
  }

  return (
    <>
      <Header
        eyebrow="Ingestion"
        title="Upload Annual Report"
        subtitle="Upload a PDF filing (up to 50 MB). Files are validated server-side using the %PDF- magic-byte signature."
      />

      <div className="page-content" style={{ maxWidth: 860 }}>
        <div className="panel">
          <div className="panel-body">
            <ReportUpload
              onUpload={handleUpload}
              uploading={uploading}
              progress={progress}
              error={error}
            />
          </div>
        </div>

        {uploaded && (
          <div className="panel section-gap">
            <div className="panel-header">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <CheckCircle2 size={18} style={{ color: "var(--forest)" }} />
                <h3 className="panel-title">Upload Confirmed</h3>
              </div>
              <span className="badge done">{uploaded.status}</span>
            </div>
            <div className="panel-body">
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "160px 1fr",
                  rowGap: 8,
                  fontSize: 13.5,
                }}
              >
                <span className="text-muted">Filename</span>
                <strong>{uploaded.filename}</strong>
                <span className="text-muted">Report ID</span>
                <span className="mono">{uploaded.report_id}</span>
              </div>

              <div style={{ display: "flex", gap: 10, marginTop: 18, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-forest"
                  disabled={processing}
                  onClick={handleRunPipeline}
                >
                  {processing ? "Running Pipeline…" : "Extract, Chunk, Index & Analyze"}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => navigate(`/reports/${encodeURIComponent(uploaded.report_id)}`)}
                >
                  Open Report Workspace <ArrowRight size={13} />
                </button>
              </div>

              {pipelineLog.length > 0 && (
                <div className="section-gap" style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
                  {pipelineLog.map((entry) => (
                    <div
                      key={entry.stage}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        gap: 12,
                        padding: "6px 0",
                        fontSize: 13,
                      }}
                    >
                      <span>
                        <span
                          className={`badge ${
                            entry.status === "done"
                              ? "done"
                              : entry.status === "warn"
                              ? "warn"
                              : "error"
                          }`}
                          style={{ marginRight: 8 }}
                        >
                          {entry.status}
                        </span>
                        <strong>{entry.stage}</strong>
                      </span>
                      <span className="mono text-muted" style={{ fontSize: 12 }}>
                        {entry.detail}
                      </span>
                    </div>
                  ))}
                  {!processing && (
                    <div style={{ marginTop: 12, display: "flex", gap: 10 }}>
                      <Link
                        to={`/analysis?reportId=${encodeURIComponent(uploaded.report_id)}`}
                        className="btn btn-sm btn-primary"
                      >
                        View Financial Analysis
                      </Link>
                      <Link
                        to={`/chat?reportId=${encodeURIComponent(uploaded.report_id)}`}
                        className="btn btn-sm"
                      >
                        Ask Questions
                      </Link>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </>
  );
}
