import math
from PySide6.QtCore import Qt, QSize, QRectF, Signal, QRect, QPointF
from PySide6.QtGui import QPainter, QPainterPath, QColor, QPen, QLinearGradient, QKeySequence
from PySide6.QtWidgets import (QLabel, QVBoxLayout, QHBoxLayout, QFrame, QPushButton,
    QComboBox, QListView, QWidget, QSizePolicy, QLineEdit, QApplication, QCheckBox,
    QProgressBar, QStyle, QStyleOptionButton, QDialog, QButtonGroup, QLayout, QStyledItemDelegate)

from .style import icon, font, MID, INK, GREEN, MUTED, MINT, WHITE


def layout(parent=None, gap=12, pad=0, vertical=True):
    box = (QVBoxLayout if vertical else QHBoxLayout)(parent)
    box.setContentsMargins(*((pad,) * 4 if isinstance(pad, int) else pad))
    box.setSpacing(gap)
    return box


def row(*items, gap=10):
    h = layout(gap=gap, vertical=False)
    for item in items:
        if isinstance(item, int):
            h.addStretch(item)
        elif isinstance(item, QLayout):
            h.addLayout(item)
        elif isinstance(item, tuple):
            h.addWidget(*item)
        else:
            h.addWidget(item)
    return h


def panel(name="box", gap=14, pad=22, vertical=True):
    frame = QFrame()
    frame.setObjectName(name)
    box = layout(frame, gap, pad, vertical)
    return frame, box


def label(text, size=14, color=INK, bold=False, wrap=False):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setText(text)
    w.setWordWrap(wrap)
    w.setStyleSheet(f"color:{color};font-size:{size}px;font-weight:{600 if bold else 400};background:transparent;")
    if wrap:
        w.setMinimumWidth(5)
    return w


class Ellipsis(QLabel):
    def __init__(self, text="", size=14, color=INK, bold=False):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumHeight(size + 10)
        self.typography = font(size, bold)
        self.ink = color
        self.setText(text)

    def setText(self, value):
        self.value = str(value or "")
        self.setToolTip(self.value)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setFont(self.typography)
        p.setPen(QColor(self.ink))
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.value, Qt.ElideRight, self.width()))


def symbol(name, color=MID, size=18):
    w = QLabel()
    w.setPixmap(icon(name, color).pixmap(QSize(size, size), w.devicePixelRatioF()))
    w.setFixedSize(size, size)
    return w


def button(text, action, glyph=None, kind="", tip="", height=39):
    b = QPushButton(("  " if glyph and text else "") + text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(height)
    b.setAutoDefault(False)
    if glyph:
        color = {"main": WHITE, "mint": "#073932", "link": GREEN, "glass": WHITE}.get(kind, MID)
        b.setIcon(icon(glyph, color))
        b.setIconSize(QSize(18, 18))
    if not text:
        b.setFixedWidth(height)
        b.setStyleSheet("padding:0;")
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if action:
        b.clicked.connect(lambda checked=False: action())
    return b


class ChoiceRows(QStyledItemDelegate):
    """Use one geometry for measurement, hit testing and painting at every DPI."""
    def __init__(self, combo):
        super().__init__(combo)
        self.combo = combo

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        return QSize(size.width() + 44, max(36, option.fontMetrics.height() + 14))

    def paint(self, painter, option, index):
        painter.save()
        painter.setClipRect(option.rect)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        hover = option.state & (QStyle.State_Selected | QStyle.State_MouseOver)
        active = self.combo.currentIndex() == index.row()
        rect = option.rect.adjusted(2, 1, -2, -1)
        if hover:
            painter.setBrush(QColor("#ddf4ee"))
            painter.drawRoundedRect(rect, 6, 6)
        painter.setFont(font(13, active))
        painter.setPen(QColor(GREEN if active or hover else INK))
        text_rect = rect.adjusted(10, 0, -29, 0)
        text = painter.fontMetrics().elidedText(str(index.data() or ""), Qt.ElideMiddle, text_rect.width())
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, text)
        if active:
            icon("check", GREEN).paint(painter, rect.right()-24, rect.center().y()-8, 17, 17)
        painter.restore()


