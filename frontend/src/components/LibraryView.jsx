import { useMemo, useState } from "react";
import {
  BookOpen,
  FolderInput,
  LayoutGrid,
  List,
  MoreVertical,
  Plus,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import { formatShortDate, getBookCoverStyle } from "../utils/bookCover";

export default function LibraryView({
  books,
  folders,
  loading,
  selectedFolderFilter,
  onChangeFolderFilter,
  searchQuery,
  onChangeSearchQuery,
  recentOnly = false,
  onOpenBookInAssistant,
  onRequestMoveBook,
  onRequestDeleteBook,
  onOpenUpload,
}) {
  const [sortBy, setSortBy] = useState(recentOnly ? "newest" : "newest");
  const [viewMode, setViewMode] = useState("grid");
  const [openMenuBookId, setOpenMenuBookId] = useState(null);

  const filteredBooks = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = books.filter((b) => {
      if (!recentOnly && selectedFolderFilter !== "all" && b.folder_id !== selectedFolderFilter) {
        return false;
      }
      if (!q) return true;
      return (
        b.title.toLowerCase().includes(q) ||
        (b.author || "").toLowerCase().includes(q) ||
        (b.folder_name || "").toLowerCase().includes(q)
      );
    });

    const sorted = [...list];
    if (sortBy === "title") {
      sorted.sort((a, b) => a.title.localeCompare(b.title));
    } else if (sortBy === "pages") {
      sorted.sort((a, b) => (b.page_count || 0) - (a.page_count || 0));
    } else if (sortBy === "chunks") {
      sorted.sort((a, b) => (b.chunk_count || 0) - (a.chunk_count || 0));
    } else {
      sorted.sort((a, b) => String(b.uploaded_at || "").localeCompare(String(a.uploaded_at || "")));
    }
    return sorted;
  }, [books, selectedFolderFilter, searchQuery, sortBy, recentOnly]);

  const activeFolderObj = folders.find((f) => f.id === selectedFolderFilter);

  return (
    <div className="view-container fade-in" onClick={() => setOpenMenuBookId(null)}>
      <div className="page-header">
        <div>
          <h1>{recentOnly ? "Recently Added" : "My Library"}</h1>
          <p>
            {recentOnly
              ? "Latest academic books and study notes indexed into Libra AI."
              : activeFolderObj
                ? `Viewing books in "${activeFolderObj.name}"`
                : "Browse, organize, and query your indexed PDFs."}
          </p>
        </div>
        <button className="btn-primary" onClick={onOpenUpload}>
          <Plus size={16} />
          <span>Upload PDF</span>
        </button>
      </div>

      <div className="library-toolbar glass-panel">
        <div className="toolbar-search">
          <Search size={16} />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onChangeSearchQuery(e.target.value)}
            placeholder="Filter by book title, author, or collection..."
          />
        </div>

        <div className="toolbar-controls">
          {!recentOnly && (
            <select
              className="select-input"
              value={selectedFolderFilter}
              onChange={(e) => onChangeFolderFilter(e.target.value)}
              aria-label="Filter by collection"
            >
              <option value="all">All Collections ({books.length})</option>
              {folders.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name} ({f.book_count})
                </option>
              ))}
            </select>
          )}

          <select
            className="select-input"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            aria-label="Sort books"
          >
            <option value="newest">Sort: Newest</option>
            <option value="title">Sort: Title (A-Z)</option>
            <option value="pages">Sort: Most Pages</option>
            <option value="chunks">Sort: Most Chunks</option>
          </select>

          <div className="view-toggle" role="group" aria-label="View layout">
            <button
              className={`toggle-btn ${viewMode === "grid" ? "active" : ""}`}
              onClick={() => setViewMode("grid")}
              title="Grid view"
            >
              <LayoutGrid size={16} />
            </button>
            <button
              className={`toggle-btn ${viewMode === "list" ? "active" : ""}`}
              onClick={() => setViewMode("list")}
              title="List view"
            >
              <List size={16} />
            </button>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="library-grid">
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <div key={n} className="skeleton-book-card glass-panel" />
          ))}
        </div>
      ) : filteredBooks.length === 0 ? (
        <div className="empty-library glass-panel">
          <BookOpen size={40} className="empty-icon" />
          <h3>No books match your view</h3>
          <p>
            {books.length === 0
              ? "Your library is empty. Upload a PDF textbook or notes to start asking AI questions."
              : "Try clearing your search filter or switching collections."}
          </p>
          <button className="btn-primary" onClick={onOpenUpload}>
            <Plus size={16} />
            <span>Add Academic PDF</span>
          </button>
        </div>
      ) : (
        <div className={viewMode === "grid" ? "library-grid" : "library-list"}>
          {filteredBooks.map((book) => {
            const cover = getBookCoverStyle(book.title, book.folder_name);
            const menuOpen = openMenuBookId === book.id;

            return (
              <article
                key={book.id}
                className={`book-card-pro glass-panel ${viewMode === "list" ? "list-row" : ""}`}
              >
                <div className="book-cover" style={{ background: cover.gradient }}>
                  <div className="book-cover-spine" />
                  <span className="book-cover-initials">{cover.initials}</span>
                  <span className="book-cover-badge">{book.page_count}p</span>
                </div>

                <div className="book-card-body">
                  <div className="book-card-top">
                    <div className="book-title-wrap">
                      <h3 title={book.title}>{book.title}</h3>
                      {book.author && <p className="book-author">by {book.author}</p>}
                    </div>

                    <div className="menu-anchor" onClick={(e) => e.stopPropagation()}>
                      <button
                        className="icon-btn"
                        aria-label={`Actions for ${book.title}`}
                        onClick={() => setOpenMenuBookId(menuOpen ? null : book.id)}
                      >
                        <MoreVertical size={17} />
                      </button>

                      {menuOpen && (
                        <div className="dropdown-menu glass-panel">
                          <button
                            onClick={() => {
                              setOpenMenuBookId(null);
                              onOpenBookInAssistant(book.id);
                            }}
                          >
                            <Sparkles size={15} />
                            <span>Ask AI Assistant</span>
                          </button>
                          <button
                            onClick={() => {
                              setOpenMenuBookId(null);
                              onRequestMoveBook(book);
                            }}
                          >
                            <FolderInput size={15} />
                            <span>Move to Folder</span>
                          </button>
                          <button
                            className="danger"
                            onClick={() => {
                              setOpenMenuBookId(null);
                              onRequestDeleteBook(book);
                            }}
                          >
                            <Trash2 size={15} />
                            <span>Delete Book</span>
                          </button>
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="book-meta-tags">
                    <span className="tag-pill">{book.folder_name}</span>
                    {book.file_status === "missing_pdf" && (
                      <span className="tag-pill warn" title="Embeddings active; original PDF missing from disk">
                        Indexed Only
                      </span>
                    )}
                  </div>

                  <div className="book-stats-row">
                    <span>{book.page_count} pages</span>
                    <span>·</span>
                    <span>{book.chunk_count} chunks</span>
                    <span>·</span>
                    <span>{formatShortDate(book.uploaded_at)}</span>
                  </div>

                  <div className="book-card-actions">
                    <button
                      className="btn-primary btn-sm"
                      onClick={() => onOpenBookInAssistant(book.id)}
                    >
                      <Sparkles size={14} />
                      <span>Ask AI</span>
                    </button>
                    <button
                      className="btn-ghost btn-sm"
                      onClick={() => onRequestMoveBook(book)}
                    >
                      <FolderInput size={14} />
                      <span>Move</span>
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
