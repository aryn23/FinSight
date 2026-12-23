import React from "react";

export default function SourceCitation({ source, index }) {
  const pages =
    source.page_numbers && source.page_numbers.length > 0
      ? `Pages ${source.page_numbers.join(", ")}`
      : "Page unavailable";

  return (
    <div className="citation-card">
      <div className="citation-header">
        <span>
          Source {index + 1} · {pages}
        </span>
        <span className="text-muted">
          sim {Number(source.similarity_score).toFixed(2)}
        </span>
      </div>
      <div
        className="mono text-muted"
        style={{ fontSize: 10.5, marginBottom: 6, wordBreak: "break-all" }}
      >
        {source.filename} · chunk {source.chunk_id.slice(0, 8)}
      </div>
      <p className="citation-excerpt">{source.supporting_excerpt}</p>
    </div>
  );
}
