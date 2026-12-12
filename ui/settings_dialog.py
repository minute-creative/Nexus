from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTabWidget, QWidget, QFileDialog, QSpinBox, QDoubleSpinBox,
    QCheckBox, QComboBox, QLineEdit, QListWidget, QListWidgetItem,
    QGroupBox, QFormLayout, QDialogButtonBox, QColorDialog, QTextBrowser,
    QMessageBox, QSizePolicy, QSlider, QTextEdit,
    QTableWidget, QTableWidgetItem, QHeaderView,
)
from pathlib import Path
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor

from config.settings_manager import MCP_PRESETS
from ui.theme import ACCENT_PRESETS as THEME_PRESETS


class MCPServerEditor(QDialog):
    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MCP Server")
        self.setMinimumWidth(480)
        self._config = config or {}
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # Preset loader
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Load preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("— choose —")
        for name in MCP_PRESETS:
            self.preset_combo.addItem(name)
        self.preset_combo.currentTextChanged.connect(self._load_preset)
        preset_row.addWidget(self.preset_combo)
        preset_row.addStretch()
        layout.addLayout(preset_row)

        form = QFormLayout()
        form.setSpacing(8)

        self.name_edit = QLineEdit(self._config.get("name", ""))
        form.addRow("Name:", self.name_edit)

        self.transport_combo = QComboBox()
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


