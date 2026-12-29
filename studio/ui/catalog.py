"""Library commands and filters. Expensive indexing is opt-in and runs off the UI thread."""
import time

from PySide6.QtCore import Qt, QMimeData, QUrl, QFile
from PySide6.QtGui import QDrag, QCursor
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu, QDialog
from studio.engine.catalog import analyze, platform, rename_media
from .media import Cover
from .style import GREEN, INK, MID, icon
from .widgets import Choice, button, row, label, layout, confirm, Ellipsis


def media_mime(items):
    urls = [QUrl.fromLocalFile(str(i.path.absolute())) for i in items if i.size and i.path.is_file()]
    if urls:
        mime = QMimeData()
        mime.setUrls(urls)
        return mime


class Catalog:
    def catalog_init(self):
        self.selection = set()
        self.anchor = None
        self.favorites = set(self.cfg.get("favorites", []))
        self.collections = self.cfg.setdefault("collections", {})
        self.index_meta = {}
        self.duplicate_ids = {}
        self.index_job = None
        self.filter_keys = {}
        self.favorites_only = False

    def catalog_controls(self, col):
        self.favorite_btn = button("", self.only_favorites, "star", "quiet", "Apenas favoritos", 35)
        self.view_btn = button("", self.toggle_view, "library" if self.cfg.get("list_view") else "list",
                               "quiet", "Alternar grade e lista", 35)
        self.filter_btn = button("", self.edit_filters, "sliders", "quiet", "Filtros e coleções", 35)
        self.library_actions = button("", self.catalog_menu, "more", "quiet", "Organizar biblioteca", 35)
        self.total = Ellipsis("", 13, MID, True)
        self.reset_btn = button("Limpar filtros", self.reset_filters, kind="link", height=32)
        self.reset_btn.hide()
        self.selected_btn = button("", self.selected_menu, "check", "quiet", "Ações da seleção", 35)
        self.selected_btn.hide()
        self.cancel_select = button("", self.clear_selection, "close", "quiet", "Limpar seleção", 33)
        self.cancel_select.hide()
        col.addLayout(row((self.total, 1), self.reset_btn, self.selected_btn, self.cancel_select,
                          self.favorite_btn, self.filter_btn, self.view_btn, self.library_actions, gap=4))

    def group_for(self, item):
        if self.page_key == "library" and item.path in self.selection:
            return [i for i in self.library.items if i.path in self.selection]
        return [item]

    def redraw_selection(self):
        for grid in (self.library, self.recent):
            for cover in grid.findChildren(Cover):
                cover.update()
        self.selected_btn.setVisible(bool(self.selection))
        self.cancel_select.setVisible(bool(self.selection))
        if self.selection:
            n = len(self.selection)
            self.selected_btn.setText(f"  {n} selecionado" + ("s" if n > 1 else "") + "  ▾")
            self.selected_btn.setFixedWidth(154)

    def clear_selection(self):
        self.selection.clear()
        self.anchor = None
        self.redraw_selection()

    def select_item(self, item, extend):
        paths = [i.path for i in self.library.items if i.size]
        if item.path not in paths:
            return
        if extend and self.anchor in paths:
            lo, hi = sorted([paths.index(self.anchor), paths.index(item.path)])
            self.selection.update(paths[lo:hi+1])
        else:
            self.selection.symmetric_difference_update([item.path])
            self.anchor = item.path
        self.redraw_selection()

    def selected_menu(self):
        group = [i for i in self.library.items if i.path in self.selection]
        if group:
            self.item_menu(group[0])

    def toggle_view(self):
        on = not self.cfg.get("list_view")
        self.pref("list_view", on)
        self.view_btn.setIcon(icon("library" if on else "list"))
        self.library.draw()

    def only_favorites(self):
        self.favorites_only = not self.favorites_only
        self.filter_library(True)

    def toggle_star(self, items):
        paths = {str(i.path) for i in items}
        if paths <= self.favorites:
            self.favorites.difference_update(paths)
        else:
            self.favorites.update(paths)
        self.pref("favorites", sorted(self.favorites))
        if self.favorites_only:
            self.filter_library()
        self.redraw_selection()

    def collection_actions(self, menu, items):
        sub = menu.addMenu(icon("folder"), "Coleções")
        for name, values in sorted(self.collections.items()):
            checked = all(str(i.path) in values for i in items)
            action = sub.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(checked)
            action.triggered.connect(lambda state, n=name: self.assign_collection(n, items, state))
        if self.collections:
            sub.addSeparator()
        sub.addAction(icon("plus"), "Nova coleção…", lambda: self.new_collection(items))

    def assign_collection(self, name, items, add=True):
        values = set(self.collections.get(name, []))
        paths = {str(i.path) for i in items}
        self.collections[name] = sorted(values | paths if add else values - paths)
        self.store.commit()
        self.filter_library()
        self.toast("Coleção atualizada · " + name)

    def new_collection(self, items):
        name, ok = QInputDialog.getText(self, "Nova coleção", "Nome da coleção")
        if ok and name.strip():
            self.assign_collection(name.strip()[:65], items)

    def remove_collection(self, name):
        if confirm(self, "Remover coleção?", "Os arquivos ficam na biblioteca e no computador.", "Remover"):
            self.collections.pop(name, None)
            self.store.commit()
            self.reset_filters()

    def catalog_menu(self):
        menu = QMenu(self)
        menu.addAction(icon("plus"), "Nova coleção…", lambda: self.new_collection([]))
        if self.collections:
            sub = menu.addMenu(icon("folder"), "Abrir coleção")
            delete = menu.addMenu("Remover coleção")
            for name in sorted(self.collections):
                sub.addAction(name, lambda n=name: self.show_collection(n))
                delete.addAction(name, lambda n=name: self.remove_collection(n))
        menu.addSeparator()
        if self.index_job:
            menu.addAction("Cancelar análise", self.index_job.cancel)
        else:
            menu.addAction(icon("copy"), "Localizar arquivos idênticos", self.find_duplicates)
        menu.addAction(icon("trash"), "Limpar histórico", self.clear_history)
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def show_collection(self, name):
        self.reset_filters()
        self.filter_keys = {"collection": name}
        self.filter_library(True)

    def edit_filters(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Filtros da biblioteca")
        dlg.setMinimumWidth(430)
        box = layout(dlg, 13, 22)
        fields = {}
        sources = sorted({platform(item.url) for item in self.items})
        for key, title, values in [
            ("collection", "Coleção", ["Todas", *sorted(self.collections)]),
            ("platform", "Origem", ["Todas", *sources]),
            ("period", "Período", ["Todo o período", "Últimas 24 horas", "Últimos 7 dias", "Últimos 30 dias"]),
            ("size", "Tamanho", ["Qualquer tamanho", "Menos de 10 MB", "10 a 100 MB", "Mais de 100 MB"]),
            ("duration", "Duração", ["Qualquer duração", "Até 1 min", "1 a 10 min", "Mais de 10 min"]),
            ("resolution", "Resolução", ["Qualquer resolução", "Abaixo de HD", "HD", "Full HD", "4K ou mais"])]:
            choice = Choice(values, self.filter_keys.get(key, values[0]))
            choice.setFixedWidth(220)
            fields[key] = choice
            box.addLayout(row(label(title, 14, MID), 1, choice))
        box.addLayout(row(button("Cancelar", dlg.reject, kind="quiet"), 1,
                          button("Aplicar", dlg.accept, "check", "main")))
        if dlg.exec():
            self.filter_keys = {k: v.currentText() for k,v in fields.items() if v.currentIndex()>0}
            self.filter_library(True)
            self.ensure_index()
        dlg.deleteLater()

    def reset_filters(self):
        self.filter_keys.clear()
        self.favorites_only = False
        self.sort.setCurrentIndex(0)
        self.search.clear()
        self.category = 0
        self.kind_tabs.group.button(0).setChecked(True)
        self.filter_library(True)

    def find_duplicates(self):
        self.reset_filters()
        self.filter_keys["identical"] = True
        self.ensure_index()

    def ensure_index(self):
        if self.index_job:
            self.index_job.cancel()
            self.index_job = None
        technical = bool({"duration", "resolution"} & self.filter_keys.keys())
        duplicate = self.filter_keys.get("identical", False)
        if not (technical or duplicate):
            return
        snapshot = self.items.copy()
        previous = self.index_meta
        self.total.setText("Analisando arquivos…")
        def ready(key, data):
            if self.index_job is not ctrl:
                return
            self.index_job = None
            if key == "done":
                self.index_meta, self.duplicate_ids = data
            elif key == "error":
                self.toast(data, True)
            self.filter_library(True)
        ctrl = self.tasks.submit(lambda c, _: analyze(c, snapshot, previous, technical, duplicate), ready)
        self.index_job = ctrl

    def filtered_items(self, items):
        opts = self.filter_keys
        coll = set(self.collections.get(opts.get("collection"), []))
        days = {"Últimas 24 horas": 1, "Últimos 7 dias": 7, "Últimos 30 dias": 30}.get(opts.get("period"))
        cutoff = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - days*86400)) if days else ""
        def matches(i):
            if self.favorites_only and str(i.path) not in self.favorites:
                return False
            if opts.get("collection") and str(i.path) not in coll:
                return False
            if opts.get("platform") and platform(i.url) != opts["platform"]:
                return False
            if i.date < cutoff or (opts.get("identical") and i.path not in self.duplicate_ids):
                return False
            if "size" in opts:
                mb = i.size / 1048576
                if opts["size"] != ("Menos de 10 MB" if mb < 10 else "10 a 100 MB" if mb <= 100 else "Mais de 100 MB"):
                    return False
            if "duration" in opts or "resolution" in opts:
                data = self.index_meta.get(f"{i.path}|{i.size}|{i.stamp}", {})
                length, res = data.get("duration", 0), data.get("resolution", 0)
                if "duration" in opts and (not length or opts["duration"] !=
                        ("Até 1 min" if length <= 60 else "1 a 10 min" if length <= 600 else "Mais de 10 min")):
                    return False
                if "resolution" in opts and (not res or opts["resolution"] !=
                        ("Abaixo de HD" if res < 720 else "HD" if res < 1080 else "Full HD" if res < 2160 else "4K ou mais")):
                    return False
            return True
        visible = [i for i in items if matches(i)]
        if opts.get("identical"):
            visible.sort(key=lambda i: self.duplicate_ids[i.path])
        self.favorite_btn.setIcon(icon("favorite" if self.favorites_only else "star", GREEN if self.favorites_only else MID))
        self.reset_btn.setVisible(bool(opts or self.favorites_only))
        self.filter_btn.setIcon(icon("sliders", GREEN if opts else MID))
        return visible

    def copy_media(self, items):
        mime = media_mime(items)
        if mime is None:
            self.toast("Arquivo ausente. Atualize a biblioteca.", True)
            return
        count = len(mime.urls())
        QApplication.clipboard().setMimeData(mime)
        self.toast("Arquivo copiado." if count == 1 else f"{count} arquivos copiados.")

    def drag_media(self, item, cover):
        mime = media_mime(self.group_for(item))
        if mime:
            drag = QDrag(cover)
            drag.setMimeData(mime)
            if not cover.pix.isNull():
                drag.setPixmap(cover.pix.scaled(125, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            drag.exec(Qt.CopyAction)
            drag.deleteLater()

    def rename_item(self, item):
        value, ok = QInputDialog.getText(self, "Renomear arquivo", "Nome sem extensão", text=item.path.stem)
        if not ok or not value.strip():
            return
        try:
            new = rename_media(item.path, value)
            self.store.renamed(item.path, new)
            self.completed[:] = [new if p == item.path else p for p in self.completed]
            self.clear_selection()
            self.refresh()
            self.toast("Arquivo renomeado · " + new.name)
        except OSError as exc:
            self.toast(str(exc), True)

    def trash_media(self, items):
        if not confirm(self, "Mover para a Lixeira?", f"{len(items)} arquivo(s) serão enviados à Lixeira do Windows.", "Mover"):
            return
        def work(control, _):
            moved = set()
            for i in items:
                control.check()
                result = QFile.moveToTrash(str(i.path))
                ok = result[0] if isinstance(result, tuple) else result
                if ok:
                    moved.add(i.path)
            return moved
        def done(key, moved):
            if key != "done":
                self.toast("Não foi possível mover os arquivos para a Lixeira.", True)
                return
            if moved:
                self.store.forget(moved)
            self.clear_selection()
            self.refresh()
            if len(moved) < len(items):
                self.toast("Alguns arquivos não puderam ser movidos para a Lixeira.", True)
            else:
                self.toast("Movido para a Lixeira.")
        self.tasks.submit(work, done)

    def catalog_keys(self, event):
        if self.page_key != "library" or isinstance(QApplication.focusWidget(), QLineEdit):
            return False
        if event.key() == Qt.Key_Escape and self.selection:
            self.clear_selection()
            return True
        if event.modifiers() & Qt.ControlModifier:
            if event.key() == Qt.Key_A:
                self.selection = {i.path for i in self.library.items if i.size}
                self.redraw_selection()
                return True
            if event.key() == Qt.Key_C and self.selection:
                self.copy_media([i for i in self.library.items if i.path in self.selection])
                return True
        return False
