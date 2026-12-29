from collections import OrderedDict
from pathlib import Path

import shiboken6
from PySide6.QtCore import Qt, QSize, QRectF, QRect, QUrl, QTimer
from PySide6.QtGui import (QImage, QPen, QPixmap, QPainter, QColor, QPainterPath, QShortcut,
    QLinearGradient, QKeySequence, QDesktopServices)
from PySide6.QtWidgets import (QWidget, QDialog, QLabel, QSlider, QSizePolicy,
    QGridLayout, QMenu, QApplication, QFrame)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget

from studio.engine.covers import local_cover, motion_frames
from studio.engine.catalog import platform
from .widgets import layout, button, row, Ellipsis, clear, clock, label
from .style import icon, font, INK, GREEN, MID, WHITE, MINT


class CoverCache:
    def __init__(self, tasks, folder):
        self.tasks = tasks
        self.folder = folder
        self.pending = {}
        self.cache = OrderedDict()

    def request(self, item, widget):
        if not item.size:
            return
        if item in self.cache:
            self.cache.move_to_end(item)
            widget.accept(self.cache[item])
        elif item in self.pending:
            self.pending[item].append(widget)
        else:
            self.pending[item] = [widget]
            self.tasks.submit(lambda *_: local_cover(item, self.folder),
                              lambda k, v: self.ready(item, k, v), image=True)

    def ready(self, item, key, result):
        waiting = self.pending.pop(item, [])
        if key != "done":
            return
        data, duration, width, height = result
        pix = QPixmap()
        if data:
            pix.loadFromData(data)
        self.cache[item] = pix, duration, width, height
        if len(self.cache) > 48:
            self.cache.popitem(last=False)
        for target in waiting:
            if shiboken6.isValid(target):
                target.accept(self.cache[item])


class Cover(QWidget):
    def __init__(self, app, item):
        super().__init__()
        self.app, self.item = app, item
        self.pix = QPixmap()
        self.duration = 0
        self.drag_origin = None
        self.movie = None
        self.frames = []
        self.hover_timer = QTimer(self, interval=530, singleShot=True)
        self.hover_timer.timeout.connect(self.animate)
        self.animation = QTimer(self, interval=240)
        self.animation.timeout.connect(self.step)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Reproduzir " + item.title)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(str(item.path))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(148)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: app.item_menu(item, self.mapToGlobal(pos)))
        app.covers.request(item, self)

    def accept(self, data):
        self.pix, self.duration, width, height = data
        self.setToolTip(self.item.path.name + (f"\n{width} × {height}" if width else ""))
        self.update()

    def resizeEvent(self, event):
        if self.minimumWidth() != self.maximumWidth():
            self.setFixedHeight(round(self.width() * 9/16))

    def animate(self):
        if not self.underMouse() or not self.item.size or self.item.audio:
            return
        media, duration = self.item, self.duration
        def ready(key, data):
            if not shiboken6.isValid(self) or self.movie is not control or key != "done" or not self.underMouse():
                return
            stride = 288 * 162 * 3
            self.frames = [QPixmap.fromImage(QImage(data[n:n+stride], 288, 162, 864, QImage.Format_RGB888))
                           for n in range(0, len(data)-stride+1, stride)]
            if self.frames:
                self.animation.start()
                self.update()
        control = self.app.tasks.submit(lambda c, _: motion_frames(c, media, duration), ready, image=True)
        self.movie = control

    def step(self):
        if self.frames:
            self.frames.append(self.frames.pop(0))
            self.update()

    def enterEvent(self, e):
        if self.app.cfg.get("hover", True):
            self.hover_timer.start()
        self.update()

    def leaveEvent(self, e):
        self.hover_timer.stop()
        self.animation.stop()
        self.frames.clear()
        if self.movie:
            self.movie.cancel()
            self.movie = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag_origin = e.position().toPoint()
            self.setFocus()

    def mouseMoveEvent(self, e):
        if self.drag_origin is not None and (e.position().toPoint()-self.drag_origin).manhattanLength() >= QApplication.startDragDistance():
            self.drag_origin = None
            self.app.drag_media(self.item, self)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.drag_origin is None:
            return
        self.drag_origin = None
        if self.rect().contains(e.position().toPoint()):
            if e.position().x() < 38 and e.position().y() < 38 and self.item.size:
                self.app.toggle_star([self.item])
            elif e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier) and self.app.page_key == "library":
                self.app.select_item(self.item, bool(e.modifiers() & Qt.ShiftModifier))
            else:
                self.app.play(self.item)

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy):
            self.app.copy_media(self.app.group_for(self.item))
        elif e.key() == Qt.Key_F2:
            self.app.rename_item(self.item)
        elif e.key() in (Qt.Key_Return, Qt.Key_Space):
            self.app.play(self.item)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = self.rect()
        path = QPainterPath()
        path.addRoundedRect(QRectF(r), 12, 12)
        p.setClipPath(path)
        if self.frames:
            p.drawPixmap(r, self.frames[0])
        elif self.pix.isNull():
            gradient = QLinearGradient(0, 0, self.width(), self.height())
            gradient.setColorAt(0, QColor("#14383f" if self.item.audio else "#dbe5e7"))
            gradient.setColorAt(1, QColor("#116955" if self.item.audio else "#eef2f3"))
            p.fillRect(r, gradient)
            color = MINT if self.item.audio else "#789096"
            icon("voice" if self.item.audio else "video", color).paint(p, r.center().x()-21, r.center().y()-21, 42, 42)
        else:
            p.drawPixmap(r, self.pix)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(5, 16, 23, 196))
        if self.duration and self.width() > 120:
            p.setFont(font(12, True))
            timing = clock(self.duration)
            width = p.fontMetrics().horizontalAdvance(timing) + 14
            box = QRect(r.right()-width-8, r.bottom()-30, width, 22)
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor(WHITE))
            p.drawText(box, Qt.AlignCenter, timing)
        if (self.underMouse() or self.hasFocus()) and not self.frames:
            p.fillRect(r, QColor(6, 22, 27, 66))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#f6fffc"))
            p.drawEllipse(r.center(), 23, 23)
            icon("play" if self.item.size else "folder", INK).paint(p, r.center().x()-10, r.center().y()-11, 22, 22)


        favorite = str(self.item.path) in self.app.favorites
        selected = self.item.path in self.app.selection and self.app.page_key == "library"
        if self.item.size and (favorite or self.underMouse() or self.hasFocus()):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(15, 33, 39, 192))
            p.drawEllipse(7, 7, 28, 28)
            icon("favorite" if favorite else "star", "#ffd770" if favorite else WHITE).paint(p, 12, 12, 18, 18)
        if selected:
            p.setClipping(False)
            p.setPen(QPen(QColor(GREEN), 4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(2,2,-2,-2), 11, 11)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(GREEN))
            p.drawEllipse(r.width()-31, 6, 24, 24)
            icon("check", WHITE).paint(p, r.width()-27, 10, 16, 16)


