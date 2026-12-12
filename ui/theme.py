"""Central design tokens and Qt stylesheets (Dark, Light, and Accent presets)."""

DARK = {
    "bg_primary": "#0d0d0f",
    "bg_secondary": "#111113",
    "bg_sidebar": "#0a0a0c",
    "bg_rail": "#08080a",
    "bg_input": "#18181b",
    "bg_popover": "#18181b",
    "bg_bubble_user": "#1e1e24",
    "bg_bubble_ai": "#111113",
    "bg_hover": "#1a1a1f",
    "bg_selected": "#1e1e28",
    "bg_code": "#090b10",
    "card_selected_bg": "#1a2540",
    "text_primary": "#f4f4f5",
    "text_secondary": "#b4b4bd",
    "text_muted": "#8e8e9a",
    "text_code": "#c3e88d",
    "border": "#27272a",
    "border_subtle": "#1f1f23",
    "border_strong": "#3f3f46",
    "accent": "#2563eb",
    "accent_hover": "#3b82f6",
    "accent_text": "#ffffff",
    "role_user": "#60a5fa",
    "role_ai": "#a78bfa",
    "error": "#ef4444",
    "success": "#22c55e",
    "warning": "#f59e0b",
    "info": "#60a5fa",
    "banner_info_bg": "#1a1a2e",
    "banner_info_fg": "#93c5fd",
    "banner_info_border": "#2e3556",
    "banner_warn_bg": "#1c1a0e",
    "banner_warn_fg": "#fbbf24",
    "banner_warn_border": "#78350f",
}

LIGHT = {
    "bg_primary": "#fafafa",
    "bg_secondary": "#f4f4f5",
    "bg_sidebar": "#f1f1f3",
    "bg_rail": "#e8e8ec",
    "bg_input": "#ffffff",
    "bg_popover": "#ffffff",
    "bg_bubble_user": "#e8eaf6",
    "bg_bubble_ai": "#ffffff",
    "bg_hover": "#ebebed",
    "bg_selected": "#e4e4e7",
    "bg_code": "#f1f5f9",
    "card_selected_bg": "#eff6ff",
    "text_primary": "#18181b",
    "text_secondary": "#4b5563",
    "text_muted": "#64748b",
    "text_code": "#0f766e",
    "border": "#d4d4d8",
    "border_subtle": "#e4e4e7",
    "border_strong": "#a1a1aa",
    "accent": "#2563eb",
    "accent_hover": "#1d4ed8",
    "accent_text": "#ffffff",
    "role_user": "#1d4ed8",
    "role_ai": "#6d28d9",
    "error": "#dc2626",
    "success": "#16a34a",
    "warning": "#b45309",
    "info": "#1d4ed8",
    "banner_info_bg": "#eff6ff",
    "banner_info_fg": "#1e40af",
    "banner_info_border": "#bfdbfe",
    "banner_warn_bg": "#fffbeb",
    "banner_warn_fg": "#92400e",
    "banner_warn_border": "#fcd34d",
}

ACCENT_PRESETS = {
    "Blue": "#2563eb",
    "Purple": "#7c3aed",
    "Pink": "#db2777",
    "Red": "#dc2626",
    "Amber": "#d97706",
    "Green": "#16a34a",
    "Cyan": "#0891b2",
}


def get_system_theme() -> str:
    """Detect Windows dark/light mode from registry. Returns 'dark' or 'light'."""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if value == 1 else "dark"
    except Exception:
        return "dark"


def _lighten(hex_color: str, amount: float = 0.15) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    r = min(255, int(r + (255 - r) * amount))
    g = min(255, int(g + (255 - g) * amount))
    b = min(255, int(b + (255 - b) * amount))
    return f"#{r:02x}{g:02x}{b:02x}"


def resolve_theme_mode(theme_mode: str = "dark") -> str:
    if theme_mode == "system":
        return get_system_theme()
    return "light" if theme_mode == "light" else "dark"


def get_palette(theme_mode: str = "dark", accent: str = "#2563eb") -> dict:
    resolved = resolve_theme_mode(theme_mode)
    c = (LIGHT if resolved == "light" else DARK).copy()
    c["accent"] = accent or "#2563eb"
    c["accent_hover"] = _lighten(c["accent"], 0.15)
    return c


