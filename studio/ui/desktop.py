"""Opt-in Windows integration. No clipboard polling or keyboard hooks."""
import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import Qt, QTimer, QAbstractNativeEventFilter
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QApplication, QSystemTrayIcon, QMenu, QDialog, QKeySequenceEdit)
from studio.engine.library import AUDIO_FORMATS
from .widgets import panel, label, row, button, layout, Check, Choice
from .style import INK, MID, GREEN, icon

SHORTCUTS = (("Baixar link", "Ctrl+Alt+V"), ("Baixar áudio", "Ctrl+Alt+A"),
             ("Adicionar à fila", "Ctrl+Alt+F"), ("Abrir pasta", "Ctrl+Alt+O"))


def native_key(text):
    seq = QKeySequence.fromString(text, QKeySequence.PortableText)
    if seq.count() != 1:
        raise ValueError("Use uma única combinação para cada ação.")
    combo = seq[0]
    key = combo.key().value
    mods = combo.keyboardModifiers()
    flags = (int(bool(mods & Qt.AltModifier)) + 2*int(bool(mods & Qt.ControlModifier))
             + 4*int(bool(mods & Qt.ShiftModifier)))
    if not flags & 3 or mods & Qt.MetaModifier:
        raise ValueError("Use Ctrl ou Alt junto com uma letra, número ou tecla F1 a F11.")
    if Qt.Key_F1.value <= key <= Qt.Key_F11.value:
        key = 112 + key - Qt.Key_F1.value
    elif not (65 <= key <= 90 or 48 <= key <= 57):
        raise ValueError("Escolha uma letra, número ou tecla F1 a F11.")
    return flags | 0x4000, key


