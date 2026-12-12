import logging
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from . import config

logger = logging.getLogger("libra_ai.database")

UNCATEGORIZED_FOLDER_ID = "uncategorized"
UNCATEGORIZED_FOLDER_NAME = "Uncategorized"

STARTER_FOLDERS = [
    "Computer Science",
    "Artificial Intelligence",
    "Machine Learning",
    "Mathematics",
    "Programming",
    "Projects",
    "Reference Books",
]

_db_lock = threading.RLock()


class DuplicateRecordError(ValueError):
    """Raised when creating or renaming a record with a conflicting unique value."""


class RecordNotFoundError(LookupError):
    """Raised when a referenced book or folder ID does not exist."""


class ProtectedFolderError(ValueError):
    """Raised when attempting to modify or delete a protected system folder."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_legacy_book_id(book_title: str) -> str:
    """Generate a deterministic UUID5 for legacy indexed books lacking a book_id."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"libra-ai:book:{book_title}"))


def _get_db_path(db_path: str | None = None) -> str:
    return os.path.abspath(db_path or config.DATABASE_PATH)


@contextmanager
def get_connection(db_path: str | None = None):
    path = _get_db_path(db_path)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | None = None, seed_defaults: bool = True) -> None:
    """Create SQLite tables, indexes, and default folders if they do not exist."""
    with _db_lock:
        with get_connection(db_path) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS folders (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    is_system INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS books (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    author TEXT DEFAULT '',
                    original_filename TEXT DEFAULT '',
                    stored_filename TEXT DEFAULT '',
                    file_path TEXT DEFAULT '',
                    folder_id TEXT NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    file_status TEXT NOT NULL DEFAULT 'available',
                    uploaded_at TEXT NOT NULL,
                    FOREIGN KEY (folder_id) REFERENCES folders(id) ON DELETE RESTRICT
                );

                CREATE INDEX IF NOT EXISTS idx_folders_name ON folders(name);
                CREATE INDEX IF NOT EXISTS idx_books_folder_id ON books(folder_id);
                CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
                CREATE INDEX IF NOT EXISTS idx_books_stored_filename ON books(stored_filename);
                """
            )

            now = _utc_now()
            conn.execute(
                """
                INSERT OR IGNORE INTO folders (id, name, is_system, created_at, updated_at)
                VALUES (?, ?, 1, ?, ?)
                """,
                (UNCATEGORIZED_FOLDER_ID, UNCATEGORIZED_FOLDER_NAME, now, now),
            )

            if seed_defaults:
                seeded = conn.execute(
                    "SELECT value FROM app_meta WHERE key = 'starter_folders_seeded'"
                ).fetchone()
                if not seeded:
                    for folder_name in STARTER_FOLDERS:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO folders (id, name, is_system, created_at, updated_at)
                            VALUES (?, ?, 0, ?, ?)
                            """,
                            (str(uuid.uuid4()), folder_name, now, now),
                        )
                    conn.execute(
                        "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('starter_folders_seeded', '1')"
                    )
        logger.info("SQLite library database initialized.")