class MediaGrid(QWidget):
    def __init__(self, app, home=False):
        super().__init__()
        self.app, self.home, self.items = app, home, []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(20)
        self.grid.setVerticalSpacing(21)
        self.grid.setAlignment(Qt.AlignTop)
        self.cols = 0
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

    def set_items(self, items):
        if self.items == items and self.grid.count():
            return
        self.items = items
        self.draw()

    def resizeEvent(self, e):
        if self.columns() != self.cols:
            QTimer.singleShot(0, self.reflow)

    def columns(self):
        if not self.home and self.app.cfg.get("list_view"):
            return 1
        return max(2, min(5, (self.width()+20)//265))

    def reflow(self):
        if shiboken6.isValid(self) and self.cols != self.columns():
            self.draw()

    def draw(self):
        clear(self.grid)
        self.cols = self.columns()
        self.grid.setVerticalSpacing(8 if self.cols == 1 else 21)
        for i in range(5):
            self.grid.setColumnStretch(i, int(i < self.cols))
        if not self.items:
            message = "Seus downloads vão aparecer aqui." if self.home else "Nenhum arquivo encontrado."
            title = label(message, 14, MID)
            title.setAlignment(Qt.AlignCenter)
            title.setMinimumHeight(136)
            title.setStyleSheet(title.styleSheet() + "border:1px dashed #cddbdc;border-radius:12px;")
            self.grid.addWidget(title, 0, 0, 1, self.cols)
            return
        entries = self.items[:self.cols*2] if self.home else self.items
        for index, item in enumerate(entries):
            cover = Cover(self.app, item)
            if self.cols == 1:
                card = QFrame()
                card.setObjectName("box")
                col = layout(card, 12, (10, 8, 12, 8), False)
                cover.setFixedSize(108, 61)
                col.addWidget(cover)
                body = layout(gap=0)
                body.addWidget(Ellipsis(item.title, 14, INK, True))
                body.addWidget(Ellipsis(platform(item.url) + "  ·  " + item.detail + "  ·  " + "/".join(reversed(item.date[:10].split("-"))), 12, MID))
                col.addLayout(body, 1)
                col.addWidget(button("", lambda i=item: self.app.copy_media(self.app.group_for(i)), "copy", "quiet", "Copiar arquivo", 34))
                col.addWidget(button("", lambda i=item: self.app.item_menu(i), "more", "quiet", "Mais ações", 34))
                self.grid.addWidget(card, index, 0)
                continue
            card = QWidget()
            col = layout(card, 0)
            col.addWidget(cover)
            col.addSpacing(7)
            more = button("", lambda i=item: self.app.item_menu(i), "more", "quiet", "Mais ações", 28)
            name = Ellipsis(item.title, 14, INK, True)
            name.setToolTip(item.path.name)
            col.addLayout(row((name, 1), more, gap=4))
            date = item.date[:10].split("-")
            date = "/".join(reversed(date)) if len(date) == 3 else ""
            source = platform(item.url) + "  ·  " if item.url else ""
            col.addWidget(Ellipsis(source + item.detail + (f"  ·  {date}" if date else ""), 12, MID))
            self.grid.addWidget(card, index//self.cols, index%self.cols)


class Player(QDialog):
    def __init__(self, app, item):
        super().__init__(app)
        self.setWindowTitle(item.path.name)
        self.setObjectName("player")
        self.setStyleSheet("QDialog#player{background:#101d24;}")
        self.resize(min(920, app.width()-40), min(650, app.height()-40))
        box = layout(self, 12, 17)
        line = row((Ellipsis(item.title, 16, WHITE, True), 1), button("Abrir fora", lambda:
                  QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path))), "open", "glass"))
        box.addLayout(line)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(.7)
        self.player.setAudioOutput(self.audio)
        self.video = QVideoWidget(self)
        self.video.setAspectRatioMode(Qt.KeepAspectRatio)
        self.player.setVideoOutput(self.video)
        if item.audio:
            self.video.hide()
            art = QLabel()
            art.setAlignment(Qt.AlignCenter)
            art.setPixmap(icon("voice", MINT).pixmap(104, 104))
            box.addWidget(art, 1)
        else:
            box.addWidget(self.video, 1)
        self.err = label("", 14, "#ffb5ac", wrap=True)
        self.err.hide()
        box.addWidget(self.err)
        self.player.errorOccurred.connect(self.failed)
        self.track = QSlider(Qt.Horizontal)
        self.track.setRange(0, 0)
        self.track.sliderMoved.connect(self.player.setPosition)
        self.track.sliderReleased.connect(lambda: self.player.setPosition(self.track.value()))
        self.player.positionChanged.connect(self.position)
        self.player.durationChanged.connect(lambda t: self.track.setRange(0, t))
        self.time = label("00:00 / 00:00", 13, WHITE)
        self.toggle = button("", self.toggle_play, "play", "glass", "Reproduzir ou pausar (Espaço)")
        self.player.playbackStateChanged.connect(lambda state: self.toggle.setIcon(
            icon("pause" if state == QMediaPlayer.PlayingState else "play", WHITE)))
        volume = QSlider(Qt.Horizontal)
        volume.setFixedWidth(86)
        volume.setRange(0, 100)
        volume.setValue(70)
        volume.valueChanged.connect(lambda v: self.audio.setVolume(v/100))
        box.addLayout(row(self.toggle, self.time, (self.track, 1),
                          button("", lambda: self.audio.setMuted(not self.audio.isMuted()), "volume", "glass", "Som"),
                          volume, button("", self.full, "full", "glass", "Tela cheia (F)")))
        for key, fn in (("Space", self.toggle_play), ("F", self.full),
                        ("Right", lambda: self.player.setPosition(self.player.position()+5000)),
                        ("Left", lambda: self.player.setPosition(max(0, self.player.position()-5000)))):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(fn)
        self.player.setSource(QUrl.fromLocalFile(str(item.path)))
        self.player.play()

    def failed(self, *args):
        self.err.setText("Não foi possível reproduzir aqui. Use “Abrir fora” para abrir no seu player.")
        self.err.show()

    def full(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def reject(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            super().reject()

    def done(self, result):
        self.player.stop()
        self.player.setSource(QUrl())
        super().done(result)

    def position(self, t):
        if not self.track.isSliderDown():
            self.track.setValue(t)
        self.time.setText(clock(t/1000) + " / " + clock(self.player.duration()/1000))

    def toggle_play(self):
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()
