import logging
import os
import tempfile
import uuid
from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename
from . import config
from .database import (
    DuplicateRecordError,
    ProtectedFolderError,
    RecordNotFoundError,
    UNCATEGORIZED_FOLDER_ID,
    create_folder,
    delete_book_record,
    delete_folder,
    get_book,
    get_book_internal,
    get_folder,
    list_books as db_list_books,
    list_folders as db_list_folders,
    move_book_to_folder,
    rename_folder,
)
from .graph import LLMConfigurationError, LLMServiceError, build_graph
from .ingest import ingest_and_register_pdf
from .migration import ensure_reconciled, index_unindexed_pdfs, reconcile_library
from .vectorstore import delete_book_chunks

PDF_MAGIC_HEADER = b"%PDF-"


def _configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )


_configure_logging()
logger = logging.getLogger("libra_ai.main")


def _is_valid_pdf_stream(file_storage) -> bool:
    """Verify the uploaded file stream begins with a valid PDF header."""
    stream = file_storage.stream
    pos = stream.tell()
    try:
        stream.seek(0)
        header = stream.read(len(PDF_MAGIC_HEADER))
        return header == PDF_MAGIC_HEADER
    finally:
        stream.seek(pos)


def _safe_remove_managed_pdf(book_internal: dict) -> bool:
    """Safely remove a managed PDF file inside DATA_DIR, preventing path traversal."""
    data_root = os.path.abspath(config.DATA_DIR)
    stored_filename = (book_internal.get("stored_filename") or "").strip()
    if not stored_filename:
        return False

    safe_name = secure_filename(os.path.basename(stored_filename))
    if not safe_name or safe_name != os.path.basename(stored_filename):
        return False

    candidate = os.path.abspath(os.path.join(data_root, safe_name))
    if os.path.commonpath([data_root, candidate]) != data_root:
        logger.warning("Blocked unsafe PDF deletion outside DATA_DIR for book_id=%s", book_internal.get("id"))
        return False

    if os.path.isfile(candidate):
        os.remove(candidate)
        return True
    return False


