import { useEffect, useState } from "react";
import { AlertTriangle, FileText, Folder, Sparkles, Upload, X } from "lucide-react";

function ModalShell({ title, onClose, children }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onClick={onClose} role="dialog" aria-modal="true">
      <div className="modal-card glass-panel" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>{title}</h3>
          <button className="icon-btn" onClick={onClose} aria-label="Close modal">
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function UploadModal({ folders, uploading, onClose, onUpload }) {
  const [file, setFile] = useState(null);
  const [folderId, setFolderId] = useState("uncategorized");

  const submit = (e) => {
    e.preventDefault();
    if (!file || uploading) return;
    onUpload(file, folderId);
  };

  return (
    <ModalShell title="Upload Academic PDF" onClose={onClose}>
      <form className="modal-form" onSubmit={submit}>
        <label className="upload-dropzone">
          <Upload size={26} className="accent-cyan" />
          <span className="dropzone-title">
            {file ? file.name : "Choose a PDF textbook, notes, or syllabus"}
          </span>
          <span className="dropzone-sub">
            {file
              ? `${(file.size / (1024 * 1024)).toFixed(2)} MB · Ready to index`
              : "Validated PDFs are chunked & embedded into ChromaDB (max 50 MB)"}
          </span>
          <input
            type="file"
            accept="application/pdf"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            style={{ display: "none" }}
          />
        </label>

        <label className="field-label">
          <span>Assign to Collection</span>
          <select
            className="select-input full"
            value={folderId}
            onChange={(e) => setFolderId(e.target.value)}
            disabled={uploading}
          >
            {folders.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </label>

        <div className="modal-actions">
          <button type="button" className="btn-ghost" onClick={onClose} disabled={uploading}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={!file || uploading}>
            {uploading ? "Indexing into ChromaDB..." : "Upload & Index"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

export function DeleteBookModal({ book, busy, onClose, onConfirm }) {
  return (
    <ModalShell title="Delete Book" onClose={onClose}>
      <div className="modal-body-stack">
        <div className="danger-callout">
          <AlertTriangle size={20} />
          <div>
            Are you sure you want to permanently delete <strong>{book.title}</strong>?
          </div>
        </div>
        <p className="muted-text">
          This removes all <strong>{book.chunk_count}</strong> indexed vector chunks from ChromaDB,
          its library metadata record, and its managed PDF file if stored locally. This action cannot
          be undone.
        </p>
        <div className="modal-actions">
          <button type="button" className="btn-ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-danger"
            onClick={() => onConfirm(book)}
            disabled={busy}
          >
            {busy ? "Deleting..." : "Delete Book"}
          </button>
        </div>
      </div>
    </ModalShell>
  );
}

export function MoveBookModal({ book, folders, busy, onClose, onConfirm }) {
  const [folderId, setFolderId] = useState(book.folder_id || "uncategorized");

  return (
    <ModalShell title="Move Book to Collection" onClose={onClose}>
      <form
        className="modal-form"
        onSubmit={(e) => {
          e.preventDefault();
          onConfirm(book, folderId);
        }}
      >
        <p className="muted-text">
          Select a destination collection for <strong>{book.title}</strong>. Embeddings are
          preserved without re-indexing.
        </p>
        <label className="field-label">
          <span>Target Collection</span>
          <select
            className="select-input full"
            value={folderId}
            onChange={(e) => setFolderId(e.target.value)}
            disabled={busy}
          >
            {folders.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </label>
        <div className="modal-actions">
          <button type="button" className="btn-ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={busy}>
            {busy ? "Moving..." : "Move Book"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

export function FolderFormModal({ mode, folder, busy, onClose, onSubmit }) {
  const [name, setName] = useState(folder?.name || "");

  return (
    <ModalShell
      title={mode === "rename" ? "Rename Collection" : "Create Collection"}
      onClose={onClose}
    >
      <form
        className="modal-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (!name.trim() || busy) return;
          onSubmit(name.trim());
        }}
      >
        <label className="field-label">
          <span>Collection Name</span>
          <div className="input-with-icon">
            <Folder size={16} />
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Distributed Systems"
              maxLength={80}
              autoFocus
            />
          </div>
        </label>
        <div className="modal-actions">
          <button type="button" className="btn-ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={!name.trim() || busy}>
            {busy ? "Saving..." : mode === "rename" ? "Save Name" : "Create Collection"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

export function DeleteFolderModal({ folder, busy, onClose, onConfirm }) {
  return (
    <ModalShell title="Delete Collection" onClose={onClose}>
      <div className="modal-body-stack">
        <p className="muted-text">
          Delete collection <strong>{folder.name}</strong>? All{" "}
          <strong>{folder.book_count}</strong> book(s) inside it will be safely moved to{" "}
          <strong>Uncategorized</strong> and will not be deleted.
        </p>
        <div className="modal-actions">
          <button type="button" className="btn-ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-danger"
            onClick={() => onConfirm(folder)}
            disabled={busy}
          >
            {busy ? "Deleting..." : "Delete Collection"}
          </button>
        </div>
      </div>
    </ModalShell>
  );
}

export function CitationModal({ citation, onClose, onAskBook }) {
  return (
    <ModalShell title="Source Passage Citation" onClose={onClose}>
      <div className="modal-body-stack">
        <div className="citation-modal-meta">
          <span className="tag-pill">{citation.book_title}</span>
          <span className="citation-page">
            <FileText size={13} />
            Page {citation.page ?? "?"}
          </span>
        </div>

        <blockquote className="citation-excerpt">
          {citation.snippet || "No excerpt preview available for this chunk."}
        </blockquote>

        <div className="modal-actions">
          {citation.book_id && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                onAskBook(citation.book_id);
                onClose();
              }}
            >
              <Sparkles size={14} />
              <span>Focus Chat on This Book</span>
            </button>
          )}
          <button type="button" className="btn-primary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </ModalShell>
  );
}
