"""Central design tokens, fonts and Qt stylesheets, matching the MiniKeep prototype."""
from pathlib import Path

BODY_FONT = "Inter"
HEADING_FONT = "Plus Jakarta Sans"
CODE_FONT = "JetBrains Mono"
_ASSETS = Path(__file__).resolve().parent / "assets"

DARK = {
    "bg_primary": "#10131B",
    "bg_secondary": "#1C1F28",
    "bg_sidebar": "#181B25",
    "bg_rail": "#181B25",
    "bg_input": "#1C1F28",
    "bg_popover": "#272A32",
    "bg_bubble_user": "#272A32",
    "bg_hover": "#272A32",
    "bg_selected": "#2B2F5C",
    "bg_code": "#0B0D13",
    "card_selected_bg": "#2B2F5C",
    "nav_active": "#4338CA",
    "text_primary": "#E9EBF4",
    "text_secondary": "#B4B8CA",
    "text_muted": "#9BA0B5",
    "text_code": "#67E8F9",
    "link": "#A5B4FC",
    "border": "#2C303D",
    "border_subtle": "#242835",
    "border_strong": "#4A5066",
    "accent": "#8B5CF6",
    "accent_hover": "#A78BFA",
    "accent_text": "#FFFFFF",
    "cyan": "#22D3EE",
    "orchid": "#EC4899",
    "coral": "#F97316",
    "think_bg": "#0F242C",
    "think_border": "#1D4C58",
    "branch_bg": "#241122",
    "branch_fg": "#F472B6",
    "branch_border": "#5A1F47",
    "local_bg": "#0C2A3A",
    "local_fg": "#7DD3FC",
    "local_border": "#155E75",
    "error": "#FB7185",
    "success": "#34D399",
    "warning": "#FB923C",
    "info": "#22D3EE",
    "banner_info_bg": "#0D1E26",
    "banner_info_fg": "#67E8F9",
    "banner_info_border": "#164E63",
    "banner_warn_bg": "#24140B",
    "banner_warn_fg": "#FB923C",
    "banner_warn_border": "#7C2D12",
    "code_keyword": "#C4B5FD",
    "code_string": "#86EFAC",
    "code_comment": "#9BA0B5",
    "code_number": "#FDBA74",
}

LIGHT = {
    "bg_primary": "#F4F5FA",
    "bg_secondary": "#FFFFFF",
    "bg_sidebar": "#ECEEF6",
    "bg_rail": "#ECEEF6",
    "bg_input": "#FFFFFF",
    "bg_popover": "#FFFFFF",
    "bg_bubble_user": "#E6E8F5",
    "bg_hover": "#E2E5F1",
    "bg_selected": "#DFE1FF",
    "bg_code": "#EEF0F7",
    "card_selected_bg": "#DFE1FF",
    "nav_active": "#4338CA",
    "text_primary": "#12141C",
    "text_secondary": "#454A5E",
    "text_muted": "#5B6178",
    "text_code": "#0369A1",
    "link": "#4338CA",
    "border": "#C5C9D8",
    "border_subtle": "#DADDE9",
    "border_strong": "#7F869F",
    "accent": "#6D28D9",
    "accent_hover": "#7C3AED",
    "accent_text": "#FFFFFF",
    "cyan": "#0369A1",
    "orchid": "#BE1E68",
    "coral": "#C2410C",
    "think_bg": "#E8F4FA",
    "think_border": "#A5D3EA",
    "branch_bg": "#FDF2F8",
    "branch_fg": "#BE1E68",
    "branch_border": "#F5D0FE",
    "local_bg": "#E0F2FE",
    "local_fg": "#075985",
    "local_border": "#7CC4EA",
    "error": "#BE123C",
    "success": "#047857",
    "warning": "#C2410C",
    "info": "#0369A1",
    "banner_info_bg": "#E0F2FE",
    "banner_info_fg": "#075985",
    "banner_info_border": "#BAE6FD",
    "banner_warn_bg": "#FFF7ED",
    "banner_warn_fg": "#B43B0B",
    "banner_warn_border": "#FED7AA",
    "code_keyword": "#6D28D9",
    "code_string": "#047857",
    "code_comment": "#5B6178",
    "code_number": "#B43B0B",
}

