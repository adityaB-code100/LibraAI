import os
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def _resolve_path(env_var: str, default_rel_path: str) -> str:
    raw = os.getenv(env_var, default_rel_path).strip() or default_rel_path
    if os.path.isabs(raw):
        return os.path.abspath(raw)
    return os.path.abspath(os.path.join(PROJECT_ROOT, raw))


DATA_DIR = _resolve_path("DATA_DIR", os.path.join("src", "data"))
CHROMA_DIR = _resolve_path("CHROMA_DIR", os.path.join("src", "CHROMA_DIR"))
DATABASE_PATH = _resolve_path("DATABASE_PATH", os.path.join("src", "libra_ai.db"))
COLLECTION_NAME = os.getenv("CHROMA_COLLECTION", "langchain").strip() or "langchain"
EMBEDDING_MODEL = (
    os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2").strip()
    or "sentence-transformers/all-MiniLM-L6-v2"
)

RAG_TOP_K = max(1, int(os.getenv("RAG_TOP_K", "6")))
RAG_TOP_K_BOOK = max(1, int(os.getenv("RAG_TOP_K_BOOK", "5")))

FLASK_DEBUG = os.getenv("FLASK_DEBUG", "false").strip().lower() in {"1", "true", "yes", "on"}
FLASK_PORT = int(os.getenv("FLASK_PORT", "8000"))
MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").strip() or "*"


def get_gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def get_gemini_model() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
