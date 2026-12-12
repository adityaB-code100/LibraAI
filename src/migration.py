import logging
import os
from . import config
from .database import (
    UNCATEGORIZED_FOLDER_ID,
    find_book_by_title,
    get_book,
    init_db,
    list_books,
    stable_legacy_book_id,
    upsert_book,
)
from .ingest import extract_pdf_author, ingest_and_register_pdf
from .vectorstore import get_all_chunk_metadatas, update_chunk_metadatas

logger = logging.getLogger("libra_ai.migration")

_latest_migration_report: dict | None = None
_reconciled_targets: set[tuple[str, str, str]] = set()


def ensure_reconciled(
    persist_directory: str | None = None,
    db_path: str | None = None,
    data_dir: str | None = None,
) -> dict:
    """Run library reconciliation once per (CHROMA_DIR, DATABASE_PATH, DATA_DIR) combination."""
    key = (
        os.path.abspath(persist_directory or config.CHROMA_DIR),
        os.path.abspath(db_path or config.DATABASE_PATH),
        os.path.abspath(data_dir or config.DATA_DIR),
    )
    if key not in _reconciled_targets or _latest_migration_report is None:
        report = reconcile_library(
            persist_directory=persist_directory,
            db_path=db_path,
            data_dir=data_dir,
        )
        _reconciled_targets.add(key)
        return report
    return _latest_migration_report


def _match_pdf_in_data_dir(
    book_title: str,
    sample_sources: set[str],
    pdf_files_by_lower: dict[str, str],
    existing_sql_book: dict | None,
) -> str | None:
    """Match an indexed book to an actual PDF filename in DATA_DIR without guessing deletions."""
    if existing_sql_book and existing_sql_book.get("stored_filename"):
        stored = existing_sql_book["stored_filename"]
        if stored.lower() in pdf_files_by_lower:
            return pdf_files_by_lower[stored.lower()]

    candidate_title_pdf = f"{book_title}.pdf".lower()
    if candidate_title_pdf in pdf_files_by_lower:
        return pdf_files_by_lower[candidate_title_pdf]

    for src in sample_sources:
        base = os.path.basename(src).lower()
        if base in pdf_files_by_lower:
            return pdf_files_by_lower[base]

    return None


