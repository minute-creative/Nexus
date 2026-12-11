"""In-app model marketplace — browse HuggingFace models, one-click download."""
from __future__ import annotations

import json
import threading
from typing import Any

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QScrollArea, QFrame, QProgressBar,
    QMessageBox, QSizePolicy,
)

# Categories mapping to HF search tags
_CATEGORIES = {
    "All": "",
    "Coding": "code",
    "Chat / General": "chat",
    "Reasoning": "reasoning",
    "Writing": "writing",
    "Small (≤4B)": "small",
    "Medium (4–13B)": "medium",
    "Large (13B+)": "large",
}

# Curated list of well-known GGUF models when HF search is unavailable
_CURATED: list[dict] = [
    {"name": "Qwen2.5-Coder-7B-Instruct-GGUF", "repo": "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF",
     "desc": "Best-in-class 7B coding model. Fast on 8GB RAM.", "tags": ["code"], "size_gb": 4.5},
    {"name": "Mistral-7B-Instruct-v0.3-GGUF", "repo": "MaziyarPanahi/Mistral-7B-Instruct-v0.3-GGUF",
     "desc": "Fast, capable 7B chat model. Great all-rounder.", "tags": ["chat"], "size_gb": 4.1},
    {"name": "Meta-Llama-3.1-8B-Instruct-GGUF", "repo": "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF",
     "desc": "Meta's flagship 8B model. Best reasoning at this size.", "tags": ["chat", "reasoning"], "size_gb": 4.9},
    {"name": "Phi-3.5-mini-instruct-GGUF", "repo": "bartowski/Phi-3.5-mini-instruct-GGUF",
     "desc": "Microsoft 3.8B model — excellent for limited RAM.", "tags": ["chat", "small"], "size_gb": 2.2},
    {"name": "DeepSeek-Coder-V2-Lite-Instruct-GGUF", "repo": "bartowski/DeepSeek-Coder-V2-Lite-Instruct-GGUF",
     "desc": "16B MoE coding model, runs like a 2.4B.", "tags": ["code"], "size_gb": 8.9},
    {"name": "Gemma-2-9b-it-GGUF", "repo": "bartowski/gemma-2-9b-it-GGUF",
     "desc": "Google Gemma 2 9B — strong writing and reasoning.", "tags": ["chat", "writing"], "size_gb": 5.4},
    {"name": "Llama-3.2-3B-Instruct-GGUF", "repo": "bartowski/Llama-3.2-3B-Instruct-GGUF",
     "desc": "Tiny but punchy 3B from Meta. Runs on any machine.", "tags": ["chat", "small"], "size_gb": 1.8},
    {"name": "Qwen2.5-72B-Instruct-GGUF", "repo": "bartowski/Qwen2.5-72B-Instruct-GGUF",
     "desc": "72B powerhouse — needs 48GB+ RAM.", "tags": ["chat", "reasoning", "large"], "size_gb": 43.0},
    {"name": "Yi-1.5-34B-Chat-GGUF", "repo": "bartowski/Yi-1.5-34B-Chat-GGUF",
     "desc": "34B bilingual model, strong at long context.", "tags": ["chat", "medium"], "size_gb": 19.5},
    {"name": "Nous-Hermes-2-Mistral-7B-DPO-GGUF", "repo": "NousResearch/Nous-Hermes-2-Mistral-7B-DPO-GGUF",
     "desc": "Instruction-tuned 7B with DPO. Excellent for agents.", "tags": ["chat"], "size_gb": 4.1},
]


class _ModelCard(QFrame):
    download_requested = Signal(str, str)   # repo, name

    def __init__(self, model: dict, parent=None):
        super().__init__(parent)
        self._model = model
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet(
            "QFrame { background: #18181b; border: 1px solid #3f3f46; border-radius: 8px; }"
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(4)

        name_lbl = QLabel(model["name"])
        name_lbl.setStyleSheet("font-weight: bold; color: #f4f4f5; font-size: 13px;")
        name_lbl.setWordWrap(True)
        layout.addWidget(name_lbl)

        desc_lbl = QLabel(model.get("desc", ""))
        desc_lbl.setStyleSheet("color: #a1a1aa; font-size: 12px;")
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        bottom = QHBoxLayout()
        tags = model.get("tags", [])
        tag_str = "  ".join(f"#{t}" for t in tags)
        tag_lbl = QLabel(tag_str)
        tag_lbl.setStyleSheet("color: #71717a; font-size: 11px;")
        bottom.addWidget(tag_lbl)

        size_gb = model.get("size_gb", 0)
        if size_gb:
            size_lbl = QLabel(f"{size_gb:.1f} GB")
            size_lbl.setStyleSheet("color: #52525b; font-size: 11px;")
            bottom.addWidget(size_lbl)

        bottom.addStretch()
        dl_btn = QPushButton("Download")
        dl_btn.setFixedWidth(90)
        dl_btn.setStyleSheet(
            "QPushButton { background: #2563eb; color: white; border-radius: 5px; padding: 4px 8px; }"
            "QPushButton:hover { background: #1d4ed8; }"
        )
        dl_btn.clicked.connect(
            lambda: self.download_requested.emit(model["repo"], model["name"])
        )
        bottom.addWidget(dl_btn)
        layout.addLayout(bottom)


class ModelMarketplace(QWidget):
    """Browse and download GGUF models."""

    download_started = Signal(str, str)   # repo, name — connect to ModelDownloader

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all_models: list[dict] = list(_CURATED)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        # Header
        header = QLabel("Model Marketplace")
        header.setStyleSheet("font-size: 16px; font-weight: bold; color: #f4f4f5;")
        layout.addWidget(header)

        sub = QLabel("Browse and download GGUF models from HuggingFace")
        sub.setStyleSheet("color: #71717a; font-size: 12px;")
        layout.addWidget(sub)

        # Search + filter row
        row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search models…")
        self._search.textChanged.connect(self._refresh)
        row.addWidget(self._search, 3)

        self._cat = QComboBox()
        for c in _CATEGORIES:
            self._cat.addItem(c)
        self._cat.currentTextChanged.connect(self._refresh)
        row.addWidget(self._cat, 1)

        layout.addLayout(row)

        # Scroll area for cards
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; }")
        self._cards_widget = QWidget()
        self._cards_layout = QVBoxLayout(self._cards_widget)
        self._cards_layout.setSpacing(8)
        self._cards_layout.addStretch()
        scroll.setWidget(self._cards_widget)
        layout.addWidget(scroll)

        self._refresh()

    def _refresh(self):
        query = self._search.text().lower()
        cat_key = self._cat.currentText()
        cat_tag = _CATEGORIES.get(cat_key, "")

        filtered = []
        for m in self._all_models:
            if query and query not in m["name"].lower() and query not in m.get("desc", "").lower():
                continue
            if cat_tag and cat_tag not in m.get("tags", []):
                continue
            filtered.append(m)

        # Remove old cards (keep the stretch at end)
        while self._cards_layout.count() > 1:
            item = self._cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for model in filtered:
            card = _ModelCard(model)
            card.download_requested.connect(self._on_download)
            self._cards_layout.insertWidget(self._cards_layout.count() - 1, card)

    def _on_download(self, repo: str, name: str):
        self.download_started.emit(repo, name)
