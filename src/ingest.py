import os
import sys
import uuid
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from . import config
from .database import UNCATEGORIZED_FOLDER_ID, upsert_book
from .vectorstore import (
    add_chunks_to_vectorstore,
    delete_book_chunks,
    get_embeddings,
    get_vectorstore,
    reset_vectorstore,
)


def sanitize_text(text: str) -> str:
    """Strip invalid UTF-8 surrogate sequences that break embedding or storage."""
    return text.encode("utf-8", errors="ignore").decode("utf-8")


def extract_pdf_author(filepath: str) -> str:
    """Safely extract author metadata from a PDF file if available."""
    try:
        reader = PdfReader(filepath)
        meta = reader.metadata
        if meta and getattr(meta, "author", None):
            author = str(meta.author).strip()
            if author.lower() not in {"", "(unspecified)", "unknown", "none"}:
                return sanitize_text(author)
    except Exception:
        pass
    return ""


def load_and_chunk_pdf(
    filepath: str,
    book_title: str,
    max_pages: int | None = None,
    book_id: str | None = None,
    source_name: str | None = None,
):
    """Load a PDF page-by-page, normalize 1-indexed page metadata, and split into chunks."""
    print(f"Loading {filepath}...")
    loader = PyPDFLoader(filepath)
    pages = loader.load()

    if max_pages:
        pages = pages[:max_pages]
        print(f"  Limited to first {max_pages} pages for testing")

    print(f"  Loaded {len(pages)} pages")

    display_source = source_name or os.path.basename(filepath)
    for page in pages:
        page.metadata["book_title"] = book_title
        page.metadata["source"] = display_source
        if book_id:
            page.metadata["book_id"] = book_id
        raw_page = page.metadata.get("page")
        if isinstance(raw_page, int):
            # PyPDFLoader uses 0-indexed page numbers; normalize to 1-indexed for citations.
            page.metadata["page"] = raw_page + 1

    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    chunks = splitter.split_documents(pages)

    valid_chunks = []
    for chunk in chunks:
        if chunk.page_content and isinstance(chunk.page_content, str):
            cleaned = sanitize_text(chunk.page_content)
            if cleaned.strip():
                chunk.page_content = cleaned
                valid_chunks.append(chunk)

    dropped = len(chunks) - len(valid_chunks)
    if dropped > 0:
        print(f"  Dropped {dropped} empty/invalid chunks")

    print(f"  Split into {len(valid_chunks)} usable chunks")
    return valid_chunks


def ingest_and_register_pdf(
    *,
    filepath: str,
    book_title: str,
    original_filename: str,
    stored_filename: str,
    folder_id: str = UNCATEGORIZED_FOLDER_ID,
    book_id: str | None = None,
    persist_directory: str | None = None,
    db_path: str | None = None,
) -> dict:
    """Chunk, embed into ChromaDB with book_id metadata, and register in SQLite atomically."""
    assigned_id = book_id or str(uuid.uuid4())
    chunks = load_and_chunk_pdf(
        filepath,
        book_title,
        book_id=assigned_id,
        source_name=stored_filename,
    )
    if not chunks:
        raise ValueError("No extractable text found in the uploaded PDF.")

    author = extract_pdf_author(filepath)
    pages_processed = len(
        {c.metadata.get("page") for c in chunks if c.metadata.get("page") is not None}
    )

    add_to_existing_vectorstore(chunks, persist_directory=persist_directory)
    try:
        book_record = upsert_book(
            book_id=assigned_id,
            title=book_title,
            author=author,
            original_filename=original_filename,
            stored_filename=stored_filename,
            file_path=filepath,
            folder_id=folder_id,
            page_count=pages_processed,
            chunk_count=len(chunks),
            file_status="available",
            db_path=db_path,
        )
    except Exception:
        # Keep ChromaDB and SQLite synchronized if SQLite registration fails.
        delete_book_chunks(assigned_id, persist_directory=persist_directory)
        raise

    return {
        "book": book_record,
        "pages_processed": pages_processed,
        "chunks_created": len(chunks),
    }


def create_new_vectorstore(chunks, persist_directory: str | None = None):
    """Wipe the existing collection and create a fresh vector store from chunks."""
    print(f"Creating NEW vector store with {len(chunks)} chunks...")
    store = reset_vectorstore(persist_directory)
    if chunks:
        store.add_documents(chunks)
    print("Done - new store created.")
    return store


def add_to_existing_vectorstore(chunks, persist_directory: str | None = None):
    """Add new chunks to the shared persisted ChromaDB store."""
    print(f"Adding {len(chunks)} new chunks to EXISTING vector store...")
    store = add_chunks_to_vectorstore(chunks, persist_directory=persist_directory)
    print("Done - existing store updated, old data preserved.")
    return store


def vectorstore_exists(persist_directory: str | None = None) -> bool:
    """Check if the configured Chroma store directory already exists with data."""
    target_dir = os.path.abspath(persist_directory or config.CHROMA_DIR)
    return os.path.exists(target_dir) and len(os.listdir(target_dir)) > 0


def ingest_data_directory(mode: str = "add", target_pdf: str | None = None):
    """Ingest either a single PDF or all PDFs found in DATA_DIR."""
    if target_pdf:
        pdf_paths = [os.path.abspath(target_pdf)]
    else:
        if not os.path.exists(config.DATA_DIR):
            print(f"Data directory not found: {config.DATA_DIR}")
            return
        pdf_paths = sorted(
            os.path.join(config.DATA_DIR, name)
            for name in os.listdir(config.DATA_DIR)
            if name.lower().endswith(".pdf")
        )

    if not pdf_paths:
        print(f"No PDF files found in {config.DATA_DIR}.")
        return

    if mode == "new":
        reset_vectorstore()

    for path in pdf_paths:
        filename = os.path.basename(path)
        title = os.path.splitext(filename)[0]
        ingest_and_register_pdf(
            filepath=path,
            book_title=title,
            original_filename=filename,
            stored_filename=filename,
        )


if __name__ == "__main__":
    cli_mode = sys.argv[1] if len(sys.argv) > 1 else "add"
    cli_pdf = sys.argv[2] if len(sys.argv) > 2 else None

    if cli_mode not in {"new", "add"}:
        print("Unknown mode. Use 'new' or 'add'.")
        sys.exit(1)

    get_embeddings()
    get_vectorstore()
    ingest_data_directory(mode=cli_mode, target_pdf=cli_pdf)
