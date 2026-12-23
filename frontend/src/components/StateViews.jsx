import React from "react";
import { AlertCircle, FileSearch, Loader2 } from "lucide-react";

export function LoadingState({ message = "Loading data from backend…" }) {
  return (
    <div className="state-box" role="status" aria-live="polite">
      <Loader2
        size={20}
        style={{ color: "var(--forest)", animation: "spin 1s linear infinite" }}
      />
      <p className="state-text" style={{ marginTop: 8 }}>
        {message}
      </p>
      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </div>
  );
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="state-box error" role="alert">
      <div style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
        <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ flex: 1 }}>
          <strong style={{ display: "block", marginBottom: 2 }}>Request Error</strong>
          <span>{message}</span>
        </div>
        {onRetry && (
          <button type="button" className="btn btn-sm" onClick={onRetry}>
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({ title = "No records found", description, action }) {
  return (
    <div className="state-box">
      <FileSearch size={22} style={{ color: "var(--ink-subtle)" }} />
      <h3 className="state-title">{title}</h3>
      {description && <p className="state-text">{description}</p>}
      {action && <div style={{ marginTop: 14 }}>{action}</div>}
    </div>
  );
}
