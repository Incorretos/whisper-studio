from functools import lru_cache
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QIcon, QPainter, QPixmap, QColor, QFont
from PySide6.QtSvg import QSvgRenderer

INK = "#152932"
MID = "#566b74"
MUTED = "#627781"
GREEN = "#007762"
MINT = "#63f2c8"
WHITE = "#ffffff"
LINE = "#dfe7e9"

# A 24 px grid keeps the outlines optically aligned on mixed DPI screens.
PATHS = {
    "star": "M12 3l3 6 6 .9-4.5 4.4 1 6.2L12 17.6l-5.5 2.9 1-6.2L3 9.9 9 9z",
    "favorite": "M12 3l3 6 6 .9-4.5 4.4 1 6.2L12 17.6l-5.5 2.9 1-6.2L3 9.9 9 9z",
    "list": "M4 6h1M4 12h1M4 18h1M9 6h11M9 12h11M9 18h11",
    "edit": "M3 21l5-1L21 7l-4-4L4 16zM14 6l4 4",
    "grip": "M9 6h.1M15 6h.1M9 12h.1M15 12h.1M9 18h.1M15 18h.1",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4",
    "library": "M3 4h7v7H3z M14 4h7v7h-7z M3 15h7v6H3z M14 15h7v6h-7z",
    "queue": "M4 5h16M4 11h10M4 17h7M16 14l5 3-5 3z",
    "add": "M4 5h16M4 11h9M4 17h6M18 13v8M14 17h8",
    "convert": "M3 8h16l-4-4M21 16H5l4 4",
    "voice": "M3 10v4M7 6v12M12 3v18M17 8v8M21 10v4",
    "facebook": "M14 22V14h3l.6-3.5H14v-2q0-2 2-2h2V3h-3q-5 0-5 5v2.5H7V14h3v8",
    "settings": "M10 3h4l.6 2.3 2.2 1.3 2.4-.6 2 3.5-1.8 1.6v2l1.8 1.6-2 3.5-2.4-.6-2.2 1.3L14 21h-4l-.6-2.1-2.2-1.3-2.4.6-2-3.5 1.8-1.6v-2L2.8 9.5l2-3.5 2.4.6 2.2-1.3z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "help": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4 3q-1 .3-1 2M12 17h.01",
    "folder": "M3 7q0-2 2-2h5l2 2h7q2 0 2 2v9q0 2-2 2H5q-2 0-2-2z M3 10h18",
    "link": "M9 15l6-6M11 6l2-2a5 5 0 0 1 7 7l-2 2M13 18l-2 2a5 5 0 0 1-7-7l2-2",
    "video": "M2 7q0-2 2-2h9q2 0 2 2v10q0 2-2 2H4q-2 0-2-2zM15 10l6-4v12l-6-4",
    "audio": "M9 17V6l11-3v12M9 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0M20 15a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "sliders": "M3 7h3m6 0h9M3 17h9m6 0h3M12 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0M18 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "eye": "M2 12q10-16 20 0-10 16-20 0 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "right": "M5 12h14m-6-6 6 6-6 6",
    "more": "M5 12h.01M12 12h.01M19 12h.01",
    "close": "M6 6l12 12M18 6 6 18",
    "refresh": "M20 10a8 8 0 1 0-1 7M20 4v6h-6",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    "plus": "M4 12h16M12 4v16",
    "down": "M6 9l6 6 6-6",
    "check": "M4 13l5 5L20 6",
    "paste": "M9 5H6Q4 5 4 7v12q0 2 2 2h12q2 0 2-2V7q0-2-2-2h-3M9 3h6v4H9zM8 12h8M8 16h6",
    "copy": "M9 9h11v12H9zM5 15H4V3h11v2",
    "play": "M7 4l13 8-13 8z",
    "pause": "M7 5v14M17 5v14",
    "open": "M11 5H5v14h14v-6M14 3h7v7M21 3 10 14",
    "trash": "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
    "upload": "M12 16V3M6 9l6-6 6 6M4 16v4h16v-4",
    "volume": "M3 9h4l5-5v16l-5-5H3zM16 9q3 3 0 6M19 6q6 6 0 12",
    "full": "M4 10V4h6M14 4h6v6M20 14v6h-6M10 20H4v-6",
    "up": "M6 15l6-6 6 6",
    "mark": "M2 10v4M7 5v14M12 2v20M17 7v10M22 10v4",
}


@lru_cache(maxsize=256)
def icon(name, color=MID):
    weight = 3.4 if name in ("more", "pause", "mark") else 1.85
    fill = color if name in ("play", "favorite") else "none"
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"><path fill="{fill}" stroke="{color}" stroke-width="{weight}" stroke-linecap="round" stroke-linejoin="round" d="{PATHS[name]}"/></svg>'
    image = QPixmap(72, 72)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    image.setDevicePixelRatio(3)
    return QIcon(image)