def _build_qss(c: dict, font_size: int = 14) -> str:
    base_px = max(12, min(20, int(font_size or 14)))
    sm_px = max(12, base_px - 2)
    md_px = max(12, base_px - 1)
    lg_px = base_px + 2

    return f"""
/* Global */
QWidget {{
    background-color: {c['bg_primary']};
    color: {c['text_primary']};
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: {base_px}px;
    border: none;
}}
QMainWindow, QDialog {{
    background-color: {c['bg_primary']};
}}
QWidget:focus {{
    outline: none;
}}

/* Containers */
QWidget[class="rail"] {{
    background-color: {c['bg_rail']};
    border-right: 1px solid {c['border_subtle']};
}}
QWidget[class="sidebar-pane"] {{
    background-color: {c['bg_sidebar']};
}}
QWidget[class="topbar"] {{
    background-color: {c['bg_primary']};
    border-bottom: 1px solid {c['border']};
}}
QWidget[class="composer"] {{
    background-color: {c['bg_primary']};
    border-top: 1px solid {c['border']};
}}
QWidget[class="search-strip"] {{
    background-color: {c['bg_input']};
    border-bottom: 1px solid {c['border']};
}}
QWidget[class="side-dock"] {{
    background-color: {c['bg_primary']};
    border-left: 1px solid {c['border_subtle']};
}}
QWidget[class="side-dock-header"] {{
    background-color: {c['bg_secondary']};
    border-bottom: 1px solid {c['border']};
}}

/* Cards, Popovers, Overlays & Banners */
QFrame[class="card"] {{
    background-color: {c['bg_input']};
    border: 1px solid {c['border']};
    border-radius: 10px;
}}
QFrame[class="card-selected"] {{
    background-color: {c['card_selected_bg']};
    border: 2px solid {c['accent']};
    border-radius: 10px;
}}
QFrame[class="popover"], QFrame[class="overlay-panel"] {{
    background-color: {c['bg_popover']};
    border: 1px solid {c['border_strong']};
    border-radius: 10px;
}}
QFrame[class="banner-info"], QLabel[class="banner-info"] {{
    background-color: {c['banner_info_bg']};
    color: {c['banner_info_fg']};
    border-bottom: 1px solid {c['banner_info_border']};
    font-size: {sm_px}px;
}}
QFrame[class="banner-warn"], QLabel[class="banner-warn"] {{
    background-color: {c['banner_warn_bg']};
    color: {c['banner_warn_fg']};
    border-bottom: 1px solid {c['banner_warn_border']};
    font-size: {sm_px}px;
}}
QFrame[class="bubble-user"] {{
    background-color: {c['bg_bubble_user']};
    border: 1px solid {c['border_subtle']};
    border-radius: 10px;
}}
QFrame[class="bubble-ai"] {{
    background-color: {c['bg_bubble_ai']};
    border: 1px solid {c['border_subtle']};
    border-radius: 10px;
}}

/* Scrollbars */
QScrollBar:vertical {{
    background: {c['bg_primary']};
    width: 7px;
    border-radius: 3px;
}}
QScrollBar::handle:vertical {{
    background: {c['text_muted']};
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {c['text_secondary']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    background: {c['bg_primary']};
    height: 7px;
    border-radius: 3px;
}}
QScrollBar::handle:horizontal {{
    background: {c['text_muted']};
    border-radius: 3px;
    min-width: 24px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* Buttons */
QPushButton {{
    background-color: {c['bg_input']};
    color: {c['text_primary']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 6px 14px;
    font-size: {md_px}px;
}}
QPushButton:hover {{
    background-color: {c['bg_hover']};
    border-color: {c['border_strong']};
}}
QPushButton:pressed {{
    background-color: {c['bg_selected']};
}}
QPushButton:focus {{
    border: 1px solid {c['accent']};
}}
QPushButton[class="primary"] {{
    background-color: {c['accent']};
    color: {c['accent_text']};
    border: 1px solid {c['accent']};
    font-weight: 600;
}}
QPushButton[class="primary"]:hover {{
    background-color: {c['accent_hover']};
    border-color: {c['accent_hover']};
}}
QPushButton[class="danger"] {{
    background-color: {c['error']};
    color: #ffffff;
    border: 1px solid {c['error']};
    font-weight: 600;
}}
QPushButton[class="ghost"] {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {c['text_secondary']};
    padding: 4px 8px;
}}
QPushButton[class="ghost"]:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
    border-color: {c['border_subtle']};
}}
QPushButton[class="ghost"]:focus {{
    border: 1px solid {c['accent']};
}}
QPushButton[class="icon-btn"] {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {c['text_secondary']};
    border-radius: 6px;
    padding: 4px;
}}
QPushButton[class="icon-btn"]:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
    border-color: {c['border']};
}}
QPushButton[class="icon-btn"]:focus {{
    border: 1px solid {c['accent']};
}}
QPushButton[class="nav-item"] {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {c['text_secondary']};
    border-radius: 7px;
    padding: 6px 10px;
    text-align: left;
    font-size: {md_px}px;
    font-weight: 500;
}}
QPushButton[class="nav-item"]:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
}}
QPushButton[class="nav-item"]:checked {{
    background-color: {c['bg_selected']};
    color: {c['text_primary']};
    border-color: {c['border']};
    font-weight: 600;
}}
QPushButton[class="nav-item"]:focus {{
    border: 1px solid {c['accent']};
}}
QPushButton[class="chip"] {{
    background-color: {c['bg_input']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 3px 10px;
    color: {c['text_secondary']};
    font-size: {sm_px}px;
}}
QPushButton[class="chip"]:hover {{
    background-color: {c['bg_hover']};
    border-color: {c['border_strong']};
    color: {c['text_primary']};
}}
QPushButton[class="card-btn"] {{
    background-color: {c['bg_input']};
    border: 1px solid {c['border']};
    border-radius: 10px;
    color: {c['text_primary']};
    font-size: {md_px}px;
    padding: 12px;
    text-align: left;
}}
QPushButton[class="card-btn"]:hover {{
    background-color: {c['bg_hover']};
    border-color: {c['accent']};
}}
QPushButton[class="card-btn"]:focus {{
    border: 2px solid {c['accent']};
}}
QPushButton:disabled {{
    color: {c['text_muted']};
    border-color: {c['border_subtle']};
}}

/* Inputs */
QLineEdit, QTextEdit, QPlainTextEdit {{
    background-color: {c['bg_input']};
    color: {c['text_primary']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {c['accent']};
    selection-color: {c['accent_text']};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {c['accent']};
}}

/* Combobox */
QComboBox {{
    background-color: {c['bg_input']};
    color: {c['text_primary']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 5px 10px;
    font-size: {md_px}px;
}}
QComboBox:hover {{
    border-color: {c['border_strong']};
}}
QComboBox:focus {{
    border: 1px solid {c['accent']};
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background-color: {c['bg_secondary']};
    color: {c['text_primary']};
    border: 1px solid {c['border_strong']};
    selection-background-color: {c['accent']};
    selection-color: {c['accent_text']};
}}

/* SpinBox */
QSpinBox, QDoubleSpinBox {{
    background-color: {c['bg_input']};
    color: {c['text_primary']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 5px 8px;
}}
QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {c['accent']};
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    background-color: {c['bg_hover']};
    border: none;
    width: 16px;
}}

/* Labels */
QLabel {{
    color: {c['text_primary']};
    background: transparent;
}}
QLabel[class="muted"] {{
    color: {c['text_secondary']};
    font-size: {sm_px}px;
}}
QLabel[class="subtle"] {{
    color: {c['text_muted']};
    font-size: {sm_px}px;
}}
QLabel[class="heading"] {{
    font-size: {lg_px}px;
    font-weight: 600;
}}
QLabel[class="hero"] {{
    font-size: 32px;
    font-weight: 700;
    color: {c['text_primary']};
}}
QLabel[class="section-cap"] {{
    font-size: {sm_px}px;
    font-weight: 600;
    color: {c['text_muted']};
}}
QLabel[class="status-ok"] {{
    color: {c['success']};
    font-size: {sm_px}px;
    font-weight: 600;
}}
QLabel[class="status-err"] {{
    color: {c['error']};
    font-size: {sm_px}px;
}}
QLabel[class="status-warn"] {{
    color: {c['warning']};
    font-size: {sm_px}px;
}}
QLabel[class="status-info"] {{
    color: {c['info']};
    font-size: {sm_px}px;
}}
QLabel[class="badge-pill"] {{
    background-color: {c['bg_input']};
    color: {c['text_secondary']};
    border: 1px solid {c['border']};
    border-radius: 4px;
    padding: 2px 8px;
    font-size: {sm_px}px;
}}
QLabel[class="accent-badge"] {{
    background-color: {c['accent']};
    color: {c['accent_text']};
    border-radius: 4px;
    padding: 2px 6px;
    font-size: {sm_px}px;
    font-weight: 700;
}}

/* Tabs */
QTabWidget::pane {{
    border: 1px solid {c['border']};
    border-radius: 8px;
    background: {c['bg_secondary']};
}}
QTabBar::tab {{
    background: transparent;
    color: {c['text_secondary']};
    padding: 8px 14px;
    border-bottom: 2px solid transparent;
    font-size: {md_px}px;
}}
QTabBar::tab:selected {{
    color: {c['text_primary']};
    border-bottom-color: {c['accent']};
    font-weight: 600;
}}
QTabBar::tab:hover {{
    color: {c['text_primary']};
}}

/* Lists, Trees, Tables */
QListWidget, QTreeWidget, QListView, QTreeView, QTableWidget {{
    background-color: {c['bg_sidebar']};
    color: {c['text_primary']};
    border: 1px solid {c['border_subtle']};
    border-radius: 6px;
    gridline-color: {c['border']};
}}
QListWidget:focus, QTreeWidget:focus, QTableWidget:focus {{
    border: 1px solid {c['accent']};
}}
QListWidget::item, QTreeWidget::item {{
    padding: 7px 10px;
    border-radius: 6px;
    color: {c['text_secondary']};
}}
QListWidget::item:hover, QTreeWidget::item:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
}}
QListWidget::item:selected, QTreeWidget::item:selected {{
    background-color: {c['bg_selected']};
    color: {c['text_primary']};
}}
QHeaderView::section {{
    background-color: {c['bg_secondary']};
    color: {c['text_secondary']};
    border: none;
    border-bottom: 1px solid {c['border']};
    padding: 6px 8px;
    font-size: {sm_px}px;
    font-weight: 600;
}}

/* Progress Bar */
QProgressBar {{
    border: none;
    background-color: {c['border']};
    border-radius: 4px;
    text-align: center;
    color: {c['text_primary']};
}}
QProgressBar::chunk {{
    background-color: {c['accent']};
    border-radius: 4px;
}}

/* Checkbox */
QCheckBox {{
    color: {c['text_primary']};
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {c['border_strong']};
    background: {c['bg_input']};
}}
QCheckBox::indicator:checked {{
    background: {c['accent']};
    border-color: {c['accent']};
}}

/* Slider */
QSlider::groove:horizontal {{
    height: 4px;
    background: {c['border']};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {c['accent']};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::sub-page:horizontal {{
    background: {c['accent']};
    border-radius: 2px;
}}

/* Splitter */
QSplitter::handle {{
    background: {c['border']};
}}
QSplitter::handle:horizontal {{ width: 1px; }}

/* Menu */
QMenuBar {{
    background-color: {c['bg_rail']};
    color: {c['text_primary']};
    border-bottom: 1px solid {c['border_subtle']};
}}
QMenuBar::item {{
    padding: 5px 10px;
}}
QMenuBar::item:selected {{
    background-color: {c['bg_hover']};
    border-radius: 4px;
}}
QMenu {{
    background-color: {c['bg_secondary']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 16px;
    border-radius: 4px;
    color: {c['text_primary']};
}}
QMenu::item:selected {{
    background-color: {c['bg_hover']};
}}
QMenu::separator {{
    height: 1px;
    background: {c['border']};
    margin: 4px 8px;
}}

/* Status bar */
QStatusBar {{
    background: {c['bg_sidebar']};
    color: {c['text_secondary']};
    font-size: {sm_px}px;
    border-top: 1px solid {c['border']};
}}

/* Group box */
QGroupBox {{
    border: 1px solid {c['border']};
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 10px;
    color: {c['text_secondary']};
    font-size: {sm_px}px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}}

/* Text browser */
QTextBrowser {{
    background: transparent;
    border: none;
    color: {c['text_primary']};
}}
QTextBrowser[class="think-box"] {{
    background-color: {c['bg_secondary']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    color: {c['text_secondary']};
    font-size: {sm_px}px;
    padding: 8px;
    font-style: italic;
}}

/* ToolTip */
QToolTip {{
    background-color: {c['bg_secondary']};
    color: {c['text_primary']};
    border: 1px solid {c['border_strong']};
    border-radius: 4px;
    padding: 4px 8px;
    font-size: {sm_px}px;
}}

/* Frame */
QFrame[frameShape="4"], QFrame[frameShape="5"] {{
    color: {c['border']};
}}
"""


def stylesheet(accent: str = "#2563eb", font_size: int = 14) -> str:
    return _build_qss(get_palette("dark", accent), font_size=font_size)


def stylesheet_light(accent: str = "#2563eb", font_size: int = 14) -> str:
    return _build_qss(get_palette("light", accent), font_size=font_size)


def app_stylesheet(theme_mode: str = "dark", accent: str = "#2563eb", font_size: int = 14) -> str:
    return _build_qss(get_palette(theme_mode, accent), font_size=font_size)
