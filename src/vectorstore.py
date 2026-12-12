import logging
import os
import threading
import time
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
from . import config

logger = logging.getLogger("libra_ai.vectorstore")

vectorstore_lock = threading.RLock()

_embeddings = None
_vectorstore = None
_vectorstore_dir = None


def get_embeddings() -> HuggingFaceEmbeddings:
    """Return a process-wide singleton HuggingFace embedding model."""
    global _embeddings
    if _embeddings is None:
        with vectorstore_lock:
            if _embeddings is None:
                logger.info("Initializing HuggingFace embedding model: %s", config.EMBEDDING_MODEL)
                _embeddings = HuggingFaceEmbeddings(model_name=config.EMBEDDING_MODEL)
                logger.info("HuggingFace embedding model ready.")
    return _embeddings


def get_vectorstore(persist_directory: str | None = None) -> Chroma:
    """Return the shared ChromaDB vectorstore instance."""
    global _vectorstore, _vectorstore_dir
    target_dir = os.path.abspath(persist_directory or config.CHROMA_DIR)

    with vectorstore_lock:
        if _vectorstore is None or _vectorstore_dir != target_dir:
            logger.info("Initializing ChromaDB vectorstore (collection=%s)", config.COLLECTION_NAME)
            os.makedirs(target_dir, exist_ok=True)
            _vectorstore = Chroma(
                collection_name=config.COLLECTION_NAME,
                persist_directory=target_dir,
                embedding_function=get_embeddings(),
            )
            _vectorstore_dir = target_dir
            logger.info("ChromaDB vectorstore initialized.")
        return _vectorstore


def refresh_vectorstore(persist_directory: str | None = None) -> Chroma:
    """Rebind the cached ChromaDB vectorstore handle (e.g. after an external collection reset)."""
    global _vectorstore, _vectorstore_dir
    with vectorstore_lock:
        target_dir = os.path.abspath(persist_directory or _vectorstore_dir or config.CHROMA_DIR)
        logger.warning("Refreshing ChromaDB vectorstore handle (collection=%s)", config.COLLECTION_NAME)
        _vectorstore = None
        _vectorstore_dir = None
        return get_vectorstore(target_dir)


def _is_stale_collection_error(exc: Exception) -> bool:
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    return "notfound" in name or ("collection" in msg and "does not exist" in msg)


def reset_vectorstore(persist_directory: str | None = None) -> Chroma:
    """Delete and recreate the Chroma collection, returning the fresh store."""
    global _vectorstore, _vectorstore_dir
    target_dir = os.path.abspath(persist_directory or config.CHROMA_DIR)

    with vectorstore_lock:
        logger.info("Resetting ChromaDB collection: %s", config.COLLECTION_NAME)
        store = get_vectorstore(target_dir)
        try:
            store.delete_collection()
        except Exception:
            logger.warning("Existing collection could not be deleted during reset; recreating.", exc_info=True)
        _vectorstore = Chroma(
            collection_name=config.COLLECTION_NAME,
            persist_directory=target_dir,
            embedding_function=get_embeddings(),
        )
        _vectorstore_dir = target_dir
        return _vectorstore


def add_chunks_to_vectorstore(chunks, persist_directory: str | None = None) -> Chroma:
    """Add document chunks to the shared ChromaDB vectorstore safely."""
    with vectorstore_lock:
        store = get_vectorstore(persist_directory)
        if chunks:
            logger.info("Adding %d chunks to ChromaDB collection '%s'", len(chunks), config.COLLECTION_NAME)
            try:
                store.add_documents(chunks)
            except Exception as exc:
                if not _is_stale_collection_error(exc):
                    raise
                store = refresh_vectorstore(persist_directory)
                store.add_documents(chunks)
        return store


