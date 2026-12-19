import sys
import os

from PySide6.QtWidgets import QApplication, QMessageBox

from config.settings_manager import SettingsManager
from backend.model_manager import ModelManager
from backend.context_manager import ContextManager
from backend.mcp_client import MCPManager
from backend.project_system import ProjectManager
from backend import api_server, compliance
from ui.main_window import MainWindow
from ui.app_icon import create_icon
from ui.theme import app_stylesheet, load_fonts

CURRENT_BUILD = "v0.3"


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MiniKeep.ai")
    app.setOrganizationName("MiniKeep")
    app.setApplicationDisplayName("MiniKeep.ai")

    load_fonts()

    # App icon (shown in taskbar, title bar, alt-tab)
    accent = "#8B5CF6"
    icon = create_icon(accent)
    app.setWindowIcon(icon)

    settings = SettingsManager()
    model_manager = ModelManager()
    import backend
    backend._shared_model_manager = model_manager
    context_manager = ContextManager()
    mcp_manager = MCPManager()
    project_manager = ProjectManager(settings.base_dir)

    accent = settings.get("appearance.accent", "#8B5CF6")
    theme_mode = settings.get("appearance.theme", "dark")
    font_size = settings.get("appearance.font_size", 14)
    app.setStyleSheet(app_stylesheet(theme_mode, accent, font_size))

    # API server
    api_server.init(model_manager, settings)
    if settings.get("api_server.enabled", False):
        api_server.run_in_thread(settings.get("api_server.port", 1234))

    # Clean up after update
    from backend.auto_updater import cleanup_old_exe
    cleanup_old_exe()

    window = MainWindow(model_manager, settings, context_manager, mcp_manager, project_manager)
    window.setWindowIcon(icon)
    window.show()

    # Defer model load until after window is visible — avoids black-window freeze.
    # _load_model_with_autotune runs hardware detection + auto-tune before loading.
    model_path = settings.get("model.path", "")
    if model_path and os.path.exists(model_path):
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: window._load_model_with_autotune(model_path))

    if settings.get("updates.check", True) and not compliance.is_enabled(settings):
        from backend.auto_updater import UpdateChecker
        checker = UpdateChecker(CURRENT_BUILD)
        checker.update_available.connect(window._on_update_available)
        checker.start()
        window._update_checker = checker  # prevent GC

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