def reconcile_library(
    persist_directory: str | None = None,
    db_path: str | None = None,
    data_dir: str | None = None,
) -> dict:
    """
    Safely reconcile ChromaDB chunks, PDF files in DATA_DIR, and SQLite metadata.

    - Preserves all existing ChromaDB embeddings and document text.
    - Backfills stable `book_id` onto legacy ChromaDB chunks without re-embedding.
    - Registers unregistered ChromaDB books into SQLite.
    - Detects missing PDFs, unindexed PDFs, and duplicate titles for review.
    """
    global _latest_migration_report

    init_db(db_path=db_path)
    target_data_dir = os.path.abspath(data_dir or config.DATA_DIR)

    pdf_files_by_lower: dict[str, str] = {}
    if os.path.exists(target_data_dir):
        for name in sorted(os.listdir(target_data_dir)):
            if name.lower().endswith(".pdf"):
                pdf_files_by_lower[name.lower()] = name

    chunk_ids, metadatas = get_all_chunk_metadatas(persist_directory=persist_directory)

    # Group Chroma chunks by stable key (existing book_id or legacy book_title).
    groups: dict[str, dict] = {}
    title_to_group_keys: dict[str, set[str]] = {}

    for cid, meta in zip(chunk_ids, metadatas):
        m = dict(meta or {})
        title = (m.get("book_title") or "Unknown").strip() or "Unknown"
        existing_bid = (m.get("book_id") or "").strip()
        group_key = existing_bid or f"legacy::{title}"

        if group_key not in groups:
            groups[group_key] = {
                "existing_book_id": existing_bid,
                "title": title,
                "chunk_ids": [],
                "metadatas": [],
                "pages": set(),
                "sources": set(),
                "needs_backfill_ids": [],
                "needs_backfill_metas": [],
            }

        g = groups[group_key]
        g["chunk_ids"].append(cid)
        g["metadatas"].append(m)
        if m.get("page") is not None:
            g["pages"].add(m.get("page"))
        if m.get("source"):
            g["sources"].add(str(m["source"]))
        if not existing_bid:
            g["needs_backfill_ids"].append(cid)
            g["needs_backfill_metas"].append(m)

        title_to_group_keys.setdefault(title.lower(), set()).add(group_key)

    existing_indexed_books: list[dict] = []
    newly_registered_books: list[dict] = []
    missing_pdfs: list[dict] = []
    duplicate_records: list[dict] = []
    manual_review: list[dict] = []
    matched_pdf_filenames: set[str] = set()
    backfilled_chunk_count = 0

    for title_lower, keys in title_to_group_keys.items():
        if len(keys) > 1:
            duplicate_records.append(
                {
                    "title": next(iter(groups[k]["title"] for k in keys)),
                    "group_count": len(keys),
                    "reason": "Multiple distinct book_id groups share the same book title.",
                }
            )

    for _group_key, g in groups.items():
        title = g["title"]
        existing_bid = g["existing_book_id"]

        # Resolve stable book_id: prefer existing chunk book_id, else existing SQLite book by title, else deterministic UUID5.
        sql_book = get_book(existing_bid, db_path=db_path) if existing_bid else find_book_by_title(title, db_path=db_path)
        was_registered = sql_book is not None

        if existing_bid:
            resolved_book_id = existing_bid
        elif sql_book is not None:
            resolved_book_id = sql_book["id"]
        else:
            resolved_book_id = stable_legacy_book_id(title)

        # Backfill book_id into ChromaDB chunks that lacked it (without re-embedding).
        if g["needs_backfill_ids"]:
            patched_metas = []
            for m in g["needs_backfill_metas"]:
                updated = dict(m)
                updated["book_id"] = resolved_book_id
                patched_metas.append(updated)
            backfilled_chunk_count += update_chunk_metadatas(
                g["needs_backfill_ids"],
                patched_metas,
                persist_directory=persist_directory,
            )

        matched_pdf = _match_pdf_in_data_dir(title, g["sources"], pdf_files_by_lower, sql_book)
        if matched_pdf:
            matched_pdf_filenames.add(matched_pdf.lower())
            full_pdf_path = os.path.join(target_data_dir, matched_pdf)
            file_status = "available"
            author = extract_pdf_author(full_pdf_path)
        else:
            full_pdf_path = ""
            file_status = "missing_pdf"
            author = sql_book.get("author", "") if sql_book else ""
            missing_pdfs.append(
                {
                    "book_id": resolved_book_id,
                    "title": title,
                    "chunk_count": len(g["chunk_ids"]),
                    "page_count": len(g["pages"]),
                }
            )

        book_record = upsert_book(
            book_id=resolved_book_id,
            title=title,
            author=author,
            original_filename=matched_pdf or (sql_book.get("original_filename", "") if sql_book else ""),
            stored_filename=matched_pdf or (sql_book.get("stored_filename", "") if sql_book else ""),
            file_path=full_pdf_path,
            folder_id=sql_book["folder_id"] if sql_book else UNCATEGORIZED_FOLDER_ID,
            page_count=len(g["pages"]),
            chunk_count=len(g["chunk_ids"]),
            file_status=file_status,
            db_path=db_path,
        )

        summary_entry = {
            "id": book_record["id"],
            "title": book_record["title"],
            "page_count": book_record["page_count"],
            "chunk_count": book_record["chunk_count"],
            "file_status": book_record["file_status"],
            "folder_name": book_record["folder_name"],
        }
        existing_indexed_books.append(summary_entry)
        if not was_registered:
            newly_registered_books.append(summary_entry)

        if any(os.path.basename(s).startswith("tmp") for s in g["sources"]):
            manual_review.append(
                {
                    "book_id": resolved_book_id,
                    "title": title,
                    "reason": "Legacy chunk source metadata references a temporary upload filename.",
                }
            )

    unindexed_pdfs = [
        {"filename": orig_name, "title": os.path.splitext(orig_name)[0]}
        for lower_name, orig_name in pdf_files_by_lower.items()
        if lower_name not in matched_pdf_filenames
    ]

    # Check if SQLite contains any book record whose chunks are completely missing from ChromaDB.
    active_ids = {b["id"] for b in existing_indexed_books}
    for sql_only in list_books(db_path=db_path):
        if sql_only["id"] not in active_ids:
            manual_review.append(
                {
                    "book_id": sql_only["id"],
                    "title": sql_only["title"],
                    "reason": "Registered in SQLite but no chunks found in ChromaDB.",
                }
            )

    report = {
        "status": "ok",
        "existing_indexed_books": existing_indexed_books,
        "newly_registered_books": newly_registered_books,
        "backfilled_chunk_count": backfilled_chunk_count,
        "missing_pdfs": missing_pdfs,
        "unindexed_pdfs": unindexed_pdfs,
        "duplicate_records": duplicate_records,
        "manual_review": manual_review,
    }
    _latest_migration_report = report
    logger.info(
        "Library reconciliation completed (indexed=%d, newly_registered=%d, backfilled_chunks=%d, missing_pdfs=%d, unindexed_pdfs=%d)",
        len(existing_indexed_books),
        len(newly_registered_books),
        backfilled_chunk_count,
        len(missing_pdfs),
        len(unindexed_pdfs),
    )
    return report


def get_latest_migration_report() -> dict | None:
    return _latest_migration_report


def index_unindexed_pdfs(
    persist_directory: str | None = None,
    db_path: str | None = None,
    data_dir: str | None = None,
) -> dict:
    """Index any PDF files in DATA_DIR that are not yet present in ChromaDB."""
    target_data_dir = os.path.abspath(data_dir or config.DATA_DIR)
    report = reconcile_library(
        persist_directory=persist_directory,
        db_path=db_path,
        data_dir=target_data_dir,
    )
    indexed_now = []
    failed = []
    for item in report["unindexed_pdfs"]:
        filename = item["filename"]
        full_path = os.path.join(target_data_dir, filename)
        try:
            res = ingest_and_register_pdf(
                filepath=full_path,
                book_title=item["title"],
                original_filename=filename,
                stored_filename=filename,
                persist_directory=persist_directory,
                db_path=db_path,
            )
            indexed_now.append(res["book"])
        except Exception as exc:
            logger.exception("Failed to index unindexed PDF '%s'", filename)
            failed.append({"filename": filename, "reason": str(exc)})

    updated_report = reconcile_library(
        persist_directory=persist_directory,
        db_path=db_path,
        data_dir=target_data_dir,
    )
    return {
        "indexed": indexed_now,
        "failed": failed,
        "report": updated_report,
    }