def _serialize_folder(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "is_system": bool(row["is_system"]),
        "book_count": int(row["book_count"]) if "book_count" in row.keys() else 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _serialize_book(row: sqlite3.Row) -> dict:
    # Internal filesystem path (`file_path`) is intentionally omitted from API payloads.
    return {
        "id": row["id"],
        "title": row["title"],
        "author": row["author"] or "",
        "original_filename": row["original_filename"] or "",
        "stored_filename": row["stored_filename"] or "",
        "folder_id": row["folder_id"],
        "folder_name": row["folder_name"] if "folder_name" in row.keys() else UNCATEGORIZED_FOLDER_NAME,
        "page_count": int(row["page_count"]),
        "chunk_count": int(row["chunk_count"]),
        "file_status": row["file_status"] or "available",
        "uploaded_at": row["uploaded_at"],
    }


def list_folders(db_path: str | None = None) -> list[dict]:
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    f.id, f.name, f.is_system, f.created_at, f.updated_at,
                    COUNT(b.id) AS book_count
                FROM folders f
                LEFT JOIN books b ON b.folder_id = f.id
                GROUP BY f.id
                ORDER BY f.is_system ASC, f.name COLLATE NOCASE ASC
                """
            ).fetchall()
            return [_serialize_folder(r) for r in rows]


def get_folder(folder_id: str, db_path: str | None = None) -> dict | None:
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            row = conn.execute(
                """
                SELECT
                    f.id, f.name, f.is_system, f.created_at, f.updated_at,
                    COUNT(b.id) AS book_count
                FROM folders f
                LEFT JOIN books b ON b.folder_id = f.id
                WHERE f.id = ?
                GROUP BY f.id
                """,
                (folder_id,),
            ).fetchone()
            return _serialize_folder(row) if row else None


def create_folder(name: str, db_path: str | None = None) -> dict:
    clean = (name or "").strip()
    if not clean:
        raise ValueError("Folder name must not be empty.")
    if len(clean) > 80:
        raise ValueError("Folder name must be 80 characters or fewer.")

    with _db_lock:
        init_db(db_path)
        now = _utc_now()
        folder_id = str(uuid.uuid4())
        try:
            with get_connection(db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO folders (id, name, is_system, created_at, updated_at)
                    VALUES (?, ?, 0, ?, ?)
                    """,
                    (folder_id, clean, now, now),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateRecordError(f"A folder named '{clean}' already exists.") from exc
        return get_folder(folder_id, db_path)


def rename_folder(folder_id: str, new_name: str, db_path: str | None = None) -> dict:
    clean = (new_name or "").strip()
    if not clean:
        raise ValueError("Folder name must not be empty.")
    if len(clean) > 80:
        raise ValueError("Folder name must be 80 characters or fewer.")

    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            existing = conn.execute(
                "SELECT id, is_system FROM folders WHERE id = ?", (folder_id,)
            ).fetchone()
            if not existing:
                raise RecordNotFoundError("Folder not found.")
            if existing["is_system"]:
                raise ProtectedFolderError("The Uncategorized folder cannot be renamed.")
            try:
                conn.execute(
                    "UPDATE folders SET name = ?, updated_at = ? WHERE id = ?",
                    (clean, _utc_now(), folder_id),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(f"A folder named '{clean}' already exists.") from exc
        return get_folder(folder_id, db_path)


def delete_folder(folder_id: str, db_path: str | None = None) -> dict:
    """Delete a non-system folder and reassign its books to Uncategorized."""
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            existing = conn.execute(
                "SELECT id, name, is_system FROM folders WHERE id = ?", (folder_id,)
            ).fetchone()
            if not existing:
                raise RecordNotFoundError("Folder not found.")
            if existing["is_system"] or folder_id == UNCATEGORIZED_FOLDER_ID:
                raise ProtectedFolderError("The Uncategorized folder cannot be deleted.")

            moved_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM books WHERE folder_id = ?", (folder_id,)
            ).fetchone()["cnt"]
            conn.execute(
                "UPDATE books SET folder_id = ? WHERE folder_id = ?",
                (UNCATEGORIZED_FOLDER_ID, folder_id),
            )
            conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))

        return {
            "deleted_folder_id": folder_id,
            "deleted_folder_name": existing["name"],
            "reassigned_books": int(moved_count),
            "fallback_folder_id": UNCATEGORIZED_FOLDER_ID,
        }


