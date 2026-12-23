import React, { useState } from "react";
import { Send } from "lucide-react";
import MessageBubble from "./MessageBubble";
import SourceCitation from "./SourceCitation";
import { EmptyState, ErrorState } from "./StateViews";

const SUGGESTED_QUESTIONS = [
  "What was the company's total revenue and growth?",
  "What were the key operational or regulatory risk factors?",
  "How did net profit and operating cash flow change?",
];

export default function ChatInterface({
  messages,
  loading,
  error,
  onAsk,
  disabled,
  disabledReason,
}) {
  const [question, setQuestion] = useState("");
  const [selectedSources, setSelectedSources] = useState([]);

  function handleSubmit(event) {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || loading || disabled) return;
    onAsk(trimmed, (sources) => {
      setSelectedSources(sources || []);
    });
    setQuestion("");
  }

  return (
    <div className="chat-layout">
      <div className="panel" style={{ overflow: "hidden" }}>
        <div className="panel-header">
          <h3 className="panel-title">Document Research Terminal</h3>
          <span className="mono text-muted" style={{ fontSize: 11 }}>
            Stateless RAG · Grounded Citations
          </span>
        </div>

        <div className="chat-stream">
          {messages.length === 0 ? (
            <div style={{ margin: "auto", maxWidth: 460, textAlign: "center" }}>
              <EmptyState
                title="Ask grounded questions"
                description={
                  disabled
                    ? disabledReason
                    : "Questions are embedded locally, matched against ChromaDB chunks, and answered strictly from retrieved report excerpts."
                }
              />
              {!disabled && (
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    gap: 6,
                    marginTop: 14,
                  }}
                >
                  {SUGGESTED_QUESTIONS.map((q) => (
                    <button
                      key={q}
                      type="button"
                      className="btn btn-sm"
                      style={{ justifyContent: "flex-start", textAlign: "left" }}
                      onClick={() => setQuestion(q)}
                    >
                      {q}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            messages.map((msg) => (
              <MessageBubble
                key={msg.id}
                message={msg}
                active={selectedSources === msg.sources && msg.sources?.length > 0}
                onSelectSources={setSelectedSources}
              />
            ))
          )}

          {loading && (
            <div className="message assistant">
              <div className="message-meta">Retrieving & Synthesizing</div>
              <p className="message-text text-muted">
                Searching indexed chunks and querying Gemini…
              </p>
            </div>
          )}
        </div>

        {error && (
          <div style={{ padding: "12px 16px", borderTop: "1px solid var(--border)" }}>
            <ErrorState message={error} />
          </div>
        )}

        <form className="chat-composer" onSubmit={handleSubmit}>
          <textarea
            className="textarea"
            rows={2}
            placeholder={
              disabled
                ? disabledReason || "Index a report before asking questions."
                : "Ask about revenue, debt, cash flows, margins, or risk factors…"
            }
            value={question}
            disabled={disabled || loading}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSubmit(e);
              }
            }}
            aria-label="Research question"
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={disabled || loading || !question.trim()}
            style={{ height: 54 }}
          >
            <Send size={15} />
            Ask
          </button>
        </form>
      </div>

      <aside className="panel">
        <div className="panel-header">
          <h3 className="panel-title">Retrieved Sources</h3>
          <span className="mono text-muted" style={{ fontSize: 11 }}>
            {selectedSources.length}
          </span>
        </div>
        <div className="panel-body">
          {selectedSources.length === 0 ? (
            <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
              Supporting page citations and exact excerpts returned by the RAG backend
              will appear here.
            </p>
          ) : (
            selectedSources.map((src, idx) => (
              <SourceCitation key={`${src.chunk_id}-${idx}`} source={src} index={idx} />
            ))
          )}
        </div>
      </aside>
    </div>
  );
}
