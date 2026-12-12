import { useState, useRef, useEffect } from "react";
import "./App.css";

const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
let idCounter = 0;
const nextId = () => ++idCounter;

function App() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [books, setBooks] = useState([]);
  const fileInputRef = useRef(null);
  const chatEndRef = useRef(null);
  const typingIntervalRef = useRef(null);

  const loadBooksList = async () => {
    const res = await fetch(`${API_URL}/books`);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const data = await res.json();
    return Array.isArray(data.books) ? data.books : [];
  };

  const fetchBooks = async () => {
    try {
      const list = await loadBooksList();
      setBooks(list);
    } catch (err) {
      console.error("Failed to fetch books", err);
    }
  };

  useEffect(() => {
    let active = true;
    loadBooksList()
      .then((list) => {
        if (active) setBooks(list);
      })
      .catch((err) => console.error("Failed to fetch books", err));

    return () => {
      active = false;
      if (typingIntervalRef.current) {
        clearInterval(typingIntervalRef.current);
      }
    };
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const typeOutMessage = (id, fullText, sources) => {
    if (typingIntervalRef.current) {
      clearInterval(typingIntervalRef.current);
    }

    const safeText = typeof fullText === "string" ? fullText : "";
    let i = 0;

    typingIntervalRef.current = setInterval(() => {
      i += 3;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === id
            ? { ...m, text: safeText.slice(0, i), typing: i < safeText.length }
            : m
        )
      );

      if (i >= safeText.length) {
        clearInterval(typingIntervalRef.current);
        typingIntervalRef.current = null;
        setMessages((prev) =>
          prev.map((m) =>
            m.id === id ? { ...m, text: safeText, sources: sources || [], typing: false } : m
          )
        );
      }
    }, 15);
  };

  const sendMessage = async () => {
    if (!input.trim() || loading) return;

    const userMsg = { id: nextId(), role: "user", text: input.trim() };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: userMsg.text }),
      });

      const data = await res.json().catch(() => ({}));
      setLoading(false);

      if (!res.ok) {
        const errorText = data.detail || data.error || `Server error (${res.status}).`;
        setMessages((prev) => [
          ...prev,
          { id: nextId(), role: "assistant", text: `Error: ${errorText}`, sources: [] },
        ]);
        return;
      }

      const answerText =
        typeof data.answer === "string" && data.answer.length > 0
          ? data.answer
          : "No response returned from the server.";

      const assistantId = nextId();
      setMessages((prev) => [
        ...prev,
        { id: assistantId, role: "assistant", text: "", sources: [], typing: true },
      ]);
      typeOutMessage(assistantId, answerText, data.sources);
    } catch {
      setLoading(false);
      setMessages((prev) => [
        ...prev,
        { id: nextId(), role: "assistant", text: "Error: couldn't reach the server.", sources: [] },
      ]);
    }
  };

  const handleUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await fetch(`${API_URL}/upload`, { method: "POST", body: formData });
      const data = await res.json().catch(() => ({}));

      setMessages((prev) => [
        ...prev,
        {
          id: nextId(),
          role: "system",
          isError: !res.ok,
          text: res.ok
            ? `Uploaded "${data.book_title}" — ${data.chunks_created} chunks indexed.`
            : `Upload failed: ${data.detail || data.error || `HTTP ${res.status}`}`,
        },
      ]);
      if (res.ok) {
        await fetchBooks();
      }
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: nextId(),
          role: "system",
          isError: true,
          text: "Upload failed: couldn't reach the server.",
        },
      ]);
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="sidebar-header">Library</div>
        <div className="book-list">
          {books.length === 0 && <div className="book-empty">No books indexed yet</div>}
          {books.map((book, i) => (
            <div key={`${book.title}-${i}`} className="book-card">
              <div className="book-title">{book.title}</div>
              <div className="book-stats">
                {book.page_count} pages · {book.chunk_count} chunks
              </div>
            </div>
          ))}
        </div>
        <button
          className="sidebar-upload-btn"
          onClick={() => fileInputRef.current?.click()}
          disabled={uploading}
        >
          {uploading ? "Indexing..." : "+ Add Book"}
        </button>
        <input
          type="file"
          accept="application/pdf"
          ref={fileInputRef}
          onChange={handleUpload}
          style={{ display: "none" }}
        />
      </aside>

      <main className="main">
        <header className="header">
          <h1>Libra AI</h1>
          <p>Agentic RAG academic library over your textbooks, with page-level citations.</p>
        </header>

        <div className="chat-window">
          {messages.length === 0 && (
            <div className="empty-state">Upload a book or ask a question to begin.</div>
          )}

          {messages.map((msg) => (
            <div key={msg.id} className={`message ${msg.role} fade-in`}>
              {msg.role === "system" ? (
                <div className={`system-msg ${msg.isError ? "error" : ""}`}>{msg.text}</div>
              ) : (
                <>
                  <div className="bubble">
                    {msg.text}
                    {msg.typing && <span className="cursor">|</span>}
                  </div>
                  {msg.sources && msg.sources.length > 0 && !msg.typing && (
                    <div className="sources fade-in">
                      <strong>Sources</strong>
                      <ul>
                        {msg.sources.map((s, idx) => (
                          <li key={idx}>{s}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </>
              )}
            </div>
          ))}

          {loading && (
            <div className="message assistant fade-in">
              <div className="bubble typing-indicator">
                <span></span><span></span><span></span>
              </div>
            </div>
          )}
          <div ref={chatEndRef} />
        </div>

        <div className="input-bar">
          <button
            className="upload-btn"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            title="Upload a PDF"
          >
            +
          </button>

          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask something about your books..."
            rows={1}
          />

          <button className="send-btn" onClick={sendMessage} disabled={loading || !input.trim()}>
            Send
          </button>
        </div>
      </main>
    </div>
  );
}

export default App;