def create_app(agent_graph_override=None) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    origins = [o.strip() for o in config.CORS_ORIGINS.split(",")] if config.CORS_ORIGINS != "*" else "*"
    CORS(app, resources={r"/*": {"origins": origins}})

    # Build the LangGraph workflow cleanly; vectorstore and LLM initialize lazily on use.
    agent_graph = agent_graph_override if agent_graph_override is not None else build_graph()

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err):
        return (
            jsonify({"detail": f"Uploaded file exceeds the {config.MAX_UPLOAD_SIZE_MB} MB limit."}),
            413,
        )

    @app.errorhandler(404)
    def handle_not_found(_err):
        return jsonify({"detail": "Endpoint not found."}), 404

    @app.errorhandler(405)
    def handle_method_not_allowed(_err):
        return jsonify({"detail": "Method not allowed."}), 405

    @app.get("/")
    def health_check():
        return jsonify({"status": "Libra AI API is running"}), 200

    # ---- Library & Book Endpoints ----

    @app.get("/books")
    def list_books():
        try:
            ensure_reconciled()
            folder_id = request.args.get("folder_id")
            query = request.args.get("q")
            books = db_list_books(folder_id=folder_id, query=query)
            return jsonify({"books": books}), 200
        except Exception:
            logger.exception("Failed to retrieve indexed books")
            return jsonify({"detail": "Failed to retrieve indexed books."}), 500

    @app.get("/books/<book_id>")
    def retrieve_book(book_id: str):
        try:
            ensure_reconciled()
            book = get_book(book_id)
            if not book:
                return jsonify({"detail": "Book not found."}), 404
            return jsonify({"book": book}), 200
        except Exception:
            logger.exception("Failed to retrieve book details")
            return jsonify({"detail": "Failed to retrieve book details."}), 500

    @app.put("/books/<book_id>/folder")
    def update_book_folder(book_id: str):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"detail": "Request body must be valid JSON."}), 400

        folder_id = payload.get("folder_id")
        if not isinstance(folder_id, str) or not folder_id.strip():
            return jsonify({"detail": "A valid 'folder_id' is required."}), 400

        try:
            ensure_reconciled()
            updated = move_book_to_folder(book_id, folder_id.strip())
            return jsonify({"book": updated}), 200
        except RecordNotFoundError as exc:
            return jsonify({"detail": str(exc)}), 404
        except Exception:
            logger.exception("Failed to move book to folder")
            return jsonify({"detail": "Failed to move book to the selected folder."}), 500

    @app.delete("/books/<book_id>")
    def delete_book(book_id: str):
        try:
            ensure_reconciled()
            book_internal = get_book_internal(book_id)
            if not book_internal:
                return jsonify({"detail": "Book not found."}), 404

            chunks_deleted = delete_book_chunks(book_id)
            delete_book_record(book_id)

            file_deleted = False
            try:
                file_deleted = _safe_remove_managed_pdf(book_internal)
            except OSError:
                logger.warning("Could not delete managed PDF file for book_id=%s", book_id, exc_info=True)

            logger.info(
                "Deleted book (book_id=%s, title=%s, chunks_deleted=%d, file_deleted=%s)",
                book_id,
                book_internal.get("title"),
                chunks_deleted,
                file_deleted,
            )
            return (
                jsonify(
                    {
                        "status": "deleted",
                        "book_id": book_id,
                        "title": book_internal.get("title", ""),
                        "chunks_deleted": chunks_deleted,
                        "file_deleted": file_deleted,
                    }
                ),
                200,
            )
        except RecordNotFoundError as exc:
            return jsonify({"detail": str(exc)}), 404
        except Exception:
            logger.exception("Failed to delete book (book_id=%s)", book_id)
            return jsonify({"detail": "Failed to delete the selected book."}), 500

    # ---- Folder & Collection Endpoints ----

    @app.get("/folders")
    def list_folders():
        try:
            ensure_reconciled()
            folders = db_list_folders()
            return jsonify({"folders": folders}), 200
        except Exception:
            logger.exception("Failed to list folders")
            return jsonify({"detail": "Failed to retrieve folders."}), 500

    @app.post("/folders")
    def create_new_folder():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"detail": "Request body must be valid JSON."}), 400

        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            return jsonify({"detail": "A non-empty folder 'name' is required."}), 400

        try:
            ensure_reconciled()
            folder = create_folder(name)
            return jsonify({"folder": folder}), 201
        except DuplicateRecordError as exc:
            return jsonify({"detail": str(exc)}), 409
        except ValueError as exc:
            return jsonify({"detail": str(exc)}), 400
        except Exception:
            logger.exception("Failed to create folder")
            return jsonify({"detail": "Failed to create folder."}), 500

    @app.put("/folders/<folder_id>")
    def rename_existing_folder(folder_id: str):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"detail": "Request body must be valid JSON."}), 400

        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            return jsonify({"detail": "A non-empty folder 'name' is required."}), 400

        try:
            ensure_reconciled()
            folder = rename_folder(folder_id, name)
            return jsonify({"folder": folder}), 200
        except RecordNotFoundError as exc:
            return jsonify({"detail": str(exc)}), 404
        except ProtectedFolderError as exc:
            return jsonify({"detail": str(exc)}), 400
        except DuplicateRecordError as exc:
            return jsonify({"detail": str(exc)}), 409
        except ValueError as exc:
            return jsonify({"detail": str(exc)}), 400
        except Exception:
            logger.exception("Failed to rename folder")
            return jsonify({"detail": "Failed to rename folder."}), 500

    @app.delete("/folders/<folder_id>")
    def delete_existing_folder(folder_id: str):
        try:
            ensure_reconciled()
            result = delete_folder(folder_id)
            return jsonify({"status": "deleted", **result}), 200
        except RecordNotFoundError as exc:
            return jsonify({"detail": str(exc)}), 404
        except ProtectedFolderError as exc:
            return jsonify({"detail": str(exc)}), 400
        except Exception:
            logger.exception("Failed to delete folder")
            return jsonify({"detail": "Failed to delete folder."}), 500

    # ---- Migration / Reconciliation Endpoints ----

    @app.get("/library/migration-report")
    def migration_report():
        try:
            report = reconcile_library()
            return jsonify(report), 200
        except Exception:
            logger.exception("Failed to generate migration report")
            return jsonify({"detail": "Failed to generate library migration report."}), 500

    @app.post("/library/index-unindexed")
    def index_unindexed():
        try:
            ensure_reconciled()
            result = index_unindexed_pdfs()
            return jsonify(result), 200
        except Exception:
            logger.exception("Failed to index unindexed PDFs")
            return jsonify({"detail": "Failed to index unindexed PDFs."}), 500

    # ---- Upload Endpoint ----

    @app.post("/upload")
    def upload_pdf():
        if "file" not in request.files:
            return jsonify({"detail": "No file field provided in request."}), 400

        uploaded_file = request.files["file"]
        raw_name = uploaded_file.filename or ""
        safe_name = secure_filename(os.path.basename(raw_name))

        if not safe_name:
            return jsonify({"detail": "Invalid or missing filename."}), 400

        if not safe_name.lower().endswith(".pdf"):
            return jsonify({"detail": "Only PDF files are supported."}), 400

        if not _is_valid_pdf_stream(uploaded_file):
            return jsonify({"detail": "Uploaded file is not a valid PDF document."}), 400

        folder_id = (request.form.get("folder_id") or UNCATEGORIZED_FOLDER_ID).strip() or UNCATEGORIZED_FOLDER_ID
        try:
            ensure_reconciled()
            if not get_folder(folder_id):
                return jsonify({"detail": "Selected folder was not found."}), 404
        except Exception:
            logger.exception("Failed to validate upload folder")
            return jsonify({"detail": "Failed to validate target folder."}), 500

        data_root = os.path.abspath(config.DATA_DIR)
        os.makedirs(data_root, exist_ok=True)
        target_path = os.path.abspath(os.path.join(data_root, safe_name))
        if os.path.commonpath([data_root, target_path]) != data_root:
            return jsonify({"detail": "Invalid upload destination path."}), 400

        # Avoid overwriting an existing unrelated PDF on name collision; disambiguate stored filename.
        stored_name = safe_name
        if os.path.exists(target_path):
            stem, ext = os.path.splitext(safe_name)
            stored_name = f"{stem}_{uuid.uuid4().hex[:8]}{ext}"
            target_path = os.path.abspath(os.path.join(data_root, stored_name))

        book_title = os.path.splitext(safe_name)[0]
        fd, temp_path = tempfile.mkstemp(suffix=".pdf", dir=data_root)
        os.close(fd)

        try:
            uploaded_file.save(temp_path)
            os.replace(temp_path, target_path)

            ingest_res = ingest_and_register_pdf(
                filepath=target_path,
                book_title=book_title,
                original_filename=safe_name,
                stored_filename=stored_name,
                folder_id=folder_id,
            )
            book = ingest_res["book"]
            logger.info(
                "PDF indexed successfully (book_id=%s, book=%s, pages=%d, chunks=%d, folder=%s)",
                book["id"],
                book_title,
                ingest_res["pages_processed"],
                ingest_res["chunks_created"],
                book["folder_name"],
            )
            return (
                jsonify(
                    {
                        "book": book,
                        "book_id": book["id"],
                        "folder_id": book["folder_id"],
                        "filename": stored_name,
                        "book_title": book["title"],
                        "pages_processed": ingest_res["pages_processed"],
                        "chunks_created": ingest_res["chunks_created"],
                        "status": "success",
                    }
                ),
                200,
            )
        except ValueError as exc:
            if os.path.exists(target_path):
                try:
                    os.remove(target_path)
                except OSError:
                    pass
            return jsonify({"detail": str(exc)}), 400
        except Exception:
            if os.path.exists(target_path):
                try:
                    os.remove(target_path)
                except OSError:
                    pass
            logger.exception("PDF upload processing failed")
            return jsonify({"detail": "Failed to process and index the uploaded PDF."}), 500
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    # ---- Chat Endpoint ----

    @app.post("/chat")
    def chat():
        logger.info("POST /chat request received; validating payload.")
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            logger.warning("POST /chat validation failed: invalid JSON payload.")
            return jsonify({"detail": "Request body must be valid JSON."}), 400

        question = payload.get("question")
        if not isinstance(question, str) or not question.strip():
            logger.warning("POST /chat validation failed: empty or missing 'question'.")
            return jsonify({"detail": "A non-empty 'question' string is required."}), 400

        raw_book_id = payload.get("book_id")
        book_id: str | None = None
        selected_book_title: str | None = None

        try:
            ensure_reconciled()
        except Exception:
            logger.exception("Library reconciliation failed during /chat")
            return jsonify({"detail": "Library initialization failed."}), 500

        if raw_book_id is not None and raw_book_id != "" and str(raw_book_id).lower() != "all":
            if not isinstance(raw_book_id, str):
                return jsonify({"detail": "Invalid 'book_id' format."}), 400
            book_id = raw_book_id.strip()
            selected_book = get_book(book_id)
            if not selected_book:
                logger.warning("POST /chat rejected: unknown book_id=%s", book_id)
                return jsonify({"detail": "Selected book was not found."}), 404
            selected_book_title = selected_book["title"]

        raw_history = payload.get("history")
        if raw_history is not None and not isinstance(raw_history, list):
            return jsonify({"detail": "'history' must be a list of chat messages."}), 400

        clean_question = question.strip()
        logger.info(
            "POST /chat validation succeeded (question_len=%d, book_id=%s).",
            len(clean_question),
            book_id or "ALL",
        )

        try:
            logger.info("Starting LangGraph execution for /chat.")
            result = agent_graph.invoke(
                {
                    "question": clean_question,
                    "book_id": book_id,
                    "selected_book_title": selected_book_title,
                    "history": raw_history or [],
                }
            )
            logger.info(
                "LangGraph execution finished (used_retrieval=%s, sources_count=%d).",
                bool(result.get("needs_retrieval", False)),
                len(result.get("sources") or []),
            )

            response_body = {
                "answer": str(result.get("answer") or ""),
                "sources": [str(s) for s in (result.get("sources") or [])],
                "citations": result.get("citations") or [],
                "used_retrieval": bool(result.get("needs_retrieval", False)),
                "book_id": book_id,
                "book_title": selected_book_title,
            }
            logger.info(
                "Serializing /chat response (answer_len=%d, sources_count=%d).",
                len(response_body["answer"]),
                len(response_body["sources"]),
            )
            return jsonify(response_body), 200
        except LLMConfigurationError as exc:
            logger.warning("Chat configuration error: %s", exc)
            return jsonify({"detail": str(exc)}), 503
        except LLMServiceError as exc:
            logger.error("Chat LLM service error (status=%d): %s", exc.status_code, exc)
            return jsonify({"detail": str(exc)}), exc.status_code
        except Exception:
            logger.exception("Chat request failed")
            return jsonify({"detail": "An unexpected error occurred while processing your question."}), 500

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=config.FLASK_PORT, debug=config.FLASK_DEBUG, threaded=True)
