import logging
import time
from typing import List, Optional, TypedDict
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, StateGraph
from . import config
from .vectorstore import similarity_search as vs_similarity_search

logger = logging.getLogger("libra_ai.graph")


class LLMConfigurationError(RuntimeError):
    """Raised when the Gemini API key or model configuration is missing."""


class LLMServiceError(RuntimeError):
    """Raised when the Gemini API returns an error or cannot be reached."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class AgentState(TypedDict, total=False):
    question: str
    book_id: Optional[str]
    selected_book_title: Optional[str]
    history: List[dict]
    search_query: str
    needs_retrieval: bool
    retrieved_docs: List
    answer: str
    sources: List[str]
    citations: List[dict]


def get_llm() -> ChatGoogleGenerativeAI:
    """Create a ChatGoogleGenerativeAI client configured from environment variables."""
    api_key = config.get_gemini_api_key()
    if not api_key:
        raise LLMConfigurationError(
            "GEMINI_API_KEY is not configured. Set it in your .env file to enable chat responses."
        )

    model = config.get_gemini_model()
    logger.info("Creating ChatGoogleGenerativeAI client (model=%s)", model)
    return ChatGoogleGenerativeAI(
        model=model,
        google_api_key=api_key,
        temperature=0,
        timeout=60,
        max_retries=2,
    )


def _translate_llm_error(exc: Exception) -> LLMServiceError:
    """Map provider exceptions to safe, user-readable HTTP error descriptions."""
    raw = str(exc)
    lower = raw.lower()

    if any(tok in lower for tok in ("api_key_invalid", "api key not valid", "unauthenticated", "permission_denied", "401", "403")):
        return LLMServiceError(
            "Gemini API authentication failed. Please verify GEMINI_API_KEY in your .env file.",
            status_code=401,
        )
    if any(tok in lower for tok in ("resource_exhausted", "rate limit", "quota", "429")):
        return LLMServiceError(
            "Gemini API rate limit or quota exceeded. Please wait a moment and try again.",
            status_code=429,
        )
    if any(tok in lower for tok in ("deadline_exceeded", "timed out", "timeout", "504")) or isinstance(exc, TimeoutError):
        return LLMServiceError(
            "Gemini API request timed out. Please try again.",
            status_code=504,
        )
    if any(tok in lower for tok in ("not_found", "is not found", "not supported for generatecontent")):
        return LLMServiceError(
            f"Configured Gemini model '{config.get_gemini_model()}' is unavailable or unsupported.",
            status_code=400,
        )
    return LLMServiceError(
        "Unable to generate a response from the Gemini API right now.",
        status_code=502,
    )


def _invoke_llm(llm, messages, stage: str):
    start = time.perf_counter()
    logger.info("Gemini invocation started (stage=%s, messages=%d)", stage, len(messages))
    try:
        response = llm.invoke(messages)
        elapsed_ms = (time.perf_counter() - start) * 1000
        content_type = type(getattr(response, "content", None)).__name__
        logger.info(
            "Gemini invocation succeeded (stage=%s, elapsed_ms=%.1f, content_type=%s)",
            stage,
            elapsed_ms,
            content_type,
        )
        return response
    except (LLMConfigurationError, LLMServiceError):
        raise
    except Exception as exc:
        logger.exception("Gemini invocation failed (stage=%s)", stage)
        raise _translate_llm_error(exc) from exc


def _extract_text_content(content) -> str:
    """Normalize LangChain/Gemini response content (str or content-block list) to clean Markdown."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            else:
                parts.append(str(item))
        return "\n".join(p for p in parts if p)
    return str(content) if content is not None else ""


def _format_source_label(doc) -> str:
    meta = getattr(doc, "metadata", None) or {}
    book_title = meta.get("book_title") or "Unknown"
    page = meta.get("page")
    page_display = str(page) if page is not None else "?"
    return f"{book_title} - Page {page_display}"


def _build_snippet(text: str, max_len: int = 320) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    truncated = cleaned[:max_len].rsplit(" ", 1)[0]
    return f"{truncated}..."