def font(size, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


QSS = """
QWidget { color:#152932; font-family:"Segoe UI"; font-size:14px; }
QFrame#selectedCard {background:#e0f7ee; border:1px solid #62cbb1; border-radius:13px;}
QListWidget#jobs {background:transparent; padding:0; border:0; outline:none;}
QListWidget#jobs::item {padding:0; border:0; background:transparent;}
QListWidget#jobs::item:selected {background:#dff7ef;}
QWidget#window, QDialog {background:#f6f8f9;}
QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget { background:transparent; border:0; }
QFrame#side {background:white; border-right:1px solid #e4e9eb;}
QFrame#box {background:white;border:1px solid #dfe7e9;border-radius:16px;}
QFrame#seg {background:#edf2f3; border-radius:9px;}
QFrame#input {background:white; border-radius:10px;}
QFrame#banner {background:#e1f7ef; border:1px solid #bde6da;border-radius:10px;}
QFrame#error {background:#ffefec; border:1px solid #f7cdc5;border-radius:10px;}
QPushButton {background:white; border:1px solid #d9e2e5; border-radius:9px; padding:0 13px; font-weight:600; font-size:13px;}
QPushButton:hover {background:#eff7f5;border-color:#b9d9d2;}
QPushButton:pressed {background:#d6efe9;}
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QTextEdit:focus {border:1px solid #0da68a;}
QPushButton#main {color:white; background:#007762; border:none;}
QPushButton#main:hover {background:#006451;}
QPushButton#mint {background:#66efc5; color:#0c302b; border:none; font-size:14px;padding:0 19px;}
QPushButton#mint:hover {background:#96f9d9;}
QPushButton#glass {color:#fff; background:rgba(255,255,255,23);border:1px solid rgba(255,255,255,85);}
QPushButton#glass:hover {background:rgba(255,255,255,49);}
QPushButton#nav {text-align:left;padding:0 14px; border:none;background:transparent; color:#4e6069; font-size:14px;}
QPushButton#nav:hover, QPushButton#quiet:hover, QPushButton#link:hover {background:#ebf2f3;}
QPushButton#nav:checked {background:#dcf6ee; color:#006e5b;}
QPushButton#quiet, QPushButton#link {background:transparent;border:none;padding:0 6px;color:#50646f;}
QPushButton#link {color:#007762;}
QPushButton#tab {background:transparent;border:none;padding:0 12px;color:#59707b;border-radius:7px;}
QPushButton#tab:checked {background:white;color:#007762;border:1px solid #dae5e5;}
QPushButton:disabled, QPushButton#main:disabled, QPushButton#mint:disabled {color:#8d9ea6;background:#e7edef; border:0;}
QPushButton#nav:focus, QPushButton#tab:focus, QPushButton#quiet:focus, QPushButton#link:focus, QPushButton#main:focus, QPushButton#mint:focus {border:1px solid #3cb699;}
QComboBox,QLineEdit,QListWidget,QTextEdit {background:white; border:1px solid #d9e2e5; border-radius:9px; padding:0 11px; selection-background-color:#c4efe3; selection-color:#0a4037;}
QTextEdit, QListWidget {padding:9px;}
QComboBox {combobox-popup:0; padding-right:24px; font-size:13px; font-weight:600;}
QComboBox::drop-down {width:0;border:none;}
QComboBox::down-arrow {image:none;}
QListWidget::item {min-height:32px; padding:2px 6px;border-radius:5px;}
QListWidget::item:selected, QListWidget::item:hover {background:#ddf4ee;color:#075346;}
QLineEdit#url {border:0;background:transparent;font-size:14px;padding:0;}
QCheckBox {spacing:9px; font-size:13px;}
QCheckBox::indicator {width:16px;height:16px; border:1px solid #afbec5; border-radius:5px; background:#fff;}
QCheckBox::indicator:checked {background:#007762;border-color:#007762;}
QProgressBar {height:5px;border:0;background:#e6eeee;border-radius:2px;}
QProgressBar::chunk {background:#07b794;border-radius:2px;}
QToolTip {background:#132d33;color:white;border:0;padding:6px;}
QMenu {background:white; padding:6px; border:1px solid #d9e2e5; border-radius:10px;}
QMenu::item {padding:8px 25px 8px 12px;border-radius:6px;font-size:13px;}
QMenu::item:selected {background:#e0f5ef;color:#006958;}
QMenu::separator {background:#e0e8ec;height:1px;margin:5px;}
QScrollBar:vertical {border:none; background:transparent; width:9px; margin:0;}
QScrollBar::handle:vertical {background:#c4d2d7;min-height:30px; border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:none;}
QSlider::groove:horizontal {height:4px;background:#738a8f;border-radius:2px;}
QSlider::sub-page:horizontal {background:#53dbb7;border-radius:2px;}
QSlider::handle:horizontal {width:12px;margin:-4px 0;background:#51e3b8;border-radius:6px;}
"""
