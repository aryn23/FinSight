import React from "react";

export default function MessageBubble({ message, onSelectSources, active }) {
  const isUser = message.role === "user";
  const isInsufficient = message.status === "insufficient_context";
  const className = isUser
    ? "message user"
    : isInsufficient
    ? "message insufficient"
    : "message assistant";

  return (
    <article className={className}>
      <div className="message-meta">
        {isUser
          ? "Question"
          : isInsufficient
          ? "Insufficient Evidence"
          : `FinSight · ${message.model || "Grounded Answer"}`}
      </div>
      <p className="message-text">{message.content}</p>
      {!isUser && message.sources && message.sources.length > 0 && (
        <div
          style={{
            marginTop: 10,
            paddingTop: 8,
            borderTop: "1px solid var(--border)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            flexWrap: "wrap",
          }}
        >
          <span className="mono text-muted" style={{ fontSize: 11 }}>
            {message.sources.length} cited source
            {message.sources.length === 1 ? "" : "s"} · Pages{" "}
            {[
              ...new Set(message.sources.flatMap((s) => s.page_numbers || [])),
            ]
              .sort((a, b) => a - b)
              .join(", ") || "—"}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => onSelectSources(message.sources)}
            style={
              active
                ? { borderColor: "var(--forest)", color: "var(--forest-dark)" }
                : undefined
            }
          >
            {active ? "Viewing Sources" : "Inspect Sources"}
          </button>
        </div>
      )}
    </article>
  );
}
