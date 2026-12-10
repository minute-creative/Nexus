from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTabWidget, QWidget, QFileDialog, QSpinBox, QDoubleSpinBox,
    QCheckBox, QComboBox, QLineEdit, QListWidget, QListWidgetItem,
    QGroupBox, QFormLayout, QDialogButtonBox, QColorDialog, QTextBrowser,
    QMessageBox, QSizePolicy, QSlider, QTextEdit,
)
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

    def __init__(self, model_manager, settings_manager, context_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(640, 500)
        self._mm = model_manager
        self._sm = settings_manager
        self._ctxm = context_manager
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
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        # Hardware info
        hw_grp = QGroupBox("Hardware Info")
        hw_layout = QVBoxLayout(hw_grp)
        self.hw_text = QTextBrowser()
        self.hw_text.setMaximumHeight(130)
        hw_layout.addWidget(self.hw_text)
        self._refresh_hw_info()
        layout.addWidget(hw_grp)

        # Auto-configure
        btn_auto = QPushButton("⚡ Auto-Configure for My Machine")
        btn_auto.setProperty("class", "primary")
        btn_auto.clicked.connect(self._auto_configure)
        layout.addWidget(btn_auto)

        self.auto_status = QLabel("")
        self.auto_status.setStyleSheet("color: #22c55e; font-size: 12px;")
        layout.addWidget(self.auto_status)

        # KV cache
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
        self.tabs.addTab(w, "System")

    def _refresh_hw_info(self):
        from backend.machine_detector import detect_machine
        try:
            m = detect_machine()
            info = (
                f"RAM: {m['ram_gb']} GB\n"
                f"CPU cores: {m['cpu_cores']} physical / {m['cpu_threads']} logical\n"
                f"GPU: {m['gpu_name']}\n"
                f"GPU VRAM: {m['gpu_vram_gb']} GB\n"
                f"Intel Xe detected: {m['is_intel_xe']}"
            )
        except Exception as e:
            info = f"Detection failed: {e}"
        self.hw_text.setPlainText(info)

    def _auto_configure(self):
        from backend.machine_detector import detect_machine, read_gguf_meta, auto_configure
        path = self.model_path_edit.text().strip()
        if not path:
            self.auto_status.setText("No model path set — browse to a .gguf file first.")
            self.auto_status.setStyleSheet("color: #f59e0b; font-size: 12px;")
            return
        try:
            machine = detect_machine()
            meta = read_gguf_meta(path)
            cfg = auto_configure(machine, meta)
            self.ctx_spin.setValue(cfg["n_ctx"])
            self.threads_spin.setValue(cfg["n_threads"])
            self.gpu_spin.setValue(cfg["n_gpu_layers"])
            mode_idx = 1 if cfg["use_mmap"] else 0
            self.memory_combo.setCurrentIndex(mode_idx)
            self._sm.set("model.n_ctx", cfg["n_ctx"])
            self._sm.set("model.n_threads", cfg["n_threads"])
            self._sm.set("model.n_gpu_layers", cfg["n_gpu_layers"])
            self._sm.set("auto_configured", True)
            self.auto_status.setText(
                f"✓ Configured: {cfg['n_ctx']} ctx, {cfg['n_threads']} threads, {cfg['n_gpu_layers']} GPU layers"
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
