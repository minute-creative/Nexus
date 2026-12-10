import sys
import os

from PySide6.QtWidgets import QApplication, QMessageBox

from config.settings_manager import SettingsManager
from backend.model_manager import ModelManager
from backend.context_manager import ContextManager
from backend.mcp_client import MCPManager
from backend import api_server
from ui.main_window import MainWindow
from ui.theme import stylesheet

CURRENT_BUILD = "v0.2"


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Nexus")
    app.setOrganizationName("Nexus")

    settings = SettingsManager()
    model_manager = ModelManager()
    context_manager = ContextManager()
    mcp_manager = MCPManager()

    accent = settings.get("appearance.accent", "#2563eb")
    app.setStyleSheet(stylesheet(accent))

    if settings.get("api_server.enabled", True):
        port = settings.get("api_server.port", 1234)
        api_server.init(model_manager, settings)
        api_server.run_in_thread(port)

    model_path = settings.get("model.path", "")
    if model_path and os.path.exists(model_path):
        try:
            mem_mode = settings.get("model.memory_mode", "ram_ssd")
            use_mmap = mem_mode in ("ram_ssd", "ssd_only")
            use_mlock = mem_mode == "full_ram"
            model_manager.load(
                model_path,
                n_ctx=settings.get("model.n_ctx", 8192),
                n_threads=settings.get("model.n_threads", 4),
                n_gpu_layers=settings.get("model.n_gpu_layers", 0),
                use_mmap=use_mmap,
                use_mlock=use_mlock,
            )
        except Exception as e:
            print(f"Auto-load failed: {e}")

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
            msg = (
                f"Nexus auto-configured for your machine:\n\n"
                f"  Context: {cfg['n_ctx']} tokens\n"
                f"  Threads: {cfg['n_threads']}\n"
                f"  GPU layers: {cfg['n_gpu_layers']}\n"
                f"  Memory mode: RAM+SSD\n\n"
                f"Adjust in Settings → System."
            )
            QMessageBox.information(None, "Auto-Configured", msg)
        except Exception:
            pass

    window = MainWindow(model_manager, settings, context_manager, mcp_manager)
    window.show()

    # Check for updates in background
    from backend.updater import check_for_update
    check_for_update(
        current_tag=CURRENT_BUILD,
        callback=lambda name, url, notes: window._show_update_banner(name, url, notes)
    )

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
