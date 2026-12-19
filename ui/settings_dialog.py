"""Settings dialog with progressive Simple/Advanced disclosure."""
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from backend import embedding_engine
from backend.model_downloader import DownloadWorker
from config.settings_manager import MCP_PRESETS
from ui.changelog_panel import ChangelogPanel, FoldersPanel
from ui.privacy_panel import PrivacyPanel
from ui.voice_panel import VoicePanel
from ui.theme import ACCENT_PRESETS as THEME_PRESETS


class _HwDetectWorker(QThread):
    done = Signal(object, str)
    error = Signal(str)

    def run(self):
        try:
            from backend.hardware_detector import detect_system, system_summary
            hw = detect_system()
            self.done.emit(hw, system_summary(hw))
        except Exception as e:
            self.error.emit(str(e))


class _AutoTuneWorker(QThread):
    done = Signal(object)
    error = Signal(str)

    def __init__(self, model_name: str, model_path: str, parent=None):
        super().__init__(parent)
        self._model_name = model_name
        self._model_path = model_path

    def run(self):
        try:
            from backend.auto_tuner import auto_tune
            from backend.hardware_detector import detect_system
            hw = detect_system()
            res = auto_tune(hw, model_name=self._model_name, model_path=self._model_path)
            self.done.emit(res)
        except Exception as e:
            self.error.emit(str(e))


class _ModelHashWorker(QThread):
    done = Signal(str, str)  # path, short_sha256

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self._path = path

    def run(self):
        import hashlib
        try:
            h = hashlib.sha256()
            with open(self._path, "rb") as f:
                while chunk := f.read(1024 * 1024):
                    h.update(chunk)
            self.done.emit(self._path, h.hexdigest()[:12])
        except Exception:
            self.done.emit(self._path, "unavailable")


class _EndpointTestWorker(QThread):
    done = Signal(str, bool)

    def __init__(self, port: int, api_key: str, parent=None):
        super().__init__(parent)
        self._port = port
        self._api_key = api_key

    def run(self):
        import time
        import httpx

        url = f"http://127.0.0.1:{self._port}/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        payload = {
            "model": "nexus-local",
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 8,
            "stream": False,
        }
        t0 = time.monotonic()
        try:
            r = httpx.post(url, json=payload, headers=headers, timeout=10.0)
            ms = int((time.monotonic() - t0) * 1000)
            if r.status_code == 200:
                self.done.emit(f"OK ({ms} ms)", True)
            elif r.status_code == 503:
                self.done.emit(f"Server reachable ({ms} ms), but no model loaded (503).", False)
            elif r.status_code in (401, 403):
                self.done.emit(f"Auth error ({r.status_code}) — check API key.", False)
            else:
                self.done.emit(f"HTTP {r.status_code}: {r.text[:80]}", False)
        except httpx.ConnectError:
            self.done.emit("Server not running", False)
        except Exception as e:
            self.done.emit(f"Error: {e}", False)


class MCPServerEditor(QDialog):
    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MCP Server")
        self.setMinimumWidth(480)
        self._config = config or {}
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Load preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.setAccessibleName("MCP preset selector")
        self.preset_combo.addItem("-- choose --")
        for name in MCP_PRESETS:
            self.preset_combo.addItem(name)
        self.preset_combo.currentTextChanged.connect(self._load_preset)
        preset_row.addWidget(self.preset_combo)
        preset_row.addStretch()
        layout.addLayout(preset_row)

        form = QFormLayout()
        form.setSpacing(8)

        self.name_edit = QLineEdit(self._config.get("name", ""))
        self.name_edit.setAccessibleName("Server name")
        form.addRow("Name:", self.name_edit)

        self.transport_combo = QComboBox()
        self.transport_combo.setAccessibleName("Transport type")
        self.transport_combo.addItems(["stdio", "sse"])
        idx = self.transport_combo.findText(self._config.get("transport", "stdio"))
        self.transport_combo.setCurrentIndex(max(0, idx))
        self.transport_combo.currentTextChanged.connect(self._on_transport_change)
        form.addRow("Transport:", self.transport_combo)

        self.command_edit = QLineEdit(self._config.get("command", ""))
        form.addRow("Command:", self.command_edit)

        self.args_edit = QLineEdit(" ".join(self._config.get("args", [])))
        self.args_edit.setPlaceholderText("space-separated args")
        form.addRow("Args:", self.args_edit)

        self.url_edit = QLineEdit(self._config.get("url", ""))
        form.addRow("URL (SSE):", self.url_edit)

        self.env_edit = QLineEdit()
        env = self._config.get("env", {})
        self.env_edit.setText("; ".join(f"{k}={v}" for k, v in env.items()))
        self.env_edit.setPlaceholderText("KEY=val; KEY2=val2")
        form.addRow("Env vars:", self.env_edit)

        self.headers_edit = QLineEdit()
        headers = self._config.get("headers", {})
        self.headers_edit.setText("; ".join(f"{k}={v}" for k, v in headers.items()))
        self.headers_edit.setPlaceholderText("Header=value; Header2=value2")
        form.addRow("Headers (SSE):", self.headers_edit)

        layout.addLayout(form)
        self._on_transport_change(self.transport_combo.currentText())

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _on_transport_change(self, t: str):
        is_stdio = t == "stdio"
        self.command_edit.setEnabled(is_stdio)
        self.args_edit.setEnabled(is_stdio)
        self.url_edit.setEnabled(not is_stdio)
        self.headers_edit.setEnabled(not is_stdio)
        self.env_edit.setEnabled(is_stdio)

    def _load_preset(self, name: str):
        if name in MCP_PRESETS:
            p = MCP_PRESETS[name]
            self.name_edit.setText(p.get("name", ""))
            transport = p.get("transport", "stdio")
            idx = self.transport_combo.findText(transport)
            self.transport_combo.setCurrentIndex(max(0, idx))
            self.command_edit.setText(p.get("command", ""))
            self.args_edit.setText(" ".join(p.get("args", [])))
            self.url_edit.setText(p.get("url", ""))
            env = p.get("env", {})
            self.env_edit.setText("; ".join(f"{k}={v}" for k, v in env.items()))
            headers = p.get("headers", {})
            self.headers_edit.setText("; ".join(f"{k}={v}" for k, v in headers.items()))

    def get_config(self) -> dict:
        cfg = {
            "name": self.name_edit.text().strip(),
            "transport": self.transport_combo.currentText(),
        }
        if cfg["transport"] == "stdio":
            cfg["command"] = self.command_edit.text().strip()
            args_text = self.args_edit.text().strip()
            cfg["args"] = args_text.split() if args_text else []
            env_text = self.env_edit.text().strip()
            cfg["env"] = {}
            if env_text:
                for part in env_text.split(";"):
                    if "=" in part:
                        k, _, v = part.strip().partition("=")
                        cfg["env"][k.strip()] = v.strip()
        else:
            cfg["url"] = self.url_edit.text().strip()
            headers_text = self.headers_edit.text().strip()
            cfg["headers"] = {}
            if headers_text:
                for part in headers_text.split(";"):
                    if "=" in part:
                        k, _, v = part.strip().partition("=")
                        cfg["headers"][k.strip()] = v.strip()
        return cfg


# The left-hand list. Every name is the title of a page in SettingsDialog.tabs.
_SECTIONS = (
    ("Everyday", ("Model", "Appearance", "Memory", "Files", "File Search", "Voice", "Persona", "Privacy")),
    ("System", ("Hardware", "MCP", "Agent", "Agent Changes", "API Server", "Sync", "Audit Log", "License")),
)