class Hotkeys(QAbstractNativeEventFilter):
    FIRST = 0x5460

    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.registered = set()

    def clear(self):
        for number in self.registered:
            ctypes.windll.user32.UnregisterHotKey(None, number)
        self.registered.clear()

    def apply(self, keys):
        if keys and sys.platform != "win32":
            raise ValueError("Estes atalhos precisam do Windows.")
        codes = [native_key(k) for k in keys]
        if len(set(codes)) != len(codes):
            raise ValueError("Cada ação precisa de uma combinação diferente.")
        self.clear()
        for i, (mods, vk) in enumerate(codes):
            number = self.FIRST+i
            if not ctypes.windll.user32.RegisterHotKey(None, number, mods, vk):
                self.clear()
                raise ValueError(f"{keys[i]} já está em uso. Escolha outra combinação.")
            self.registered.add(number)

    def nativeEventFilter(self, event_type, message):
        if self.registered and bytes(event_type).startswith(b"windows_"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x312 and msg.wParam in self.registered:
                i = msg.wParam-self.FIRST
                QTimer.singleShot(0, lambda: self.callback(i))
                return True, 0
        return False, 0


class Desktop:
    def desktop_settings(self, col):
        card, box = panel()
        box.addWidget(label("Downloads", 17, INK, True))
        for key, title, choices, values, default in (
            ("parallel", "Simultâneos", ["1", "2", "3", "4", "5"], [1, 2, 3, 4, 5], 2),
            ("speed_limit", "Velocidade por link", ["Sem limite", "512 KB/s", "1 MB/s", "2 MB/s", "5 MB/s", "10 MB/s"],
             [0, 512, 1024, 2048, 5120, 10240], 0),
            ("retries", "Tentativas extras de rede", ["Nenhuma", "1", "3", "5", "10"], [0, 1, 3, 5, 10], 3)):
            value = self.cfg.get(key, default)
            if value not in values:
                value = default
                self.cfg[key] = value
            choice = Choice(choices, choices[values.index(value)])
            choice.setFixedWidth(168)
            choice.currentIndexChanged.connect(lambda i, k=key, v=values: self.set_transfer_pref(k, v[i]))
            box.addLayout(row(label(title, 14, MID), 1, choice))
        box.addWidget(self.setting_check("clean_names", "Limpar nomes e remover o identificador do link", True))
        box.addWidget(self.setting_check("hover", "Prévia silenciosa ao passar o mouse na biblioteca", True))
        col.addWidget(card)
        card, box = panel()
        box.addWidget(label("Integração com o Windows", 17, INK, True))
        self.tray_pref = self.setting_check("tray", "Minimizar para a bandeja ao fechar ou minimizar a janela")
        self.tray_pref.toggled.connect(self.sync_tray)
        box.addWidget(self.tray_pref)
        self.notifications = self.setting_check("notify", "Notificar ao terminar downloads em segundo plano")
        self.notifications.toggled.connect(self.sync_tray)
        box.addWidget(self.notifications)
        self.keys_status = label("Desativados", 13, MID)
        box.addLayout(row(label("Atalhos globais", 14, MID), self.keys_status, 1,
                          button("Configurar", self.edit_shortcuts, "settings", "link")))
        col.addWidget(card)

    def set_transfer_pref(self, key, value):
        self.pref(key, value)
        if key == "parallel" and not self.updating():
            self.advance_queue()

    def setting_check(self, key, text, default=False):
        check = Check(text)
        check.setChecked(self.cfg.get(key, default))
        check.toggled.connect(lambda enabled: self.pref(key, enabled))
        return check

    def connect_desktop(self):
        self.exiting = False
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("Whisper Studio")
        self.tray_menu = QMenu(self)
        for text, glyph, action in (
            ("Abrir Whisper Studio", "mark", self.restore_window),
            ("Colar e baixar", "download", lambda: self.shortcut_action(0)),
            ("Colar na fila", "queue", lambda: self.shortcut_action(2)),
            ("Abrir pasta", "folder", lambda: self.open_folder())):
            self.tray_menu.addAction(icon(glyph), text, action)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Sair", self.exit_app)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(lambda reason: self.restore_window() if reason in
            (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.messageClicked.connect(self.restore_window)
        self.sync_tray()
        self.hotkeys = Hotkeys(self.shortcut_action)
        QApplication.instance().installNativeEventFilter(self.hotkeys)
        if self.cfg.get("hotkeys"):
            try:
                self.hotkeys.apply(self.cfg["hotkeys"])
                self.keys_status.setText("Ativados")
            except ValueError as exc:
                self.toast(exc, True)

    def sync_tray(self):
        if hasattr(self, "tray"):
            self.tray.setVisible(bool(self.cfg.get("tray") or self.cfg.get("notify")) and self.tray.isSystemTrayAvailable())

    def disconnect_desktop(self):
        self.hotkeys.clear()
        QApplication.instance().removeNativeEventFilter(self.hotkeys)
        self.tray.hide()

    def notify(self, title, text):
        if self.cfg.get("notify") and self.tray.isVisible() and not self.isActiveWindow():
            self.tray.showMessage(title, text[:125], QSystemTrayIcon.Information, 3500)

    def exit_app(self):
        self.exiting = True
        if not self.close():
            self.exiting = False
        else:
            QApplication.quit()

    def restore_window(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def shortcut_action(self, i):
        if QApplication.activeModalWidget():
            return
        if i == 3:
            self.open_folder()
            return
        text = QApplication.clipboard().text().strip()
        from studio.engine.jobs import is_url
        if not text or not all(is_url(s.strip()) for s in text.splitlines() if s.strip()):
            self.restore_window()
            self.toast("Copie o link de um vídeo ou áudio primeiro.", True)
            return
        opts = self.options()
        if i == 1:
            opts["download_format"] = self.cfg.get("audio_fmt", AUDIO_FORMATS[0])
            if opts["download_format"] not in AUDIO_FORMATS:
                opts["download_format"] = AUDIO_FORMATS[0]
        self.submit_text(text, i == 2, opts=opts, background=True)

    def edit_shortcuts(self):
        dlg = QDialog(self)
        dlg.setMinimumWidth(430)
        dlg.setWindowTitle("Atalhos globais")
        box = layout(dlg, 14, 24)
        use = Check("Ativar atalhos mesmo com a janela minimizada")
        previous = self.cfg.get("hotkeys", [])
        use.setChecked(bool(previous))
        box.addWidget(use)
        edits = []
        for i, (title, default) in enumerate(SHORTCUTS):
            edit = QKeySequenceEdit(QKeySequence(previous[i] if i < len(previous) else default))
            edit.setMaximumSequenceLength(1)
            edit.setFixedSize(170, 36)
            edits.append(edit)
            box.addLayout(row(label(title, 14, MID), 1, edit))
        message = label("Combine Ctrl ou Alt com uma letra, número ou F1 a F11.", 13, MID, wrap=True)
        box.addWidget(message)
        def apply():
            keys = [e.keySequence().toString(QKeySequence.PortableText) for e in edits] if use.isChecked() else []
            try:
                self.hotkeys.apply(keys)
            except ValueError as exc:
                message.setText(str(exc))
                try:
                    self.hotkeys.apply(previous)
                except ValueError:
                    self.keys_status.setText("Indisponíveis")
                return
            self.pref("hotkeys", keys)
            self.keys_status.setText("Ativados" if keys else "Desativados")
            dlg.accept()
        box.addLayout(row(1, button("Cancelar", dlg.reject), button("Salvar", apply, kind="main")))
        dlg.exec()
        dlg.deleteLater()
