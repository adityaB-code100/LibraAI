export const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function requestJson(path, options = {}) {
  const res = await fetch(`${API_URL}${path}`, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const message = data.detail || data.error || `Request failed (HTTP ${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  getHealth: () => requestJson("/"),
  getBooks: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.folder_id && params.folder_id !== "all") qs.set("folder_id", params.folder_id);
    if (params.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson(`/books${suffix}`);
  },
  getBook: (bookId) => requestJson(`/books/${encodeURIComponent(bookId)}`),
  deleteBook: (bookId) =>
    requestJson(`/books/${encodeURIComponent(bookId)}`, { method: "DELETE" }),
  moveBookFolder: (bookId, folderId) =>
    requestJson(`/books/${encodeURIComponent(bookId)}/folder`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder_id: folderId }),
    }),

  getFolders: () => requestJson("/folders"),
  createFolder: (name) =>
    requestJson("/folders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  renameFolder: (folderId, name) =>
    requestJson(`/folders/${encodeURIComponent(folderId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  deleteFolder: (folderId) =>
    requestJson(`/folders/${encodeURIComponent(folderId)}`, { method: "DELETE" }),

  uploadPdf: (file, folderId) => {
    const formData = new FormData();
    formData.append("file", file);
    if (folderId) {
      formData.append("folder_id", folderId);
    }
    return requestJson("/upload", { method: "POST", body: formData });
  },

  chat: ({ question, bookId, history }) =>
    requestJson("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        book_id: bookId && bookId !== "all" ? bookId : null,
        history: Array.isArray(history) ? history : [],
      }),
    }),

  getMigrationReport: () => requestJson("/library/migration-report"),
  indexUnindexedPdfs: () =>
    requestJson("/library/index-unindexed", { method: "POST" }),
};