def list_books(
    folder_id: str | None = None,
    query: str | None = None,
    db_path: str | None = None,
) -> list[dict]:
    with _db_lock:
        init_db(db_path)
        sql = """
            SELECT
                b.*,
                f.name AS folder_name
            FROM books b
            JOIN folders f ON f.id = b.folder_id
            WHERE 1 = 1
        """
        params: list = []
        if folder_id and folder_id != "all":
            sql += " AND b.folder_id = ?"
            params.append(folder_id)
        if query and query.strip():
            like = f"%{query.strip()}%"
            sql += " AND (b.title LIKE ? OR b.author LIKE ? OR f.name LIKE ?)"
            params.extend([like, like, like])
        sql += " ORDER BY b.uploaded_at DESC, b.title COLLATE NOCASE ASC"

        with get_connection(db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
            return [_serialize_book(r) for r in rows]


def get_book(book_id: str, db_path: str | None = None) -> dict | None:
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            row = conn.execute(
                """
                SELECT b.*, f.name AS folder_name
                FROM books b
                JOIN folders f ON f.id = b.folder_id
                WHERE b.id = ?
                """,
                (book_id,),
            ).fetchone()
            return _serialize_book(row) if row else None


def get_book_internal(book_id: str, db_path: str | None = None) -> dict | None:
    """Return full internal book record (including file_path) for backend deletion only."""
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            row = conn.execute(
                """
                SELECT b.*, f.name AS folder_name
                FROM books b
                JOIN folders f ON f.id = b.folder_id
                WHERE b.id = ?
                """,
                (book_id,),
            ).fetchone()
            return dict(row) if row else None


def find_book_by_title(title: str, db_path: str | None = None) -> dict | None:
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            row = conn.execute(
                """
                SELECT b.*, f.name AS folder_name
                FROM books b
                JOIN folders f ON f.id = b.folder_id
                WHERE b.title = ?
                LIMIT 1
                """,
                (title,),
            ).fetchone()
            return _serialize_book(row) if row else None


def upsert_book(
    *,
    book_id: str,
    title: str,
    author: str = "",
    original_filename: str = "",
    stored_filename: str = "",
    file_path: str = "",
    folder_id: str = UNCATEGORIZED_FOLDER_ID,
    page_count: int = 0,
    chunk_count: int = 0,
    file_status: str = "available",
    uploaded_at: str | None = None,
    db_path: str | None = None,
) -> dict:
    with _db_lock:
        init_db(db_path)
        target_folder = folder_id or UNCATEGORIZED_FOLDER_ID
        with get_connection(db_path) as conn:
            folder_row = conn.execute(
                "SELECT id FROM folders WHERE id = ?", (target_folder,)
            ).fetchone()
            if not folder_row:
                raise RecordNotFoundError(f"Folder '{target_folder}' not found.")

            ts = uploaded_at or _utc_now()
            conn.execute(
                """
                INSERT INTO books (
                    id, title, author, original_filename, stored_filename,
                    file_path, folder_id, page_count, chunk_count, file_status, uploaded_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    author = CASE WHEN excluded.author != '' THEN excluded.author ELSE books.author END,
                    original_filename = CASE WHEN excluded.original_filename != '' THEN excluded.original_filename ELSE books.original_filename END,
                    stored_filename = CASE WHEN excluded.stored_filename != '' THEN excluded.stored_filename ELSE books.stored_filename END,
                    file_path = CASE WHEN excluded.file_path != '' THEN excluded.file_path ELSE books.file_path END,
                    page_count = excluded.page_count,
                    chunk_count = excluded.chunk_count,
                    file_status = excluded.file_status
                """,
                (
                    book_id,
                    title,
                    author,
                    original_filename,
                    stored_filename,
                    file_path,
                    target_folder,
                    int(page_count),
                    int(chunk_count),
                    file_status,
                    ts,
                ),
            )
        return get_book(book_id, db_path)


def move_book_to_folder(book_id: str, folder_id: str, db_path: str | None = None) -> dict:
    target_folder = (folder_id or "").strip() or UNCATEGORIZED_FOLDER_ID
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            book_row = conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone()
            if not book_row:
                raise RecordNotFoundError("Book not found.")
            folder_row = conn.execute(
                "SELECT id FROM folders WHERE id = ?", (target_folder,)
            ).fetchone()
            if not folder_row:
                raise RecordNotFoundError("Target folder not found.")
            conn.execute(
                "UPDATE books SET folder_id = ? WHERE id = ?", (target_folder, book_id)
            )
        return get_book(book_id, db_path)


def delete_book_record(book_id: str, db_path: str | None = None) -> dict:
    with _db_lock:
        init_db(db_path)
        with get_connection(db_path) as conn:
            existing = conn.execute(
                "SELECT id, title FROM books WHERE id = ?", (book_id,)
            ).fetchone()
            if not existing:
                raise RecordNotFoundError("Book not found.")
            conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
        return {"id": existing["id"], "title": existing["title"]}
