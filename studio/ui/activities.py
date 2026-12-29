"""Downloads have independent controls, rows and immutable transfer settings."""
from pathlib import Path
import re
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (QApplication, QMenu, QListWidget, QListWidgetItem,
    QAbstractItemView, QLabel, QProgressBar, QDialog, QFileDialog)

from studio.engine.catalog import identity, private_url
from studio.engine.jobs import download, is_source, is_url, helpful
from studio.engine.library import AUDIO, AUDIO_FORMATS, VIDEO_FORMATS, QUALITIES
from studio.engine.transfer import task, fingerprint, persist, restore_queue, discard
from .widgets import button, label, layout, row, panel, Ellipsis, LinkEdit, Choice, confirm, symbol
from .style import icon, GREEN, INK, MID
from .widgets import Progress, clear


def rate(text):
    m = re.search(r"([\d.]+)\s*([KMG]?)i?B/s", text, re.I)
    return float(m[1]) * 1024 ** ("", "K", "M", "G").index(m[2].upper()) if m else 0


def caption(job):
    url = job["url"]
    if isinstance(url, Path) or is_source(url):
        return "Publicação do Facebook"
    return job.get("title") or url.partition("?")[0]


class WaitingList(QListWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setObjectName("jobs")
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setSpacing(2)
        self.setMinimumHeight(126)

    def dropEvent(self, event):
        src = self.currentRow()
        dst = self.indexAt(event.position().toPoint()).row()
        if dst < 0:
            dst = self.count()-1
        if 0 <= src != dst and self.count() <= len(self.owner.queue):
            self.owner.queue.insert(dst, self.owner.queue.pop(src))
            QTimer.singleShot(0, self.owner, self.owner.show_queue)
        event.ignore()


class Activities:
    def queue_page(self):
        self.running = {}
        self.queue, self.failures = restore_queue(self.store.queue, self.cfg)
        self.completed = []
        self.activity_rows = {}
        self.history_source = None
        self.queue_limit = 60
        self.draining = False
        self.focus_job = None
        self.run_queue = button("Iniciar fila", self.start_queue, "play", "main")
        self.empty_queue = button("", self.queue_actions, "more", "quiet", "Ações da fila")
        col = self.page("queue", "Atividades", self.run_queue, self.empty_queue)
        self.queue_input = LinkEdit()
        self.queue_input.queue_mode = True
        self.queue_input.pasted.connect(lambda text: self.submit_text(text, True))
        self.queue_input.setFixedHeight(42)
        self.queue_input.setPlaceholderText("Cole um ou mais links para baixar depois")
        add = lambda: self.submit_text(self.queue_input.text() or QApplication.clipboard().text(), True)
        self.queue_input.returnPressed.connect(add)
        col.addLayout(row((self.queue_input, 1), button("Colar na fila", add, "paste")))
        self.queue_filter = Choice(["Ativos e fila", "Aguardando", "Com erro", "Concluídos"])
        self.queue_filter.setFixedWidth(175)
        self.queue_filter.currentIndexChanged.connect(lambda _: self.show_queue(False))
        self.queue_info = Ellipsis("", 13, MID, True)
        self.retry_all = button("Repetir falhas", self.retry_failed, "refresh", "link")
        col.addLayout(row((self.queue_info, 1), self.retry_all, self.queue_filter))
        self.activity_box = layout(gap=9)
        col.addLayout(self.activity_box)
        self.waiting = WaitingList(self)
        col.addWidget(self.waiting)
        self.more_jobs = button("Mostrar mais", self.next_jobs, "down")
        col.addWidget(self.more_jobs)
        col.addStretch()
        self.status_tick = QTimer(self, interval=200)
        self.status_tick.timeout.connect(self.update_progress)

    def next_jobs(self):
        self.queue_limit += 60
        self.show_queue(False)

    def options(self, indices=None):
        keys = ("download_path", "download_format", "video_quality", "browser_login", "dl_subs", "dl_auto_subs")
        return {**{k: self.cfg.get(k, "") for k in keys}, "playlist": self.playlist.isChecked(), "items": indices,
                "clean_names": self.cfg.get("clean_names", True), "speed_limit": self.cfg.get("speed_limit", 0),
                "retries": self.cfg.get("retries", 3)}

    def previous_downloads(self):
        # Store replaces its entries on add/forget. Cache the URL index between pastes.
        if self.history_source is not self.store.entries:
            self.history_source = self.store.entries
            self.download_index = {}
            for entry in self.history_source:
                if entry.get("url") and entry.get("status") == "Sucesso":
                    p = Path(entry.get("filepath", ""))
                    key = identity(entry["url"]), p.suffix[1:].lower() in AUDIO
                    self.download_index.setdefault(key, []).append(p)
        return self.download_index

    def submit_text(self, text, enqueue=False, indices=None, opts=None, force=False, background=False):
        if not enqueue and self.updating():
            return
        text = text.strip()
        if is_source(text):
            if enqueue:
                self.toast("O código da página não fica na fila. Use a seção Facebook.", True)
            else:
                self.submit_source(text)
            return
        urls = list(dict.fromkeys(s.strip() for s in text.splitlines() if s.strip()))
        if not urls or not all(map(is_url, urls)):
            self.toast("Copie um link válido de vídeo ou áudio. Para vários, use um por linha.", True)
            return
        opts = opts or self.options(indices)
        known = {fingerprint(j) for j in [*self.queue, *self.running.values()] if not j.get("private")}
        history = self.previous_downloads() if not force and not opts.get("playlist") and not indices else {}
        audio = opts["download_format"] in AUDIO_FORMATS
        added, repeats = [], []
        for url in urls:
            job = task(url, opts)
            key = fingerprint(job)
            if key in known:
                continue
            known.add(key)
            old = next((p for p in history.get((identity(url), audio), ()) if p.is_file()), None)
            if old:
                if not enqueue:
                    repeats.append((url, old))
                    continue
                job["previous"] = old
            if private_url(url):
                job["private"] = True
            added.append(job)
        if added:
            if enqueue:
                self.queue.extend(added)
                self.toast("Adicionado à fila." if len(added)==1 else f"{len(added)} links adicionados à fila.")
            else:
                for job in added:
                    job["immediate"] = True
                self.queue.extend(added)
            if not background:
                self.link.clear()
                self.fb_link.clear()
                self.queue_input.clear()
                self.clear_preview()
            self.advance_queue()
        elif not repeats:
            self.toast("O link já está na fila ou em andamento.")
        if repeats:
            self.duplicate_notice(repeats, opts)

    def duplicate_notice(self, repeats, opts):
        path = repeats[0][1]
        self.toast("Já baixado · " + path.name if len(repeats)==1 else f"{len(repeats)} links já baixados.")
        self.timeout.stop()
        self.duplicate_actions.show()
        self.duplicate_path = path
        self.duplicate_again = lambda: self.submit_text("\n".join(u for u, _ in repeats), opts=opts, force=True)
        if self.isHidden() or self.isMinimized():
            self.restore_window()

    def submit_source(self, source):
        if self.updating():
            return
        if self.running:
            self.toast("Aguarde o download atual antes de enviar o código da página.", True)
            return
        job = task(source, self.options())
        job["private"] = True
        self.begin(job)
        self.show_queue()

    def begin(self, job):
        job.pop("error", None)
        job.pop("interrupted", None)
        job.pop("immediate", None)
        uid = job["uid"]
        self.running[uid] = job
        opts = dict(job["opts"])
        if not job.get("private"):
            opts["resume_id"] = uid
        job.update(progress=("Conectando…", -1), speed=0)
        self.focus_job = self.focus_job or uid

        def event(key, value):
            if key == "saved":
                job["saved"] = value[0]
                self.saved(value)
            elif key == "meta":
                title, image = value
                job["title"] = title
                if image:
                    job["image"] = image
                    self.activity_thumbnail(job)
            elif key == "progress":
                job["progress"] = value
                job["speed"] = rate(value[0])
            else:
                self.finish_job(job, key, value)
        job["control"] = self.tasks.submit(lambda c, send: download(c, send, job["url"], opts), event)
        self.status_tick.start()

    def finish_job(self, job, key, value):
        self.running.pop(job["uid"])
        job.pop("control", None)
        job.pop("image", None)
        job.pop("art", None)
        if key == "done":
            file = job.get("saved")
            if file:
                self.completed.insert(0, file)
                self.completed = self.completed[:150]
                if self.duplicate_actions.isHidden() or self.notice_slot.isHidden():
                    self.toast("Salvo · " + file.name)
                self.notify("Download concluído", file.name)
        elif key == "error":
            message = helpful(str(value))
            if not job.get("private"):
                job["error"] = message
                self.failures.append(job)
            self.toast(message, True)
            self.notify("Falha no download", message)
        else:
            self.clear_partial(job)
            self.toast("Download cancelado.")
        self.advance_queue()

    def clear_partial(self, job):
        if not job.get("private"):
            opts = dict(job["opts"], resume_id=job["uid"])
            self.tasks.submit(lambda *_: discard(opts), lambda *_: None)

    def advance_queue(self):
        while len(self.running) < self.cfg.get("parallel", 2) and not self.updating():
            i = next((i for i, job in enumerate(self.queue) if self.draining or job.get("immediate")), None)
            if i is None:
                break
            self.begin(self.queue.pop(i))
        if not self.queue:
            self.draining = False
        self.show_queue()

    def start_queue(self):
        if self.updating():
            return
        if self.draining or any(job.get("immediate") for job in self.queue):
            self.draining = False
            for job in self.queue:
                job.pop("immediate", None)
        else:
            self.draining = True
        self.advance_queue()

    def save_jobs(self):
        persist(self.store.queue, self.running.values(), self.queue, self.failures)

    def show_queue(self, write=True):
        if write:
            self.save_jobs()
        n = len(self.running) + len(self.queue)
        self.badge.setVisible(bool(n or self.failures))
        self.badge.setText(str(n or len(self.failures)))
        auto = self.draining or any(j.get("immediate") for j in self.queue)
        self.run_queue.setText("  Parar após os atuais" if auto else "  Iniciar fila")
        self.run_queue.setIcon(icon("pause" if auto else "play", "#ffffff"))
        self.run_queue.setEnabled(bool(self.queue) or auto)
        self.empty_queue.setEnabled(True)
        self.retry_all.setVisible(bool(self.failures))
        if self.focus_job not in self.running:
            self.focus_job = next(iter(self.running), None)
        if self.running:
            self.busy["download"] = self.running[self.focus_job]["control"]
        else:
            self.busy.pop("download", None)
            self.status_tick.stop()
        self.foot.setVisible(bool(self.running) and self.page_key != "queue")
        if self.page_key == "queue":
            clear(self.activity_box)
            self.activity_rows.clear()
            self.waiting.clear()
            self.waiting.hide()
            self.more_jobs.hide()
            mode = self.queue_filter.currentIndex()
            if mode == 0:
                for j in self.running.values():
                    self.draw_active(j)
            if mode in (0, 1) and self.queue:
                self.draw_waiting()
            elif mode == 2 or (mode == 0 and not self.running and self.failures):
                for j in self.failures[:self.queue_limit]:
                    self.draw_failed(j)
                self.more_jobs.setVisible(len(self.failures) > self.queue_limit)
            elif mode == 3:
                self.draw_completed()
            if not self.activity_box.count() and self.waiting.isHidden():
                empty, box = panel(pad=32)
                msg = ("Fila vazia", "Nenhum link aguardando", "Nenhum erro pendente", "Sem downloads concluídos")[mode]
                box.addWidget(label(msg, 17, INK, True), 0, Qt.AlignCenter)
                if mode < 2:
                    box.addWidget(label("Cole vários links de uma vez, um por linha.", 14, MID), 0, Qt.AlignCenter)
                self.activity_box.addWidget(empty)
        self.update_progress()

    def draw_waiting(self):
        self.waiting.show()
        self.waiting.setFixedHeight(min(420, len(self.queue)*76+10))
        self.more_jobs.setVisible(len(self.queue)>self.queue_limit)
        for job in self.queue[:self.queue_limit]:
            opts = job["opts"]
            cell = QListWidgetItem()
            cell.setSizeHint(QSize(0, 68))
            self.waiting.addItem(cell)
            card, line = panel("box", 10, (15, 7, 11, 7), False)
            line.addWidget(symbol("grip"))
            info = layout(gap=0)
            info.addWidget(Ellipsis(caption(job), 14, INK, True))
            state = ("Já baixado" if job.get("previous") else "Interrompido" if job.get("interrupted")
                     else "Só nesta sessão" if job.get("private") else "Na fila")
            path = Path(opts["download_path"])
            detail = Ellipsis(f"{state}  ·  {opts['download_format']}  ·  {path.name or path}", 12, MID)
            detail.setToolTip(str(path))
            info.addWidget(detail)
            line.addLayout(info, 1)
            line.addWidget(button("", lambda j=job: self.wait_menu(j), "more", "quiet", "Opções do download", 32))
            self.waiting.setItemWidget(cell, card)

    def draw_failed(self, job):
        card, line = panel("box", 10, (16, 10, 10, 10), False)
        info = layout(gap=0)
        info.addWidget(Ellipsis(caption(job), 14, INK, True))
        info.addWidget(Ellipsis(job["error"], 13, "#af4334"))
        line.addLayout(info, 1)
        line.addWidget(button("", lambda: self.retry_failed(job), "refresh", "quiet", "Tentar novamente"))
        line.addWidget(button("", lambda: self.remove_failed(job), "close", "quiet", "Descartar falha"))
        self.activity_box.addWidget(card)

    def draw_completed(self):
        by_path = {item.path: item for item in self.items if item.size}
        outputs = list(dict.fromkeys(self.completed + [Path(e["filepath"]) for e in self.store.entries if e.get("filepath")]))
        items = [by_path[p] for p in outputs if p in by_path]
        for i in items[:20]:
            card, line = panel("box", 12, (14, 8, 12, 8), False)
            line.addWidget(symbol("check", GREEN))
            line.addWidget(Ellipsis(i.title, 14, INK, True), 1)
            line.addWidget(button("", lambda item=i: self.play(item), "play", "quiet", "Reproduzir"))
            line.addWidget(button("", lambda item=i: self.copy_media([item]), "copy", "quiet", "Copiar arquivo"))
            line.addWidget(button("", lambda p=i.path: self.open_folder(p), "folder", "quiet", "Abrir pasta"))
            self.activity_box.addWidget(card)
        if len(items) > 20:
            self.activity_box.addWidget(button("Ver tudo na biblioteca", lambda: self.go("library"), "library", "link"))

    def draw_active(self, job):
        uid = job["uid"]
        bar = Progress(lambda: self.stop_download(uid), lambda: self.pause_download(uid))
        bar.cover.setFixedSize(86, 48)
        bar.start(caption(job))
        self.activity_box.addWidget(bar)
        self.activity_rows[uid] = bar

    def activity_thumbnail(self, job):
        from PySide6.QtGui import QPixmap
        from studio.engine.covers import remote_cover
        image = job["image"]
        def done(key, data):
            if key == "done" and job.get("image") == image and data:
                pix = QPixmap()
                if pix.loadFromData(data):
                    job["art"] = pix.scaled(86, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.tasks.submit(lambda *_: remote_cover(image), done, image=True)

    def update_progress(self):
        total = 0
        for uid, job in self.running.items():
            paused = job["control"].paused.is_set()
            if not paused:
                total += job["speed"]
            bars = [self.activity_rows.get(uid)]
            if uid == self.focus_job:
                bars.append(self.taskbar)
            for bar in bars:
                if bar is None or (bar is not self.taskbar and self.page_key != "queue"):
                    continue
                title = caption(job)
                if bar is self.taskbar and len(self.running)>1:
                    title = f"{len(self.running)} simultâneos  ·  " + title
                bar.show()
                bar.name.setText(title)
                bar.pause.setIcon(icon("play" if paused else "pause"))
                bar.pause.setToolTip("Continuar" if paused else "Pausar")
                bar.progress(("Em pausa", job["progress"][1]) if paused else job["progress"])
                bar.cover.setVisible("art" in job)
                if "art" in job:
                    bar.cover.setPixmap(job["art"])
        text = f"{len(self.running)} em curso   ·   {len(self.queue)} na fila"
        if total:
            text += f"   ·   {total/1048576:.1f} MB/s".replace(".", ",")
        self.queue_info.setText(text)

    def stop_download(self, uid=None):
        job = self.running.get(uid or self.focus_job)
        if job:
            job["control"].cancel()

    def pause_download(self, uid=None):
        job = self.running.get(uid or self.focus_job)
        if job:
            ctrl = job["control"]
            if ctrl.paused.is_set():
                ctrl.paused.clear()
            else:
                ctrl.paused.set()
            self.update_progress()

    def move_up(self, i):
        if 0 < i < len(self.queue):
            self.queue.insert(i-1, self.queue.pop(i))
            self.show_queue()

    def remove_queued(self, i):
        if 0 <= i < len(self.queue):
            self.clear_partial(self.queue.pop(i))
            self.show_queue()

    def clear_queue(self):
        if confirm(self, "Limpar fila?", "Só os links em espera e suas partes temporárias serão removidos.", "Limpar"):
            for job in self.queue:
                self.clear_partial(job)
            self.queue.clear()
            self.draining = False
            self.show_queue()

    def remove_failed(self, job):
        self.failures.remove(job)
        self.clear_partial(job)
        self.show_queue()

    def retry_failed(self, single=None):
        if self.updating():
            return
        for job in [single] if single else self.failures.copy():
            self.failures.remove(job)
            job["opts"]["browser_login"] = self.cfg.get("browser_login", "")
            job.pop("error", None)
            job["immediate"] = True
            self.queue.append(job)
        self.queue_filter.setCurrentIndex(0)
        self.advance_queue()

    def queue_actions(self):
        menu = QMenu(self)
        menu.addAction("Configurar downloads", lambda: self.go("settings"))
        if self.queue:
            menu.addAction("Limpar fila", self.clear_queue)
        if self.failures:
            menu.addAction("Ver falhas", lambda: self.queue_filter.setCurrentIndex(2))
            menu.addAction("Descartar falhas", self.clear_failures)
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def clear_failures(self):
        if confirm(self, "Descartar falhas?", "Remove as tentativas e partes temporárias. Os arquivos salvos continuam na pasta.", "Descartar"):
            for job in self.failures:
                self.clear_partial(job)
            self.failures.clear()
            self.show_queue()

    def wait_menu(self, job):
        menu = QMenu(self)
        if job.get("previous"):
            menu.addAction("Mostrar arquivo existente", lambda: self.open_folder(job["previous"]))
        run = menu.addAction("Baixar agora")
        edit = menu.addAction("Formato e destino…")
        first = menu.addAction("Mover para o início")
        remove = menu.addAction("Remover")
        choice = menu.exec(QCursor.pos())
        menu.deleteLater()
        if job not in self.queue:
            return
        if choice == remove:
            self.remove_queued(self.queue.index(job))
        elif choice == run or choice == first:
            self.queue.remove(job)
            self.queue.insert(0, job)
            if choice == run:
                job["immediate"] = True
            self.advance_queue()
        elif choice == edit:
            self.edit_job(job)

    def edit_job(self, job):
        opts = job["opts"]
        dlg = QDialog(self)
        dlg.setWindowTitle("Opções do download")
        dlg.setMinimumWidth(400)
        col = layout(dlg, 12, 22)
        fmt = Choice(VIDEO_FORMATS+AUDIO_FORMATS, opts["download_format"])
        quality = Choice(QUALITIES, opts["video_quality"])
        path = Ellipsis(opts["download_path"])
        def change():
            value = QFileDialog.getExistingDirectory(dlg, "Pasta de destino", path.value)
            if value:
                path.setText(value)
        col.addWidget(fmt)
        col.addWidget(quality)
        col.addLayout(row((path,1), button("Alterar", change, "folder")))
        col.addLayout(row(1, button("Cancelar", dlg.reject), button("Salvar", dlg.accept, kind="main")))
        if dlg.exec() and job in self.queue:
            self.clear_partial(job)
            job.pop("interrupted", None)
            job["uid"] = task(job["url"], opts)["uid"]
            opts.update(download_format=fmt.currentText(), video_quality=quality.currentText(), download_path=path.value)
            self.show_queue()
        dlg.deleteLater()
