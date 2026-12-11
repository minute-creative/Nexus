"""Batch file processor — runs a prompt template over multiple files using the loaded model."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal, QThread


SUPPORTED_EXTENSIONS = {
    ".txt", ".md", ".py", ".js", ".ts", ".json", ".yaml", ".yml",
    ".csv", ".html", ".css", ".xml", ".toml", ".ini", ".cfg", ".log",
    ".rst", ".tex", ".sql", ".sh", ".bat",
}

_PLACEHOLDER_HELP = (
    "Use {filename} for the file name, {content} for file contents.\n"
    "Example: Summarise this file in 3 bullet points:\n\n{content}"
)


class BatchWorker(QThread):
    """Processes files one at a time, emitting progress and results."""

    progress = Signal(int, int, str)   # current, total, filename
    result_ready = Signal(str, str)    # filename, response
    file_error = Signal(str, str)      # filename, error message
    finished = Signal()

    def __init__(self, model_manager, files: list, template: str,
                 max_tokens: int = 512, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._files = files
        self._template = template
        self._max_tokens = max_tokens
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        total = len(self._files)
        gen = {
            "max_tokens": self._max_tokens,
            "temperature": 0.3,
            "top_p": 0.9,
            "top_k": 40,
            "repeat_penalty": 1.1,
        }
        for i, path in enumerate(self._files):
            if self._stop:
                break
            self.progress.emit(i + 1, total, path.name)
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
                prompt_text = (
                    self._template
                    .replace("{filename}", path.name)
                    .replace("{content}", content[:8000])
                )
                messages = [{"role": "user", "content": prompt_text}]
                response = self._mm.complete(messages, gen)
                self.result_ready.emit(path.name, response.strip())
            except Exception as exc:
                self.file_error.emit(path.name, str(exc))
        self.finished.emit()
