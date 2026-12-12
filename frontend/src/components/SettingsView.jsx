import { AlertTriangle, CheckCircle2, Database, RefreshCw, Server } from "lucide-react";
import { API_URL } from "../api";

export default function SettingsView({
  migrationReport,
  syncing,
  onRefreshReport,
  onIndexUnindexed,
}) {
  const unindexed = migrationReport?.unindexed_pdfs || [];
  const missing = migrationReport?.missing_pdfs || [];
  const duplicates = migrationReport?.duplicate_records || [];
  const manualReview = migrationReport?.manual_review || [];

  return (
    <div className="view-container fade-in">
      <div className="page-header">
        <div>
          <h1>Settings & Library Sync</h1>
          <p>Inspect backend connectivity, vector store health, and SQLite–ChromaDB reconciliation.</p>
        </div>
        <button className="btn-secondary" onClick={onRefreshReport} disabled={syncing}>
          <RefreshCw size={15} className={syncing ? "spin" : ""} />
          <span>Refresh Diagnostics</span>
        </button>
      </div>

      <div className="settings-grid">
        <section className="glass-panel section-card">
          <div className="section-header">
            <div className="title-with-icon">
              <Server size={18} className="accent-cyan" />
              <h2>System Configuration</h2>
            </div>
          </div>

          <div className="kv-list">
            <div className="kv-row">
              <span>Backend API Endpoint</span>
              <code>{API_URL}</code>
            </div>
            <div className="kv-row">
              <span>Vector Store</span>
              <code>ChromaDB (Persisted)</code>
            </div>
            <div className="kv-row">
              <span>Embedding Model</span>
              <code>all-MiniLM-L6-v2</code>
            </div>
            <div className="kv-row">
              <span>Orchestration & LLM</span>
              <code>LangGraph + Google Gemini API</code>
            </div>
          </div>
        </section>

        <section className="glass-panel section-card">
          <div className="section-header">
            <div className="title-with-icon">
              <Database size={18} className="accent-cyan" />
              <h2>Data Reconciliation Report</h2>
            </div>
          </div>

          {!migrationReport ? (
            <p className="muted-text">Loading reconciliation status...</p>
          ) : (
            <div className="report-summary">
              <div className="report-row">
                <CheckCircle2 size={16} className="accent-green" />
                <span>
                  Indexed books registered:{" "}
                  <strong>{migrationReport.existing_indexed_books?.length || 0}</strong>
                </span>
              </div>
              <div className="report-row">
                <AlertTriangle size={16} className={unindexed.length ? "accent-amber" : "accent-green"} />
                <span>
                  Unindexed PDFs on disk: <strong>{unindexed.length}</strong>
                </span>
              </div>
              <div className="report-row">
                <AlertTriangle size={16} className={missing.length ? "accent-amber" : "accent-green"} />
                <span>
                  Indexed books missing PDF on disk: <strong>{missing.length}</strong>
                </span>
              </div>
              <div className="report-row">
                <AlertTriangle
                  size={16}
                  className={duplicates.length || manualReview.length ? "accent-amber" : "accent-green"}
                />
                <span>
                  Manual review / duplicates:{" "}
                  <strong>{duplicates.length + manualReview.length}</strong>
                </span>
              </div>

              {unindexed.length > 0 && (
                <div className="unindexed-box">
                  <div className="unindexed-list">
                    <strong>Unindexed files:</strong>{" "}
                    {unindexed.map((u) => u.filename).join(", ")}
                  </div>
                  <button
                    className="btn-primary btn-sm"
                    onClick={onIndexUnindexed}
                    disabled={syncing}
                  >
                    {syncing ? "Indexing PDFs..." : `Index ${unindexed.length} Unindexed PDF(s)`}
                  </button>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
