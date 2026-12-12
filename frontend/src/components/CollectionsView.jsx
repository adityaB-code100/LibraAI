import { Folder, FolderPlus, Lock, Pencil, Trash2 } from "lucide-react";

export default function CollectionsView({
  folders,
  onOpenFolder,
  onRequestCreateFolder,
  onRequestRenameFolder,
  onRequestDeleteFolder,
}) {
  return (
    <div className="view-container fade-in">
      <div className="page-header">
        <div>
          <h1>Collections</h1>
          <p>Organize your academic books into subject folders without re-indexing embeddings.</p>
        </div>
        <button className="btn-primary" onClick={onRequestCreateFolder}>
          <FolderPlus size={16} />
          <span>New Collection</span>
        </button>
      </div>

      <div className="collections-grid">
        {folders.map((folder) => (
          <div
            key={folder.id}
            className="collection-card glass-panel"
            onClick={() => onOpenFolder(folder.id)}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onOpenFolder(folder.id);
              }
            }}
          >
            <div className="collection-top">
              <div className="collection-icon">
                <Folder size={22} />
              </div>

              <div className="collection-actions" onClick={(e) => e.stopPropagation()}>
                {folder.is_system ? (
                  <span className="system-badge" title="Default fallback collection">
                    <Lock size={12} />
                    <span>Default</span>
                  </span>
                ) : (
                  <>
                    <button
                      className="icon-btn"
                      title="Rename folder"
                      aria-label={`Rename ${folder.name}`}
                      onClick={() => onRequestRenameFolder(folder)}
                    >
                      <Pencil size={15} />
                    </button>
                    <button
                      className="icon-btn danger"
                      title="Delete folder"
                      aria-label={`Delete ${folder.name}`}
                      onClick={() => onRequestDeleteFolder(folder)}
                    >
                      <Trash2 size={15} />
                    </button>
                  </>
                )}
              </div>
            </div>

            <h3 className="collection-name">{folder.name}</h3>
            <p className="collection-count">
              {folder.book_count} {folder.book_count === 1 ? "book" : "books"}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