class SettingsDialog(QDialog):
    accent_changed = Signal(str)
    model_loaded = Signal()
    model_unloaded = Signal()
    api_server_toggled = Signal(bool, int)
    mcp_connect_requested = Signal(dict)
    mcp_disconnect_requested = Signal(str)

    def __init__(self, model_manager, settings_manager, context_manager, parent=None,
                 memory_vault=None, sync_manager=None, doc_indexer=None,
                 rag_engine=None, agent_runner=None, auto_manager=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(700, 540)
        self._mm = model_manager
        self._sm = settings_manager
        self._ctxm = context_manager
        self._memory_vault = memory_vault
        self._sync_manager = sync_manager
        self._doc_indexer = doc_indexer
        self._rag_engine = rag_engine
        self._agent_runner = agent_runner
        self._auto_manager = auto_manager
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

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

        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _build_model_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        # Model file
        file_grp = QGroupBox("Model File")
        fl = QVBoxLayout(file_grp)
        file_row = QHBoxLayout()
        self.model_path_edit = QLineEdit(self._sm.get("model.path", ""))
        self.model_path_edit.setPlaceholderText("Path to .gguf file…")
        file_row.addWidget(self.model_path_edit)
        btn_browse = QPushButton("Browse…")
        btn_browse.clicked.connect(self._browse_model)
        file_row.addWidget(btn_browse)
        fl.addLayout(file_row)

        btn_row = QHBoxLayout()
        self.btn_load = QPushButton("Load Model")
        self.btn_load.setProperty("class", "primary")
        self.btn_load.clicked.connect(self._load_model)
        btn_row.addWidget(self.btn_load)
        self.btn_unload = QPushButton("Unload")
        self.btn_unload.clicked.connect(self._unload_model)
        btn_row.addWidget(self.btn_unload)
        btn_row.addStretch()
        fl.addLayout(btn_row)

        self.model_status = QLabel("Status: " + ("Loaded" if self._mm.is_loaded() else "Not loaded"))
        self.model_status.setStyleSheet("color: #71717a; font-size: 12px;")
        fl.addWidget(self.model_status)
        layout.addWidget(file_grp)

        # Memory mode
        mem_grp = QGroupBox("Memory Mode")
        ml = QFormLayout(mem_grp)
        self.memory_combo = QComboBox()
        self.memory_combo.addItems(["Full RAM", "RAM + SSD (recommended)", "SSD Only"])
        mode_map = {"full_ram": 0, "ram_ssd": 1, "ssd_only": 2}
        self.memory_combo.setCurrentIndex(mode_map.get(self._sm.get("model.memory_mode", "ram_ssd"), 1))
        ml.addRow("Mode:", self.memory_combo)
        layout.addWidget(mem_grp)

        # Parameters
        param_grp = QGroupBox("Parameters")
        pl = QFormLayout(param_grp)

        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(512, 131072)
        self.ctx_spin.setSingleStep(512)
        self.ctx_spin.setValue(self._sm.get("model.n_ctx", 8192))
        pl.addRow("Context size:", self.ctx_spin)

        self.threads_spin = QSpinBox()
        self.threads_spin.setRange(1, 32)
        self.threads_spin.setValue(self._sm.get("model.n_threads", 4))
        pl.addRow("Threads:", self.threads_spin)

        self.gpu_spin = QSpinBox()
        self.gpu_spin.setRange(0, 128)
        self.gpu_spin.setValue(self._sm.get("model.n_gpu_layers", 0))
        pl.addRow("GPU layers:", self.gpu_spin)

        layout.addWidget(param_grp)

        # Generation
        gen_grp = QGroupBox("Generation")
        gl = QFormLayout(gen_grp)

        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setValue(self._sm.get("model.temperature", 0.7))
        gl.addRow("Temperature:", self.temp_spin)

        self.topp_spin = QDoubleSpinBox()
        self.topp_spin.setRange(0.0, 1.0)
        self.topp_spin.setSingleStep(0.05)
        self.topp_spin.setValue(self._sm.get("model.top_p", 0.9))
        gl.addRow("Top-P:", self.topp_spin)

        self.topk_spin = QSpinBox()
        self.topk_spin.setRange(1, 200)
        self.topk_spin.setValue(self._sm.get("model.top_k", 40))
        gl.addRow("Top-K:", self.topk_spin)

        self.repeat_spin = QDoubleSpinBox()
        self.repeat_spin.setRange(1.0, 2.0)
        self.repeat_spin.setSingleStep(0.05)
        self.repeat_spin.setValue(self._sm.get("model.repeat_penalty", 1.1))
        gl.addRow("Repeat penalty:", self.repeat_spin)

        self.maxtok_spin = QSpinBox()
        self.maxtok_spin.setRange(64, 32768)
        self.maxtok_spin.setSingleStep(256)
        self.maxtok_spin.setValue(self._sm.get("model.max_tokens", 2048))
        gl.addRow("Max tokens:", self.maxtok_spin)

        layout.addWidget(gen_grp)

        btn_save = QPushButton("Save Model Settings")
        btn_save.setProperty("class", "primary")
        btn_save.clicked.connect(self._save_model_settings)
        layout.addWidget(btn_save)
        layout.addStretch()

        self.tabs.addTab(w, "Model")

    def _browse_model(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Model", "", "GGUF Files (*.gguf);;All Files (*)")
        if path:
            self.model_path_edit.setText(path)

    def _load_model(self):
        path = self.model_path_edit.text().strip()
        if not path:
            return
        mode_map = {0: "full_ram", 1: "ram_ssd", 2: "ssd_only"}
        mem_mode = mode_map.get(self.memory_combo.currentIndex(), "ram_ssd")
        use_mmap = mem_mode in ("ram_ssd", "ssd_only")
        use_mlock = mem_mode == "full_ram"

        self._sm.set("model.path", path)
        self._sm.set("model.n_ctx", self.ctx_spin.value())
        self._sm.set("model.n_threads", self.threads_spin.value())
        self._sm.set("model.n_gpu_layers", self.gpu_spin.value())
        self._sm.set("model.memory_mode", mem_mode)

        try:
            self._mm.load(
                path,
                n_ctx=self.ctx_spin.value(),
                n_threads=self.threads_spin.value(),
                n_gpu_layers=self.gpu_spin.value(),
                use_mmap=use_mmap,
                use_mlock=use_mlock,
            )
            self.model_status.setText("Status: Loaded ✓")
            self.model_status.setStyleSheet("color: #22c55e; font-size: 12px;")
            self.model_loaded.emit()
        except Exception as e:
            self.model_status.setText(f"Status: Error — {e}")
            self.model_status.setStyleSheet("color: #ef4444; font-size: 12px;")

    def _unload_model(self):
        self._mm.unload()
        self.model_status.setText("Status: Not loaded")
        self.model_status.setStyleSheet("color: #71717a; font-size: 12px;")
        self.model_unloaded.emit()

    def _save_model_settings(self):
        self._sm.set("model.temperature", self.temp_spin.value())
        self._sm.set("model.top_p", self.topp_spin.value())
        self._sm.set("model.top_k", self.topk_spin.value())
        self._sm.set("model.repeat_penalty", self.repeat_spin.value())
        self._sm.set("model.max_tokens", self.maxtok_spin.value())

    def _build_api_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        grp = QGroupBox("Local API Server")
        fl = QFormLayout(grp)

        self.api_enabled = QCheckBox("Enable OpenAI-compatible API")
        self.api_enabled.setChecked(self._sm.get("api_server.enabled", True))
        fl.addRow(self.api_enabled)

        self.api_port = QSpinBox()
        self.api_port.setRange(1024, 65535)
        self.api_port.setValue(self._sm.get("api_server.port", 1234))
        fl.addRow("Port:", self.api_port)

        self.api_key_edit = QLineEdit(self._sm.get("api_server.api_key", ""))
        self.api_key_edit.setPlaceholderText("Leave empty for no auth")
        self.api_key_edit.setEchoMode(QLineEdit.Password)
        fl.addRow("API Key:", self.api_key_edit)

        layout.addWidget(grp)

        info = QLabel("API base URL: http://localhost:1234/v1")
        info.setStyleSheet("color: #71717a; font-size: 12px;")
        layout.addWidget(info)

        # ── Web UI (browser access) ──────────────────────────────────────────
        web_grp = QGroupBox("Local Web UI")
        wl = QVBoxLayout(web_grp)

        self.web_lan_enabled = QCheckBox("Allow access from other devices on my network (LAN)")
        self.web_lan_enabled.setChecked(self._sm.get("web_ui.lan_enabled", False))
        wl.addWidget(self.web_lan_enabled)

        web_note = QLabel(
            "Off: the web UI is reachable only from this computer (safest).\n"
            "On: phones/tablets on the same Wi-Fi can connect — they must enter the "
            "API key above as an access token. The web UI never opens to the public "
            "internet; for remote use, put your devices on a private VPN like Tailscale."
        )
        web_note.setWordWrap(True)
        web_note.setStyleSheet("color: #71717a; font-size: 12px;")
        wl.addWidget(web_note)
        layout.addWidget(web_grp)

        btn_save = QPushButton("Save & Restart Server")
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

    def _build_mcp_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        layout.addWidget(QLabel("MCP Servers:"))

        self.mcp_list = QListWidget()
        layout.addWidget(self.mcp_list, 1)
        self._refresh_mcp_list()

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Add Server")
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
        for s in servers:
            item = QListWidgetItem(f"{s['name']} [{s.get('transport','stdio').upper()}]")
            item.setData(Qt.UserRole, s)
            self.mcp_list.addItem(item)

    def _add_mcp(self):
        dlg = MCPServerEditor(parent=self)
        if dlg.exec():
            cfg = dlg.get_config()
            servers = self._sm.get("mcp_servers", [])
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

        grp = QGroupBox("Accent Color")
        gl = QVBoxLayout(grp)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        for name, color in THEME_PRESETS.items():
            btn = QPushButton()
            btn.setFixedSize(28, 28)
            btn.setStyleSheet(f"background: {color}; border-radius: 14px; border: 2px solid transparent;")
            btn.setToolTip(name)
            btn.clicked.connect(lambda _, c=color: self._set_accent(c))
            preset_row.addWidget(btn)
        preset_row.addStretch()
        gl.addLayout(preset_row)

        custom_row = QHBoxLayout()
        self.accent_preview = QLabel()
        self.accent_preview.setFixedSize(28, 28)
        current = self._sm.get("appearance.accent", "#2563eb")
        self.accent_preview.setStyleSheet(f"background: {current}; border-radius: 14px;")
        custom_row.addWidget(self.accent_preview)
        btn_custom = QPushButton("Custom Color…")
        btn_custom.clicked.connect(self._pick_custom)
        custom_row.addWidget(btn_custom)
        custom_row.addStretch()
        gl.addLayout(custom_row)

        layout.addWidget(grp)

        # Font size
        font_grp = QGroupBox("Interface Font Size")
        fgl = QFormLayout(font_grp)
        font_row = QHBoxLayout()
        self.font_slider = QSlider(Qt.Horizontal)
        self.font_slider.setRange(10, 20)
        self.font_slider.setValue(self._sm.get("appearance.font_size", 14))
        self.font_size_lbl = QLabel(f"{self.font_slider.value()}px")
        self.font_slider.valueChanged.connect(lambda v: self.font_size_lbl.setText(f"{v}px"))
        self.font_slider.valueChanged.connect(lambda v: self._sm.set("appearance.font_size", v))
        font_row.addWidget(self.font_slider)
        font_row.addWidget(self.font_size_lbl)
        fgl.addRow("Size:", font_row)
        layout.addWidget(font_grp)

        # Default system prompt
        sys_grp = QGroupBox("Default System Prompt")
        sgl = QVBoxLayout(sys_grp)
        sgl.addWidget(QLabel("Applied to every new conversation (can be overridden per chat):"))
        self.sys_prompt_edit = QTextEdit()
        self.sys_prompt_edit.setMaximumHeight(100)
        self.sys_prompt_edit.setPlainText(self._sm.get("default_system_prompt", ""))
        self.sys_prompt_edit.setPlaceholderText("e.g. You are a helpful assistant…")
        sgl.addWidget(self.sys_prompt_edit)
        btn_save_sys = QPushButton("Save Default Prompt")
        btn_save_sys.clicked.connect(self._save_default_sys)
        sgl.addWidget(btn_save_sys)
        layout.addWidget(sys_grp)

        layout.addStretch()
        self.tabs.addTab(w, "Appearance")

    def _save_default_sys(self):
        self._sm.set("default_system_prompt", self.sys_prompt_edit.toPlainText().strip())

    def _set_accent(self, color: str):
        self._sm.set("appearance.accent", color)
        self.accent_preview.setStyleSheet(f"background: {color}; border-radius: 14px;")
        self.accent_changed.emit(color)

    def _pick_custom(self):
        current = self._sm.get("appearance.accent", "#2563eb")
        color = QColorDialog.getColor(QColor(current), self, "Pick Accent Color")
        if color.isValid():
            self._set_accent(color.name())

    def _build_system_tab(self):
        from PySide6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border:none")
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        # ── Hardware detection ────────────────────────────────────────────
        hw_grp = QGroupBox("Detected Hardware")
        hw_layout = QVBoxLayout(hw_grp)
        self.hw_text = QTextBrowser()
        self.hw_text.setMaximumHeight(160)
        self.hw_text.setStyleSheet("font-family:Consolas,monospace;font-size:12px")
        hw_layout.addWidget(self.hw_text)

        btn_rescan = QPushButton("🔄 Rescan Hardware")
        btn_rescan.clicked.connect(self._refresh_hw_info)
        hw_layout.addWidget(btn_rescan)
        layout.addWidget(hw_grp)

        # ── GPU / Backend settings ────────────────────────────────────────
        gpu_grp = QGroupBox("GPU & Backend")
        gl = QFormLayout(gpu_grp)

        self.backend_combo = QComboBox()
        self.backend_combo.addItems(["CPU Only", "Vulkan (Intel/AMD/NVIDIA)", "CUDA (NVIDIA)"])
        backend = self._sm.get("model.backend", "cpu")
        backend_map = {"cpu": 0, "vulkan": 1, "cuda": 2}
        self.backend_combo.setCurrentIndex(backend_map.get(backend, 0))
        self.backend_combo.currentIndexChanged.connect(self._on_backend_changed)
        gl.addRow("Backend:", self.backend_combo)

        self.gpu_select_combo = QComboBox()
        self.gpu_select_combo.addItem("Auto-detect best GPU")
        gl.addRow("GPU:", self.gpu_select_combo)

        self.gpu_layers_spin = QSpinBox()
        self.gpu_layers_spin.setRange(0, 200)
        self.gpu_layers_spin.setValue(self._sm.get("model.n_gpu_layers", 0))
        self.gpu_layers_spin.setToolTip("Number of model layers to offload to GPU. 0 = CPU only, -1 = all layers")
        gl.addRow("GPU Layers:", self.gpu_layers_spin)

        self.auto_gpu_check = QCheckBox("Auto-calculate GPU layers based on VRAM")
        self.auto_gpu_check.setChecked(self._sm.get("model.auto_gpu_layers", True))
        self.auto_gpu_check.toggled.connect(lambda c: self.gpu_layers_spin.setEnabled(not c))
        self.gpu_layers_spin.setEnabled(not self.auto_gpu_check.isChecked())
        gl.addRow(self.auto_gpu_check)

        self.kv_precision_combo = QComboBox()
        self.kv_precision_combo.addItem("F16 — full precision (default)", 1)
        self.kv_precision_combo.addItem("Q8_0 — ~50% less VRAM, negligible quality loss", 8)
        self.kv_precision_combo.addItem("Q4_0 — ~75% less VRAM, slight quality loss", 2)
        saved_type_k = self._sm.get("model.type_k", 1)
        for i in range(self.kv_precision_combo.count()):
            if self.kv_precision_combo.itemData(i) == saved_type_k:
                self.kv_precision_combo.setCurrentIndex(i)
                break
        self.kv_precision_combo.setToolTip(
            "KV cache precision. Q8 is recommended when VRAM is limited — it frees ~50% "
            "of KV cache VRAM, letting more model layers run on GPU with no measurable "
            "quality difference on most tasks."
        )
        gl.addRow("KV Cache Precision:", self.kv_precision_combo)

        layout.addWidget(gpu_grp)

        # ── CPU settings ──────────────────────────────────────────────────
        cpu_grp = QGroupBox("CPU Settings")
        cl = QFormLayout(cpu_grp)

        self.sys_threads_spin = QSpinBox()
        self.sys_threads_spin.setRange(1, 64)
        self.sys_threads_spin.setValue(self._sm.get("model.n_threads", 4))
        self.sys_threads_spin.setToolTip("Number of CPU threads for inference")
        cl.addRow("Threads:", self.sys_threads_spin)

        self.auto_threads_check = QCheckBox("Auto-detect optimal thread count")
        self.auto_threads_check.setChecked(self._sm.get("model.auto_threads", True))
        self.auto_threads_check.toggled.connect(lambda c: self.sys_threads_spin.setEnabled(not c))
        self.sys_threads_spin.setEnabled(not self.auto_threads_check.isChecked())
        cl.addRow(self.auto_threads_check)

        layout.addWidget(cpu_grp)

        # ── Auto-configure ────────────────────────────────────────────────
        btn_auto = QPushButton("⚡ Auto-Configure Everything for My Machine")
        btn_auto.setProperty("class", "primary")
        btn_auto.setFixedHeight(40)
        btn_auto.clicked.connect(self._auto_configure)
        layout.addWidget(btn_auto)

        self.auto_status = QLabel("")
        self.auto_status.setStyleSheet("color: #22c55e; font-size: 12px;")
        self.auto_status.setWordWrap(True)
        layout.addWidget(self.auto_status)

        btn_save_hw = QPushButton("Save Hardware Settings")
        btn_save_hw.clicked.connect(self._save_hw_settings)
        layout.addWidget(btn_save_hw)

        # ── KV cache ─────────────────────────────────────────────────────
        kv_grp = QGroupBox("KV Cache (SSD)")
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

        self._refresh_hw_info()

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
        # Sync to Model tab spinners
        self.gpu_spin.setValue(self.gpu_layers_spin.value())
        self.threads_spin.setValue(self.sys_threads_spin.value())
        self.auto_status.setText("✓ Hardware settings saved")
        self.auto_status.setStyleSheet("color: #22c55e; font-size: 12px;")

    def _refresh_hw_info(self):
        from backend.hardware_detector import detect_system, system_summary
        try:
            self._hw_info = detect_system()
            self.hw_text.setPlainText(system_summary(self._hw_info))

            # Populate GPU dropdown
            self.gpu_select_combo.clear()
            self.gpu_select_combo.addItem("Auto-detect best GPU")
            for i, gpu in enumerate(self._hw_info.gpus):
                tag = " ★" if i == self._hw_info.recommended_gpu_index else ""
                self.gpu_select_combo.addItem(f"{gpu.name} ({gpu.vendor}, {gpu.vram_mb}MB){tag}")

            # Auto-select recommended backend
            rec = self._hw_info.recommended_backend
            if rec == "cuda":
                self.backend_combo.setCurrentIndex(2)
            elif rec == "vulkan":
                self.backend_combo.setCurrentIndex(1)
            else:
                self.backend_combo.setCurrentIndex(0)

        except Exception as e:
            self.hw_text.setPlainText(f"Detection failed: {e}")

    def _auto_configure(self):
        from backend.hardware_detector import detect_system
        from backend.auto_tuner import auto_tune

        path = self.model_path_edit.text().strip()
        model_name = ""
        if path:
            from pathlib import Path as P
            model_name = P(path).stem

        try:
            hw = detect_system()
            result = auto_tune(hw, model_name=model_name, model_path=path)

            # Apply to UI
            self.sys_threads_spin.setValue(result.n_threads)
            self.threads_spin.setValue(result.n_threads)
            self.gpu_layers_spin.setValue(result.n_gpu_layers)
            self.gpu_spin.setValue(result.n_gpu_layers)
            self.ctx_spin.setValue(result.n_ctx)

            backend_map = {"cpu": 0, "vulkan": 1, "cuda": 2}
            self.backend_combo.setCurrentIndex(backend_map.get(result.backend, 0))

            # Apply KV precision to combo
            for i in range(self.kv_precision_combo.count()):
                if self.kv_precision_combo.itemData(i) == result.type_k:
                    self.kv_precision_combo.setCurrentIndex(i)
                    break

            # Save
            self._sm.set("model.n_ctx", result.n_ctx)
            self._sm.set("model.n_threads", result.n_threads)
            self._sm.set("model.n_batch", result.n_batch)
            self._sm.set("model.n_gpu_layers", result.n_gpu_layers)
            self._sm.set("model.type_k", result.type_k)
            self._sm.set("model.type_v", result.type_v)
            self._sm.set("model.flash_attn", result.flash_attn)
            self._sm.set("model.backend", result.backend)
            self._sm.set("model.auto_gpu_layers", True)
            self._sm.set("model.auto_threads", True)
            self._sm.set("auto_configured", True)

            kv_labels = {1: "F16", 8: "Q8_0 (−50% VRAM)", 2: "Q4_0 (−75% VRAM)"}
            explanation = "\n".join(result.explanation) if result.explanation else ""
            self.auto_status.setText(
                f"✓ Auto-configured:\n"
                f"  Backend: {result.backend.upper()}"
                f"{' (' + result.gpu_name + ')' if result.gpu_name else ''}\n"
                f"  GPU layers: {result.n_gpu_layers} · KV: {kv_labels.get(result.type_k, 'F16')}\n"
                f"  Threads: {result.n_threads} · Batch: {result.n_batch} · Ctx: {result.n_ctx}\n"
                f"{explanation}"
            )
            self.auto_status.setStyleSheet("color: #22c55e; font-size: 12px;")
        except Exception as e:
            self.auto_status.setText(f"Error: {e}")
            self.auto_status.setStyleSheet("color: #ef4444; font-size: 12px;")

    def _refresh_kv_info(self):
        mb = self._ctxm.kv_disk_usage_mb()
        self.kv_size_label.setText(f"Disk usage: {mb} MB")

    def _clear_kv(self):
        self._ctxm.clear_all_kv()
        self._refresh_kv_info()

    # ── Memory tab ────────────────────────────────────────────────────────────

    def _build_memory_tab(self):
        from ui.memory_panel import MemoryPanel
        if self._memory_vault:
            w = MemoryPanel(self._memory_vault)
        else:
            w = QWidget()
            lyt = QVBoxLayout(w)
            lyt.addWidget(QLabel("Memory vault not available."))
        self.tabs.addTab(w, "Memory")

    # ── Sync tab ──────────────────────────────────────────────────────────────

    def _build_license_tab(self):
        w = QWidget()
        lyt = QVBoxLayout(w)

        status_box = QGroupBox("License status")
        sb = QFormLayout(status_box)
        self._lic_status = QLabel("—")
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
            "Give your machine ID to the seller only for a machine-locked license."))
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
                f"Licensed to {s.get('name') or 'you'} — tier {s.get('tier')}, expires {exp}.")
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
        QMessageBox.information(self, "Machine ID copied",
                                f"Your machine ID has been copied:\n\n{fp}")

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
            panel.sync_enabled.connect(
                lambda url: self._sync_manager.enable(url))
            panel.sync_disabled.connect(self._sync_manager.disable)
            panel.export_requested.connect(self._on_export_vault)
            panel.import_requested.connect(self._on_import_vault)
        lyt.addWidget(panel, 1)
        self.tabs.addTab(wrapper, "Sync")

        # ── Audit Log tab ─────────────────────────────────────────────────────
        self._setup_audit_tab()

        # ── Embeddings tab ────────────────────────────────────────────────────
        self._setup_embeddings_tab()

    def _setup_audit_tab(self):
        from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView
        w = QWidget()
        lyt = QVBoxLayout(w)
        lyt.setSpacing(8)

        info = QLabel(
            "Append-only log of every interaction. "
            "Stored at: " + str(Path.home() / ".nexus" / "audit.jsonl")
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#a1a1aa;font-size:12px;")
        lyt.addWidget(info)

        btn_row = QHBoxLayout()
        btn_refresh = QPushButton("Refresh")
        btn_export = QPushButton("Export CSV…")
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(btn_export)
        btn_row.addStretch()
        lyt.addLayout(btn_row)

        self._audit_table = QTableWidget(0, 5)
        self._audit_table.setHorizontalHeaderLabels(["Time", "Role", "Model", "Conv", "Preview"])
        self._audit_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self._audit_table.setStyleSheet(
            "QTableWidget{background:#18181b;color:#f4f4f5;border:1px solid #3f3f46;}"
            "QHeaderView::section{background:#27272a;color:#a1a1aa;border:none;padding:4px;}"
        )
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
            except Exception as exc:
                pass

        def export_csv():
            from PySide6.QtWidgets import QFileDialog, QMessageBox
            path, _ = QFileDialog.getSaveFileName(w, "Export Audit Log", "audit_log.csv", "CSV (*.csv)")
            if path:
                from backend.audit_log import AuditLog
                log = AuditLog(Path.home() / ".nexus" / "audit.jsonl")
                n = log.export_csv(Path(path))
                QMessageBox.information(w, "Exported", f"Wrote {n} rows to {path}")

        btn_refresh.clicked.connect(refresh_audit)
        btn_export.clicked.connect(export_csv)
        refresh_audit()
        self.tabs.addTab(w, "Audit Log")

    def _setup_embeddings_tab(self):
        w = QWidget()
        lyt = QVBoxLayout(w)
        lyt.setSpacing(12)

        info = QLabel(
            "Local embedding model used for document search (RAG). "
            "Sentence-transformers is recommended for best quality."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#a1a1aa;font-size:12px;")
        lyt.addWidget(info)

        from PySide6.QtWidgets import QGroupBox, QComboBox
        grp = QGroupBox("Embedding Model")
        grp_lyt = QVBoxLayout(grp)

        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("Model:"))
        self._embed_combo = QComboBox()
        self._embed_combo.addItems([
            "all-MiniLM-L6-v2 (recommended, ~80MB)",
            "all-mpnet-base-v2 (higher quality, ~420MB)",
            "paraphrase-MiniLM-L3-v2 (fastest, ~60MB)",
            "TF-IDF (no download, keyword-only fallback)",
        ])
        saved = self._sm.get("embedding_model", "all-MiniLM-L6-v2")
        for i in range(self._embed_combo.count()):
            if saved in self._embed_combo.itemText(i):
                self._embed_combo.setCurrentIndex(i)
                break
        model_row.addWidget(self._embed_combo, 1)
        grp_lyt.addLayout(model_row)

        self._embed_status = QLabel("")
        self._embed_status.setStyleSheet("color:#a1a1aa;font-size:12px;")
        grp_lyt.addWidget(self._embed_status)

        btn_row = QHBoxLayout()
        btn_install = QPushButton("Install / Verify")
        btn_save_embed = QPushButton("Save")
        btn_row.addWidget(btn_install)
        btn_row.addWidget(btn_save_embed)
        btn_row.addStretch()
        grp_lyt.addLayout(btn_row)
        lyt.addWidget(grp)
        lyt.addStretch()

        def install_model():
            model_str = self._embed_combo.currentText()
            model_id = model_str.split(" ")[0]
            self._embed_status.setText(f"Installing {model_id}…")
            import threading
            def _do():
                try:
                    from sentence_transformers import SentenceTransformer
                    SentenceTransformer(model_id)
                    self._embed_status.setText(f"✓ {model_id} ready")
                except ImportError:
                    self._embed_status.setText("sentence-transformers not installed — run: pip install sentence-transformers")
                except Exception as e:
                    self._embed_status.setText(f"Error: {e}")
            threading.Thread(target=_do, daemon=True).start()

        def save_embed():
            model_str = self._embed_combo.currentText()
            model_id = model_str.split(" ")[0]
            self._sm.set("embedding_model", model_id)
            self._embed_status.setText("Saved. Restart to apply.")

        btn_install.clicked.connect(install_model)
        btn_save_embed.clicked.connect(save_embed)
        self.tabs.addTab(w, "Embeddings")

    def _on_export_vault(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from backend.vault_exporter import VaultExporter
        from pathlib import Path
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Vault", "nexus_vault.zip", "ZIP Archive (*.zip)")
        if path:
            try:
                VaultExporter().export_vault(Path(path))
                QMessageBox.information(self, "Export", f"Vault exported to {path}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", str(e))

    def _on_import_vault(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from backend.vault_exporter import VaultExporter
        from pathlib import Path
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Vault", "", "ZIP Archive (*.zip)")
        if path:
            try:
                VaultExporter().import_vault(Path(path), merge=True)
                QMessageBox.information(self, "Import", "Vault imported successfully.")
            except Exception as e:
                QMessageBox.critical(self, "Import Error", str(e))

    # ── Files / RAG tab ───────────────────────────────────────────────────────

    def _build_files_tab(self):
        from PySide6.QtWidgets import QSplitter
        from PySide6.QtCore import Qt
        from ui.index_settings_panel import IndexSettingsPanel
        from ui.file_chat_widget import FileChatWidget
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
            splitter.addWidget(IndexSettingsPanel(self._doc_indexer))
            self._file_chat = FileChatWidget(rag)
            self._file_chat.query_submitted.connect(self._on_file_query)
            splitter.addWidget(self._file_chat)
            splitter.setSizes([300, 400])
            lyt.addWidget(splitter)
        else:
            lyt.addWidget(QLabel("Document indexer not available."))
        self.tabs.addTab(wrapper, "Files")

    def _on_file_query(self, question: str, context_chunks: list):
        # For now show a message — in a full app this would open a chat
        from PySide6.QtWidgets import QMessageBox
        ctx = "\n\n".join(c.get("chunk_text", "") for c in context_chunks[:3])
        QMessageBox.information(
            self, "File Query",
            f"Question: {question}\n\nContext preview:\n{ctx[:400]}"
        )

    # ── Agent tab ─────────────────────────────────────────────────────────────

    def _build_agent_tab(self):
        from ui.agent_panel import AgentPanel
        if self._agent_runner and self._auto_manager:
            w = AgentPanel(self._agent_runner, self._auto_manager)
        else:
            w = QWidget()
            lyt = QVBoxLayout(w)
            lyt.addWidget(QLabel("Agent not available — load a model first."))
        self.tabs.addTab(w, "Agent")

    def _build_persona_tab(self):
        pw = QWidget()
        pl = QVBoxLayout(pw)
        pl.setContentsMargins(16, 16, 16, 16)
        pl.setSpacing(10)
        heading = QLabel("<b>Persistent Instructions</b>")
        pl.addWidget(heading)
        desc = QLabel(
            "These instructions are added to every conversation's system prompt automatically. "
            "Use them to set your preferred tone, background, or response style."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("color:#a1a1aa;font-size:12px")
        pl.addWidget(desc)
        self._persona_edit = QTextEdit()
        self._persona_edit.setPlaceholderText(
            "Example: Always reply in concise bullet points. I am a software developer. Prefer Python examples."
        )
        self._persona_edit.setPlainText(self._sm.get("persona.text", ""))
        self._persona_edit.setMinimumHeight(140)
        self._persona_edit.textChanged.connect(
            lambda: self._sm.set("persona.text", self._persona_edit.toPlainText().strip())
        )
        pl.addWidget(self._persona_edit)
        pl.addStretch()
        self.tabs.addTab(pw, "Persona")
