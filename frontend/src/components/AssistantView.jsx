import { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  BookOpen,
  Check,
  ChevronDown,
  Eraser,
  FileText,
  Layers,
  Plus,
  RefreshCw,
  Search,
  Send,
  Sparkles,
} from "lucide-react";
import { getBookCoverStyle } from "../utils/bookCover";

const ALL_BOOKS_PROMPTS = [
  "Summarize the main topics covered across my uploaded books.",
  "Compare key concepts found in the indexed documents.",
  "What are the most important technical takeaways from the project PDF?",
  "List the syllabus units and core objectives available in the library.",
];

const SINGLE_BOOK_PROMPTS = [
  "Summarize the key concepts and structure of this book.",
  "What are the most important definitions and takeaways here?",
  "Explain the main methodology or architecture described in this document.",
  "List the core topics covered with page references.",
];

export default function AssistantView({
  books,
  selectedBookId,
  onSelectBookId,
  messages,
  loading,
  onSendMessage,
  onRetryMessage,
  onClearChat,
  onOpenUpload,
  onInspectCitation,
}) {
  const [input, setInput] = useState("");
  const [selectorOpen, setSelectorOpen] = useState(false);
  const [bookQuery, setBookQuery] = useState("");
  const chatEndRef = useRef(null);
  const selectorRef = useRef(null);

  const selectedBook = useMemo(
    () => books.find((b) => b.id === selectedBookId) || null,
    [books, selectedBookId]
  );

  const filteredBooks = useMemo(() => {
    const q = bookQuery.trim().toLowerCase();
    if (!q) return books;
    return books.filter(
      (b) =>
        b.title.toLowerCase().includes(q) ||
        (b.folder_name || "").toLowerCase().includes(q) ||
        (b.author || "").toLowerCase().includes(q)
    );
  }, [books, bookQuery]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    const handleOutside = (e) => {
      if (selectorRef.current && !selectorRef.current.contains(e.target)) {
        setSelectorOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  const handleSubmit = (e) => {
    e?.preventDefault();
    if (!input.trim() || loading) return;
    const text = input.trim();
    setInput("");
    onSendMessage(text);
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const prompts = selectedBook ? SINGLE_BOOK_PROMPTS : ALL_BOOKS_PROMPTS;

  return (
    <div className="assistant-shell fade-in">
      <header className="assistant-topbar glass-panel">
        <div className="assistant-header-left">
          <div className="assistant-title-row">
            <Sparkles size={18} className="accent-cyan" />
            <h1>AI Research Assistant</h1>
          </div>
          <p className="assistant-scope-indicator">
            {selectedBook ? (
              <>
                Focused on: <span className="scope-chip">{selectedBook.title}</span>
              </>
            ) : (
              <>
                Searching across: <span className="scope-chip all">All Books ({books.length})</span>
              </>
            )}
          </p>
        </div>

        <div className="assistant-header-controls">
          <div className="book-selector-wrap" ref={selectorRef}>
            <button
              type="button"
              className="book-selector-btn"
              onClick={() => setSelectorOpen((v) => !v)}
              aria-expanded={selectorOpen}
            >
              {selectedBook ? (
                <>
                  <span
                    className="selector-dot"
                    style={{ background: getBookCoverStyle(selectedBook.title).gradient }}
                  />
                  <span className="selector-label">{selectedBook.title}</span>
                </>
              ) : (
                <>
                  <Layers size={15} className="accent-cyan" />
                  <span className="selector-label">All Books</span>
                </>
              )}
              <ChevronDown size={15} />
            </button>

            {selectorOpen && (
              <div className="book-selector-popover glass-panel">
                <div className="selector-search">
                  <Search size={14} />
                  <input
                    type="text"
                    value={bookQuery}
                    onChange={(e) => setBookQuery(e.target.value)}
                    placeholder="Search books..."
                    autoFocus
                  />
                </div>

                <div className="selector-options">
                  <button
                    type="button"
                    className={`selector-option ${selectedBookId === "all" ? "selected" : ""}`}
                    onClick={() => {
                      onSelectBookId("all");
                      setSelectorOpen(false);
                      setBookQuery("");
                    }}
                  >
                    <div className="option-icon all">
                      <Layers size={15} />
                    </div>
                    <div className="option-text">
                      <span className="option-title">All Books</span>
                      <span className="option-sub">Automatic RAG across {books.length} books</span>
                    </div>
                    {selectedBookId === "all" && <Check size={15} className="accent-cyan" />}
                  </button>

                  {filteredBooks.length === 0 ? (
                    <div className="selector-empty">No matching books found</div>
                  ) : (
                    filteredBooks.map((book) => {
                      const cover = getBookCoverStyle(book.title, book.folder_name);
                      const isSel = selectedBookId === book.id;
                      return (
                        <button
                          key={book.id}
                          type="button"
                          className={`selector-option ${isSel ? "selected" : ""}`}
                          onClick={() => {
                            onSelectBookId(book.id);
                            setSelectorOpen(false);
                            setBookQuery("");
                          }}
                        >
                          <div className="option-cover" style={{ background: cover.gradient }}>
                            {cover.initials}
                          </div>
                          <div className="option-text">
                            <span className="option-title" title={book.title}>
                              {book.title}
                            </span>
                            <span className="option-sub">
                              {book.page_count}p · {book.folder_name}
                            </span>
                          </div>
                          {isSel && <Check size={15} className="accent-cyan" />}
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            )}
          </div>

          {messages.length > 0 && (
            <button
              type="button"
              className="btn-ghost btn-sm"
              onClick={onClearChat}
              title="Clear chat history"
            >
              <Eraser size={15} />
              <span>Clear</span>
            </button>
          )}
        </div>
      </header>

      <div className="assistant-chat-area">
        {messages.length === 0 ? (
          <div className="assistant-empty">
            <div className="assistant-orb" aria-hidden="true">
              <Sparkles size={26} />
            </div>
            <h2>
              {selectedBook
                ? `Ask anything about "${selectedBook.title}"`
                : "Ask across your entire academic library"}
            </h2>
            <p>
              {selectedBook
                ? "Answers and citations are strictly scoped to this selected book."
                : "Libra AI analyzes your question, searches relevant books in ChromaDB, and returns grounded Markdown answers with exact page citations."}
            </p>

            <div className="prompt-chips">
              {prompts.map((prompt, idx) => (
                <button
                  key={idx}
                  type="button"
                  className="prompt-chip glass-panel"
                  onClick={() => onSendMessage(prompt)}
                  disabled={loading}
                >
                  <BookOpen size={14} />
                  <span>{prompt}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="chat-thread">
            {messages.map((msg) => (
              <div key={msg.id} className={`chat-row ${msg.role} fade-in`}>
                {msg.role === "system" ? (
                  <div className={`system-pill ${msg.isError ? "error" : ""}`}>{msg.text}</div>
                ) : msg.role === "user" ? (
                  <div className="user-bubble">
                    <div className="user-bubble-text">{msg.text}</div>
                    {msg.scopeLabel && <div className="bubble-scope">{msg.scopeLabel}</div>}
                  </div>
                ) : (
                  <div className={`ai-response-card glass-panel ${msg.isError ? "error" : ""}`}>
                    <div className="ai-card-head">
                      <span className="ai-badge">
                        <Sparkles size={13} />
                        <span>Libra AI</span>
                      </span>
                      {msg.bookTitle ? (
                        <span className="ai-scope-tag">Scoped: {msg.bookTitle}</span>
                      ) : msg.usedRetrieval ? (
                        <span className="ai-scope-tag">Library RAG</span>
                      ) : null}
                    </div>

                    <div className="markdown-body">
                      {msg.typing ? (
                        <div className="typing-plain">
                          {msg.text}
                          <span className="typing-cursor" />
                        </div>
                      ) : (
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.text}</ReactMarkdown>
                      )}
                    </div>

                    {msg.isError && msg.retryQuestion && (
                      <div className="error-actions">
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={() => onRetryMessage(msg.retryQuestion, msg.retryBookId)}
                        >
                          <RefreshCw size={14} />
                          <span>Retry</span>
                        </button>
                      </div>
                    )}

                    {!msg.typing && msg.citations && msg.citations.length > 0 && (
                      <div className="citations-section">
                        <div className="citations-label">Verified Sources</div>
                        <div className="citations-grid">
                          {msg.citations.map((cite, idx) => (
                            <button
                              key={`${cite.book_id || cite.book_title}-${cite.page}-${idx}`}
                              type="button"
                              className="citation-card"
                              onClick={() => onInspectCitation(cite)}
                            >
                              <div className="citation-card-top">
                                <span className="citation-index">[{idx + 1}]</span>
                                <span className="citation-book" title={cite.book_title}>
                                  {cite.book_title}
                                </span>
                                <span className="citation-page">
                                  <FileText size={11} />
                                  p. {cite.page ?? "?"}
                                </span>
                              </div>
                              {cite.snippet && (
                                <p className="citation-snippet">{cite.snippet}</p>
                              )}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {!msg.typing &&
                      (!msg.citations || msg.citations.length === 0) &&
                      msg.sources &&
                      msg.sources.length > 0 && (
                        <div className="citations-section">
                          <div className="citations-label">Sources</div>
                          <div className="citation-pills">
                            {msg.sources.map((src, idx) => (
                              <span key={idx} className="citation-pill">
                                [{idx + 1}] {src}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                  </div>
                )}
              </div>
            ))}

            {loading && (
              <div className="chat-row assistant fade-in">
                <div className="ai-thinking glass-panel">
                  <div className="thinking-dots">
                    <span />
                    <span />
                    <span />
                  </div>
                  <span>
                    {selectedBook
                      ? `Searching "${selectedBook.title}" & synthesizing with Gemini...`
                      : "Analyzing query, searching ChromaDB & generating answer..."}
                  </span>
                </div>
              </div>
            )}
            <div ref={chatEndRef} />
          </div>
        )}
      </div>

      <form className="assistant-input-bar glass-panel" onSubmit={handleSubmit}>
        <button
          type="button"
          className="icon-btn upload-trigger"
          onClick={onOpenUpload}
          title="Upload PDF"
          aria-label="Upload PDF"
        >
          <Plus size={18} />
        </button>

        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            selectedBook
              ? `Ask a question about "${selectedBook.title}"...`
              : "Ask anything across your academic library..."
          }
          rows={1}
        />

        <button
          type="submit"
          className="btn-primary send-cta"
          disabled={loading || !input.trim()}
        >
          <Send size={16} />
          <span>Send</span>
        </button>
      </form>
    </div>
  );
}