class SettingsDialog(QDialog):
    accent_changed = Signal(str)
    theme_changed = Signal(str)
    font_size_changed = Signal(int)
    simple_mode_changed = Signal(bool)
    model_loaded = Signal()
    model_unloaded = Signal()
    api_server_toggled = Signal(bool, int)
    mcp_connect_requested = Signal(dict)
    mcp_disconnect_requested = Signal(str)
    file_query_requested = Signal(str, list)

    def __init__(
        self,
        model_manager,
        settings_manager,
        context_manager,
        parent=None,
        memory_vault=None,
        sync_manager=None,
        doc_indexer=None,
        rag_engine=None,
        agent_runner=None,
        auto_manager=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(760, 560)
        self.resize(960, 680)
        self._mm = model_manager
        self._sm = settings_manager
        self._ctxm = context_manager
        self._memory_vault = memory_vault
        self._sync_manager = sync_manager
        self._doc_indexer = doc_indexer
        self._rag_engine = rag_engine
        self._agent_runner = agent_runner
        self._auto_manager = auto_manager
        self._load_worker = None
        self._hw_worker = None
        self._tune_worker = None
        self._search_worker = None
        self._hash_worker = None
        self._test_worker = None
        self._pinned_hashes: dict[str, str] = {}
        self._adv_tabs = {"API Server", "Sync", "Audit Log", "Agent", "License"}
        self._setup_ui()

    def _sm_bool(self, key: str, default: bool) -> bool:
        val = self._sm.get(key, default)
        return val if isinstance(val, bool) else default

    def _sm_int(self, key: str, default: int) -> int:
        val = self._sm.get(key, default)
        return val if isinstance(val, int) and not isinstance(val, bool) else default

    def _sm_float(self, key: str, default: float) -> float:
        val = self._sm.get(key, default)
        return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else default

    def _sm_str(self, key: str, default: str) -> str:
        val = self._sm.get(key, default)
        return val if isinstance(val, str) else default

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        # Progressive-disclosure header bar
        mode_bar = QFrame()
        mode_bar.setProperty("class", "side-dock-header")
        mb = QHBoxLayout(mode_bar)
        mb.setContentsMargins(16, 10, 16, 10)
        mb.setSpacing(10)

        self.simple_mode_check = QCheckBox("Simple Mode")
        self.simple_mode_check.setAccessibleName("Toggle simple settings mode")
        is_simple = self._sm_bool("ui.simple_mode", True)
        self.simple_mode_check.setChecked(is_simple)
        self.simple_mode_check.toggled.connect(self._on_simple_mode_toggled)
        mb.addWidget(self.simple_mode_check)

        mode_hint = QLabel(
            "Hides technical AI & developer controls. Uncheck anytime for full control."
        )
        mode_hint.setProperty("class", "muted")
        mb.addWidget(mode_hint, 1)
        layout.addWidget(mode_bar)

        body = QHBoxLayout()
        body.setSpacing(0)
        self._section_list = QListWidget()
        self._section_list.setProperty("class", "section-list")
        self._section_list.setAccessibleName("Settings sections")
        self._section_list.setFixedWidth(180)
        self._section_list.currentItemChanged.connect(self._on_section_chosen)
        body.addWidget(self._section_list)
        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()
        self.tabs.currentChanged.connect(self._show_current_section)
        body.addWidget(self.tabs, 1)
        layout.addLayout(body, 1)

        self._build_model_tab()
        self._build_api_tab()
        self._build_mcp_tab()
        self._build_appearance_tab()
        self._build_system_tab()
        self._build_memory_tab()
        self._build_sync_tab()
        self._build_files_tab()
        self._build_agent_tab()
        self._build_persona_tab()
        self._build_license_tab()

        for heading, names in _SECTIONS:
            item = QListWidgetItem(heading)
            item.setFlags(Qt.NoItemFlags)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            self._section_list.addItem(item)
            self._section_list.addItems(names)
        self._apply_simple_mode(is_simple)
        self._show_current_section()

        btn_wrap = QWidget()
        bw = QHBoxLayout(btn_wrap)
        bw.setContentsMargins(16, 8, 16, 12)
        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btns.rejected.connect(self.reject)
        bw.addWidget(btns)
        layout.addWidget(btn_wrap)

    def select_tab(self, name: str):
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i).lower() == name.lower():
                if not self.tabs.isTabVisible(i):
                    self.simple_mode_check.setChecked(False)
                self.tabs.setCurrentIndex(i)
                break

    def _on_simple_mode_toggled(self, simple: bool):
        self._sm.set("ui.simple_mode", simple)
        self._apply_simple_mode(simple)
        self.simple_mode_changed.emit(simple)

    def _apply_simple_mode(self, simple: bool):
        show_adv = not simple
        self._model_adv_group.setVisible(show_adv)
        self._hw_adv_group.setVisible(show_adv)
        for i in range(self.tabs.count()):
            tab_name = self.tabs.tabText(i)
            visible = True if show_adv else (tab_name not in self._adv_tabs)
            self.tabs.setTabVisible(i, visible)
            for item in self._section_list.findItems(tab_name, Qt.MatchExactly):
                item.setHidden(not visible)

    def _on_section_chosen(self, item):
        if item:
            self.select_tab(item.text())

    def _show_current_section(self, _index: int = 0):
        items = self._section_list.findItems(self.tabs.tabText(self.tabs.currentIndex()), Qt.MatchExactly)
        if items:
            self._section_list.setCurrentItem(items[0])

    def _build_model_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        file_grp = QGroupBox("AI Model File")
        fl = QVBoxLayout(file_grp)
        file_row = QHBoxLayout()
        self.model_path_edit = QLineEdit(self._sm_str("model.path", ""))
        self.model_path_edit.setPlaceholderText("Select an AI model (.gguf) file...")
        self.model_path_edit.setAccessibleName("AI model file path")
        file_row.addWidget(self.model_path_edit)
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_model)
        file_row.addWidget(btn_browse)
        fl.addLayout(file_row)

        btn_row = QHBoxLayout()
        self.btn_load = QPushButton("Load Model")
        self.btn_load.setProperty("class", "primary")
        self.btn_load.setAccessibleName("Load selected AI model")
        self.btn_load.clicked.connect(self._load_model)
        btn_row.addWidget(self.btn_load)
        self.btn_unload = QPushButton("Unload")
        self.btn_unload.clicked.connect(self._unload_model)
        btn_row.addWidget(self.btn_unload)
        btn_row.addStretch()
        fl.addLayout(btn_row)

        loaded = bool(self._mm and self._mm.is_loaded())
        self.model_status = QLabel("Status: " + ("Ready" if loaded else "No model loaded"))
        self.model_status.setProperty("class", "status-ok" if loaded else "muted")
        fl.addWidget(self.model_status)

        self.model_pin_lbl = QLabel("Pinned identity: none selected")
        self.model_pin_lbl.setProperty("class", "mono")
        self.model_pin_lbl.setWordWrap(True)
        fl.addWidget(self.model_pin_lbl)
        self._refresh_model_hash()
        self.model_path_edit.textChanged.connect(lambda _t: self._refresh_model_hash())
        layout.addWidget(file_grp)

        mem_grp = QGroupBox("Speed && Memory Balance")
        ml = QFormLayout(mem_grp)
        self.memory_combo = QComboBox()
        self.memory_combo.setAccessibleName("Memory usage preset")
        self.memory_combo.addItems([
            "Fastest (keep full model in RAM)",
            "Balanced (recommended — RAM + SSD)",
            "Low Memory (stream from SSD)",
        ])
        mode_map = {"full_ram": 0, "ram_ssd": 1, "ssd_only": 2}
        self.memory_combo.setCurrentIndex(mode_map.get(self._sm_str("model.memory_mode", "ram_ssd"), 1))
        ml.addRow("Preset:", self.memory_combo)
        layout.addWidget(mem_grp)

        # Power-user parameters (collapsed when Simple Mode is on)
        self._model_adv_group = QWidget()
        adv_l = QVBoxLayout(self._model_adv_group)
        adv_l.setContentsMargins(0, 0, 0, 0)
        adv_l.setSpacing(12)

        param_grp = QGroupBox("Context && Compute Parameters")
        pl = QFormLayout(param_grp)

        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(512, 131072)
        self.ctx_spin.setSingleStep(512)
        self.ctx_spin.setValue(self._sm_int("model.n_ctx", 8192))
        pl.addRow("Context size (n_ctx):", self.ctx_spin)

        self.threads_spin = QSpinBox()
        self.threads_spin.setRange(1, 64)
        self.threads_spin.setValue(self._sm_int("model.n_threads", 4))
        pl.addRow("CPU threads (n_threads):", self.threads_spin)

        self.gpu_spin = QSpinBox()
        self.gpu_spin.setRange(0, 128)
        self.gpu_spin.setValue(self._sm_int("model.n_gpu_layers", 0))
        pl.addRow("GPU layers (n_gpu_layers):", self.gpu_spin)
        adv_l.addWidget(param_grp)

        gen_grp = QGroupBox("Sampling && Generation")
        gl = QFormLayout(gen_grp)

        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setValue(self._sm_float("model.temperature", 0.7))
        gl.addRow("Temperature:", self.temp_spin)

        self.topp_spin = QDoubleSpinBox()
        self.topp_spin.setRange(0.0, 1.0)
        self.topp_spin.setSingleStep(0.05)
        self.topp_spin.setValue(self._sm_float("model.top_p", 0.9))
        gl.addRow("Top-P:", self.topp_spin)

        self.topk_spin = QSpinBox()
        self.topk_spin.setRange(1, 200)
        self.topk_spin.setValue(self._sm_int("model.top_k", 40))
        gl.addRow("Top-K:", self.topk_spin)

        self.repeat_spin = QDoubleSpinBox()
        self.repeat_spin.setRange(1.0, 2.0)
        self.repeat_spin.setSingleStep(0.05)
        self.repeat_spin.setValue(self._sm_float("model.repeat_penalty", 1.1))
        gl.addRow("Repeat penalty:", self.repeat_spin)

        self.maxtok_spin = QSpinBox()
        self.maxtok_spin.setRange(64, 32768)
        self.maxtok_spin.setSingleStep(256)
        self.maxtok_spin.setValue(self._sm_int("model.max_tokens", 2048))
        gl.addRow("Max reply tokens:", self.maxtok_spin)
        adv_l.addWidget(gen_grp)

        btn_save = QPushButton("Save Generation Settings")
        btn_save.setProperty("class", "primary")
        btn_save.clicked.connect(self._save_model_settings)
        adv_l.addWidget(btn_save)
        layout.addWidget(self._model_adv_group)

        layout.addStretch()
        scroll.setWidget(w)
        self.tabs.addTab(scroll, "Model")

    def _browse_model(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Model", "", "AI Model Files (*.gguf);;All Files (*)"
        )
        if path:
            self.model_path_edit.setText(path)

    def _set_model_status(self, text: str, status_class: str):
        self.model_status.setText(text)
        self.model_status.setProperty("class", status_class)
        self.model_status.style().unpolish(self.model_status)
        self.model_status.style().polish(self.model_status)

    def _load_model(self):
        path = self.model_path_edit.text().strip()
        if not path:
            return
        mode_map = {0: "full_ram", 1: "ram_ssd", 2: "ssd_only"}
        mem_mode = mode_map.get(self.memory_combo.currentIndex(), "ram_ssd")
        # Off when the whole model is on the GPU, or it would be held in memory twice.
        use_mmap = mem_mode in ("ram_ssd", "ssd_only") and self._sm_bool("model.use_mmap", True)
        use_mlock = mem_mode == "full_ram"

        self._sm.set("model.path", path)
        if self.ctx_spin.value() != self._sm_int("model.n_ctx", self.ctx_spin.value()):
            # A size chosen by hand is kept the next time the app tunes itself.
            self._sm.set("model.auto_ctx", False)
        self._sm.set("model.n_ctx", self.ctx_spin.value())
        self._sm.set("model.n_threads", self.threads_spin.value())
        self._sm.set("model.n_gpu_layers", self.gpu_spin.value())
        self._sm.set("model.memory_mode", mem_mode)

        load_async = getattr(self._mm, "load_async", None)
        if callable(load_async):
            worker = load_async(
                path,
                n_ctx=self.ctx_spin.value(),
                n_threads=self.threads_spin.value(),
                n_gpu_layers=self.gpu_spin.value(),
                n_batch=self._sm_int("model.n_batch", 512),
                n_threads_batch=self._sm_int("model.n_threads_batch", 0),
                use_mmap=use_mmap,
                use_mlock=use_mlock,
                flash_attn=self._sm_bool("model.flash_attn", False),
                type_k=self._sm_int("model.type_k", 1),
                type_v=self._sm_int("model.type_v", 1),
                shared_gpu=self._sm_bool("model.shared_gpu", False),
            )
            if isinstance(worker, QThread):
                self._load_worker = worker
                self.btn_load.setEnabled(False)
                self._set_model_status("Status: Loading model...", "status-info")
                worker.finished.connect(self._on_async_load_done)
                worker.error.connect(self._on_async_load_error)
                worker.start()
                return

        try:
            self._mm.load(
                path,
                n_ctx=self.ctx_spin.value(),
                n_threads=self.threads_spin.value(),
                n_gpu_layers=self.gpu_spin.value(),
                use_mmap=use_mmap,
                use_mlock=use_mlock,
            )
            self._set_model_status("Status: Loaded", "status-ok")
            self.model_loaded.emit()
        except Exception as e:
            self._set_model_status(f"Status: Error - {e}", "status-err")

    def _on_async_load_done(self):
        self.btn_load.setEnabled(True)
        self._set_model_status("Status: Loaded", "status-ok")
        self.model_loaded.emit()

    def _on_async_load_error(self, msg: str):
        self.btn_load.setEnabled(True)
        self._set_model_status(f"Status: Error - {msg}", "status-err")

    def _unload_model(self):
        self._mm.unload()
        self._set_model_status("Status: Not loaded", "muted")
        self.model_unloaded.emit()

    def _save_model_settings(self):
        self._sm.set("model.temperature", self.temp_spin.value())
        self._sm.set("model.top_p", self.topp_spin.value())
        self._sm.set("model.top_k", self.topk_spin.value())
        self._sm.set("model.repeat_penalty", self.repeat_spin.value())
        self._sm.set("model.max_tokens", self.maxtok_spin.value())
        self._set_model_status("Generation settings saved.", "status-ok")

    def _build_api_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        grp = QGroupBox("Local API Server")
        fl = QFormLayout(grp)

        self.api_enabled = QCheckBox("Enable OpenAI-compatible API")
        self.api_enabled.setChecked(self._sm_bool("api_server.enabled", False))
        fl.addRow(self.api_enabled)

        self.api_port = QSpinBox()
        self.api_port.setRange(1024, 65535)
        self.api_port.setValue(self._sm_int("api_server.port", 1234))
        fl.addRow("Port:", self.api_port)

        self.api_key_edit = QLineEdit(self._sm_str("api_server.api_key", ""))
        self.api_key_edit.setPlaceholderText("Leave empty for no auth")
        self.api_key_edit.setEchoMode(QLineEdit.Password)
        fl.addRow("API Key:", self.api_key_edit)
        layout.addWidget(grp)

        self._api_url_lbl = QLabel(f"API base URL: http://localhost:{self.api_port.value()}/v1")
        self._api_url_lbl.setProperty("class", "muted")
        self.api_port.valueChanged.connect(
            lambda p: self._api_url_lbl.setText(f"API base URL: http://localhost:{p}/v1")
        )
        layout.addWidget(self._api_url_lbl)

        test_row = QHBoxLayout()
        self._btn_test_api = QPushButton("Test endpoint")
        self._btn_test_api.clicked.connect(self._test_api_endpoint)
        test_row.addWidget(self._btn_test_api)
        self._api_test_status = QLabel("")
        self._api_test_status.setProperty("class", "muted")
        test_row.addWidget(self._api_test_status, 1)
        layout.addLayout(test_row)

        integ_grp = QGroupBox("Use MiniKeep from other tools")
        il = QHBoxLayout(integ_grp)
        for tool_key, label in [
            ("continue", "Copy Continue.dev"),
            ("obsidian", "Copy Obsidian"),
            ("openwebui", "Copy Open WebUI"),
            ("generic", "Copy Generic"),
        ]:
            btn_cp = QPushButton(label)
            btn_cp.setProperty("class", "chip")
            btn_cp.clicked.connect(lambda _=False, tk=tool_key: self._copy_integration_config(tk))
            il.addWidget(btn_cp)
        layout.addWidget(integ_grp)

        web_grp = QGroupBox("Local Web UI")
        wl = QVBoxLayout(web_grp)
        self.web_lan_enabled = QCheckBox("Allow access from other devices on my network (LAN)")
        self.web_lan_enabled.setChecked(self._sm_bool("web_ui.lan_enabled", False))
        wl.addWidget(self.web_lan_enabled)

        web_note = QLabel(
            "Off: web UI is reachable only from this computer.\n"
            "On: phones/tablets on your Wi-Fi can connect using the API key above."
        )
        web_note.setWordWrap(True)
        web_note.setProperty("class", "muted")
        wl.addWidget(web_note)
        layout.addWidget(web_grp)

        btn_save = QPushButton("Save & Apply Server Settings")
        btn_save.setProperty("class", "primary")
        btn_save.clicked.connect(self._save_api)
        layout.addWidget(btn_save)
        layout.addStretch()

        self.tabs.addTab(w, "API Server")

    def _save_api(self):
        enabled = self.api_enabled.isChecked()
        port = self.api_port.value()
        self._sm.set("api_server.enabled", enabled)
        self._sm.set("api_server.port", port)
        self._sm.set("api_server.api_key", self.api_key_edit.text())
        self._sm.set("web_ui.lan_enabled", self.web_lan_enabled.isChecked())
        self.api_server_toggled.emit(enabled, port)

    def _copy_integration_config(self, tool_key: str):
        import json
        from PySide6.QtWidgets import QApplication

        port = self.api_port.value()
        key = self.api_key_edit.text().strip() or "nexus-local"
        base = f"http://localhost:{port}/v1"
        if tool_key == "continue":
            txt = json.dumps(
                {
                    "models": [
                        {
                            "title": "MiniKeep Local",
                            "provider": "openai",
                            "model": "nexus-local",
                            "apiBase": base,
                            "apiKey": key,
                        }
                    ]
                },
                indent=2,
            )
        elif tool_key == "obsidian":
            txt = f"Base URL: {base}\nModel: nexus-local\nAPI Key: {key}"
        elif tool_key == "openwebui":
            txt = f"OPENAI_API_BASE_URL={base}\nOPENAI_API_KEY={key}"
        else:
            txt = json.dumps({"base_url": base, "api_key": key, "model": "nexus-local"}, indent=2)
        QApplication.clipboard().setText(txt)
        self._api_test_status.setText(f"Copied {tool_key} config to clipboard.")
        self._api_test_status.setProperty("class", "status-ok")
        self._api_test_status.style().unpolish(self._api_test_status)
        self._api_test_status.style().polish(self._api_test_status)

    def _test_api_endpoint(self):
        if self._test_worker and self._test_worker.isRunning():
            return
        self._btn_test_api.setEnabled(False)
        self._api_test_status.setText("Testing...")
        self._test_worker = _EndpointTestWorker(
            self.api_port.value(),
            self.api_key_edit.text().strip(),
            self,
        )
        self._test_worker.done.connect(self._on_api_test_done)
        self._test_worker.start()

    def _on_api_test_done(self, msg: str, ok: bool):
        self._btn_test_api.setEnabled(True)
        self._api_test_status.setText(msg)
        self._api_test_status.setProperty("class", "status-ok" if ok else "status-err")
        self._api_test_status.style().unpolish(self._api_test_status)
        self._api_test_status.style().polish(self._api_test_status)

    def _build_mcp_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 16, 16, 16)

        hint = QLabel(
            "Connect MiniKeep to local folders, GitHub, or other desktop tools via MCP servers."
        )
        hint.setProperty("class", "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.mcp_list = QListWidget()
        self.mcp_list.setAccessibleName("Configured MCP servers")
        layout.addWidget(self.mcp_list, 1)
        self._refresh_mcp_list()

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Add Tool Server")
        btn_add.clicked.connect(self._add_mcp)
        btn_row.addWidget(btn_add)
        btn_connect = QPushButton("Connect")
        btn_connect.setProperty("class", "primary")
        btn_connect.clicked.connect(self._connect_mcp)
        btn_row.addWidget(btn_connect)
        btn_disconnect = QPushButton("Disconnect")
        btn_disconnect.clicked.connect(self._disconnect_mcp)
        btn_row.addWidget(btn_disconnect)
        btn_edit = QPushButton("Edit")
        btn_edit.clicked.connect(self._edit_mcp)
        btn_row.addWidget(btn_edit)
        btn_remove = QPushButton("Remove")
        btn_remove.setProperty("class", "danger")
        btn_remove.clicked.connect(self._remove_mcp)
        btn_row.addWidget(btn_remove)
        layout.addLayout(btn_row)

        self.tabs.addTab(w, "MCP")

    def _refresh_mcp_list(self):
        self.mcp_list.clear()
        servers = self._sm.get("mcp_servers", [])
        if not isinstance(servers, list):
            return
        for s in servers:
            item = QListWidgetItem(f"{s['name']} [{s.get('transport', 'stdio').upper()}]")
            item.setData(Qt.UserRole, s)
            self.mcp_list.addItem(item)

    def _add_mcp(self):
        dlg = MCPServerEditor(parent=self)
        if dlg.exec():
            cfg = dlg.get_config()
            servers = self._sm.get("mcp_servers", [])
            if not isinstance(servers, list):
                servers = []
            servers.append(cfg)
            self._sm.set("mcp_servers", servers)
            self._refresh_mcp_list()

    def _edit_mcp(self):
        item = self.mcp_list.currentItem()
        if not item:
            return
        cfg = item.data(Qt.UserRole)
        dlg = MCPServerEditor(config=cfg, parent=self)
        if dlg.exec():
            new_cfg = dlg.get_config()
            servers = self._sm.get("mcp_servers", [])
            for i, s in enumerate(servers):
                if s.get("name") == cfg.get("name"):
                    servers[i] = new_cfg
                    break
            self._sm.set("mcp_servers", servers)
            self._refresh_mcp_list()

    def _remove_mcp(self):
        item = self.mcp_list.currentItem()
        if not item:
            return
        cfg = item.data(Qt.UserRole)
        servers = self._sm.get("mcp_servers", [])
        servers = [s for s in servers if s.get("name") != cfg.get("name")]
        self._sm.set("mcp_servers", servers)
        self._refresh_mcp_list()

    def _connect_mcp(self):
        item = self.mcp_list.currentItem()
        if not item:
            return
        cfg = item.data(Qt.UserRole)
        self.mcp_connect_requested.emit(cfg)

    def _disconnect_mcp(self):
        item = self.mcp_list.currentItem()
        if not item:
            return
        cfg = item.data(Qt.UserRole)
        self.mcp_disconnect_requested.emit(cfg.get("name", ""))

    def _build_appearance_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        theme_grp = QGroupBox("Color Mode")
        tl = QFormLayout(theme_grp)
        self.theme_combo = QComboBox()
        self.theme_combo.setAccessibleName("Color theme mode")
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Match Windows System", "system")
        cur_theme = self._sm_str("appearance.theme", "dark")
        for i in range(self.theme_combo.count()):
            if self.theme_combo.itemData(i) == cur_theme:
                self.theme_combo.setCurrentIndex(i)
                break
        self.theme_combo.currentIndexChanged.connect(self._on_theme_selected)
        tl.addRow("Theme:", self.theme_combo)
        layout.addWidget(theme_grp)

        grp = QGroupBox("Accent Color")
        gl = QVBoxLayout(grp)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        for name, color in THEME_PRESETS.items():
            btn = QPushButton()
            btn.setFixedSize(28, 28)
            btn.setStyleSheet(f"background: {color}; border-radius: 14px; border: 2px solid transparent;")
            btn.setToolTip(name)
            btn.setAccessibleName(f"Accent color {name}")
            btn.clicked.connect(lambda _, c=color: self._set_accent(c))
            preset_row.addWidget(btn)
        preset_row.addStretch()
        gl.addLayout(preset_row)

        custom_row = QHBoxLayout()
        self.accent_preview = QLabel()
        self.accent_preview.setFixedSize(28, 28)
        current = self._sm_str("appearance.accent", "#8B5CF6")
        self.accent_preview.setStyleSheet(f"background: {current}; border-radius: 14px;")
        custom_row.addWidget(self.accent_preview)
        btn_custom = QPushButton("Custom Color...")
        btn_custom.clicked.connect(self._pick_custom)
        custom_row.addWidget(btn_custom)
        custom_row.addStretch()
        gl.addLayout(custom_row)
        layout.addWidget(grp)

        font_grp = QGroupBox("Text Size")
        fgl = QFormLayout(font_grp)
        font_row = QHBoxLayout()
        self.font_slider = QSlider(Qt.Horizontal)
        self.font_slider.setAccessibleName("Interface text size")
        self.font_slider.setRange(10, 20)
        self.font_slider.setValue(self._sm_int("appearance.font_size", 14))
        self.font_size_lbl = QLabel(f"{self.font_slider.value()}px")
        self.font_slider.valueChanged.connect(self._on_font_size_changed)
        font_row.addWidget(self.font_slider)
        font_row.addWidget(self.font_size_lbl)
        fgl.addRow("Size:", font_row)
        layout.addWidget(font_grp)

        sys_grp = QGroupBox("Default Assistant Instructions")
        sgl = QVBoxLayout(sys_grp)
        sgl.addWidget(QLabel("Applied to every new conversation (can be changed per chat):"))
        self.sys_prompt_edit = QTextEdit()
        self.sys_prompt_edit.setMaximumHeight(96)
        self.sys_prompt_edit.setPlainText(self._sm_str("default_system_prompt", ""))
        self.sys_prompt_edit.setPlaceholderText("e.g. Answer concisely in plain English...")
        sgl.addWidget(self.sys_prompt_edit)
        btn_save_sys = QPushButton("Save Default Instructions")
        btn_save_sys.clicked.connect(self._save_default_sys)
        sgl.addWidget(btn_save_sys)
        layout.addWidget(sys_grp)

        proactive_grp = QGroupBox("Desktop Context")
        pgl = QVBoxLayout(proactive_grp)
        self.proactive_check = QCheckBox(
            "Show helpful toast suggestions when switching apps (off by default)"
        )
        self.proactive_check.setAccessibleName("Toggle proactive app switch suggestions")
        self.proactive_check.setChecked(self._sm_bool("proactive_suggestions", False))
        self.proactive_check.toggled.connect(
            lambda c: self._sm.set("proactive_suggestions", c)
        )
        pgl.addWidget(self.proactive_check)
        layout.addWidget(proactive_grp)

        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(w)
        self.tabs.addTab(scroll, "Appearance")

    def _on_theme_selected(self, _idx: int):
        mode = self.theme_combo.currentData() or "dark"
        self._sm.set("appearance.theme", mode)
        self.theme_changed.emit(mode)

    def _on_font_size_changed(self, value: int):
        self.font_size_lbl.setText(f"{value}px")
        self._sm.set("appearance.font_size", value)
        self.font_size_changed.emit(value)

    def _save_default_sys(self):
        self._sm.set("default_system_prompt", self.sys_prompt_edit.toPlainText().strip())

    def _set_accent(self, color: str):
        self._sm.set("appearance.accent", color)
        self.accent_preview.setStyleSheet(f"background: {color}; border-radius: 14px;")
        self.accent_changed.emit(color)

    def _pick_custom(self):
        current = self._sm_str("appearance.accent", "#8B5CF6")
        color = QColorDialog.getColor(QColor(current), self, "Pick Accent Color")
        if color.isValid():
            self._set_accent(color.name())

    def _build_system_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        hw_grp = QGroupBox("Your Computer")
        hw_layout = QVBoxLayout(hw_grp)
        self.hw_text = QTextBrowser()
        self.hw_text.setMaximumHeight(150)
        self.hw_text.setProperty("class", "mono")
        self.hw_text.setPlainText("Click Rescan Hardware or wait for scan to finish...")
        hw_layout.addWidget(self.hw_text)

        self._btn_rescan = QPushButton("Rescan Hardware")
        self._btn_rescan.clicked.connect(self._refresh_hw_info)
        hw_layout.addWidget(self._btn_rescan)
        layout.addWidget(hw_grp)

        self._btn_auto = QPushButton("Auto-Configure Best Settings for My PC")
        self._btn_auto.setProperty("class", "primary")
        self._btn_auto.setFixedHeight(40)
        self._btn_auto.clicked.connect(self._auto_configure)
        layout.addWidget(self._btn_auto)

        self.auto_status = QLabel("")
        self.auto_status.setProperty("class", "status-ok")
        self.auto_status.setWordWrap(True)
        layout.addWidget(self.auto_status)

        # Advanced GPU / Backend / CPU controls (collapsed when Simple Mode is on)
        self._hw_adv_group = QWidget()
        adv_l = QVBoxLayout(self._hw_adv_group)
        adv_l.setContentsMargins(0, 0, 0, 0)
        adv_l.setSpacing(12)

        gpu_grp = QGroupBox("GPU && Acceleration")
        gl = QFormLayout(gpu_grp)

        self.backend_combo = QComboBox()
        self.backend_combo.addItems(["CPU Only", "Vulkan (Intel/AMD/NVIDIA)", "CUDA (NVIDIA)"])
        backend = self._sm_str("model.backend", "cpu")
        backend_map = {"cpu": 0, "vulkan": 1, "cuda": 2}
        self.backend_combo.setCurrentIndex(backend_map.get(backend, 0))
        self.backend_combo.currentIndexChanged.connect(self._on_backend_changed)
        gl.addRow("Backend:", self.backend_combo)

        self.gpu_select_combo = QComboBox()
        self.gpu_select_combo.addItem("Auto-detect best GPU")
        gl.addRow("GPU:", self.gpu_select_combo)

        self.gpu_layers_spin = QSpinBox()
        self.gpu_layers_spin.setRange(0, 200)
        self.gpu_layers_spin.setValue(self._sm_int("model.n_gpu_layers", 0))
        self.gpu_layers_spin.setToolTip("Model layers offloaded to GPU. 0 = CPU only, -1 = all")
        gl.addRow("GPU Layers:", self.gpu_layers_spin)

        self.auto_gpu_check = QCheckBox("Auto-calculate GPU layers based on VRAM")
        self.auto_gpu_check.setChecked(self._sm_bool("model.auto_gpu_layers", True))
        self.auto_gpu_check.toggled.connect(lambda c: self.gpu_layers_spin.setEnabled(not c))
        self.gpu_layers_spin.setEnabled(not self.auto_gpu_check.isChecked())
        gl.addRow(self.auto_gpu_check)

        self.kv_precision_combo = QComboBox()
        self.kv_precision_combo.addItem("F16 - full precision (default)", 1)
        self.kv_precision_combo.addItem("Q8_0 - ~50% less VRAM (recommended)", 8)
        saved_type_k = self._sm_int("model.type_k", 1)
        for i in range(self.kv_precision_combo.count()):
            if self.kv_precision_combo.itemData(i) == saved_type_k:
                self.kv_precision_combo.setCurrentIndex(i)
                break
        gl.addRow("KV Cache Precision:", self.kv_precision_combo)
        adv_l.addWidget(gpu_grp)

        cpu_grp = QGroupBox("CPU Settings")
        cl = QFormLayout(cpu_grp)

        self.sys_threads_spin = QSpinBox()
        self.sys_threads_spin.setRange(1, 64)
        self.sys_threads_spin.setValue(self._sm_int("model.n_threads", 4))
        cl.addRow("Threads:", self.sys_threads_spin)

        self.auto_threads_check = QCheckBox("Auto-detect optimal thread count")
        self.auto_threads_check.setChecked(self._sm_bool("model.auto_threads", True))
        self.auto_threads_check.toggled.connect(lambda c: self.sys_threads_spin.setEnabled(not c))
        self.sys_threads_spin.setEnabled(not self.auto_threads_check.isChecked())
        cl.addRow(self.auto_threads_check)
        adv_l.addWidget(cpu_grp)

        btn_save_hw = QPushButton("Save Hardware Settings")
        btn_save_hw.clicked.connect(self._save_hw_settings)
        adv_l.addWidget(btn_save_hw)

        layout.addWidget(self._hw_adv_group)

        kv_grp = QGroupBox("Conversation Fast-Resume Storage")
        kv_layout = QHBoxLayout(kv_grp)
        self.kv_size_label = QLabel()
        self._refresh_kv_info()
        kv_layout.addWidget(self.kv_size_label)
        kv_layout.addStretch()
        btn_clear = QPushButton("Clear Cache")
        btn_clear.clicked.connect(self._clear_kv)
        kv_layout.addWidget(btn_clear)
        layout.addWidget(kv_grp)

        layout.addStretch()
        scroll.setWidget(w)
        self.tabs.addTab(scroll, "Hardware")

        QTimer.singleShot(0, self._refresh_hw_info)

    def _on_backend_changed(self, idx: int):
        backend_names = {0: "cpu", 1: "vulkan", 2: "cuda"}
        backend = backend_names.get(idx, "cpu")
        self.gpu_layers_spin.setEnabled(backend != "cpu" and not self.auto_gpu_check.isChecked())
        self.gpu_select_combo.setEnabled(backend != "cpu")
        self.auto_gpu_check.setEnabled(backend != "cpu")

    def _save_hw_settings(self):
        backend_names = {0: "cpu", 1: "vulkan", 2: "cuda"}
        self._sm.set("model.backend", backend_names.get(self.backend_combo.currentIndex(), "cpu"))
        self._sm.set("model.n_gpu_layers", self.gpu_layers_spin.value())
        self._sm.set("model.n_threads", self.sys_threads_spin.value())
        self._sm.set("model.auto_gpu_layers", self.auto_gpu_check.isChecked())
        self._sm.set("model.auto_threads", self.auto_threads_check.isChecked())
        kv_type = self.kv_precision_combo.currentData()
        self._sm.set("model.type_k", kv_type)
        self._sm.set("model.type_v", kv_type)
        self.gpu_spin.setValue(self.gpu_layers_spin.value())
        self.threads_spin.setValue(self.sys_threads_spin.value())
        self._set_auto_status("Hardware settings saved.", True)

    def _set_auto_status(self, text: str, ok: bool):
        self.auto_status.setText(text)
        self.auto_status.setProperty("class", "status-ok" if ok else "status-err")
        self.auto_status.style().unpolish(self.auto_status)
        self.auto_status.style().polish(self.auto_status)

    def _refresh_hw_info(self):
        if self._hw_worker and self._hw_worker.isRunning():
            return
        self._btn_rescan.setEnabled(False)
        self._hw_worker = _HwDetectWorker(self)
        self._hw_worker.done.connect(self._on_hw_done)
        self._hw_worker.error.connect(self._on_hw_error)
        self._hw_worker.start()

    def _on_hw_done(self, hw, summary: str):
        self._btn_rescan.setEnabled(True)
        self._hw_info = hw
        self.hw_text.setPlainText(summary)

        self.gpu_select_combo.clear()
        self.gpu_select_combo.addItem("Auto-detect best GPU")
        for i, gpu in enumerate(hw.gpus):
            tag = " [Recommended]" if i == hw.recommended_gpu_index else ""
            self.gpu_select_combo.addItem(f"{gpu.name} ({gpu.vendor}, {gpu.vram_mb}MB){tag}")

        rec = hw.recommended_backend
        if rec == "cuda":
            self.backend_combo.setCurrentIndex(2)
        elif rec == "vulkan":
            self.backend_combo.setCurrentIndex(1)
        else:
            self.backend_combo.setCurrentIndex(0)

    def _on_hw_error(self, msg: str):
        self._btn_rescan.setEnabled(True)
        self.hw_text.setPlainText(f"Detection failed: {msg}")

    def _auto_configure(self):
        if self._tune_worker and self._tune_worker.isRunning():
            return
        path = self.model_path_edit.text().strip()
        model_name = Path(path).stem if path else ""
        self._btn_auto.setEnabled(False)
        self._set_auto_status("Checking PC hardware and optimizing settings...", True)
        self._tune_worker = _AutoTuneWorker(model_name, path, self)
        self._tune_worker.done.connect(self._on_auto_tune_done)
        self._tune_worker.error.connect(self._on_auto_tune_error)
        self._tune_worker.start()

    def _on_auto_tune_done(self, result):
        self._btn_auto.setEnabled(True)
        self.sys_threads_spin.setValue(result.n_threads)
        self.threads_spin.setValue(result.n_threads)
        self.gpu_layers_spin.setValue(result.n_gpu_layers)
        self.gpu_spin.setValue(result.n_gpu_layers)
        self.ctx_spin.setValue(result.n_ctx)

        backend_map = {"cpu": 0, "vulkan": 1, "cuda": 2}
        self.backend_combo.setCurrentIndex(backend_map.get(result.backend, 0))

        for i in range(self.kv_precision_combo.count()):
            if self.kv_precision_combo.itemData(i) == result.type_k:
                self.kv_precision_combo.setCurrentIndex(i)
                break

        self._sm.set("model.auto_ctx", True)
        self._sm.set("model.n_ctx", result.n_ctx)
        self._sm.set("model.n_threads", result.n_threads)
        self._sm.set("model.n_batch", result.n_batch)
        self._sm.set("model.n_gpu_layers", result.n_gpu_layers)
        self._sm.set("model.type_k", result.type_k)
        self._sm.set("model.type_v", result.type_v)
        self._sm.set("model.flash_attn", result.flash_attn)
        self._sm.set("model.use_mmap", result.use_mmap)
        self._sm.set("model.shared_gpu", result.shared_gpu)
        self._sm.set("model.backend", result.backend)
        self._sm.set("model.auto_gpu_layers", True)
        self._sm.set("model.auto_threads", True)
        self._sm.set("auto_configured", True)

        kv_labels = {1: "F16", 8: "Q8_0 (-50% VRAM)"}
        explanation = "\n".join(result.explanation) if result.explanation else ""
        self._set_auto_status(
            f"Auto-configured for {result.backend.upper()}"
            f"{' (' + result.gpu_name + ')' if result.gpu_name else ''}: "
            f"GPU layers {result.n_gpu_layers}, KV {kv_labels.get(result.type_k, 'F16')}, "
            f"Threads {result.n_threads}, Ctx {result.n_ctx}.\n{explanation}",
            True,
        )

    def _on_auto_tune_error(self, msg: str):
        self._btn_auto.setEnabled(True)
        self._set_auto_status(f"Error: {msg}", False)

    def _refresh_kv_info(self):
        mb = self._ctxm.kv_disk_usage_mb()
        self.kv_size_label.setText(f"Disk usage: {mb} MB")

    def _clear_kv(self):
        self._ctxm.clear_all_kv()
        self._refresh_kv_info()

    def _build_memory_tab(self):
        from ui.memory_panel import MemoryPanel
        if self._memory_vault:
            w = MemoryPanel(self._memory_vault, settings_manager=self._sm)
        else:
            w = QWidget()
            lyt = QVBoxLayout(w)
            lyt.addWidget(QLabel("Memory vault not available."))
        self.tabs.addTab(w, "Memory")

    def _build_license_tab(self):
        w = QWidget()
        lyt = QVBoxLayout(w)
        lyt.setContentsMargins(16, 16, 16, 16)
        lyt.setSpacing(10)

        status_box = QGroupBox("License status")
        sb = QFormLayout(status_box)
        self._lic_status = QLabel("--")
        self._lic_status.setWordWrap(True)
        sb.addRow(self._lic_status)
        lyt.addWidget(status_box)

        activate_box = QGroupBox("Activate")
        ab = QVBoxLayout(activate_box)
        ab.addWidget(QLabel("Paste your license key:"))
        self._lic_input = QLineEdit()
        self._lic_input.setPlaceholderText("xxxxx.xxxxx")
        ab.addWidget(self._lic_input)
        row = QHBoxLayout()
        activate_btn = QPushButton("Activate")
        activate_btn.clicked.connect(self._on_activate_license)
        row.addWidget(activate_btn)
        copy_id_btn = QPushButton("Copy my machine ID")
        copy_id_btn.clicked.connect(self._on_copy_machine_id)
        row.addWidget(copy_id_btn)
        row.addStretch(1)
        ab.addLayout(row)
        ab.addWidget(QLabel(
            "Give your machine ID to the seller only for a machine-locked license."
        ))
        lyt.addWidget(activate_box)
        lyt.addStretch(1)

        self._refresh_license_status()
        self.tabs.addTab(w, "License")

    def _refresh_license_status(self):
        try:
            from backend.license_manager import current_status
            s = current_status()
        except Exception as e:
            self._lic_status.setText(f"Licensing unavailable: {e}")
            return
        reason = s.get("reason")
        if s.get("licensed"):
            exp = s.get("expires") or "never"
            self._lic_status.setText(
                f"Licensed to {s.get('name') or 'you'} - tier {s.get('tier')}, expires {exp}."
            )
        elif reason == "no_public_key":
            self._lic_status.setText("Licensing is not configured for this build.")
        elif reason == "no_license":
            self._lic_status.setText("Unlicensed (free mode). Paste a key below to activate.")
        elif reason == "expired":
            self._lic_status.setText("Your license has expired. Enter a renewed key.")
        elif reason == "wrong_machine":
            self._lic_status.setText("This license is locked to a different machine.")
        else:
            self._lic_status.setText(f"License not valid ({reason}).")

    def _on_activate_license(self):
        key = self._lic_input.text().strip()
        if not key:
            return
        from backend.license_manager import save_license, verify_license
        if save_license(key):
            self._lic_input.clear()
            self._refresh_license_status()
            QMessageBox.information(self, "Activated", "License activated. Thank you!")
        else:
            _, _, reason = verify_license(key)
            QMessageBox.warning(self, "Invalid license", f"Could not activate: {reason}.")

    def _on_copy_machine_id(self):
        from backend.license_manager import hardware_fingerprint
        from PySide6.QtWidgets import QApplication
        fp = hardware_fingerprint()
        QApplication.clipboard().setText(fp)
        QMessageBox.information(
            self, "Machine ID copied", f"Your machine ID has been copied:\n\n{fp}"
        )

    def _build_sync_tab(self):
        from ui.sync_settings_panel import SyncSettingsPanel
        from ui.sync_status_widget import SyncStatusWidget
        wrapper = QWidget()
        lyt = QVBoxLayout(wrapper)
        lyt.setContentsMargins(0, 0, 0, 0)
        lyt.setSpacing(0)
        if self._sync_manager:
            status = SyncStatusWidget()
            self._sync_manager.status_changed.connect(status.set_status)
            lyt.addWidget(status)
        panel = SyncSettingsPanel(self._sm)
        if self._sync_manager:
            panel.sync_enabled.connect(lambda url: self._sync_manager.enable(url))
            panel.sync_disabled.connect(self._sync_manager.disable)
            panel.export_requested.connect(self._on_export_vault)
            panel.import_requested.connect(self._on_import_vault)
        lyt.addWidget(panel, 1)
        self.tabs.addTab(wrapper, "Sync")

        self._setup_audit_tab()
        self._setup_embeddings_tab()

    def _setup_audit_tab(self):
        from backend.compliance import (
            OUTBOUND_FEATURES,
            OUTBOUND_REASONS,
            disable as disable_compliance,
            enable as enable_compliance,
            generate_report,
            is_enabled as compliance_is_enabled,
        )

        w = QWidget()
        lyt = QVBoxLayout(w)
        lyt.setContentsMargins(16, 16, 16, 16)
        lyt.setSpacing(10)

        comp_grp = QGroupBox("Compliance Mode")
        cl = QVBoxLayout(comp_grp)
        self._comp_check = QCheckBox("Enable Compliance Mode (lock down outbound features)")
        self._comp_check.setAccessibleName("Enable compliance lockdown mode")
        self._comp_check.setChecked(compliance_is_enabled(self._sm))
        cl.addWidget(self._comp_check)

        self._comp_features_lbl = QLabel(
            "Disabled under Compliance Mode:\n"
            + "\n".join(f"- {f}: {OUTBOUND_REASONS.get(f, '')}" for f in OUTBOUND_FEATURES)
        )
        self._comp_features_lbl.setWordWrap(True)
        self._comp_features_lbl.setProperty("class", "muted")
        self._comp_features_lbl.setVisible(self._comp_check.isChecked())
        cl.addWidget(self._comp_features_lbl)

        def _on_comp_toggled(checked: bool):
            if checked:
                enable_compliance(self._sm)
            else:
                disable_compliance(self._sm)
            self._comp_features_lbl.setVisible(checked)

        self._comp_check.toggled.connect(_on_comp_toggled)
        lyt.addWidget(comp_grp)

        info = QLabel(
            "Append-only log of every interaction. "
            "Stored at: " + str(Path.home() / ".nexus" / "audit.jsonl")
        )
        info.setWordWrap(True)
        info.setProperty("class", "muted")
        lyt.addWidget(info)

        btn_row = QHBoxLayout()
        btn_refresh = QPushButton("Refresh")
        btn_export = QPushButton("Export CSV...")
        btn_report = QPushButton("Generate Compliance Report...")
        btn_report.setProperty("class", "primary")
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(btn_export)
        btn_row.addWidget(btn_report)
        btn_row.addStretch()
        lyt.addLayout(btn_row)

        self._audit_table = QTableWidget(0, 5)
        self._audit_table.setHorizontalHeaderLabels(["Time", "Role", "Model", "Conv", "Preview"])
        self._audit_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        lyt.addWidget(self._audit_table)

        def refresh_audit():
            try:
                from backend.audit_log import AuditLog
                log = AuditLog(Path.home() / ".nexus" / "audit.jsonl")
                entries = log.read_entries(limit=200)
                self._audit_table.setRowCount(len(entries))
                for i, e in enumerate(entries):
                    self._audit_table.setItem(i, 0, QTableWidgetItem(e.get("ts", "")[:19]))
                    self._audit_table.setItem(i, 1, QTableWidgetItem(e.get("role", e.get("event", ""))))
                    self._audit_table.setItem(i, 2, QTableWidgetItem(e.get("model", "")[-30:]))
                    self._audit_table.setItem(i, 3, QTableWidgetItem(e.get("conv", "")[:8]))
                    self._audit_table.setItem(i, 4, QTableWidgetItem(e.get("content_preview", "")[:80]))
            except Exception:
                pass

        def export_csv():
            path, _ = QFileDialog.getSaveFileName(w, "Export Audit Log", "audit_log.csv", "CSV (*.csv)")
            if path:
                from backend.audit_log import AuditLog
                log = AuditLog(Path.home() / ".nexus" / "audit.jsonl")
                n = log.export_csv(Path(path))
                QMessageBox.information(w, "Exported", f"Wrote {n} rows to {path}")

        def export_report():
            path, _ = QFileDialog.getSaveFileName(
                w, "Save Compliance Report", "compliance_report.md", "Markdown (*.md)"
            )
            if path:
                from backend.audit_log import AuditLog
                log = AuditLog(Path.home() / ".nexus" / "audit.jsonl")
                md = generate_report(self._sm, log)
                Path(path).write_text(md, encoding="utf-8")
                QMessageBox.information(w, "Saved", f"Compliance report written to {path}")

        btn_refresh.clicked.connect(refresh_audit)
        btn_export.clicked.connect(export_csv)
        btn_report.clicked.connect(export_report)
        refresh_audit()
        self.tabs.addTab(w, "Audit Log")

    def _refresh_model_hash(self):
        path = self.model_path_edit.text().strip()
        if not path or not Path(path).is_file():
            self.model_pin_lbl.setText("Pinned identity: no local model file selected")
            return
        name = Path(path).name
        if path in self._pinned_hashes:
            self.model_pin_lbl.setText(
                f"{name} ({self._pinned_hashes[path]}) — pinned — updates only when you choose."
            )
            return
        self.model_pin_lbl.setText(f"{name} (computing SHA-256...)")
        self._hash_worker = _ModelHashWorker(path, self)
        self._hash_worker.done.connect(self._on_model_hash_done)
        self._hash_worker.start()

    def _on_model_hash_done(self, path: str, sha: str):
        self._pinned_hashes[path] = sha
        if self.model_path_edit.text().strip() == path:
            self.model_pin_lbl.setText(
                f"{Path(path).name} ({sha}) — pinned — updates only when you choose."
            )

    def _setup_embeddings_tab(self):
        w = QWidget()
        lyt = QVBoxLayout(w)
        lyt.setContentsMargins(16, 16, 16, 16)
        lyt.setSpacing(12)

        info = QLabel(
            "Your files are always searched by the words in them. Search by meaning also finds "
            "text that says the same thing in other words: \"holiday\" finds \"annual leave\".\n\n"
            f"It needs one download of {embedding_engine.MODEL_MB} MB from huggingface.co. "
            "After that it runs on this PC, and neither your files nor your questions leave it. "
            "It works best in English."
        )
        info.setWordWrap(True)
        info.setProperty("class", "muted")
        lyt.addWidget(info)

        row = QHBoxLayout()
        self._search_btn = QPushButton()
        self._search_btn.setAccessibleName("Download or remove search by meaning")
        self._search_btn.clicked.connect(self._toggle_search_model)
        row.addWidget(self._search_btn)
        row.addStretch()
        lyt.addLayout(row)
        self._search_status = QLabel()
        self._search_status.setWordWrap(True)
        lyt.addWidget(self._search_status)
        lyt.addStretch()
        self._show_search_state()
        self.tabs.addTab(w, "File Search")

    def _show_search_state(self, note: str = ""):
        installed = embedding_engine.is_installed()
        self._search_btn.setText("Remove" if installed else f"Download ({embedding_engine.MODEL_MB} MB)")
        self._search_status.setText(note or (
            "Search by meaning is on." if installed else "Search by meaning is off. Files are searched by words."))

    def _toggle_search_model(self):
        if self._search_worker:
            self._search_worker.stop()
            return
        if embedding_engine.is_installed():
            embedding_engine.remove()
            self._show_search_state()
            return
        self._search_worker = DownloadWorker(
            embedding_engine.MODEL_URL, str(embedding_engine.model_path()) + ".new")
        self._search_worker.progress.connect(
            lambda pct, detail: self._search_status.setText(f"Downloading: {pct}%  {detail}"))
        self._search_worker.finished.connect(self._on_search_downloaded)
        self._search_worker.error.connect(self._on_search_failed)
        self._search_btn.setText("Cancel")
        self._search_worker.start()

    def _on_search_downloaded(self, path: str):
        self._search_worker = None
        if embedding_engine.install(Path(path)):
            self._show_search_state(
                "Search by meaning is on. Open the Files tab and press Update Index to prepare your files.")
        else:
            self._show_search_state("The download was damaged and has been deleted. Please try again.")

    def _on_search_failed(self, message: str):
        self._search_worker = None
        self._show_search_state(
            "Download cancelled." if message == "Cancelled" else f"The download failed: {message}")

    def done(self, result: int):
        if self._search_worker:
            self._search_worker.stop()
            self._search_worker.wait(5000)
        super().done(result)

    def _on_export_vault(self):
        from backend.vault_exporter import VaultExporter
        path, _ = QFileDialog.getSaveFileName(self, "Export Vault", "nexus_vault.zip", "ZIP Archive (*.zip)")
        if path:
            try:
                VaultExporter().export_vault(Path(path))
                QMessageBox.information(self, "Export", f"Vault exported to {path}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", str(e))

    def _on_import_vault(self):
        from backend.vault_exporter import VaultExporter
        path, _ = QFileDialog.getOpenFileName(self, "Import Vault", "", "ZIP Archive (*.zip)")
        if path:
            try:
                VaultExporter().import_vault(Path(path), merge=True)
                QMessageBox.information(self, "Import", "Vault imported successfully.")
            except Exception as e:
                QMessageBox.critical(self, "Import Error", str(e))

    def _build_files_tab(self):
        from ui.file_chat_widget import FileChatWidget
        from ui.index_settings_panel import IndexSettingsPanel
        wrapper = QWidget()
        lyt = QVBoxLayout(wrapper)
        lyt.setContentsMargins(0, 0, 0, 0)
        if self._doc_indexer:
            if self._rag_engine is not None:
                rag = self._rag_engine
            else:
                from backend.rag_engine import RAGEngine
                rag = RAGEngine(self._doc_indexer)
            splitter = QSplitter(Qt.Orientation.Horizontal)
            splitter.addWidget(IndexSettingsPanel(self._doc_indexer, self._sm))
            self._file_chat = FileChatWidget(rag)
            self._file_chat.query_submitted.connect(self._on_file_query)
            splitter.addWidget(self._file_chat)
            splitter.setSizes([300, 400])
            lyt.addWidget(splitter)
        else:
            lyt.addWidget(QLabel("Document library not initialized."))
        self.tabs.addTab(wrapper, "Files")

    def _on_file_query(self, question: str, context_chunks: list):
        from PySide6.QtCore import QMetaMethod
        if self.isSignalConnected(QMetaMethod.fromSignal(self.file_query_requested)):
            self.file_query_requested.emit(question, context_chunks)
        else:
            ctx = "\n\n".join(c.get("chunk_text", "") for c in context_chunks[:3])
            QMessageBox.information(
                self, "Document Answer Context",
                f"Question: {question}\n\nRelevant snippet:\n{ctx[:400]}",
            )

    def _build_agent_tab(self):
        from ui.agent_panel import AgentPanel
        if self._agent_runner and self._auto_manager:
            w = AgentPanel(self._agent_runner, self._auto_manager)
        else:
            w = QWidget()
            lyt = QVBoxLayout(w)
            lyt.addWidget(QLabel("Agent not available - load a model first."))
        self.tabs.addTab(w, "Agent")

        self.tabs.addTab(VoicePanel(self._sm), "Voice")
        self.tabs.addTab(PrivacyPanel(self._sm), "Privacy")

        changes = QWidget()
        layout = QVBoxLayout(changes)
        layout.addWidget(ChangelogPanel(), 1)
        layout.addWidget(FoldersPanel(self._sm))
        self.tabs.addTab(changes, "Agent Changes")

    def _build_persona_tab(self):
        pw = QWidget()
        pl = QVBoxLayout(pw)
        pl.setContentsMargins(16, 16, 16, 16)
        pl.setSpacing(10)
        heading = QLabel("Persistent Instructions")
        heading.setProperty("class", "subheading")
        pl.addWidget(heading)
        desc = QLabel(
            "These instructions are added to every conversation automatically. "
            "Use them to set your preferred tone, background, or response style."
        )
        desc.setWordWrap(True)
        desc.setProperty("class", "muted")
        pl.addWidget(desc)
        self._persona_edit = QTextEdit()
        self._persona_edit.setPlaceholderText(
            "Example: Always reply clearly in short paragraphs or bullet points."
        )
        self._persona_edit.setPlainText(self._sm_str("persona.text", ""))
        self._persona_edit.setMinimumHeight(140)
        self._persona_edit.textChanged.connect(
            lambda: self._sm.set("persona.text", self._persona_edit.toPlainText().strip())
        )
        pl.addWidget(self._persona_edit)
        pl.addStretch()
        self.tabs.addTab(pw, "Persona")
