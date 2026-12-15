import os
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QSize, QUrl
from PySide6.QtGui import QShortcut, QKeySequence, QIcon, QCursor, QDesktopServices
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QStackedWidget, QScrollArea,
    QButtonGroup, QFileDialog, QMenu, QFrame, QLineEdit, QLabel, QSizePolicy)
from studio.engine.library import Store, RESOURCES, scan, save, read, MEDIA
from studio.engine.covers import prune
from .style import GREEN, MID, WHITE, INK, MINT, MUTED, QSS, icon
from .widgets import (layout, row, panel, button, label, symbol, confirm, Choice,
                      Ellipsis, segment, Progress)
from .media import MediaGrid, Player, CoverCache
from .tasks import Tasks
from .downloads import Downloads
from .tools import Tools
from .updates import Updates


class Window(Downloads, Tools, Updates, QMainWindow):
    def __init__(self, store=None):
        super().__init__()
        self.store = store or Store()
        self.cfg = self.store.cfg
        self.tasks = Tasks(self)
        self.covers = CoverCache(self.tasks, self.store.cache)
        self.items = []
        self.refresh_token = 0
        self.busy = {}
        self.queue = read(self.store.queue, [])
        self.draining = False
        self.current = None
        self.preview_run = None
        self.setWindowTitle("Whisper Studio")
        self.setWindowIcon(QIcon(str(RESOURCES / "icon.ico")))
        self.setMinimumSize(930, 590)
        area = self.screen().availableGeometry()
        self.resize(min(self.cfg.get("width", 1190), area.width()-20),
                    min(self.cfg.get("height", 898), area.height()-45))
        self.setAcceptDrops(True)
        root = QWidget()
        root.setObjectName("window")
        self.setCentralWidget(root)
        outer = layout(root, 0, 0, False)
        self.stack = QStackedWidget()
        self.pages = {}
        self.nav = {}
        outer.addWidget(self.sidebar())
        main = layout(gap=0)
        outer.addLayout(main, 1)
        self.notice_slot = QWidget()
        notice = layout(self.notice_slot, 0, (34, 14, 34, 0))
        self.notice, body = panel("banner", 10, (15, 8, 10, 8), False)
        self.message = label("", 13, INK, True, True)
        body.addWidget(self.message, 1)
        body.addWidget(button("", self.notice_slot.hide, "close", "quiet", "Fechar aviso", 28))
        notice.addWidget(self.notice)
        self.notice_slot.hide()
        self.timeout = QTimer(self, singleShot=True)
        self.timeout.timeout.connect(self.notice_slot.hide)
        main.addWidget(self.notice_slot)
        main.addWidget(self.stack, 1)
        self.foot = QWidget()
        status = layout(self.foot, 0, (32, 0, 32, 16))
        self.taskbar = Progress(self.stop_download, self.pause_download)
        status.addWidget(self.taskbar)
        self.foot.hide()
        main.addWidget(self.foot)
        self.folders = []
        self.home_page()
        self.library_page()
        self.queue_page()
        self.facebook_page()
        self.convert_page()
        self.speech_page()
        self.updates_page()
        self.settings_page()
        self.help_page()
        self.go("home")
        self.show_queue()
        for key, fn in (("Ctrl+Shift+V", self.quick_preview), ("Ctrl+L", self.focus_link),
                        ("Ctrl+J", lambda: self.go("library")), ("F5", self.refresh)):
            QShortcut(QKeySequence(key), self).activated.connect(fn)
        self.tasks.submit(lambda *_: prune(self.store.cache), lambda *_: None, image=True)
        self.refresh()
        self.store.commit()
        if not self.store.log.exists():
            save(self.store.log, self.store.entries)

    def sidebar(self):
        side, box = panel("side", 5, (15, 29, 15, 18))
        side.setFixedWidth(213)
        logo = symbol("mark", MINT, 28)
        logo.setFixedSize(39, 39)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet("background:#102e34;border-radius:12px;")
        brand = label("Whisper", 20, INK, True)
        top = row(logo, brand, label("Studio", 16, MID), 1, gap=5)
        top.setContentsMargins(7, 0, 0, 0)
        top.insertSpacing(1, 2)
        box.addLayout(top)
        self.nav_group = QButtonGroup(self)
        for key, name, glyph in [
            ("", "PRINCIPAL", ""), ("home", "Baixar", "download"), ("queue", "Fila", "queue"),
            ("library", "Biblioteca", "library"), ("", "FERRAMENTAS", ""),
            ("conversion", "Converter", "convert"), ("speech", "Transcrever", "voice"),
            ("facebook", "Facebook", "facebook"), ("", "", ""),
            ("updates", "Atualizações", "refresh"), ("settings", "Preferências", "settings"), ("help", "Ajuda", "help")]:
            if not name:
                box.addStretch()
                continue
            if not key:
                box.addSpacing(23 if name == "PRINCIPAL" else 18)
                heading = label(name, 11, "#738790", True)
                heading.setStyleSheet(heading.styleSheet() + "letter-spacing:1.2px;padding-left:14px;")
                box.addWidget(heading)
                box.addSpacing(3)
                continue
            b = button(" " + name, lambda k=key: self.go(k), glyph, "nav", height=42)
            b.setIconSize(QSize(20, 20))
            b.setCheckable(True)
            b.toggled.connect(lambda active, b=b, g=glyph: b.setIcon(icon(g, GREEN if active else MID)))
            self.nav_group.addButton(b)
            self.nav[key] = b
            if key == "queue":
                self.badge = QLabel(b)
                self.badge.setGeometry(139, 11, 31, 22)
                self.badge.setAlignment(Qt.AlignCenter)
                self.badge.setStyleSheet("background:#c8f0e6;color:#006050;border-radius:8px;font-size:12px;font-weight:600;")
                self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
            box.addWidget(b)
        return side

    def page(self, key, title, *actions):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        child = QWidget()
        col = layout(child, 19, (34, 28, 34, 30))
        col.setAlignment(Qt.AlignTop)
        col.addLayout(row(label(title, 28, INK, True), 1, *actions, gap=9))
        area.setWidget(child)
        self.stack.addWidget(area)
        self.pages[key] = area
        return col

    def go(self, key):
        self.nav[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])
        self.page_key = key
        if key == "home":
            self.link.setFocus()
        elif key == "library":
            self.filter_library()
            self.refresh()
        elif key == "queue":
            self.queue_input.setFocus()
        elif key == "updates":
            self.sync_voice_label()
            if not self.versions_checked:
                self.check_versions()
        elif key == "speech":
            self.voice_note()
            if not self.device_checked:
                self.detect_devices()
        elif key == "facebook":
            self.fb_link.setFocus()

    def updating(self):
        if "update" in self.busy:
            self.toast("Aguarde a atualização ou cancele na seção Atualizações.")
            return True
        return False

    def toast(self, text, error=False):
        self.notice.setObjectName("error" if error else "banner")
        self.notice.style().unpolish(self.notice)
        self.notice.style().polish(self.notice)
        self.message.setText(str(text)[:550])
        self.notice_slot.show()
        self.timeout.start(14500 if error else 4700)

    def pref(self, key, value):
        self.cfg[key] = value
        self.store.commit()

    def folder_control(self):
        b = button("", self.folder_menu, "folder", tip="Abrir ou alterar a pasta")
        b.setFixedWidth(196)
        self.folders.append(b)
        self.folder_text(b)
        return b

    def folder_text(self, b):
        path = Path(self.cfg["download_path"])
        b.setText("  " + b.fontMetrics().elidedText(path.name or str(path), Qt.ElideMiddle, 124) + "    ▾")
        b.setToolTip(str(path))

    def folder_menu(self):
        menu = QMenu(self)
        menu.addAction(icon("folder"), "Abrir pasta", self.open_folder)
        menu.addAction(icon("convert"), "Alterar pasta…", self.change_folder)
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def open_folder(self):
        path = Path(self.cfg["download_path"])
        try:
            path.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        except OSError as e:
            self.toast(e, True)

    def change_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Pasta de downloads", self.cfg["download_path"])
        if path:
            self.pref("download_path", path)
            for b in self.folders:
                self.folder_text(b)
            self.setting_path.setText(path)
            self.refresh()

    def refresh(self):
        self.refresh_token += 1
        token = self.refresh_token
        data = self.cfg["download_path"], list(self.store.entries), list(self.cfg.get("hidden", []))

        def finished(key, value):
            if key == "done" and self.refresh_token == token:
                self.items = value
                if not self.recent.isHidden():
                    self.recent.set_items([item for item in value if item.size])
                self.filter_library()
        self.tasks.submit(lambda *_: scan(*data), finished)

    def library_page(self):
        self.library_limit = 24
        self.category = 0
        col = self.page("library", "Biblioteca", button("", self.refresh, "refresh", "quiet", "Atualizar (F5)"),
                        self.folder_control())
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar na biblioteca")
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(40)
        self.search.textChanged.connect(lambda: self.filter_library(True))
        tabs = segment([("Todos", ""), ("Vídeos", "video"), ("Áudios", "audio")], self.select_kind)
        self.sort = Choice(["Mais recentes", "Mais antigos", "Nome", "Tamanho", "Ausentes"],
                           change=lambda _: self.filter_library(True))
        self.sort.setFixedWidth(155)
        col.addLayout(row(tabs, (self.search, 1), self.sort))
        self.total = label("", 13, MID, True)
        col.addLayout(row(self.total, 1, button("Limpar histórico", self.clear_history, "trash", "quiet", height=31)))
        self.library = MediaGrid(self)
        col.addWidget(self.library)
        self.more = button("Mostrar mais", self.load_more, "down")
        col.addWidget(self.more)
        col.addStretch()

    def clear_history(self):
        if confirm(self, "Limpar histórico?", "Os arquivos continuam no computador. Eles ficarão ocultos até você restaurá-los nas Preferências.", "Limpar"):
            self.store.forget({i.path for i in self.items})
            self.refresh()

    def load_more(self):
        self.library_limit += 24
        self.filter_library()

    def select_kind(self, number):
        self.category = number
        self.filter_library(True)

    def filter_library(self, reset=False):
        if reset:
            self.library_limit = 24
        mode = self.sort.currentIndex()
        visible = [item for item in self.items if (item.size == 0) == (mode == 4)
                   and self.search.text().strip().casefold() in item.path.name.casefold()
                   and (not self.category or int(item.audio) == self.category-1)]
        if mode == 1:
            visible.reverse()
        elif mode == 2:
            visible.sort(key=lambda i: i.title.casefold())
        elif mode == 3:
            visible.sort(key=lambda i: -i.size)
        n = len(visible)
        amount = sum(i.size for i in visible) / 1048576
        unit = f"{amount/1024:.2f} GB" if amount > 1024 else f"{amount:.1f} MB"
        self.total.setText(f"{n} {'arquivo' if n == 1 else 'arquivos'}" + (f"   ·   {unit}".replace(".", ",") if n else ""))
        if self.page_key == "library":
            self.library.set_items(visible[:self.library_limit])
        self.more.setVisible(n > self.library_limit)

    def play(self, item):
        if not item.path.is_file():
            self.toast("Arquivo ausente. Use o menu da mídia para copiar o link ou remover o registro.", True)
            self.refresh()
            return
        player = Player(self, item)
        player.exec()
        player.deleteLater()

    def item_menu(self, item, pos=None):
        menu = QMenu(self)
        if item.size:
            menu.addAction(icon("play"), "Reproduzir", lambda: self.play(item))
            menu.addAction(icon("folder"), "Abrir pasta", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path.parent))))
            menu.addAction(icon("convert"), "Converter", lambda: self.add_files([item.path]))
            menu.addAction(icon("voice"), "Transcrever", lambda: self.set_speech(item.path))
            menu.addSeparator()
        if item.url:
            menu.addAction(icon("link"), "Copiar link", lambda: QApplication.clipboard().setText(item.url))
        menu.addAction(icon("copy"), "Copiar nome", lambda: QApplication.clipboard().setText(item.path.name))
        menu.addAction(icon("trash"), "Remover do histórico", lambda: self.forget(item))
        menu.exec(pos or QCursor.pos())
        menu.deleteLater()

    def forget(self, item):
        self.store.forget({item.path})
        self.refresh()
        self.toast("Removido do histórico. O arquivo continua na pasta.")

    def saved(self, info):
        self.store.add(*info)
        self.refresh()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        local = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if not local:
            self.submit_text(event.mimeData().text(), self.page_key == "queue")
        elif local[0].suffix.lower() in (".txt", ".html", ".htm"):
            self.submit_source(local[0])
        elif self.page_key == "speech":
            self.set_speech(local[0])
        else:
            self.add_files(local)
        event.acceptProposedAction()

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Paste) and self.page_key in ("home", "queue", "facebook"):
            self.submit_text(QApplication.clipboard().text(), self.page_key == "queue")
            return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        if self.busy and not confirm(self, "Cancelar tarefas e sair?", "As tarefas em andamento serão interrompidas. A fila de links fica salva.", "Sair"):
            e.ignore()
            return
        self.tasks.close()
        self.cfg.update(width=self.normalGeometry().width(), height=self.normalGeometry().height())
        self.store.commit()
        super().closeEvent(e)


def run():
    args = list(sys.argv)
    if sys.platform == "win32":
        args += ["-platform", "windows:darkmode=0"]
    app = QApplication(args)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    app.setApplicationName("Whisper Studio")
    window = Window()
    window.show()
    sys.exit(app.exec())
