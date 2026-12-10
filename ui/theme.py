DARK = {
    "bg_primary": "#0d0d0f",
    "bg_secondary": "#111113",
    "bg_sidebar": "#0a0a0c",
    "bg_input": "#18181b",
    "bg_bubble_user": "#1e1e24",
    "bg_bubble_ai": "#111113",
    "bg_hover": "#1a1a1f",
    "bg_selected": "#1e1e28",
    "text_primary": "#f4f4f5",
    "text_secondary": "#a1a1aa",
    "text_muted": "#52525b",
    "border": "#27272a",
    "border_subtle": "#1f1f23",
    "accent": "#2563eb",
    "accent_hover": "#3b82f6",
    "accent_text": "#ffffff",
    "error": "#ef4444",
    "success": "#22c55e",
    "warning": "#f59e0b",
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


def _lighten(hex_color: str, amount: float = 0.15) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    r = min(255, int(r + (255 - r) * amount))
    g = min(255, int(g + (255 - g) * amount))
    b = min(255, int(b + (255 - b) * amount))
    return f"#{r:02x}{g:02x}{b:02x}"


def stylesheet(accent: str = "#2563eb") -> str:
    accent_hover = _lighten(accent, 0.15)
    c = DARK.copy()
    c["accent"] = accent
    c["accent_hover"] = accent_hover

    return f"""
/* Global */
QWidget {{
    background-color: {c['bg_primary']};
    color: {c['text_primary']};
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 14px;
    border: none;
    outline: none;
}}
QMainWindow, QDialog {{
    background-color: {c['bg_primary']};
}}

/* Scrollbars */
QScrollBar:vertical {{
    background: {c['bg_primary']};
    width: 6px;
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
    height: 6px;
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
    font-size: 13px;
}}
QPushButton:hover {{
    background-color: {c['bg_hover']};
    border-color: {c['text_muted']};
}}
QPushButton:pressed {{
    background-color: {c['bg_selected']};
}}
QPushButton[class="primary"] {{
    background-color: {c['accent']};
    color: {c['accent_text']};
    border: none;
}}
QPushButton[class="primary"]:hover {{
    background-color: {accent_hover};
}}
QPushButton[class="danger"] {{
    background-color: {c['error']};
    color: white;
    border: none;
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
    padding: 8px 12px;
    selection-background-color: {c['accent']};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border-color: {c['accent']};
}}

/* Combobox */
QComboBox {{
    background-color: {c['bg_input']};
    color: {c['text_primary']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 5px 10px;
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background-color: {c['bg_secondary']};
    border: 1px solid {c['border']};
    selection-background-color: {c['accent']};
}}

/* SpinBox */
QSpinBox, QDoubleSpinBox {{
    background-color: {c['bg_input']};
    color: {c['text_primary']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 5px 8px;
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
    font-size: 12px;
}}
QLabel[class="heading"] {{
    font-size: 16px;
    font-weight: 600;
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
    padding: 8px 16px;
    border-bottom: 2px solid transparent;
    font-size: 13px;
}}
QTabBar::tab:selected {{
    color: {c['text_primary']};
    border-bottom-color: {c['accent']};
}}
QTabBar::tab:hover {{
    color: {c['text_primary']};
}}

/* Lists */
QListWidget {{
    background-color: {c['bg_sidebar']};
    border: none;
    outline: none;
}}
QListWidget::item {{
    padding: 8px 12px;
    border-radius: 6px;
    color: {c['text_secondary']};
}}
QListWidget::item:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
}}
QListWidget::item:selected {{
    background-color: {c['bg_selected']};
    color: {c['text_primary']};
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
    border: 1px solid {c['border']};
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
    color: {c['text_muted']};
    font-size: 12px;
    border-top: 1px solid {c['border']};
}}

/* Group box */
QGroupBox {{
    border: 1px solid {c['border']};
    border-radius: 8px;
    margin-top: 8px;
    padding-top: 8px;
    color: {c['text_secondary']};
    font-size: 12px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}}

/* Text browser */
QTextBrowser {{
    background: transparent;
    border: none;
    color: {c['text_primary']};
}}

/* Frame */
QFrame[frameShape="4"], QFrame[frameShape="5"] {{
    color: {c['border']};
}}
"""