class Choice(QComboBox):
    def __init__(self, values, value="", change=None):
        super().__init__()
        view = QListView()
        self.setView(view)
        self.setItemDelegate(ChoiceRows(self))
        self.setMaxVisibleItems(10)
        view.setUniformItemSizes(True)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setMouseTracking(True)
        view.setSpacing(0)
        view.setStyleSheet("QListView{background:white;padding:4px;border:1px solid #cedbdd;outline:none;}")
        self.setCursor(Qt.PointingHandCursor)
        self.addItems(values)
        self.setCurrentText(value)
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(92)
        if change:
            self.currentTextChanged.connect(change)

    def showPopup(self):
        width = max((self.fontMetrics().horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        self.view().setMinimumWidth(min(max(self.width()-2, width + 66), 520))
        super().showPopup()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        icon("down").paint(painter, self.width() - 26, self.height() // 2 - 8, 16, 16)

    def wheelEvent(self, e):
        e.ignore()


class Check(QCheckBox):
    def paintEvent(self, e):
        super().paintEvent(e)
        if self.isChecked():
            p = QPainter(self)
            icon("check", WHITE).paint(p, 1, (self.height()-16)//2, 16, 16)


def segment(names, action, current=0):
    w, h = panel("seg", 2, 3, False)
    group = QButtonGroup(w)
    for i, (text, glyph) in enumerate(names):
        b = button(text, None, glyph, "tab", height=34)
        b.setCheckable(True)
        b.setChecked(i == current)
        if glyph:
            b.toggled.connect(lambda checked, b=b, g=glyph: b.setIcon(icon(g, GREEN if checked else MID)))
            if i == current:
                b.setIcon(icon(glyph, GREEN))
        group.addButton(b, i)
        h.addWidget(b)
    group.idClicked.connect(action)
    w.setFixedHeight(40)
    w.group = group
    return w


def field(name, widget):
    col = layout(gap=7)
    col.addWidget(label(name, 13, MID, True))
    col.addWidget(widget)
    return col


def clear(box):
    while box.count():
        item = box.takeAt(0)
        child = item.widget()
        if child:
            child.hide()
            child.deleteLater()
        elif item.layout():
            clear(item.layout())


def clock(seconds):
    secs = max(0, int(seconds or 0))
    h, s = divmod(secs, 3600)
    m, s = divmod(s, 60)
    return (f"{h}:" if h else "") + f"{m:02d}:{s:02d}"


class LinkEdit(QLineEdit):
    pasted = Signal(str)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Paste):
            self.pasted.emit(QApplication.clipboard().text().strip())
        else:
            super().keyPressEvent(event)

    def insertFromClipboard(self):
        self.pasted.emit(QApplication.clipboard().text().strip())

    def contextMenuEvent(self, event):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.addAction("Colar na fila" if getattr(self, "queue_mode", False) else "Colar e baixar", self.insertFromClipboard)
        menu.addAction("Colar para editar", self.paste)
        menu.addSeparator()
        menu.addAction("Copiar", self.copy)
        menu.addAction("Selecionar tudo", self.selectAll)
        menu.addAction("Limpar", self.clear)
        menu.exec(event.globalPos())
        menu.deleteLater()


class Wave(QWidget):
    """Ink background and custom flowing line art clipped to the panel."""
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(0, 0, w, h), 18, 18)
        p.setClipPath(shape)
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0, QColor("#102630"))
        bg.setColorAt(.62, QColor("#10343e"))
        bg.setColorAt(1, QColor("#095547"))
        p.fillRect(self.rect(), bg)
        ink = QLinearGradient(.29*w, 0, w, 0)
        ink.setColorAt(0, QColor(32, 227, 200, 0))
        ink.setColorAt(.58, QColor(42, 202, 185, 137))
        ink.setColorAt(1, QColor(132, 255, 183, 169))
        p.setPen(QPen(ink, .95))
        for i in range(29):
            t = i / 28
            line = QPainterPath(QPointF(w*.28, h*(.45+.48*t)))
            line.cubicTo(w*.52, h*(.8-1.04*t), w*.53, h*(-.3+1.5*t), w*.69, h*(.14+.28*t))
            line.cubicTo(w*.84, h*(.36-1.2*t), w*.86, h*(-.39+1.54*t), w*1.04, h*(.13+.33*t))
            p.drawPath(line)


class Progress(QFrame):
    def __init__(self, stop, pause=None):
        super().__init__()
        self.setObjectName("box")
        box = layout(self, 7, (18, 12, 16, 15))
        self.name = Ellipsis("", 14, INK, True)
        self.status = Ellipsis("", 13, MID)
        self.percent = label("", 13, GREEN, True)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(5)
        self.pause = button("", pause, "pause", "quiet", "Pausar", 33)
        if pause is None:
            self.pause.hide()
        self.cover = QLabel()
        self.cover.hide()
        info = layout(gap=0)
        info.addWidget(self.name)
        info.addWidget(self.status)
        line = row(self.cover, info, self.percent, self.pause,
                   button("", stop, "close", "quiet", "Cancelar", 33), gap=8)
        line.setStretch(1, 1)
        box.addLayout(line)
        box.addWidget(self.bar)
        self.hide()

    def start(self, name):
        self.name.setText(name)
        self.pause.setIcon(icon("pause"))
        self.pause.setToolTip("Pausar")
        self.cover.hide()
        self.progress(("Preparando…", -1))
        self.show()

    def progress(self, data):
        text, number = data
        self.status.setText(text)
        self.bar.setRange(0, 100 if number >= 0 else 0)
        self.bar.setValue(max(0, number))
        self.percent.setText(f"{number}%" if number >= 0 else "")


def confirm(owner, text, message, yes):
    dlg = QDialog(owner)
    dlg.setWindowTitle("Whisper Studio")
    dlg.setFixedWidth(445)
    body = layout(dlg, 16, 24)
    body.addWidget(label(text, 19, INK, True, True))
    body.addWidget(label(message, 14, MID, wrap=True))
    body.addLayout(row(1, button("Voltar", dlg.reject), button(yes, dlg.accept, kind="main")))
    result = dlg.exec()
    dlg.deleteLater()
    return result == QDialog.Accepted