ACCENT_PRESETS = {
    "Violet": "#8B5CF6",
    "Blue": "#2563eb",
    "Orchid": "#EC4899",
    "Cyan": "#22D3EE",
    "Coral": "#F97316",
    "Purple": "#7c3aed",
    "Green": "#10B981",
    "Red": "#FB7185",
}


def load_fonts() -> None:
    """Register the fonts shipped with the app. Needs a running QApplication."""
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication

    for path in (_ASSETS / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(path))
    font = QFont(BODY_FONT)
    # Hinting rounds letter widths, which closes the gaps between words in small headings.
    font.setHintingPreference(QFont.PreferNoHinting)
    QGuiApplication.setFont(font)


_current: dict = {}


def current() -> dict:
    """The colours in use, for text that is drawn as HTML and not by the stylesheet."""
    return _current or get_palette()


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


def get_palette(theme_mode: str = "dark", accent: str = "#8B5CF6") -> dict:
    resolved = resolve_theme_mode(theme_mode)
    c = (LIGHT if resolved == "light" else DARK).copy()
    chosen = accent or c["accent"]
    # Adapt default Obsidian Violet to higher-contrast Light Mist Violet on light backgrounds
    if resolved == "light" and chosen.lower() == "#8b5cf6":
        chosen = LIGHT["accent"]
    c["accent"] = chosen
    c["accent_hover"] = _lighten(c["accent"], 0.15)
    if c["accent"].lower() in ("#8b5cf6", "#6d28d9"):
        c["cta_bg"] = (
            "qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            "stop:0 #BE1E68, stop:0.55 #6D28D9, stop:1 #4338CA)"
        )
        c["cta_hover"] = (
            "qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            "stop:0 #D0307A, stop:0.55 #7C3AED, stop:1 #5046E5)"
        )
    else:
        c["cta_bg"] = c["accent"]
        c["cta_hover"] = c["accent_hover"]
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
    font-family: "{BODY_FONT}", "Segoe UI";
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
}}
QWidget[class="sidebar"], QWidget[class="sidebar"] .QWidget,
QWidget[class="sidebar"] QStackedWidget, QWidget[class="sidebar"] QListWidget {{
    background-color: {c['bg_sidebar']};
}}
QWidget[class="sidebar"] QListWidget {{
    border: none;
}}
QWidget[class="topbar"] {{
    background-color: {c['bg_primary']};
    border-bottom: 1px solid {c['border']};
}}
QWidget[class="composer"] {{
    background-color: {c['bg_primary']};
}}
QFrame[class="composer-card"] .QWidget, QFrame[class="card"] .QWidget {{
    background-color: transparent;
}}
QFrame[class="composer-card"] {{
    background-color: {c['bg_input']};
    border: 1px solid {c['border_strong']};
    border-radius: 14px;
}}
QPlainTextEdit[class="composer-input"] {{
    background-color: transparent;
    border: none;
    padding: 2px 4px;
    color: {c['text_primary']};
}}
QPlainTextEdit[class="composer-input"]:focus {{
    border: none;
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
QFrame[class="turn-row"] {{
    background-color: transparent;
    border: none;
}}
QFrame[class="bubble-user"] {{
    background-color: {c['bg_bubble_user']};
    border: 1px solid {c['border_strong']};
    border-radius: 14px;
}}
QFrame[class="bubble-ai"] {{
    background-color: transparent;
    border: none;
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
    background: {c['cta_bg']};
    color: {c['accent_text']};
    border: none;
    border-radius: 8px;
    font-weight: 600;
}}
QPushButton[class="primary"]:hover {{
    background: {c['cta_hover']};
}}
QPushButton[class="danger"] {{
    background-color: transparent;
    color: {c['error']};
    border: 1px solid {c['error']};
    font-weight: 600;
}}
QPushButton[class="ghost"] {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {c['text_secondary']};
    padding: 2px 8px;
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
    border-radius: 8px;
    padding: 6px 8px;
    text-align: left;
    font-size: {md_px}px;
    font-weight: 500;
}}
QPushButton[class="nav-item"]:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
}}
QPushButton[class="nav-item"]:checked {{
    background-color: {c['nav_active']};
    color: #FFFFFF;
    border-color: {c['nav_active']};
    font-weight: 600;
}}
QPushButton[class="nav-item"]:focus {{
    border: 1px solid {c['accent']};
}}
QPushButton[class="chip"] {{
    background-color: {c['bg_input']};
    border: 1px solid {c['border']};
    border-radius: 11px;
    min-height: 16px;
    padding: 3px 12px;
    color: {c['text_secondary']};
    font-size: {sm_px}px;
    font-weight: 500;
}}
QPushButton[class="chip"]::menu-indicator {{
    width: 0;
}}
QPushButton[class="chip"]:focus {{
    border: 1px solid {c['accent']};
}}
QPushButton[class="chip"]:hover {{
    background-color: {c['bg_hover']};
    border-color: {c['border_strong']};
    color: {c['text_primary']};
}}
QPushButton[class="card-btn"] {{
    background-color: {c['bg_secondary']};
    border: 1px solid {c['border']};
    border-radius: 12px;
    color: {c['text_primary']};
}}
QLabel[class="card-title"] {{
    font-family: "{HEADING_FONT}", "Segoe UI";
    font-weight: 600;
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
    background-color: {c['bg_popover']};
    color: {c['text_primary']};
    border: 1px solid {c['border_strong']};
    border-radius: 8px;
    padding: 4px;
    outline: 0;
    selection-background-color: {c['bg_selected']};
    selection-color: {c['text_primary']};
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
QLabel[class="heading"], QLabel[class="subheading"], QLabel[class="role-ai"] {{
    font-family: "{HEADING_FONT}", "Segoe UI";
    font-weight: 600;
}}
QLabel[class="heading"] {{
    font-size: {lg_px}px;
    font-weight: 600;
}}
QLabel[class="hero"] {{
    font-family: "{HEADING_FONT}", "Segoe UI";
    font-size: 28px;
    font-weight: 600;
}}
QLabel[class="local-pill"] {{
    background-color: {c['local_bg']};
    color: {c['local_fg']};
    border: 1px solid {c['local_border']};
    border-radius: 11px;
    padding: 4px 12px;
    font-size: {sm_px}px;
    font-weight: 500;
}}
*[class="mono"] {{
    font-family: "{CODE_FONT}", Consolas;
    font-size: {md_px}px;
}}
QLabel[class="section-title"] {{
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
QLabel[class="branch-pill"] {{
    background-color: {c['branch_bg']};
    color: {c['branch_fg']};
    border: 1px solid {c['branch_border']};
    border-radius: 10px;
    padding: 2px 9px;
    font-size: {sm_px}px;
    font-weight: 600;
}}

/* Tabs */
QTabWidget::pane {{
    border: none;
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
QListWidget[class="section-list"] {{
    background-color: {c['bg_sidebar']};
    border: none;
    border-radius: 0;
    padding: 8px;
}}
QListWidget::item:disabled {{
    color: {c['text_muted']};
    background: transparent;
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
QCheckBox, QRadioButton {{
    background: transparent;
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
    background: {c['nav_active']};
    image: url("{(_ASSETS / 'check.svg').as_posix()}");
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
    background-color: {c['think_bg']};
    border: 1px solid {c['think_border']};
    border-left: 3px solid {c['cyan']};
    border-radius: 8px;
    color: {c['text_secondary']};
    font-size: {sm_px}px;
    padding: 10px;
}}
QPushButton[class="think-toggle"] {{
    background-color: transparent;
    border: none;
    color: {c['cyan']};
    font-size: {sm_px}px;
    font-weight: 600;
    padding: 2px 4px;
    text-align: left;
}}
QPushButton[class="think-toggle"]:hover {{
    color: {c['text_primary']};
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


def app_stylesheet(theme_mode: str = "dark", accent: str = "#8B5CF6", font_size: int = 14) -> str:
    global _current
    _current = get_palette(theme_mode, accent)
    return _build_qss(_current, font_size=font_size)
