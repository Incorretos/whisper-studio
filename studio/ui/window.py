import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QSize, QUrl, QEvent
from PySide6.QtGui import QShortcut, QKeySequence, QIcon, QCursor, QDesktopServices
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QStackedWidget, QScrollArea,
    QButtonGroup, QFileDialog, QMenu, QFrame, QLineEdit, QLabel, QSizePolicy)
from studio.engine.library import Store, RESOURCES, scan, save, read, last_saved_in
from studio.engine.covers import prune
from .explorer import select_file
from .style import GREEN, MID, WHITE, INK, MINT, MUTED, QSS, icon
from .widgets import (layout, row, panel, button, label, symbol, confirm, Choice,
                      Ellipsis, segment, Progress)
from .media import MediaGrid, Player, CoverCache
from .tasks import Tasks
from .downloads import Downloads
from .activities import Activities
from .desktop import Desktop
from .catalog import Catalog
from .tools import Tools
from .updates import Updates


class Window(Downloads, Activities, Desktop, Catalog, Tools, Updates, QMainWindow):
    def __init__(self, store=None):
        super().__init__()
        self.store = store or Store()
        self.cfg = self.store.cfg
        self.tasks = Tasks(self)
        self.covers = CoverCache(self.tasks, self.store.cache)
        self.catalog_init()
        self.items = []
        self.refresh_token = 0
        self.refresh_delay = QTimer(self, interval=180, singleShot=True)
        self.refresh_delay.timeout.connect(self.refresh)
        self.busy = {}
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
        self.duplicate_actions = QWidget()
        actions = layout(self.duplicate_actions, 4, 0, False)
        actions.addWidget(button("Abrir pasta", lambda: self.open_folder(self.duplicate_path), kind="link", height=31))
        actions.addWidget(button("Baixar de novo", self.repeat_download, kind="main", height=31))
        self.duplicate_actions.hide()
        body.addWidget(self.duplicate_actions)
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
        self.connect_desktop()
        QTimer.singleShot(4500, self, self.auto_check)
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
            ("", "PRINCIPAL", ""), ("home", "Baixar", "download"), ("queue", "Atividades", "queue"),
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
        self.foot.setVisible(bool(self.running) and key != "queue")
        if key == "home":
            self.link.setFocus()
        elif key == "library":
            self.filter_library()
            self.refresh()
        elif key == "queue":
            self.queue_input.setFocus()
            self.show_queue(False)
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

    def repeat_download(self):
        self.notice_slot.hide()
        self.duplicate_again()

    def toast(self, text, error=False):
        self.duplicate_actions.hide()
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
        menu.addAction(icon("folder"), "Abrir pasta", lambda: self.open_folder())
        menu.addAction(icon("convert"), "Alterar pasta…", self.change_folder)
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def open_folder(self, file=None):
        folder = file.parent if file is not None else Path(self.cfg["download_path"])
        entries = self.store.entries

        def locate(*_):
            if file is None:
                folder.mkdir(parents=True, exist_ok=True)
                target = last_saved_in(folder, entries)
            elif file.is_file():
                target = file
            else:
                raise FileNotFoundError("Arquivo movido ou excluído. Atualizando a biblioteca.")
            if target is not None and sys.platform == "win32":
                try:
                    select_file(target)
                    return True
                except OSError:
                    return False

        def finished(key, selected):
            if key == "error":
                self.toast(selected, True)
                self.refresh()
            elif key == "done" and not selected:
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                    self.toast("Não foi possível abrir a pasta.", True)
                elif selected is False:
                    self.toast("O Explorador abriu a pasta, mas não conseguiu selecionar o arquivo.", True)

        self.tasks.submit(locate, finished)

    def change_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Pasta de downloads", self.cfg["download_path"])
        if path:
            self.pref("download_path", path)
            for b in self.folders:
                self.folder_text(b)
            self.setting_path.setText(path)
            self.refresh()

    def refresh(self):
        self.refresh_delay.stop()
        self.refresh_token += 1
        token = self.refresh_token
        data = self.cfg["download_path"], list(self.store.entries), list(self.cfg.get("hidden", []))

        def finished(key, value):
            if key == "done" and self.refresh_token == token:
                self.items = value
                self.favorites = set(self.cfg.get("favorites", []))
                self.history_source = None
                self.ensure_index()
                if not self.recent.isHidden():
                    self.recent.set_items([item for item in value if item.size])
                self.filter_library()
                if self.page_key == "queue" and self.queue_filter.currentIndex() == 3:
                    self.show_queue(False)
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
        self.kind_tabs = tabs
        col.addLayout(row(tabs, (self.search, 1), self.sort))
        self.catalog_controls(col)
        self.library = MediaGrid(self)
        col.addWidget(self.library)
        self.more = button("Mostrar mais", self.load_more, "down")
        col.addWidget(self.more)
        col.addStretch()

    def clear_history(self):
        if confirm(self, "Limpar histórico?", "Os arquivos continuam no computador. Os favoritos, as associações a coleções e os registros da biblioteca serão removidos.", "Limpar"):
            self.store.forget({i.path for i in self.items})
            self.clear_selection()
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
        visible = self.filtered_items(visible)
        n = len(visible)
        amount = sum(i.size for i in visible) / 1048576
        unit = f"{amount/1024:.2f} GB" if amount > 1024 else f"{amount:.1f} MB"
        self.total.setText(f"{n} {'arquivo' if n == 1 else 'arquivos'}" + (f"   ·   {unit}".replace(".", ",") if n else ""))
        scope = self.filter_keys.get("collection") or ("Idênticos" if self.filter_keys.get("identical") else "")
        if scope:
            self.total.setText(scope + "  ·  " + self.total.value)
        if self.index_job:
            self.total.setText("Analisando arquivos…")
        if self.page_key == "library":
            self.selection.intersection_update(i.path for i in visible[:self.library_limit])
            self.library.set_items(visible[:self.library_limit])
            self.redraw_selection()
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
        group = self.group_for(item)
        if item.size:
            menu.addAction(icon("copy"), "Copiar arquivo" if len(group)==1 else f"Copiar {len(group)} arquivos",
                           lambda: self.copy_media(group))
            if len(group) == 1:
                menu.addAction(icon("play"), "Reproduzir", lambda: self.play(item))
                menu.addAction(icon("folder"), "Abrir pasta", lambda: self.open_folder(item.path))
                menu.addAction(icon("edit"), "Renomear…", lambda: self.rename_item(item))
            menu.addSeparator()
            starred = all(str(i.path) in self.favorites for i in group)
            menu.addAction(icon("star"), "Remover dos favoritos" if starred else "Favoritar", lambda: self.toggle_star(group))
            self.collection_actions(menu, group)
            menu.addAction(icon("convert"), "Converter", lambda: self.add_files([i.path for i in group]))
            if len(group)==1:
                menu.addAction(icon("voice"), "Transcrever", lambda: self.set_speech(item.path))
            menu.addSeparator()
        if len(group) == 1:
            if item.url:
                menu.addAction(icon("link"), "Copiar link", lambda: QApplication.clipboard().setText(item.url))
            menu.addAction(icon("copy"), "Copiar nome", lambda: QApplication.clipboard().setText(item.path.name))
        menu.addAction(icon("close"), "Remover do histórico", lambda: self.forget(item))
        if item.size:
            menu.addAction(icon("trash"), "Mover para a Lixeira…", lambda: self.trash_media(group))
        menu.exec(pos or QCursor.pos())
        menu.deleteLater()

    def forget(self, item):
        self.store.forget({i.path for i in self.group_for(item)})
        self.clear_selection()
        self.refresh()
        self.toast("Removido do histórico. O arquivo continua na pasta.")

    def saved(self, info):
        self.store.add(*info)
        self.refresh_delay.start()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        local = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if not local:
            urls = [u.toString() for u in event.mimeData().urls() if u.scheme() in ("http", "https")]
            self.submit_text("\n".join(urls) or event.mimeData().text(), self.page_key == "queue")
        elif local[0].suffix.lower() in (".txt", ".html", ".htm"):
            self.submit_source(local[0])
        elif self.page_key == "speech":
            self.set_speech(local[0])
        else:
            self.add_files(local)
        event.acceptProposedAction()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "peek"):
            compact = event.size().width() <= 1010
            self.peek.setText("" if compact else "  Prévia")
            self.peek.setFixedWidth(36 if compact else 78)
            self.peek.setStyleSheet("padding:0;")

    def keyPressEvent(self, e):
        if self.catalog_keys(e):
            return
        if e.matches(QKeySequence.Paste) and self.page_key in ("home", "queue", "facebook"):
            self.submit_text(QApplication.clipboard().text(), self.page_key == "queue")
            return
        super().keyPressEvent(e)

    def changeEvent(self, e):
        super().changeEvent(e)
        if (e.type() == QEvent.WindowStateChange and self.isMinimized()
                and hasattr(self, "tray") and self.cfg.get("tray") and self.tray.isVisible()
                and self.tray.isSystemTrayAvailable()):
            self.hide()

    def closeEvent(self, e):
        if not self.exiting and self.cfg.get("tray") and self.tray.isVisible() and self.tray.isSystemTrayAvailable():
            e.ignore()
            self.hide()
            return
        if self.busy and not confirm(self, "Interromper e sair?", "Os links comuns ficam na fila para retomar. Códigos de página e links temporários não são guardados.", "Sair"):
            e.ignore()
            return
        self.save_jobs()
        self.disconnect_desktop()
        self.refresh_delay.stop()
        self.tasks.close()
        self.cfg.update(width=self.normalGeometry().width(), height=self.normalGeometry().height())
        self.store.commit()
        super().closeEvent(e)