def _normalize_history(history: list[dict] | None, limit: int = 6) -> list[dict]:
    if not isinstance(history, list):
        return []
    cleaned = []
    for item in history[-limit:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
            cleaned.append({"role": role, "content": content.strip()})
    return cleaned


def _parse_query_analysis(raw_text: str, fallback_question: str) -> tuple[bool, str]:
    """Parse structured ROUTE / QUERY output from the query analyzer with safe fallbacks."""
    text = (raw_text or "").strip()
    upper = text.upper()
    needs_retrieval = "DIRECT" not in upper or "RETRIEVE" in upper
    standalone_query = fallback_question

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("ROUTE:"):
            route_val = stripped.split(":", 1)[1].strip().upper()
            needs_retrieval = "DIRECT" not in route_val or "RETRIEVE" in route_val
        elif stripped.upper().startswith("QUERY:"):
            q_val = stripped.split(":", 1)[1].strip()
            if q_val:
                standalone_query = q_val

    return needs_retrieval, standalone_query


def build_graph(llm=None, vectorstore=None):
    """Build and compile the Libra AI LangGraph workflow."""

    def _resolve_llm():
        return llm if llm is not None else get_llm()

    def decide_retrieval(state: AgentState) -> AgentState:
        question = state["question"]
        selected_title = state.get("selected_book_title")
        history = _normalize_history(state.get("history"))

        scope_note = (
            f"The user currently has a specific book selected: '{selected_title}'. "
            if selected_title
            else "The user is searching across All Books in the academic library. "
        )

        if history:
            history_lines = "\n".join(
                f"{'Student' if m['role'] == 'user' else 'Assistant'}: {m['content'][:400]}"
                for m in history
            )
            messages = [
                SystemMessage(
                    content=(
                        "You are a routing classifier and query rewriter for Libra AI, an academic library assistant. "
                        f"{scope_note}"
                        "Given recent conversation history and the student's latest message:\n"
                        "1. Decide whether searching uploaded books is needed (RETRIEVE) or if it is purely casual "
                        "greeting/thanks unrelated to study content (DIRECT).\n"
                        "2. Rewrite the latest message into a concise standalone search query resolving pronouns "
                        "or follow-up references using the conversation history.\n\n"
                        "Respond strictly in two lines:\n"
                        "ROUTE: RETRIEVE or DIRECT\n"
                        "QUERY: <standalone search query>"
                    )
                ),
                HumanMessage(content=f"Conversation history:\n{history_lines}\n\nLatest question: {question}"),
            ]
            response = _invoke_llm(_resolve_llm(), messages, stage="decide")
            raw = _extract_text_content(response.content)
            needs_retrieval, standalone_query = _parse_query_analysis(raw, question)
        else:
            messages = [
                SystemMessage(
                    content=(
                        "You are a routing classifier for Libra AI, an academic library assistant. "
                        f"{scope_note}"
                        "Decide whether a user's message requires searching uploaded academic textbooks, "
                        "lecture notes, or syllabi, or if it is a general greeting/chit-chat that can be "
                        "answered directly.\n\n"
                        "Reply with ONLY one word:\n"
                        "- RETRIEVE: for any academic question, summary, definition, concept explanation, "
                        "syllabus query, comparison, or factual question.\n"
                        "- DIRECT: only for greetings, thanks, or casual conversation unrelated to study material."
                    )
                ),
                HumanMessage(content=question),
            ]
            response = _invoke_llm(_resolve_llm(), messages, stage="decide")
            decision = _extract_text_content(response.content).strip().upper()
            needs_retrieval = "DIRECT" not in decision or "RETRIEVE" in decision
            standalone_query = question

        state["needs_retrieval"] = needs_retrieval
        state["search_query"] = standalone_query
        logger.info(
            "[decide] '%s' -> %s (search_query='%s', book_scope=%s)",
            question,
            "RETRIEVE" if needs_retrieval else "DIRECT",
            standalone_query,
            selected_title or "All Books",
        )
        return state

    def retrieve_documents(state: AgentState) -> AgentState:
        query = state.get("search_query") or state["question"]
        book_id = state.get("book_id") or None
        top_k = config.RAG_TOP_K_BOOK if book_id else config.RAG_TOP_K

        logger.info(
            "ChromaDB retrieval started (query_len=%d, k=%d, book_id=%s)",
            len(query),
            top_k,
            book_id or "ALL",
        )
        docs = vs_similarity_search(query, k=top_k, book_id=book_id, store_override=vectorstore)

        state["retrieved_docs"] = docs

        sources: list[str] = []
        citations: list[dict] = []
        seen_citation_keys: set[tuple] = set()

        for doc in docs:
            meta = getattr(doc, "metadata", None) or {}
            doc_book_id = meta.get("book_id") or ""
            book_title = meta.get("book_title") or "Unknown"
            page = meta.get("page")
            label = _format_source_label(doc)

            if label not in sources:
                sources.append(label)

            cite_key = (doc_book_id, book_title, page)
            if cite_key not in seen_citation_keys:
                seen_citation_keys.add(cite_key)
                citations.append(
                    {
                        "book_id": doc_book_id,
                        "book_title": book_title,
                        "page": page,
                        "snippet": _build_snippet(getattr(doc, "page_content", "") or ""),
                    }
                )

        state["sources"] = sources
        state["citations"] = citations
        logger.info(
            "[retrieve] Found %d chunks (unique_sources=%d)",
            len(docs),
            len(sources),
        )
        return state

    def generate_answer(state: AgentState) -> AgentState:
        question = state["question"]
        selected_title = state.get("selected_book_title")
        history = _normalize_history(state.get("history"))

        if state.get("needs_retrieval"):
            docs = state.get("retrieved_docs") or []
            if not docs:
                logger.info("Context construction: 0 chunks retrieved; returning honest empty-context response.")
                if selected_title:
                    state["answer"] = (
                        f"I couldn't find relevant passages in **{selected_title}** for your question. "
                        "Try rephrasing your query or switching to **All Books**."
                    )
                else:
                    state["answer"] = (
                        "I couldn't find any relevant passages in the uploaded library books. "
                        "Please upload a relevant academic PDF or rephrase your question."
                    )
                state["sources"] = []
                state["citations"] = []
                return state

            context_blocks = []
            for doc in docs:
                label = _format_source_label(doc)
                content_text = getattr(doc, "page_content", None) or ""
                context_blocks.append(f"[{label}]\n{content_text}")
            context = "\n\n---\n\n".join(context_blocks)
            logger.info(
                "Context constructed (chunks=%d, context_chars=%d)",
                len(context_blocks),
                len(context),
            )

            scope_instruction = (
                f"You are answering strictly from the selected book: '{selected_title}'. "
                if selected_title
                else "You may synthesize and compare information across multiple retrieved books when relevant. "
            )

            messages = [
                SystemMessage(
                    content=(
                        "You are Libra AI, an intelligent academic research library assistant. "
                        f"{scope_instruction}"
                        "Answer the student's question using ONLY the provided textbook excerpts.\n\n"
                        "Formatting & Grounding Rules:\n"
                        "- Format your response in clean, readable Markdown (headings ##/###, bullet/numbered lists, "
                        "**bold** key terms, tables, and fenced code blocks where appropriate).\n"
                        "- Cite the exact book title and page number inline (e.g., `(Book Title, p. 12)`).\n"
                        "- Never invent facts, page numbers, or citations.\n"
                        '- If the provided excerpts do not contain enough information to answer, reply clearly: '
                        '"I couldn\'t find this in the provided textbooks."'
                    )
                )
            ]
            for turn in history:
                if turn["role"] == "user":
                    messages.append(HumanMessage(content=turn["content"]))
                else:
                    messages.append(AIMessage(content=turn["content"]))
            messages.append(HumanMessage(content=f"Context:\n{context}\n\nQuestion: {question}"))
        else:
            state["sources"] = []
            state["citations"] = []
            logger.info("Context construction skipped (direct response path).")
            messages = [
                SystemMessage(
                    content=(
                        "You are Libra AI, a helpful academic research library assistant. "
                        "Respond concisely, politely, and in clean Markdown."
                    )
                )
            ]
            for turn in history:
                if turn["role"] == "user":
                    messages.append(HumanMessage(content=turn["content"]))
                else:
                    messages.append(AIMessage(content=turn["content"]))
            messages.append(HumanMessage(content=question))

        response = _invoke_llm(_resolve_llm(), messages, stage="generate")
        answer_text = _extract_text_content(response.content).strip()
        state["answer"] = answer_text

        if "couldn't find this in the provided textbooks" in answer_text.lower():
            logger.info("Answer indicates topic not found in context; clearing sources and citations.")
            state["sources"] = []
            state["citations"] = []

        return state

    def should_retrieve(state: AgentState) -> str:
        return "retrieve" if state["needs_retrieval"] else "generate"

    workflow = StateGraph(AgentState)
    workflow.add_node("decide", decide_retrieval)
    workflow.add_node("retrieve", retrieve_documents)
    workflow.add_node("generate", generate_answer)

    workflow.set_entry_point("decide")
    workflow.add_conditional_edges(
        "decide",
        should_retrieve,
        {"retrieve": "retrieve", "generate": "generate"},
    )
    workflow.add_edge("retrieve", "generate")
    workflow.add_edge("generate", END)

    return workflow.compile()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    graph_app = build_graph()
    test_questions = [
        "Hi, how are you?",
        "tell me about project",
    ]
    for q in test_questions:
        print(f"\n{'=' * 50}")
        print(f"Q: {q}")
        res = graph_app.invoke({"question": q})
        print(f"A: {res['answer']}")
        print(f"Sources: {res.get('sources', [])}")
