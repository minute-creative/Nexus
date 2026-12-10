import sys
import os

from PySide6.QtWidgets import QApplication, QMessageBox

from config.settings_manager import SettingsManager
from backend.model_manager import ModelManager
from backend.context_manager import ContextManager
from backend.mcp_client import MCPManager
from backend.project_system import ProjectManager
from backend import api_server
from ui.main_window import MainWindow
from ui.app_icon import create_icon
from ui.theme import stylesheet

CURRENT_BUILD = "v0.3"


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Nexus")
    app.setOrganizationName("Nexus")
    app.setApplicationDisplayName("Nexus")

    # App icon (shown in taskbar, title bar, alt-tab)
    accent = "#2563eb"
    icon = create_icon(accent)
    app.setWindowIcon(icon)

    settings = SettingsManager()
    model_manager = ModelManager()
    context_manager = ContextManager()
    mcp_manager = MCPManager()
    project_manager = ProjectManager(settings.base_dir)

    accent = settings.get("appearance.accent", "#2563eb")
    app.setStyleSheet(stylesheet(accent))

    # API server
    if settings.get("api_server.enabled", True):
        port = settings.get("api_server.port", 1234)
        api_server.init(model_manager, settings)
        api_server.run_in_thread(port)

    # Auto-load model
    model_path = settings.get("model.path", "")
    if model_path and os.path.exists(model_path):
        try:
            mem_mode = settings.get("model.memory_mode", "ram_ssd")
            model_manager.load(
                model_path,
                n_ctx=settings.get("model.n_ctx", 8192),
                n_threads=settings.get("model.n_threads", 4),
                n_gpu_layers=settings.get("model.n_gpu_layers", 0),
                use_mmap=mem_mode in ("ram_ssd", "ssd_only"),
                use_mlock=mem_mode == "full_ram",
            )
        except Exception as e:
            print(f"Auto-load failed: {e}")

    # Auto-configure on first run
    if not settings.get("auto_configured", False) and model_path and os.path.exists(model_path):
        from backend.machine_detector import detect_machine, read_gguf_meta, auto_configure
        try:
            machine = detect_machine()
            meta = read_gguf_meta(model_path)
            cfg = auto_configure(machine, meta)
            settings.set("model.n_ctx", cfg["n_ctx"])
            settings.set("model.n_threads", cfg["n_threads"])
            settings.set("model.n_gpu_layers", cfg["n_gpu_layers"])
            settings.set("auto_configured", True)
        except Exception:
            pass

    # Clean up after update
    from backend.auto_updater import cleanup_old_exe
    cleanup_old_exe()

    window = MainWindow(model_manager, settings, context_manager, mcp_manager, project_manager)
    window.setWindowIcon(icon)
    window.show()

    # Check for updates
    from backend.auto_updater import UpdateChecker
    checker = UpdateChecker(CURRENT_BUILD)
    checker.update_available.connect(window._on_update_available)
    checker.start()
    window._update_checker = checker  # prevent GC

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
