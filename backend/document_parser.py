"""Document parser: extract plain text from PDF, DOCX, TXT, MD, code files."""

from __future__ import annotations

import mimetypes
import re
from pathlib import Path


def parse_file(path: Path) -> str:
    """Return plain text from *path*. Returns empty string on failure."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            return _parse_pdf(path)
        elif suffix in (".docx", ".doc"):
            return _parse_docx(path)
        elif suffix in (".txt", ".md", ".rst", ".csv", ".log"):
            return path.read_text(encoding="utf-8", errors="replace")
        elif suffix in (
            ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp",
            ".h", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".kt",
            ".sh", ".bat", ".ps1", ".yaml", ".yml", ".toml", ".json",
            ".html", ".css", ".sql",
        ):
            return path.read_text(encoding="utf-8", errors="replace")
        else:
            # Try as plain text
            return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _parse_pdf(path: Path) -> str:
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        return "\n\n".join(
            page.extract_text() or "" for page in reader.pages
        ).strip()
    except ImportError:
        pass
    try:
        import pdfminer.high_level as pdfminer
        return pdfminer.extract_text(str(path))
    except ImportError:
        return ""


def _parse_docx(path: Path) -> str:
    try:
        import docx
        doc = docx.Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs if p.text)
    except ImportError:
        return ""


def is_indexable(path: Path) -> bool:
    """Return True for file types worth indexing."""
    suffix = path.suffix.lower()
    return suffix in {
        ".pdf", ".docx", ".doc", ".txt", ".md", ".rst",
        ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp",
        ".h", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".kt",
        ".sh", ".bat", ".yaml", ".yml", ".toml", ".json",
        ".html", ".css", ".sql", ".csv", ".log",
    }


def chunk_text(text: str, chunk_size: int = 150, overlap: int = 30) -> list[str]:
    """Split *text* into overlapping pieces of *chunk_size* words, keeping its lines.

    150 words fit in the 256 tokens that the meaning-search model reads. Text without
    spaces, such as Chinese or encoded data, is counted in pieces of 12 characters.
    """
    words = [m.span() for m in re.finditer(r"\S{1,12}", text)]
    chunks = []
    for i in range(0, len(words), chunk_size - overlap):
        last = min(i + chunk_size, len(words))
        chunks.append(text[words[i][0]:words[last - 1][1]])
        if last == len(words):
            break
    return chunks
