import React from "react";

export default function ProcessingStatus({ report }) {
  const steps = [
    {
      label: "Uploaded",
      done: true,
      detail: report?.filename || "Stored",
    },
    {
      label: "Text Extracted",
      done: Boolean(report?.is_extracted),
      warn: report?.is_potentially_scanned,
      detail: report?.is_extracted
        ? `${report.total_pages ?? 0} pages · ${report.extraction_status}`
        : "Pending",
    },
    {
      label: "Chunked",
      done: Boolean(report?.is_chunked),
      detail: report?.is_chunked ? `${report.total_chunks} chunks` : "Pending",
    },
    {
      label: "Indexed (ChromaDB)",
      done: Boolean(report?.is_indexed),
      detail: report?.is_indexed ? `${report.indexed_chunks} vectors` : "Pending",
    },
    {
      label: "Financial Analysis",
      done: Boolean(report?.is_analyzed),
      detail: report?.is_analyzed ? `${report.metrics_count} metrics` : "Pending",
    },
  ];

  return (
    <div className="pipeline-list">
      {steps.map((step, idx) => {
        const badgeClass = step.warn ? "warn" : step.done ? "done" : "";
        const badgeText = step.warn ? "Check PDF" : step.done ? "Complete" : "Not Run";
        return (
          <div key={step.label} className="pipeline-step">
            <span className="pipeline-step-num">Stage 0{idx + 1}</span>
            <p className="pipeline-step-title">{step.label}</p>
            <div>
              <span className={`badge ${badgeClass}`}>{badgeText}</span>
            </div>
            <span className="text-muted mono" style={{ fontSize: 11 }}>
              {step.detail}
            </span>
          </div>
        );
      })}
    </div>
  );
}
