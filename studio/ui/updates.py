from studio.engine.components import check_media, ensure_voice, update_media, voice_info
from studio.engine.jobs import update_downloader
from .style import GREEN, INK, MID
from .widgets import Choice, Progress, button, label, layout, panel, row, symbol


class Updates:
    def updates_page(self):
        self.check_button = button("Verificar versões", self.check_versions, "refresh")
        col = self.page("updates", "Atualizações", self.check_button)
        self.versions_checked = False
        self.install_yt = button("Atualizar yt-dlp", self.update_yt, "refresh")
        self.install_media = button("Atualizar FFmpeg", self.update_ff, "refresh")
        self.install_voice = button("Instalar motor", self.update_voice, "download")
        self.voice_kind = Choice(["CPU", "GPU NVIDIA"])
        self.voice_kind.setFixedWidth(145)
        self.version_labels = {}
        specs = [
            ("yt", "download", "Downloads", "O yt-dlp mantém a leitura dos links em dia.", self.install_yt),
            ("ff", "convert", "Vídeo e áudio", "FFmpeg e FFprobe fazem as conversões e geram as capas.", self.install_media),
            ("voice", "voice", "Transcrição", "O Whisper e o PyTorch são instalados na primeira transcrição. Você também pode instalar agora.", self.install_voice)]
        for key, glyph, name, description, action in specs:
            card, body = panel("box", 9, 20)
            self.version_labels[key] = label("Aguardando verificação", 13, GREEN, True, True)
            body.addLayout(row(symbol(glyph, GREEN, 21), label(name, 17, INK, True), 1, action))
            body.addWidget(label(description, 14, MID, wrap=True))
            if key == "voice":
                body.addLayout(row((self.version_labels[key], 1), self.voice_kind))
            else:
                body.addWidget(self.version_labels[key])
            col.addWidget(card)
        self.update_bar = Progress(self.cancel_update)
        col.addWidget(self.update_bar)
        col.addStretch()
        self.sync_voice_label()

    def sync_voice_label(self):
        current = voice_info()
        self.voice_note()
        desc = "Ainda não instalado"
        if current:
            desc = f"Whisper {current['whisper']}  ·  PyTorch {current['torch']}"
            self.install_voice.setText("  Atualizar motor")
            self.voice_kind.setVisible(current.get("backend") == "cpu")
        else:
            self.install_voice.setText("  Instalar motor")
            if self.voice_kind.parentWidget():
                self.voice_kind.show()
        self.version_labels["voice"].setText(desc)

    def cancel_update(self):
        if "update" in self.busy:
            self.busy["update"].cancel()
            self.update_bar.status.setText("Cancelando…")

    def check_versions(self):
        if "update" in self.busy or not self.check_button.isEnabled():
            return
        self.versions_checked = True
        self.check_button.setEnabled(False)
        self.sync_voice_label()
        for key in ("yt", "ff"):
            self.version_labels[key].setText("Verificando…")

        def result(key, versions):
            self.check_button.setEnabled(True)
            if key != "done":
                self.toast(versions or "Não foi possível consultar as versões.", True)
                return
            self.version_labels["yt"].setText("yt-dlp  " + versions.get("yt-dlp", "ausente"))
            self.version_labels["ff"].setText(
                f"FFmpeg  {versions.get('ffmpeg','ausente')}   ·   FFprobe  {versions.get('ffprobe','ausente')}")
            if not {"ffmpeg", "ffprobe"}.issubset(versions):
                self.install_media.setText("  Instalar FFmpeg")
            else:
                self.install_media.setText("  Atualizar FFmpeg")
        self.tasks.submit(lambda control, _: check_media(control), result)

    def update_yt(self):
        self.update_component("Atualizando yt-dlp", update_downloader, "yt-dlp atualizado.")

    def update_ff(self):
        self.update_component("FFmpeg e FFprobe", update_media, "FFmpeg e FFprobe instalados e verificados.")

    def update_voice(self):
        device = "cuda" if self.voice_kind.currentIndex() else "cpu"
        self.update_component("Whisper e PyTorch", lambda c, send: ensure_voice(c, send, device, update=True),
                              "Motor de transcrição instalado e verificado.")

    def update_component(self, title, work, success):
        if self.busy:
            self.toast("Aguarde as tarefas em andamento terminarem.", True)
            return
        buttons = (self.install_yt, self.install_voice, self.install_media, self.check_button, self.voice_kind)
        for btn in buttons:
            btn.setEnabled(False)
        self.update_bar.start(title)
        scroll = self.pages["updates"]
        scroll.ensureWidgetVisible(self.update_bar)

        def result(key, data):
            if key == "progress":
                self.update_bar.progress(data)
                return
            self.busy.pop("update", None)
            self.update_bar.hide()
            for btn in buttons:
                btn.setEnabled(True)
            if key == "done":
                self.toast(success)
                self.sync_voice_label()
                self.check_versions()
            elif key == "error":
                self.toast(data, True)
            else:
                self.toast("Atualização cancelada.")
        self.busy["update"] = self.tasks.submit(work, result)
