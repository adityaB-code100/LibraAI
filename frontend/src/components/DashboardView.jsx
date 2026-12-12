import { useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Database,
  FileText,
  FolderKanban,
  Layers,
  Plus,
  Search,
  Sparkles,
} from "lucide-react";
import { formatShortDate, getBookCoverStyle } from "../utils/bookCover";

export default function DashboardView({
  books,
  folders,
  loading,
  migrationReport,
  onNavigate,
  onOpenBookInAssistant,
  onOpenFolderInLibrary,
  onOpenUpload,
  onSearchLibrary,
}) {
  const [heroQuery, setHeroQuery] = useState("");

  const totalBooks = books.length;
  const totalPages = books.reduce((sum, b) => sum + (b.page_count || 0), 0);
  const totalChunks = books.reduce((sum, b) => sum + (b.chunk_count || 0), 0);
  const totalCollections = folders.length;
  const recentBooks = [...books].slice(0, 6);
  const unindexedCount = migrationReport?.unindexed_pdfs?.length || 0;

  const handleHeroSearch = (e) => {
    e.preventDefault();
    onSearchLibrary(heroQuery.trim());
  };

  return (
    <div className="view-container fade-in">
      <section className="hero-banner glass-panel">
        <div className="hero-glow" aria-hidden="true" />
        <div className="hero-content">
          <div className="hero-eyebrow">
            <Sparkles size={14} />
            <span>Agentic Academic Knowledge Engine</span>
          </div>
          <h1>Welcome back to Libra AI</h1>
          <p className="hero-subtitle">
            Search across your indexed textbooks, organize collections, and generate citation-grounded
            answers with Google Gemini and ChromaDB.
          </p>

          <form className="hero-search" onSubmit={handleHeroSearch}>
            <Search size={18} className="search-icon" />
            <input
              type="text"
              value={heroQuery}
              onChange={(e) => setHeroQuery(e.target.value)}
              placeholder="Search books by title, author, or collection..."
            />
            <button type="submit" className="btn-primary">
              Search Library
            </button>
          </form>

          <div className="hero-actions">
            <button className="btn-primary" onClick={() => onNavigate("assistant")}>
              <Sparkles size={16} />
              <span>Open AI Assistant</span>
              <ArrowRight size={15} />
            </button>
            <button className="btn-secondary" onClick={onOpenUpload}>
              <Plus size={16} />
              <span>Upload Academic PDF</span>
            </button>
          </div>
        </div>
      </section>

      {unindexedCount > 0 && (
        <section className="alert-banner glass-panel">
          <div>
            <strong>{unindexedCount} unindexed PDF(s) detected</strong> in your data folder.
            <span className="muted-inline">
              {" "}
              Review and index them safely in Settings.
            </span>
          </div>
          <button className="btn-secondary btn-sm" onClick={() => onNavigate("settings")}>
            Inspect Library Sync
          </button>
        </section>
      )}

      <section className="stats-grid" aria-label="Library statistics">
        <div className="stat-card glass-panel">
          <div className="stat-icon blue">
            <BookOpen size={20} />
          </div>
          <div>
            <div className="stat-value">{loading ? "—" : totalBooks}</div>
            <div className="stat-label">Indexed Books</div>
          </div>
        </div>

        <div className="stat-card glass-panel">
          <div className="stat-icon violet">
            <FileText size={20} />
          </div>
          <div>
            <div className="stat-value">{loading ? "—" : totalPages.toLocaleString()}</div>
            <div className="stat-label">Total Pages</div>
          </div>
        </div>

        <div className="stat-card glass-panel">
          <div className="stat-icon cyan">
            <Database size={20} />
          </div>
          <div>
            <div className="stat-value">{loading ? "—" : totalChunks.toLocaleString()}</div>
            <div className="stat-label">Vector Chunks</div>
          </div>
        </div>

        <div className="stat-card glass-panel">
          <div className="stat-icon indigo">
            <FolderKanban size={20} />
          </div>
          <div>
            <div className="stat-value">{loading ? "—" : totalCollections}</div>
            <div className="stat-label">Collections</div>
          </div>
        </div>
      </section>

      <div className="dashboard-split">
        <section className="glass-panel section-card">
          <div className="section-header">
            <div>
              <h2>Recently Added Books</h2>
              <p>Click any book to start a book-filtered RAG session.</p>
            </div>
            <button className="btn-ghost btn-sm" onClick={() => onNavigate("recent")}>
              View all
            </button>
          </div>

          {loading ? (
            <div className="skeleton-grid">
              {[1, 2, 3].map((n) => (
                <div key={n} className="skeleton-card" />
              ))}
            </div>
          ) : recentBooks.length === 0 ? (
            <div className="empty-panel">
              <p>No books indexed yet. Upload your first academic PDF to begin.</p>
            </div>
          ) : (
            <div className="recent-grid">
              {recentBooks.map((book) => {
                const cover = getBookCoverStyle(book.title, book.folder_name);
                return (
                  <button
                    key={book.id}
                    className="mini-book-card"
                    onClick={() => onOpenBookInAssistant(book.id)}
                  >
                    <div className="mini-cover" style={{ background: cover.gradient }}>
                      <span>{cover.initials}</span>
                    </div>
                    <div className="mini-book-info">
                      <div className="mini-book-title" title={book.title}>
                        {book.title}
                      </div>
                      <div className="mini-book-meta">
                        {book.page_count} pages · {book.folder_name}
                      </div>
                      <div className="mini-book-date">{formatShortDate(book.uploaded_at)}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        <section className="glass-panel section-card">
          <div className="section-header">
            <div>
              <h2>Collection Shortcuts</h2>
              <p>Jump straight into an academic subject folder.</p>
            </div>
            <button className="btn-ghost btn-sm" onClick={() => onNavigate("collections")}>
              Manage
            </button>
          </div>

          <div className="shortcut-list">
            {folders.slice(0, 7).map((folder) => (
              <button
                key={folder.id}
                className="shortcut-row"
                onClick={() => onOpenFolderInLibrary(folder.id)}
              >
                <span className="shortcut-left">
                  <Layers size={15} />
                  <span>{folder.name}</span>
                </span>
                <span className="pill-count">{folder.book_count}</span>
              </button>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
