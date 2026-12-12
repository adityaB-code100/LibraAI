import {
  BookOpen,
  Clock,
  FolderKanban,
  Home,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Settings,
  Sparkles,
  X,
} from "lucide-react";

const NAV_ITEMS = [
  { id: "home", label: "Home", icon: Home },
  { id: "library", label: "My Library", icon: BookOpen },
  { id: "assistant", label: "AI Assistant", icon: Sparkles },
  { id: "collections", label: "Collections", icon: FolderKanban },
  { id: "recent", label: "Recently Added", icon: Clock },
  { id: "settings", label: "Settings", icon: Settings },
];

export default function Sidebar({
  activeTab,
  onSelectTab,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
  onOpenMobile,
  onOpenUpload,
  bookCount,
}) {
  return (
    <>
      <header className="mobile-topbar">
        <button
          className="icon-btn"
          onClick={onOpenMobile}
          aria-label="Open navigation menu"
        >
          <Menu size={20} />
        </button>
        <div className="mobile-brand">
          <span className="brand-orb" />
          <span>Libra AI</span>
        </div>
        <button className="btn-primary btn-sm" onClick={onOpenUpload}>
          <Plus size={16} />
          <span>Upload</span>
        </button>
      </header>

      {mobileOpen && <div className="sidebar-backdrop" onClick={onCloseMobile} />}

      <aside className={`sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}>
        <div className="sidebar-top">
          <div className="brand-block">
            <div className="brand-logo" aria-hidden="true">
              <Sparkles size={18} />
            </div>
            {!collapsed && (
              <div className="brand-text">
                <span className="brand-name">Libra AI</span>
                <span className="brand-tag">Research RAG</span>
              </div>
            )}
          </div>

          <button
            className="icon-btn desktop-only"
            onClick={onToggleCollapse}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>

          <button
            className="icon-btn mobile-only"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
          >
            <X size={18} />
          </button>
        </div>

        <button
          className="sidebar-upload-cta"
          onClick={() => {
            onOpenUpload();
            onCloseMobile();
          }}
          title="Upload PDF"
        >
          <Plus size={18} />
          {!collapsed && <span>Add Academic PDF</span>}
        </button>

        <nav className="sidebar-nav" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                className={`nav-item ${isActive ? "active" : ""}`}
                onClick={() => {
                  onSelectTab(item.id);
                  onCloseMobile();
                }}
                title={collapsed ? item.label : undefined}
              >
                <Icon size={18} className="nav-icon" />
                {!collapsed && <span className="nav-label">{item.label}</span>}
                {!collapsed && item.id === "library" && (
                  <span className="nav-badge">{bookCount}</span>
                )}
              </button>
            );
          })}
        </nav>

        {!collapsed && (
          <div className="sidebar-footer">
            <div className="status-pill">
              <span className="status-dot" />
              <span>Gemini + ChromaDB Active</span>
            </div>
          </div>
        )}
      </aside>
    </>
  );
}
