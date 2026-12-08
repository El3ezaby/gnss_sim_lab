"""Professional dark theme stylesheet."""

APP_STYLE = """
QMainWindow, QWidget {
    background-color: #0f1419;
    color: #e7e9ea;
    font-family: "Segoe UI", "Ubuntu", "Cantarell", sans-serif;
    font-size: 13px;
}
QTabWidget::pane {
    border: 1px solid #2f3336;
    border-radius: 8px;
    background: #16181c;
    margin-top: 4px;
}
QTabBar::tab {
    background: #1a1d21;
    color: #8b98a5;
    padding: 10px 22px;
    margin-right: 2px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    border: 1px solid #2f3336;
    border-bottom: none;
    min-width: 140px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background: #16181c;
    color: #00ba7c;
    border-bottom: 2px solid #00ba7c;
}
QTabBar::tab:hover:!selected {
    color: #e7e9ea;
    background: #1e2228;
}
QGroupBox {
    border: 1px solid #2f3336;
    border-radius: 10px;
    margin-top: 14px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
    color: #e7e9ea;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 8px;
    color: #00ba7c;
}
QPushButton {
    background-color: #1d9bf0;
    color: white;
    border: none;
    border-radius: 8px;
    padding: 9px 18px;
    font-weight: 600;
    min-height: 18px;
}
QPushButton:hover {
    background-color: #1a8cd8;
}
QPushButton:pressed {
    background-color: #1570b0;
}
QPushButton:disabled {
    background-color: #2f3336;
    color: #6e767d;
}
QPushButton#danger {
    background-color: #f4212e;
}
QPushButton#danger:hover {
    background-color: #d11a26;
}
QPushButton#success {
    background-color: #00ba7c;
}
QPushButton#success:hover {
    background-color: #00a06a;
}
QPushButton#secondary {
    background-color: #2f3336;
    color: #e7e9ea;
}
QPushButton#secondary:hover {
    background-color: #3e444a;
}
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox {
    background-color: #0f1419;
    border: 1px solid #2f3336;
    border-radius: 6px;
    padding: 7px 10px;
    color: #e7e9ea;
    selection-background-color: #1d9bf0;
}
QLineEdit:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #1d9bf0;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background: #16181c;
    border: 1px solid #2f3336;
    selection-background-color: #1d9bf0;
    color: #e7e9ea;
}
QCheckBox {
    spacing: 8px;
    color: #e7e9ea;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 4px;
    border: 1px solid #2f3336;
    background: #0f1419;
}
QCheckBox::indicator:checked {
    background: #00ba7c;
    border-color: #00ba7c;
}
QLabel#title {
    font-size: 18px;
    font-weight: 700;
    color: #e7e9ea;
}
QLabel#subtitle {
    color: #8b98a5;
    font-size: 12px;
}
QLabel#status_ok {
    color: #00ba7c;
    font-weight: 600;
}
QLabel#status_warn {
    color: #ffad1f;
    font-weight: 600;
}
QLabel#status_err {
    color: #f4212e;
    font-weight: 600;
}
QStatusBar {
    background: #0f1419;
    border-top: 1px solid #2f3336;
    color: #8b98a5;
}
QTextEdit, QPlainTextEdit {
    background-color: #0f1419;
    border: 1px solid #2f3336;
    border-radius: 6px;
    color: #c4cdd5;
    font-family: "Cascadia Code", "Consolas", "Monospace";
    font-size: 12px;
}
QScrollBar:vertical {
    background: #0f1419;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #2f3336;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""
