import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import Header from "../components/Header";
import ChatInterface from "../components/ChatInterface";
import { ErrorState, LoadingState } from "../components/StateViews";
import { askQuestion, extractApiError, listReports } from "../services/api";

export default function AiResearch() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [reports, setReports] = useState([]);
  const [selectedReportId, setSelectedReportId] = useState(
    searchParams.get("reportId") || ""
  );
  const [topK, setTopK] = useState(5);
  const [messages, setMessages] = useState([]);
  const [loadingReports, setLoadingReports] = useState(true);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const [listError, setListError] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const data = await listReports();
        setReports(data);
      } catch (err) {
        setListError(extractApiError(err));
      } finally {
        setLoadingReports(false);
      }
    })();
  }, []);

  const indexedReports = reports.filter((r) => r.is_indexed);
  const noIndexedReports = !loadingReports && indexedReports.length === 0;

  async function handleAsk(question, onSourcesReady) {
    const userMsg = {
      id: `u-${Date.now()}`,
      role: "user",
      content: question,
    };
    setMessages((prev) => [...prev, userMsg]);
    setAsking(true);
    setError("");

    try {
      const response = await askQuestion({
        question,
        reportId: selectedReportId || null,
        topK: Number(topK),
      });
      const assistantMsg = {
        id: `a-${Date.now()}`,
        role: "assistant",
        content: response.answer,
        sources: response.sources || [],
        status: response.status,
        model: response.model,
      };
      setMessages((prev) => [...prev, assistantMsg]);
      if (onSourcesReady) onSourcesReady(assistantMsg.sources);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setAsking(false);
    }
  }

  return (
    <>
      <Header
        eyebrow="AI Research"
        title="Grounded Document Q&A"
        subtitle="Query indexed annual reports via local ChromaDB retrieval and Gemini with strict source citations."
        actions={
          <button
            type="button"
            className="btn"
            onClick={() => setMessages([])}
            disabled={messages.length === 0}
          >
            Clear Session
          </button>
        }
      />

      <div className="page-content">
        {listError && (
          <div style={{ marginBottom: 16 }}>
            <ErrorState message={listError} />
          </div>
        )}

        <div className="panel" style={{ marginBottom: 20 }}>
          <div
            className="panel-body"
            style={{
              display: "grid",
              gridTemplateColumns: "1fr 160px",
              gap: 16,
              alignItems: "end",
            }}
          >
            <div>
              <label htmlFor="chat-report-select" className="field-label">
                Report Scope
              </label>
              <select
                id="chat-report-select"
                className="select"
                value={selectedReportId}
                onChange={(e) => {
                  setSelectedReportId(e.target.value);
                  if (e.target.value) {
                    setSearchParams({ reportId: e.target.value });
                  } else {
                    setSearchParams({});
                  }
                }}
              >
                <option value="">All indexed reports ({indexedReports.length})</option>
                {indexedReports.map((r) => (
                  <option key={r.report_id} value={r.report_id}>
                    {r.filename} ({r.indexed_chunks} vectors)
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="chat-topk" className="field-label">
                Retrieved Chunks (top_k)
              </label>
              <select
                id="chat-topk"
                className="select"
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
              >
                {[3, 5, 8, 10].map((k) => (
                  <option key={k} value={k}>
                    Top {k}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {loadingReports ? (
          <LoadingState message="Checking indexed reports…" />
        ) : (
          <ChatInterface
            messages={messages}
            loading={asking}
            error={error}
            onAsk={handleAsk}
            disabled={noIndexedReports}
            disabledReason="No indexed reports are available yet. Upload, extract, chunk, and index a PDF before asking questions."
          />
        )}
      </div>
    </>
  );
}