def delete_book_chunks(book_id: str, persist_directory: str | None = None) -> int:
    """Delete only the chunks belonging to a specific book_id from ChromaDB."""
    if not book_id:
        return 0

    with vectorstore_lock:
        store = get_vectorstore(persist_directory)
        try:
            existing = store._collection.get(where={"book_id": book_id}, include=[])
            ids = existing.get("ids") or []
            if ids:
                store._collection.delete(where={"book_id": book_id})
            return len(ids)
        except Exception as exc:
            if not _is_stale_collection_error(exc):
                raise
            store = refresh_vectorstore(persist_directory)
            existing = store._collection.get(where={"book_id": book_id}, include=[])
            ids = existing.get("ids") or []
            if ids:
                store._collection.delete(where={"book_id": book_id})
            return len(ids)


def get_all_chunk_metadatas(persist_directory: str | None = None) -> tuple[list[str], list[dict]]:
    """Return all chunk IDs and metadata dicts from the Chroma collection."""
    with vectorstore_lock:
        store = get_vectorstore(persist_directory)
        try:
            data = store._collection.get(include=["metadatas"])
        except Exception as exc:
            if not _is_stale_collection_error(exc):
                raise
            store = refresh_vectorstore(persist_directory)
            data = store._collection.get(include=["metadatas"])
    return data.get("ids") or [], data.get("metadatas") or []


def update_chunk_metadatas(
    chunk_ids: list[str],
    metadatas: list[dict],
    persist_directory: str | None = None,
    batch_size: int = 200,
) -> int:
    """Update metadata in-place on existing ChromaDB chunks without re-embedding."""
    if not chunk_ids:
        return 0

    with vectorstore_lock:
        store = get_vectorstore(persist_directory)
        for idx in range(0, len(chunk_ids), batch_size):
            batch_ids = chunk_ids[idx : idx + batch_size]
            batch_meta = metadatas[idx : idx + batch_size]
            try:
                store._collection.update(ids=batch_ids, metadatas=batch_meta)
            except Exception as exc:
                if not _is_stale_collection_error(exc):
                    raise
                store = refresh_vectorstore(persist_directory)
                store._collection.update(ids=batch_ids, metadatas=batch_meta)
    return len(chunk_ids)


def similarity_search(
    query: str,
    k: int = 4,
    book_id: str | None = None,
    persist_directory: str | None = None,
    store_override=None,
):
    """Run similarity search with optional strict book_id metadata filtering."""
    start = time.perf_counter()
    where_filter = {"book_id": book_id} if book_id else None

    with vectorstore_lock:
        store = store_override if store_override is not None else get_vectorstore(persist_directory)
        try:
            docs = store.similarity_search(query, k=k, filter=where_filter)
        except Exception as exc:
            if store_override is not None or not _is_stale_collection_error(exc):
                raise
            logger.warning("Stale ChromaDB collection handle detected during search; refreshing and retrying.")
            store = refresh_vectorstore(persist_directory)
            docs = store.similarity_search(query, k=k, filter=where_filter)

    if book_id:
        # Defense-in-depth: never allow chunks from other books to leak into filtered results.
        docs = [d for d in docs if (getattr(d, "metadata", None) or {}).get("book_id") == book_id]

    elapsed_ms = (time.perf_counter() - start) * 1000
    logger.info(
        "ChromaDB similarity_search completed (k=%d, book_filter=%s, results=%d, elapsed_ms=%.1f)",
        k,
        bool(book_id),
        len(docs),
        elapsed_ms,
    )
    return docs


def list_indexed_books(persist_directory: str | None = None) -> list[dict]:
    """Return unique indexed books directly from ChromaDB metadata."""
    _ids, metadatas = get_all_chunk_metadatas(persist_directory=persist_directory)

    books: dict[str, dict] = {}
    for meta in metadatas:
        if not meta:
            continue
        title = meta.get("book_title", "Unknown")
        book_id = meta.get("book_id", "")
        page = meta.get("page")
        key = book_id or title

        if key not in books:
            books[key] = {"id": book_id, "title": title, "chunk_count": 0, "pages": set()}

        books[key]["chunk_count"] += 1
        if page is not None:
            books[key]["pages"].add(page)

    return [
        {
            "id": data["id"],
            "title": data["title"],
            "chunk_count": data["chunk_count"],
            "page_count": len(data["pages"]),
        }
        for data in books.values()
    ]
