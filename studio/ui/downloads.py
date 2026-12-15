from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtWidgets import (QApplication, QLineEdit, QFrame, QWidget, QLabel, QDialog,
    QFileDialog, QListWidget, QListWidgetItem, QSizePolicy)
from PySide6.QtGui import QPixmap
from studio.engine.library import VIDEO_FORMATS, AUDIO_FORMATS, QUALITIES, save
from studio.engine.jobs import download, preview, is_source, is_url
from studio.engine.covers import remote_cover, preview_frame
from .style import INK, MID, MINT, GREEN, WHITE, icon
from .widgets import (layout, row, label, button, symbol, clear, Wave, LinkEdit,
    panel, Choice, segment, Check, Ellipsis, confirm, clock)
from .media import MediaGrid


class Downloads:
    def home_page(self):
        col = self.page("home", "Downloads", self.folder_control())
        hero = Wave()
        form = layout(hero, 19, (25, 22, 25, 24))
        form.addWidget(label("Novo download", 21, WHITE, True))
        box, line = panel("input", 10, (15, 0, 11, 0), False)
        box.setMinimumWidth(160)
        box.setFixedHeight(50)
        line.addWidget(symbol("link", MID, 20))
        self.link = LinkEdit()
        self.link.setObjectName("url")
        self.link.setPlaceholderText("Cole o link de um vídeo ou áudio")
        self.link.setClearButtonEnabled(True)
        self.link.pasted.connect(self.submit_text)
        self.link.returnPressed.connect(self.quick_download)
        self.link.textChanged.connect(self.edited)
        line.addWidget(self.link, 1)
        self.shortcut_hint = label("Ctrl + V", 11, MID, True)
        self.shortcut_hint.setStyleSheet(self.shortcut_hint.styleSheet()+"background:#edf2f4; border-radius:5px; padding:4px 7px;")
        self.shortcut_hint.setFixedHeight(25)
        line.addWidget(self.shortcut_hint)
        self.get_button = button("Colar e baixar", self.quick_download, "download", "mint", height=50)
        enqueue = button("Fila", lambda: self.quick_download(True), "add", "glass", "Adicionar à fila sem iniciar", 50)
        form.addLayout(row((box, 1), self.get_button, enqueue))
        col.addWidget(hero)
        options, opts = panel("box", 13, (16, 14, 16, 14))
        fmt = self.cfg["download_format"]
        self.audio = fmt in AUDIO_FORMATS
        self.kind = segment([("Vídeo", "video"), ("Áudio", "audio")], self.switch_kind, int(self.audio))
        self.format = Choice(AUDIO_FORMATS if self.audio else VIDEO_FORMATS, fmt,
                             lambda f: self.pref("download_format", f) if f else None)
        self.quality = Choice(QUALITIES, self.cfg["video_quality"], lambda v: self.pref("video_quality", v))
        if self.audio:
            self.quality.hide()
        self.format.setToolTip("Formato de saída. Original preserva o arquivo baixado.")
        self.quality.setToolTip("Qualidade máxima desejada, conforme a disponibilidade")
        self.expand = button("", self.options_toggle, "sliders", "quiet", "Legendas, playlist e sessão", 38)
        self.peek = button("Prévia", self.quick_preview, "eye", "quiet", "Ver antes de baixar (Ctrl+Shift+V)")
        opts.addLayout(row(self.kind, (self.format, 1), (self.quality, 1), self.peek, self.expand, gap=9))
        self.extra, advanced = panel("", 12, (3, 3, 3, 3))
        self.subtitles = Check("Legendas")
        self.automatic = Check("Legendas automáticas")
        self.playlist = Check("Playlist inteira")
        for w, key in ((self.subtitles, "dl_subs"), (self.automatic, "dl_auto_subs")):
            w.setChecked(bool(self.cfg.get(key)))
            w.toggled.connect(lambda on, k=key: self.pref(k, on))
        advanced.addLayout(row(self.subtitles, self.automatic, self.playlist, 1,
                               button("Sessão", lambda: self.go("settings"), "settings", "link")))
        self.extra.hide()
        opts.addWidget(self.extra)
        col.addWidget(options)
        self.preview_box, preview_layout = panel("box", 14, 14, False)
        self.preview_art = QLabel()
        self.preview_art.setFixedSize(144, 81)
        self.preview_art.setAlignment(Qt.AlignCenter)
        self.preview_art.setStyleSheet("background:#e7edef;border-radius:8px;")
        preview_layout.addWidget(self.preview_art)
        info = layout(gap=0)
        self.preview_name = Ellipsis("", 15, INK, True)
        self.preview_sub = Ellipsis("", 13, MID)
        info.addWidget(self.preview_name)
        info.addWidget(self.preview_sub)
        preview_layout.addLayout(info, 1)
        self.pick = button("Selecionar vídeos", self.pick_playlist, "queue")
        preview_layout.addWidget(self.pick)
        preview_layout.addWidget(button("", self.clear_preview, "close", "quiet", "Fechar prévia"))
        col.addWidget(self.preview_box)
        self.clear_preview()
        self.toggle_history = button("", self.toggle_recent, "up", "quiet", "Ocultar recentes", 32)
        col.addSpacing(1)
        col.addLayout(row(label("Baixados recentemente", 20, INK, True), self.toggle_history, 1,
                          button("Ver biblioteca", lambda: self.go("library"), "right", "link", height=33)))
        self.recent = MediaGrid(self, True)
        col.addWidget(self.recent)
        self.display_recent()
        col.addStretch()

    def options_toggle(self):
        self.extra.setVisible(self.extra.isHidden())
        self.expand.setIcon(icon("sliders", GREEN if self.extra.isVisible() else MID))

    def toggle_recent(self):
        self.pref("show_history", not self.cfg.get("show_history", True))
        self.display_recent()

    def display_recent(self):
        show = self.cfg.get("show_history", True)
        self.recent.setVisible(show)
        if show and self.items:
            self.recent.set_items([item for item in self.items if item.size])
        self.toggle_history.setIcon(icon("up" if show else "down"))
        self.toggle_history.setToolTip("Ocultar recentes" if show else "Mostrar recentes")

    def switch_kind(self, index):
        if self.audio == bool(index):
            return
        self.cfg["audio_fmt" if self.audio else "video_fmt"] = self.format.currentText()
        self.audio = bool(index)
        self.quality.setVisible(not self.audio)
        self.format.clear()
        self.format.addItems(AUDIO_FORMATS if self.audio else VIDEO_FORMATS)
        self.format.setCurrentText(self.cfg.get("audio_fmt" if self.audio else "video_fmt", ""))

    def focus_link(self):
        self.go("home")
        self.link.selectAll()

    def edited(self, text):
        self.get_button.setText("  Baixar" if text.strip() else "  Colar e baixar")
        self.shortcut_hint.setVisible(not text)
        self.clear_preview()

    def clear_preview(self):
        if self.preview_run:
            self.preview_run.cancel()
            self.preview_run = None
        self.preview_box.hide()
        self.preview_data = {}
        self.peek.setEnabled(True)

    def quick_preview(self):
        if self.updating():
            return
        if self.page_key != "home":
            self.go("home")
        url = self.link.text().strip() or QApplication.clipboard().text().strip()
        if not is_url(url):
            self.toast("Copie um link para ver a prévia.", True)
            return
        self.link.setText(url)
        self.clear_preview()
        self.preview_name.setText("Buscando informações…")
        self.preview_sub.setText(urlsplit(url).hostname)
        self.preview_art.setPixmap(icon("video").pixmap(35, 35))
        self.pick.hide()
        self.peek.setEnabled(False)
        self.preview_box.show()
        opts = dict(self.cfg)

        def result(key, data):
            if self.preview_run is not control:
                return
            self.peek.setEnabled(True)
            if key == "error":
                self.clear_preview()
                self.toast(data, True)
            elif key == "done":
                self.preview_data = data
                self.preview_name.setText(data["title"])
                count = len(data["entries"])
                self.preview_sub.setText(f"{count} vídeos" if count else
                    "  ·  ".join(filter(None, [urlsplit(url).hostname, clock(data["duration"]) if data["duration"] else ""])))
                self.pick.setVisible(bool(count))
                self.load_art(data["thumb"], self.preview_art, lambda: self.preview_run is control, url)
        control = self.tasks.submit(lambda c, _: preview(c, url, opts), result)
        self.preview_run = control

    def load_art(self, url, target, valid, fallback=None):
        def show(key, result):
            if valid() and key == "done" and result:
                pix = QPixmap()
                pix.loadFromData(result)
                target.setPixmap(pix.scaled(target.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
                target.show()
        def fetch(*_):
            if url:
                try:
                    image = remote_cover(url)
                    if image:
                        return image
                except (OSError, ValueError):
                    pass
            return preview_frame(fallback) if fallback else b""
        self.tasks.submit(fetch, show, image=True)

    def pick_playlist(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Escolher vídeos")
        dialog.resize(615, 490)
        col = layout(dialog, 14, 22)
        col.addWidget(label("Vídeos da playlist", 20, INK, True))
        choices = QListWidget()
        for i, name in self.preview_data["entries"]:
            entry = QListWidgetItem(f"{i}.  {name}")
            entry.setData(Qt.UserRole, i)
            entry.setCheckState(Qt.Checked)
            choices.addItem(entry)
        col.addWidget(choices, 1)

        def mark(state):
            for i in range(choices.count()):
                choices.item(i).setCheckState(state)
        col.addLayout(row(button("Todos", lambda: mark(Qt.Checked)), button("Nenhum", lambda: mark(Qt.Unchecked)), 1,
                          button("Baixar seleção", dialog.accept, "download", "main")))
        if dialog.exec():
            indices = [str(choices.item(i).data(Qt.UserRole)) for i in range(choices.count())
                       if choices.item(i).checkState() == Qt.Checked]
            if indices:
                self.submit_text(self.link.text(), False, ",".join(indices))
            else:
                self.toast("Selecione pelo menos um vídeo.", True)
        dialog.deleteLater()

    def quick_download(self, enqueue=False):
        self.submit_text(self.link.text().strip() or QApplication.clipboard().text(), enqueue)

    def options(self, indices=None):
        keys = ("download_path", "download_format", "video_quality", "browser_login", "dl_subs", "dl_auto_subs")
        return {**{k: self.cfg.get(k, "") for k in keys}, "playlist": self.playlist.isChecked(), "items": indices}

    def submit_text(self, text, enqueue=False, indices=None):
        if not enqueue and self.updating():
            return
        text = text.strip()
        if is_source(text):
            if enqueue:
                self.toast("O código da página não é salvo na fila. Use Facebook para baixar.", True)
            else:
                self.submit_source(text)
            return
        urls = list(dict.fromkeys(s.strip() for s in text.splitlines() if s.strip()))
        if not urls or not all(map(is_url, urls)):
            self.toast("Copie um link válido de vídeo ou áudio. Para vários, use um por linha.", True)
            return
        opts = self.options(indices)
        queued = enqueue or "download" in self.busy or len(urls) > 1
        if queued:
            known = [item["url"] for item in self.queue]
            added = [dict(url=u, opts=opts) for u in urls if u not in known and u != self.current]
            self.queue.extend(added)
            self.show_queue()
            self.toast(("Adicionado à fila." if len(added) == 1 else f"{len(added)} links adicionados à fila.")
                       if added else "O link já está na fila ou em andamento.")
            if not enqueue and added:
                self.draining = True
                self.advance_queue()
        else:
            self.begin(urls[0], opts)
        self.link.clear()
        self.fb_link.clear()
        self.queue_input.clear()
        self.clear_preview()

    def submit_source(self, source):
        if self.updating():
            return
        if "download" in self.busy:
            self.toast("Aguarde o download atual antes de enviar o código da página.", True)
            return
        self.begin(source, self.options())

    def begin(self, source, opts):
        self.current = source
        self.clear_preview()
        self.foot.show()
        title = "Publicação do Facebook" if isinstance(source, Path) or is_source(source) else source
        self.taskbar.start(title)
        self.taskbar.cover.setFixedSize(90, 51)
        self.live_image = None
        self.last_state = ("Conectando…", -1)
        self.last_saved = None

        def event(key, value):
            if key == "saved":
                self.last_saved = value[0]
                self.saved(value)
            elif key == "meta":
                title, image = value
                self.taskbar.name.setText(title or "Baixando")
                if image:
                    self.live_image = image
                    self.load_art(image, self.taskbar.cover, lambda: self.busy.get("download") is control and self.live_image == image)
            elif key == "progress":
                self.last_state = value
                if not control.paused.is_set():
                    self.taskbar.progress(value)
            else:
                self.foot.hide()
                del self.busy["download"]
                self.current = None
                if key == "done":
                    self.toast("Salvo em " + str(self.last_saved))
                elif key == "error":
                    self.toast(value, True)
                    if isinstance(source, str) and is_url(source) and not self.link.text():
                        self.link.setText(source)
                elif key == "cancelled":
                    self.toast("Download cancelado.")
                    self.draining = False
                self.show_queue()
                if self.draining:
                    self.advance_queue()

        control = self.tasks.submit(lambda c, send: download(c, send, source, opts), event)
        self.busy["download"] = control
        self.show_queue()

    def stop_download(self):
        if "download" in self.busy:
            self.busy["download"].cancel()
            self.taskbar.status.setText("Cancelando…")

    def pause_download(self):
        control = self.busy.get("download")
        if not control:
            return
        if control.paused.is_set():
            control.paused.clear()
            self.taskbar.progress(self.last_state)
            self.taskbar.pause.setIcon(icon("pause"))
            self.taskbar.pause.setToolTip("Pausar")
        else:
            control.paused.set()
            self.taskbar.status.setText("Pausado")
            self.taskbar.pause.setIcon(icon("play"))
            self.taskbar.pause.setToolTip("Retomar")

    def queue_page(self):
        self.run_queue = button("Iniciar fila", self.start_queue, "play", "main")
        self.empty_queue = button("Limpar", self.clear_queue, "trash", "quiet")
        col = self.page("queue", "Fila", self.empty_queue, self.run_queue)
        self.queue_input = LinkEdit()
        self.queue_input.queue_mode = True
        self.queue_input.pasted.connect(lambda text: self.submit_text(text, True))
        self.queue_input.setFixedHeight(42)
        self.queue_input.setPlaceholderText("Link do vídeo ou áudio")
        add = lambda: self.submit_text(self.queue_input.text() or QApplication.clipboard().text(), True)
        self.queue_input.returnPressed.connect(add)
        col.addLayout(row((self.queue_input, 1), button("Adicionar", add, "add"),
                          button("Colar na fila", lambda: self.submit_text(QApplication.clipboard().text(), True), "paste")))
        self.queue_list = layout(gap=10)
        col.addLayout(self.queue_list)
        col.addStretch()

    def show_queue(self):
        save(self.store.queue, self.queue)
        self.badge.setVisible(bool(self.queue))
        self.badge.setText(str(len(self.queue)))
        clear(self.queue_list)
        self.run_queue.setText("  Parar após este" if self.draining else "  Iniciar fila")
        self.run_queue.setEnabled(bool(self.queue) or self.draining)
        self.empty_queue.setEnabled(bool(self.queue))
        if not self.queue:
            w, box = panel(pad=38)
            for child in (symbol("queue", GREEN, 35), label("Nenhum link aguardando", 18, INK, True),
                          label("Use “Colar na fila” para adicionar vários links, um por linha.", 14, MID)):
                box.addWidget(child, 0, Qt.AlignHCenter)
            self.queue_list.addWidget(w)
        for i, item in enumerate(self.queue):
            w, line = panel("box", 12, (17, 12, 12, 12), False)
            line.addWidget(label(f"{i+1:02d}", 13, GREEN, True))
            info = layout(gap=0)
            info.addWidget(Ellipsis(item["url"], 14, INK, True))
            opts = item["opts"]
            info.addWidget(Ellipsis(opts["download_format"] + "  ·  " + opts["download_path"], 13, MID))
            line.addLayout(info, 1)
            if i:
                line.addWidget(button("", lambda i=i: self.move_up(i), "up", "quiet", "Mover para cima"))
            line.addWidget(button("", lambda i=i: self.remove_queued(i), "close", "quiet", "Remover da fila"))
            self.queue_list.addWidget(w)

    def move_up(self, i):
        self.queue.insert(i-1, self.queue.pop(i))
        self.show_queue()

    def remove_queued(self, i):
        self.queue.pop(i)
        self.show_queue()

    def clear_queue(self):
        if confirm(self, "Limpar fila?", "Os links que aguardam download serão removidos.", "Limpar"):
            self.queue.clear()
            self.draining = False
            self.show_queue()

    def start_queue(self):
        if self.updating():
            return
        self.draining = not self.draining
        self.advance_queue()

    def advance_queue(self):
        if "download" not in self.busy and self.draining:
            if self.queue:
                item = self.queue.pop(0)
                self.begin(item["url"], item["opts"])
            else:
                self.draining = False
        self.show_queue()

    def facebook_page(self):
        col = self.page("facebook", "Facebook", self.folder_control())
        w, box = panel(pad=24)
        box.addWidget(label("Link da publicação", 18, INK, True))
        self.fb_link = LinkEdit()
        self.fb_link.setFixedHeight(44)
        self.fb_link.setPlaceholderText("Cole o link do Facebook ou o código da página")
        self.fb_link.pasted.connect(self.submit_text)
        fn = lambda: self.submit_text(self.fb_link.text() or QApplication.clipboard().text())
        self.fb_link.returnPressed.connect(fn)
        box.addLayout(row((self.fb_link, 1), button("Baixar", fn, "download", "main", height=44)))
        col.addWidget(w)
        w, box = panel(pad=24)
        box.addWidget(label("Usar o código da página", 18, INK, True))
        box.addWidget(label("Para vídeos que você consegue assistir no navegador, mas que não abrem pelo link.", 14, MID, wrap=True))
        for i, text in enumerate(("Abra a publicação individual no navegador.", "Pressione Ctrl + U para abrir o código-fonte.",
                                  "Use Ctrl + A e Ctrl + C para copiar tudo."), 1):
            box.addLayout(row(label(f"0{i}", 13, GREEN, True), label(text, 14), 1))
        box.addLayout(row(button("Colar código e baixar", self.paste_code, "paste", "main"),
                          button("Abrir HTML ou TXT", self.open_source, "folder"), 1))
        col.addWidget(w)
        col.addWidget(label("O código é processado no computador e não fica salvo no histórico.", 13, MID))
        col.addStretch()

    def paste_code(self):
        text = QApplication.clipboard().text().strip()
        if is_source(text):
            self.submit_source(text)
        else:
            self.toast("Copie o código completo da página do Facebook.", True)

    def open_source(self):
        name, _ = QFileDialog.getOpenFileName(self, "Abrir página salva", "", "Página (*.html *.htm *.txt)")
        if name:
            self.submit_source(Path(name))
