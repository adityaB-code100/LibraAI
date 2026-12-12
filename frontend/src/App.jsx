import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, X, XCircle } from "lucide-react";
import "./App.css";
import { api } from "./api";
import Sidebar from "./components/Sidebar";
import DashboardView from "./components/DashboardView";
import LibraryView from "./components/LibraryView";
import AssistantView from "./components/AssistantView";
import CollectionsView from "./components/CollectionsView";
import SettingsView from "./components/SettingsView";
import {
  CitationModal,
  DeleteBookModal,
  DeleteFolderModal,
  FolderFormModal,
  MoveBookModal,
  UploadModal,
} from "./components/Modals";

let idCounter = 0;
const nextId = () => ++idCounter;

function App() {
  const [activeTab, setActiveTab] = useState("home");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [books, setBooks] = useState([]);
  const [folders, setFolders] = useState([]);
  const [migrationReport, setMigrationReport] = useState(null);
  const [libraryLoading, setLibraryLoading] = useState(true);

  // Library filters
  const [folderFilter, setFolderFilter] = useState("all");
  const [librarySearch, setLibrarySearch] = useState("");

  // AI Assistant state
  const [selectedBookId, setSelectedBookId] = useState("all");
  const [messages, setMessages] = useState([]);
  const [chatLoading, setChatLoading] = useState(false);

  // Modals & operations
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [deleteBookTarget, setDeleteBookTarget] = useState(null);
  const [moveBookTarget, setMoveBookTarget] = useState(null);
  const [folderModal, setFolderModal] = useState(null); // { mode: 'create'|'rename', folder? }
  const [deleteFolderTarget, setDeleteFolderTarget] = useState(null);
  const [citationTarget, setCitationTarget] = useState(null);
  const [modalBusy, setModalBusy] = useState(false);
  const [syncing, setSyncing] = useState(false);

  // Toast notifications
  const [toast, setToast] = useState(null);
  const typingIntervalRef = useRef(null);
  const toastTimerRef = useRef(null);

  const showToast = useCallback((message, type = "success") => {
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    setToast({ message, type });
    toastTimerRef.current = setTimeout(() => setToast(null), 4200);
  }, []);

  const refreshLibraryData = useCallback(async () => {
    const [booksData, foldersData] = await Promise.all([api.getBooks(), api.getFolders()]);
    setBooks(Array.isArray(booksData.books) ? booksData.books : []);
    setFolders(Array.isArray(foldersData.folders) ? foldersData.folders : []);
  }, []);

  const refreshReport = useCallback(async () => {
    try {
      const rep = await api.getMigrationReport();
      setMigrationReport(rep);
    } catch (err) {
      console.error("Failed to fetch migration report", err);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([api.getBooks(), api.getFolders(), api.getMigrationReport()])
      .then(([booksData, foldersData, rep]) => {
        if (!active) return;
        setBooks(Array.isArray(booksData.books) ? booksData.books : []);
        setFolders(Array.isArray(foldersData.folders) ? foldersData.folders : []);
        setMigrationReport(rep);
      })
      .catch((err) => {
        if (active) showToast(`Could not load library: ${err.message}`, "error");
      })
      .finally(() => {
        if (active) setLibraryLoading(false);
      });

    return () => {
      active = false;
      if (typingIntervalRef.current) clearInterval(typingIntervalRef.current);
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    };
  }, [showToast]);

  const typeOutAssistantMessage = (msgId, fullText, meta) => {
    if (typingIntervalRef.current) clearInterval(typingIntervalRef.current);
    const safeText = typeof fullText === "string" ? fullText : "";
    const step = Math.max(4, Math.ceil(safeText.length / 45));
    let i = 0;

    typingIntervalRef.current = setInterval(() => {
      i += step;
      const done = i >= safeText.length;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId
            ? {
                ...m,
                text: done ? safeText : safeText.slice(0, i),
                typing: !done,
                ...(done ? meta : {}),
              }
            : m
        )
      );

      if (done) {
        clearInterval(typingIntervalRef.current);
        typingIntervalRef.current = null;
      }
    }, 18);
  };

  const handleSendMessage = async (questionText, explicitBookId = null) => {
    const cleanQuestion = (questionText || "").trim();
    if (!cleanQuestion || chatLoading) return;

    const targetBookId = explicitBookId ?? selectedBookId;
    const targetBook = books.find((b) => b.id === targetBookId);
    const scopeLabel = targetBook ? targetBook.title : "All Books";

    const historyPayload = messages
      .filter((m) => (m.role === "user" || m.role === "assistant") && !m.isError && m.text)
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.text }));

    setMessages((prev) => [
      ...prev,
      { id: nextId(), role: "user", text: cleanQuestion, scopeLabel },
    ]);
    setChatLoading(true);

    try {
      const data = await api.chat({
        question: cleanQuestion,
        bookId: targetBookId,
        history: historyPayload,
      });
      setChatLoading(false);

      const answerText =
        typeof data.answer === "string" && data.answer.length > 0
          ? data.answer
          : "No response returned from the server.";

      const assistantId = nextId();
      setMessages((prev) => [
        ...prev,
        {
          id: assistantId,
          role: "assistant",
          text: "",
          sources: [],
          citations: [],
          typing: true,
        },
      ]);

      typeOutAssistantMessage(assistantId, answerText, {
        sources: Array.isArray(data.sources) ? data.sources : [],
        citations: Array.isArray(data.citations) ? data.citations : [],
        usedRetrieval: Boolean(data.used_retrieval),
        bookTitle: data.book_title || null,
      });
    } catch (err) {
      setChatLoading(false);
      setMessages((prev) => [
        ...prev,
        {
          id: nextId(),
          role: "assistant",
          isError: true,
          text: `**Request Error:** ${err.message || "Could not reach the Libra AI backend."}`,
          retryQuestion: cleanQuestion,
          retryBookId: targetBookId,
          sources: [],
          citations: [],
        },
      ]);
    }
  };

  const handleUpload = async (file, folderId) => {
    setUploading(true);
    try {
      const data = await api.uploadPdf(file, folderId);
      await refreshLibraryData();
      await refreshReport();
      setUploadOpen(false);
      showToast(
        `Indexed "${data.book_title}" (${data.pages_processed} pages, ${data.chunks_created} chunks).`
      );
    } catch (err) {
      showToast(`Upload failed: ${err.message}`, "error");
    } finally {
      setUploading(false);
    }
  };

  const handleConfirmDeleteBook = async (book) => {
    setModalBusy(true);
    try {
      await api.deleteBook(book.id);
      if (selectedBookId === book.id) {
        setSelectedBookId("all");
      }
      await refreshLibraryData();
      await refreshReport();
      setDeleteBookTarget(null);
      showToast(`Deleted "${book.title}" from the library.`);
    } catch (err) {
      showToast(`Delete failed: ${err.message}`, "error");
    } finally {
      setModalBusy(false);
    }
  };

  const handleConfirmMoveBook = async (book, targetFolderId) => {
    setModalBusy(true);
    try {
      const res = await api.moveBookFolder(book.id, targetFolderId);
      await refreshLibraryData();
      setMoveBookTarget(null);
      showToast(`Moved "${book.title}" to "${res.book.folder_name}".`);
    } catch (err) {
      showToast(`Move failed: ${err.message}`, "error");
    } finally {
      setModalBusy(false);
    }
  };

  const handleSubmitFolderForm = async (name) => {
    setModalBusy(true);
    try {
      if (folderModal.mode === "rename" && folderModal.folder) {
        await api.renameFolder(folderModal.folder.id, name);
        showToast(`Renamed collection to "${name}".`);
      } else {
        await api.createFolder(name);
        showToast(`Created collection "${name}".`);
      }
      await refreshLibraryData();
      setFolderModal(null);
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setModalBusy(false);
    }
  };

  const handleConfirmDeleteFolder = async (folder) => {
    setModalBusy(true);
    try {
      const res = await api.deleteFolder(folder.id);
      if (folderFilter === folder.id) {
        setFolderFilter("all");
      }
      await refreshLibraryData();
      setDeleteFolderTarget(null);
      showToast(
        `Deleted "${folder.name}". ${res.reassigned_books || 0} book(s) moved to Uncategorized.`
      );
    } catch (err) {
      showToast(`Could not delete folder: ${err.message}`, "error");
    } finally {
      setModalBusy(false);
    }
  };

  const handleIndexUnindexed = async () => {
    setSyncing(true);
    try {
      const res = await api.indexUnindexedPdfs();
      setMigrationReport(res.report);
      await refreshLibraryData();
      const count = res.indexed?.length || 0;
      showToast(
        count > 0
          ? `Successfully indexed ${count} unindexed PDF(s).`
          : "All PDFs in data folder are already indexed."
      );
    } catch (err) {
      showToast(`Indexing failed: ${err.message}`, "error");
    } finally {
      setSyncing(false);
    }
  };

  const openBookInAssistant = (bookId) => {
    setSelectedBookId(bookId);
    setActiveTab("assistant");
  };

  const openFolderInLibrary = (folderId) => {
    setFolderFilter(folderId);
    setActiveTab("library");
  };

  const handleDashboardSearch = (q) => {
    setLibrarySearch(q);
    setFolderFilter("all");
    setActiveTab("library");
  };

  return (
    <div className="app-shell">
      <div className="ambient-bg" aria-hidden="true" />

      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
        mobileOpen={mobileMenuOpen}
        onOpenMobile={() => setMobileMenuOpen(true)}
        onCloseMobile={() => setMobileMenuOpen(false)}
        onOpenUpload={() => setUploadOpen(true)}
        bookCount={books.length}
      />

      <main className="main-workspace">
        {activeTab === "home" && (
          <DashboardView
            books={books}
            folders={folders}
            loading={libraryLoading}
            migrationReport={migrationReport}
            onNavigate={setActiveTab}
            onOpenBookInAssistant={openBookInAssistant}
            onOpenFolderInLibrary={openFolderInLibrary}
            onOpenUpload={() => setUploadOpen(true)}
            onSearchLibrary={handleDashboardSearch}
          />
        )}

        {(activeTab === "library" || activeTab === "recent") && (
          <LibraryView
            books={books}
            folders={folders}
            loading={libraryLoading}
            selectedFolderFilter={folderFilter}
            onChangeFolderFilter={setFolderFilter}
            searchQuery={librarySearch}
            onChangeSearchQuery={setLibrarySearch}
            recentOnly={activeTab === "recent"}
            onOpenBookInAssistant={openBookInAssistant}
            onRequestMoveBook={(book) => setMoveBookTarget(book)}
            onRequestDeleteBook={(book) => setDeleteBookTarget(book)}
            onOpenUpload={() => setUploadOpen(true)}
          />
        )}

        {activeTab === "assistant" && (
          <AssistantView
            books={books}
            selectedBookId={selectedBookId}
            onSelectBookId={setSelectedBookId}
            messages={messages}
            loading={chatLoading}
            onSendMessage={(q) => handleSendMessage(q)}
            onRetryMessage={(q, bid) => handleSendMessage(q, bid)}
            onClearChat={() => setMessages([])}
            onOpenUpload={() => setUploadOpen(true)}
            onInspectCitation={(cite) => setCitationTarget(cite)}
          />
        )}

        {activeTab === "collections" && (
          <CollectionsView
            folders={folders}
            onOpenFolder={openFolderInLibrary}
            onRequestCreateFolder={() => setFolderModal({ mode: "create" })}
            onRequestRenameFolder={(folder) => setFolderModal({ mode: "rename", folder })}
            onRequestDeleteFolder={(folder) => setDeleteFolderTarget(folder)}
          />
        )}

        {activeTab === "settings" && (
          <SettingsView
            migrationReport={migrationReport}
            syncing={syncing}
            onRefreshReport={async () => {
              setSyncing(true);
              await refreshReport();
              setSyncing(false);
              showToast("Library diagnostics refreshed.");
            }}
            onIndexUnindexed={handleIndexUnindexed}
          />
        )}
      </main>

      {uploadOpen && (
        <UploadModal
          folders={folders}
          uploading={uploading}
          onClose={() => !uploading && setUploadOpen(false)}
          onUpload={handleUpload}
        />
      )}

      {deleteBookTarget && (
        <DeleteBookModal
          book={deleteBookTarget}
          busy={modalBusy}
          onClose={() => !modalBusy && setDeleteBookTarget(null)}
          onConfirm={handleConfirmDeleteBook}
        />
      )}

      {moveBookTarget && (
        <MoveBookModal
          book={moveBookTarget}
          folders={folders}
          busy={modalBusy}
          onClose={() => !modalBusy && setMoveBookTarget(null)}
          onConfirm={handleConfirmMoveBook}
        />
      )}

      {folderModal && (
        <FolderFormModal
          mode={folderModal.mode}
          folder={folderModal.folder}
          busy={modalBusy}
          onClose={() => !modalBusy && setFolderModal(null)}
          onSubmit={handleSubmitFolderForm}
        />
      )}

      {deleteFolderTarget && (
        <DeleteFolderModal
          folder={deleteFolderTarget}
          busy={modalBusy}
          onClose={() => !modalBusy && setDeleteFolderTarget(null)}
          onConfirm={handleConfirmDeleteFolder}
        />
      )}

      {citationTarget && (
        <CitationModal
          citation={citationTarget}
          onClose={() => setCitationTarget(null)}
          onAskBook={openBookInAssistant}
        />
      )}

      {toast && (
        <div className={`toast-banner glass-panel ${toast.type}`} role="status">
          {toast.type === "error" ? (
            <XCircle size={18} className="accent-red" />
          ) : (
            <CheckCircle2 size={18} className="accent-green" />
          )}
          <span>{toast.message}</span>
          <button className="icon-btn" onClick={() => setToast(null)} aria-label="Dismiss">
            <X size={14} />
          </button>
        </div>
      )}
    </div>
  );
}

export default App;
