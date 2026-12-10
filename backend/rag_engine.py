"""RAG (Retrieval-Augmented Generation) engine.

Retrieves relevant document chunks and builds a context-enriched prompt.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from backend.document_indexer import DocumentIndexer


class RAGEngine:
    """Wrap a DocumentIndexer to build RAG context for the model."""

    MAX_CONTEXT_CHARS = 3000

    def __init__(self, indexer: DocumentIndexer):
        self._indexer = indexer

    def get_context(self, query: str, top_k: int = 5) -> str:
        """Return a formatted context string to prepend to the system prompt."""
        results = self._indexer.search(query, top_k=top_k)
        if not results:
            return ""

        parts = ["Relevant document excerpts:\n"]
        total = 0
        for r in results:
            fname = r.get("file_name", "unknown")
            chunk = r.get("chunk_text", "")
            score = r.get("score", 0.0)
            if score < 0.1:
                continue
            entry = f"[{fname}]\n{chunk}\n"
            if total + len(entry) > self.MAX_CONTEXT_CHARS:
                break
            parts.append(entry)
            total += len(entry)

        if len(parts) == 1:
            return ""
        return "\n".join(parts)

    def build_messages(self, user_query: str, existing_messages: list[dict],
                       top_k: int = 5) -> list[dict]:
        """Inject RAG context into the message list as a system message."""
        context = self.get_context(user_query, top_k=top_k)
        if not context:
            return existing_messages

        # Insert a system message just before the last user message
        result = list(existing_messages)
        rag_msg = {"role": "system", "content": context}
        # Find position of last user message
        for i in range(len(result) - 1, -1, -1):
            if result[i].get("role") == "user":
                result.insert(i, rag_msg)
                return result
        result.insert(0, rag_msg)
        return result

    def search(self, query: str, top_k: int = 10) -> list[dict]:
        """Direct search, e.g. for the file chat panel."""
        return self._indexer.search(query, top_k=top_k)