def run():
    args = list(sys.argv)
    diagnostics = "--self-test" in args
    if diagnostics:
        args += ["-platform", "offscreen"]
    elif sys.platform == "win32":
        args += ["-platform", "windows:darkmode=0"]
    app = QApplication(args)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    app.setApplicationName("Whisper Studio")
    from studio.engine.release import VERSION
    app.setApplicationVersion(VERSION)
    if diagnostics:
        import tempfile
        from studio.engine.process import tool, HIDDEN
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp), Path(tmp))
            store.cfg.update(download_path=tmp, app_check=False, hover=False)
            window = Window(store)
            window.show()
            for page in ("home", "queue", "library", "settings", "conversion", "facebook", "help"):
                window.go(page)
                app.processEvents()
                if window.stack.currentWidget() != window.pages[page] or window.grab().isNull():
                    sys.exit(2)
            if window.windowIcon().pixmap(32,32).isNull():
                sys.exit(3)
            for exe in ("ffmpeg", "ffprobe", "yt-dlp"):
                result = subprocess.run([tool(exe), "--version" if exe=="yt-dlp" else "-version"],
                    capture_output=True, timeout=30, creationflags=HIDDEN)
                if result.returncode:
                    sys.exit(4)
            window.close()
        return
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    import hashlib
    from studio.engine.library import DATA
    key = "WhisperStudio-" + hashlib.sha256(str(DATA).encode()).hexdigest()[:18]
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.UserAccessOption)
    from PySide6.QtCore import QLockFile
    DATA.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(DATA / "studio.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        client = QLocalSocket()
        client.connectToServer(key)
        client.waitForConnected(1200)
        return
    server.listen(key)
    window = Window()
    def wake():
        while server.hasPendingConnections():
            server.nextPendingConnection().deleteLater()
        window.restore_window()
    server.newConnection.connect(wake)
    window.show()
    sys.exit(app.exec())
