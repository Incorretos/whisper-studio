from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (QApplication, QFileDialog, QListWidget, QListWidgetItem, QTextEdit,
    QAbstractItemView)
from studio.engine.library import FORMATS, MEDIA, VIDEO_FORMATS, AUDIO_FORMATS
from studio.engine.jobs import convert_many
from studio.engine.components import voice_info
from studio.engine.transcribe import gpus, export_text, transcribe
from .style import INK, MID, GREEN, MINT, icon
from .widgets import layout, panel, field, button, row, label, Ellipsis, Choice, Progress, symbol

FILTER = "Vídeo e áudio (" + " ".join("*." + ext for ext in sorted(MEDIA)) + ")"
LANG = {"Automático": "", "Português": "pt", "Inglês": "en", "Espanhol": "es", "Francês": "fr",
        "Italiano": "it", "Alemão": "de", "Japonês": "ja", "Chinês": "zh", "Russo": "ru"}


class Tools:
    def convert_page(self):
        self.files = []
        self.convert_folder = self.cfg.get("convert_path", "")
        col = self.page("conversion", "Converter", button("Adicionar arquivos", self.browse_files, "plus", "main"))
        w, box = panel()
        self.file_count = label("Arquivos", 18, INK, True)
        self.remove_btn = button("Remover seleção", self.remove_files, "trash", "quiet")
        self.remove_btn.hide()
        box.addLayout(row(self.file_count, 1, self.remove_btn))
        self.convert_list = QListWidget()
        self.convert_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.convert_list.setMinimumHeight(140)
        self.convert_list.setMaximumHeight(158)
        self.convert_list.hide()
        self.convert_list.setAlternatingRowColors(False)
        box.addWidget(self.convert_list)
        self.hint = button("Arraste vídeos ou áudios para cá ou clique para escolher", self.browse_files, "upload", height=130)
        self.hint.setStyleSheet("QPushButton{background:#f5fbfa;color:#167564;border:1px dashed #8ebeb3;border-radius:12px;}QPushButton:hover{background:#e4f7f1;}")
        box.addWidget(self.hint)
        col.addWidget(w)
        w, box = panel()
        self.convert_format = Choice(list(FORMATS)[1:], self.cfg["convert_format"], lambda f: self.pref("convert_format", f))
        box.addLayout(field("Formato de saída", self.convert_format))
        self.target = Ellipsis(self.convert_folder or "Usar a pasta de downloads", 14, MID)
        box.addLayout(row(symbol("folder"), (self.target, 1), button("Alterar pasta", self.pick_target, kind="link")))
        col.addWidget(w)
        self.convert_run = button("Converter", self.convert, "convert", "main", height=43)
        col.addLayout(row(1, self.convert_run))
        self.convert_progress = Progress(lambda: self.busy["convert"].cancel())
        col.addWidget(self.convert_progress)
        col.addStretch()
        self.convert_run.setEnabled(False)

    def pick_target(self):
        folder = QFileDialog.getExistingDirectory(self, "Pasta de saída", self.convert_folder or self.cfg["download_path"])
        if folder:
            self.target.setText(folder)
            self.convert_folder = folder
            self.pref("convert_path", folder)

    def browse_files(self):
        self.add_files([Path(f) for f in QFileDialog.getOpenFileNames(self, "Adicionar arquivos", self.cfg["download_path"], FILTER)[0]])

    def add_files(self, paths):
        self.go("conversion")
        for path in paths:
            if path not in self.files and path.suffix[1:].lower() in MEDIA and path.is_file():
                self.files.append(path)
                item = QListWidgetItem(icon("video"), path.name)
                item.setToolTip(str(path))
                self.convert_list.addItem(item)
        self.hint.setVisible(not self.files)
        self.remove_btn.setVisible(bool(self.files))
        self.convert_list.setVisible(bool(self.files))
        self.convert_run.setEnabled(bool(self.files) and "convert" not in self.busy)
        self.file_count.setText(f"Arquivos   ·   {len(self.files)}")

    def remove_files(self):
        for i in sorted((i.row() for i in self.convert_list.selectedIndexes()), reverse=True):
            self.files.pop(i)
            self.convert_list.takeItem(i)
        self.add_files([])

    def operation(self, name, title, bar, start, fn, finish):
        bar.start(title)
        start.setEnabled(False)
        def result(key, data):
            if key == "progress":
                bar.progress(data)
            elif key == "saved":
                self.saved(data)
            else:
                self.busy.pop(name, None)
                if name == "speech":
                    self.voice_note()
                    self.sync_voice_label()
                bar.hide()
                start.setEnabled(name != "convert" or bool(self.files))
                if key == "done":
                    finish(data)
                else:
                    self.toast(data or "Tarefa cancelada.", key == "error")
        self.busy[name] = self.tasks.submit(fn, result)

    def convert(self):
        if self.updating():
            return
        fmt = self.convert_format.currentText()
        dest = Path(self.convert_folder or self.cfg["download_path"])
        paths = list(self.files)
        self.operation("convert", fmt, self.convert_progress, self.convert_run,
                       lambda c, send: convert_many(c, send, paths, fmt, dest),
                       lambda _: self.toast(f"Conversão concluída em {dest}."))

    def speech_page(self):
        self.source = None
        self.segments = []
        self.devices = []
        col = self.page("speech", "Transcrever", button("Escolher arquivo", self.choose_speech, "folder"))
        w, box = panel()
        self.speech_file = Ellipsis("Escolha um vídeo ou áudio ou arraste o arquivo para cá.", 15, MID, True)
        box.addLayout(row(symbol("voice", GREEN, 24), (self.speech_file, 1)))
        self.model = Choice(["tiny", "base", "small", "medium", "large", "large-v3", "turbo"], self.cfg.get("model", "base"))
        self.mode = Choice(["Transcrever", "Traduzir para inglês"])
        self.language = Choice(list(LANG), self.cfg.get("language", "Automático"))
        self.device = Choice(["CPU"])
        box.addLayout(row(field("Modelo", self.model), field("Idioma do áudio", self.language), field("Tarefa", self.mode)))
        self.speech_run = button("Transcrever", self.start_speech, "voice", "main", height=41)
        self.speech_run.setEnabled(False)
        self.mode.currentIndexChanged.connect(lambda i: self.speech_run.setText("  Traduzir" if i else "  Transcrever"))
        box.addLayout(row(label("Processamento", 13, MID, True), (self.device, 1), self.speech_run))
        self.voice_hint = label("", 13, MID, wrap=True)
        box.addWidget(self.voice_hint)
        self.device.currentIndexChanged.connect(self.voice_note)
        self.voice_note()
        col.addWidget(w)
        self.speech_progress = Progress(lambda: self.busy["speech"].cancel())
        col.addWidget(self.speech_progress)
        self.result = QTextEdit()
        self.result.setAcceptRichText(False)
        self.result.setPlaceholderText("A transcrição vai aparecer aqui.")
        self.result.setMinimumHeight(185)
        col.addLayout(row(label("Texto", 18, INK, True), 1, button("Copiar", self.copy_result, "copy", "quiet"),
                          button("Exportar", self.export, "download")))
        col.addWidget(self.result, 1)
        self.device_checked = False

    def voice_note(self):
        current = voice_info()
        gpu = self.device.currentIndex() > 0
        if current and (current.get("backend") != "cpu" or not gpu):
            message = "Motor instalado. O modelo selecionado é baixado só se estiver faltando."
        elif gpu:
            message = "Na primeira transcrição, o motor para GPU baixa vários GB. Para economizar espaço, escolha CPU."
        else:
            message = "Na primeira transcrição, o programa baixa Whisper, PyTorch para CPU e o modelo escolhido."
        self.voice_hint.setText(message)

    def detect_devices(self):
        self.device_checked = True
        self.tasks.submit(lambda *_: gpus(), self.got_devices)

    def got_devices(self, key, data):
        if key == "done" and data:
            self.device.addItems(data)
            if self.cfg.get("hardware_type") == "cuda":
                self.device.setCurrentText(self.cfg.get("gpu_selection") if self.cfg.get("gpu_selection") in data else data[0])

    def choose_speech(self):
        name = QFileDialog.getOpenFileName(self, "Escolher mídia", self.cfg["download_path"], FILTER)[0]
        if name:
            self.set_speech(Path(name))

    def set_speech(self, path):
        if "speech" in self.busy:
            self.toast("Já existe uma transcrição em andamento.", True)
            return
        self.go("speech")
        self.source = path
        self.speech_file.setText(path.name)
        self.speech_run.setEnabled(True)

    def start_speech(self):
        if self.updating():
            return
        mode = "translate" if self.mode.currentIndex() else "transcribe"
        model = self.model.currentText()
        if mode == "translate" and model == "turbo":
            self.toast("Escolha outro modelo para traduzir para inglês.", True)
            return
        selected = self.device.currentText()
        device = "cuda:" + selected.split(":")[0] if selected != "CPU" else "cpu"
        language = self.language.currentText()
        self.cfg.update(model=model, language=language, gpu_selection=selected, hardware_type=device.split(":")[0])
        self.store.commit()
        path = self.source
        self.operation("speech", path.name, self.speech_progress, self.speech_run,
                       lambda c, send: transcribe(c, send, path, model, mode, device, LANG[language]), self.transcribed)

    def transcribed(self, data):
        self.result.setPlainText(data["text"])
        self.segments = data["segments"]
        self.toast("Transcrição concluída." if data["text"] else "Não encontrei fala no áudio.")

    def copy_result(self):
        if self.result.toPlainText():
            QApplication.clipboard().setText(self.result.toPlainText())
            self.toast("Texto copiado.")

    def export(self):
        text = self.result.toPlainText()
        if not text:
            self.toast("Transcreva um arquivo ou digite o texto antes de exportar.", True)
            return
        name, which = QFileDialog.getSaveFileName(self, "Exportar texto ou legendas",
            str(self.source.with_suffix("")) if self.source else "", "Texto (*.txt);;Legenda (*.srt);;WebVTT (*.vtt)")
        if name:
            path = Path(name)
            if path.suffix.lower() not in (".srt", ".vtt", ".txt"):
                path = Path(name + which.split("*")[1][:-1])
            try:
                export_text(path, text, self.segments)
                self.toast("Arquivo salvo em " + str(path))
            except (OSError, ValueError) as error:
                self.toast(error, True)

    def settings_page(self):
        col = self.page("settings", "Preferências")
        w, box = panel()
        box.addWidget(label("Pasta de downloads", 17, INK, True))
        self.setting_path = Ellipsis(self.cfg["download_path"], 14, MID)
        box.addLayout(row(symbol("folder"), (self.setting_path, 1), button("Alterar pasta", self.change_folder)))
        box.addLayout(row(button("Mostrar arquivos ocultos da pasta", self.restore, "refresh", "link"), 1))
        col.addWidget(w)
        self.desktop_settings(col)
        w, box = panel()
        box.addWidget(label("Sessão do navegador", 17, INK, True))
        box.addWidget(label("Para sites que exigem login, use a sessão do seu navegador ou um arquivo local de cookies.", 14, MID, wrap=True))
        current = self.cfg.get("browser_login", "Nenhum")
        self.login = Choice(["Nenhum", "firefox", "edge", "chrome", "brave", "opera"])
        if current.startswith("Arquivo:"):
            self.login.addItem(current)
        self.login.setCurrentText(current)
        self.login.currentTextChanged.connect(lambda text: self.pref("browser_login", text))
        box.addLayout(row((self.login, 1), button("Escolher cookies.txt", self.cookies, "folder")))
        col.addWidget(w)
        w, box = panel()
        box.addWidget(label("Ferramentas de mídia", 17, INK, True))
        self.update_btn = button("Atualizações", lambda: self.go("updates"), "refresh")
        box.addLayout(row((label("Consulte as versões ou atualize yt-dlp, FFmpeg e o motor de voz.", 14, MID, wrap=True), 1),
                          self.update_btn))
        col.addWidget(w)
        col.addStretch()

    def restore(self):
        self.pref("hidden", [])
        self.refresh()
        self.toast("Os arquivos presentes na pasta voltaram à biblioteca.")

    def cookies(self):
        file = QFileDialog.getOpenFileName(self, "Usar cookies", "", "Cookies (*.txt)")[0]
        if file:
            try:
                with open(file, encoding="utf-8-sig", errors="replace") as fp:
                    sample = fp.read(8192)
                if not any(line.count("\t") >= 6 for line in sample.splitlines()):
                    raise ValueError("Escolha um arquivo de cookies no formato Netscape.")
                value = "Arquivo: " + file
                self.login.addItem(value)
                self.login.setCurrentText(value)
            except (ValueError, OSError) as error:
                self.toast(error, True)

    def help_page(self):
        col = self.page("help", "Ajuda")
        w, box = panel()
        box.addWidget(label("Atalhos", 18, INK, True))
        for hotkey, title in [("Ctrl + V", "Baixar direto no campo de link"), ("Ctrl + Shift + V", "Ver a prévia antes de baixar"),
                              ("Ctrl + L", "Focar o campo de link"), ("Ctrl + J", "Abrir a biblioteca"),
                              ("Ctrl + clique / Shift + clique", "Selecionar vários arquivos"), ("Ctrl + C / F2", "Copiar o arquivo ou renomear"),
                              ("F5", "Atualizar os arquivos da biblioteca"), ("Espaço  /  F", "Pausar ou ampliar o player")]:
            box.addLayout(row(label(title, 14, MID), 1, label(hotkey, 13, GREEN, True)))
        col.addWidget(w)
        w, box = panel()
        for title, message in [
            ("Como preparar vários downloads?", "Em Atividades, copie um link por linha e use Colar na fila. Cada item guarda o formato, a qualidade e a pasta escolhidos em Baixar."),
            ("Como separar os favoritos?", "Passe o mouse sobre a capa e clique na estrela. Na Biblioteca, use a estrela para filtrar. No menu de cada mídia, escolha Coleções."),
            ("Como retomar um download?", "Em Atividades, escolha Iniciar fila para os links interrompidos. O reaproveitamento das partes depende do site. Use Repetir falhas para os links com erro."),
            ("Onde estão as mídias anteriores?", "A biblioteca reúne o histórico e os arquivos da pasta atual. Use o filtro Ausentes para consultar links de arquivos movidos."),
            ("Como exportar legendas?", "Em Transcrever, escolha o idioma da fala e clique em Transcrever. Exporte em SRT ou VTT com os tempos originais, ou em TXT para salvar o texto editado.")]:
            box.addWidget(label(title, 15, INK, True))
            box.addWidget(label(message, 14, MID, wrap=True))
        col.addWidget(w)
        col.addStretch()
