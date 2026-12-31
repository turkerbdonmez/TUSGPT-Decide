"""Local-first model selection and opt-in, verified downloads."""
from pathlib import Path
import shutil

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFileDialog, QGridLayout,
                               QProgressBar, QRadioButton, QScrollArea, QSizePolicy)

from catalog import MODELS
import model_store as store
from theme import box, button, frame, icon, label, mark, recolor


def _size(path):
    try:
        return path.stat().st_size if path.is_file() else None
    except OSError:
        return None


def _disk_free(folder):
    try:
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        return shutil.disk_usage(folder).free
    except OSError:
        return None


class ModelPicker(QDialog):
    """The welcome page and the experimental family share one download workflow."""

    def __init__(self, parent, family="reranker", welcome=False):
        super().__init__(parent)
        self.c, self.prefs = parent.c, parent.prefs
        self.colors = parent.colors
        self.welcome = welcome
        self.family = family
        self.experimental = family == "gguf"
        self.items = [m for m in MODELS.values() if m.kind == family]
        self.folder = Path(self.prefs.value("download_dir", str(store.model_dir()), type=str))
        self.working = False
        self._start_revision = self.c.revision
        self.setWindowTitle("Deneysel ayarlar" if self.experimental else "TUSGPT-Decide · Model seçimi")
        self.setMinimumSize(536, 380)
        bounds = parent.screen().availableGeometry()
        self.resize(min(648, bounds.width()-32), min(638, bounds.height()-68))
        root = box(self, margins=(20, 18, 20, 16), gap=12)
        top = box(horizontal=True, gap=11)
        top.addWidget(mark(42))
        title = box(gap=2)
        title.addWidget(label("Deneysel ayarlar" if self.experimental else
                              "TUSGPT-Decide’a hoş geldiniz" if welcome else "Reranker sürümleri", "head"))
        title.addWidget(label("GGUF  ·  Bağımsız model" if self.experimental else
                              "Reranker 1B  ·  Yerel sıralama", "secondary"))
        top.addLayout(title, 1)
        bilge = "https://bilge.gov.tr/license"
        top.addWidget(button("Built with Bilge  ↗", lambda: QDesktopServices.openUrl(QUrl(bilge)),
                             "attribution", tip=bilge))
        root.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        wrapper = frame()
        body = box(wrapper, margins=(1, 0, 5, 0), gap=10)
        scroll.setWidget(wrapper)
        root.addWidget(scroll, 1)
        lead = ("Bir GGUF sürümü seçin. Model açıldığında önceki model bellekten çıkarılır. "
                "GGUF ve Reranker farklı sonuçlar verebilir." if self.experimental else
                "Bir sürüm seçin. BF16 tam sürümdür. Küçük sürümler CPU testlerinde "
                "daha az RAM kullandı ve daha yavaş çalıştı.")
        body.addWidget(label(lead, "secondary", True))
        self.group = QButtonGroup(self)
        self.choices, self.links = {}, {}
        self.grid = grid = QGridLayout()
        grid.setVerticalSpacing(4)
        grid.setHorizontalSpacing(0)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        for col, name in enumerate(("Sürüm", "Dosya", "Ort. RAM¹", "Kaynak")):
            heading = label(name, "caption")
            heading.setContentsMargins(12, 3, 0, 3)
            grid.addWidget(heading, 0, col)
        for i, model in enumerate(self.items, 1):
            name = ("FP16" if model.key == "f16" else model.precision) + ("  ·  Tam" if i == 1 else "")
            radio = QRadioButton(name)
            radio.setCursor(Qt.PointingHandCursor)
            radio.setAccessibleName(f"{model.label}, dosya {model.disk}, ortalama RAM {model.ram}")
            self.group.addButton(radio, i-1)
            self.choices[model.key] = radio
            link = button("HF  ↗", lambda m=model: self.view_file(m), "attribution",
                          tip=f"Hugging Face’te {model.name} dosyasını görüntüle")
            self.links[model.key] = link
            widgets = [radio, label(model.disk), label(model.ram), link]
            for j, w in enumerate(widgets):
                w.setMinimumHeight(41)
                w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                grid.addWidget(w, i, j)
        body.addLayout(grid)
        self.group.idToggled.connect(lambda i, on: self.selection_changed() if on else None)
        body.addWidget(label("¹ Üç kısa örnekte CPU işleminin ortalama tepe belleği. İşletim sistemi, "
                             "uzun metinler ve ekran kartı için ek bellek gerekebilir.", "small", True))
        self.address = button("", self.view_repo, "attribution", tip="Hugging Face deposunu aç")
        self.address.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        repo = box(horizontal=True, gap=5)
        repo.addWidget(self.address, 1)
        self.copy_url = button("", self.copy_link, "icon", "copy", "Seçili dosyanın indirme bağlantısını kopyala")
        repo.addWidget(self.copy_url)
        body.addLayout(repo)
        pathrow = box(horizontal=True, gap=8)
        self.location = button("Konum", self.change_folder, "outline", "folder")
        pathrow.addWidget(self.location)
        self.target = label("", "small")
        self.target.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        pathrow.addWidget(self.target, 1)
        self.free = label("", "caption")
        pathrow.addWidget(self.free)
        body.addLayout(pathrow)
        self.search = button("Yerelde ara", self.search_local, "outline",
                             tip="Seçili sürümü yerel model klasörlerinde ara, doğrula ve aç")
        statusrow = box(horizontal=True, gap=12)
        self.status = label("", "small", True)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        statusrow.addWidget(self.status, 1)
        statusrow.addWidget(self.search)
        body.addLayout(statusrow)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(7)
        self.bar.hide()
        body.addWidget(self.bar)
        body.addStretch()
        root.addWidget(frame("line"))
        buttons = box(horizontal=True, gap=8)
        self.skip = button("Sonra indireceğim" if welcome else "Kapat", self.reject)
        buttons.addWidget(self.skip)
        buttons.addStretch()
        self.local = button("Dosya seç", self.browse, "outline", "folder")
        buttons.addWidget(self.local)
        self.download = button("Modeli indir", self.use, "solid", "download")
        self.download.setDefault(True)
        buttons.addWidget(self.download)
        root.addLayout(buttons)
        self.c.changed.connect(self.refresh)
        self.c.problem.connect(self.error)
        current = self.c.requested if self.c.stage in self.c.BUSY else self.c.model
        key = current.key if current.kind == family else self.items[0].key
        recolor(self, self.colors)
        self.choices[key].setChecked(True)
        self.refresh()

    @property
    def spec(self):
        return self.items[self.group.checkedId()]

    def view_file(self, model):
        QDesktopServices.openUrl(QUrl(model.url.replace("/resolve/", "/blob/", 1)))

    def view_repo(self):
        QDesktopServices.openUrl(QUrl("https://huggingface.co/" + self.spec.repo_id))

    def copy_link(self):
        QApplication.clipboard().setText(self.spec.url)
        if self.c.stage not in self.c.BUSY:
            self.status.setText("Seçili dosyanın indirme bağlantısı kopyalandı.")

    def selection_changed(self):
        for i, model in enumerate(self.items, 1):
            sel = model == self.spec
            c = self.colors
            bg = c["soft" if sel else "side"]
            fg = c["brand" if sel else "fg"]
            for j in range(4):
                radius = ("border-top-left-radius:10px;border-bottom-left-radius:10px;" if j == 0 else
                          "border-top-right-radius:10px;border-bottom-right-radius:10px;" if j == 3 else "")
                css = f"background:{bg};color:{fg};padding-left:12px;{radius}"
                w = self.grid.itemAtPosition(i, j).widget()
                if j == 3:
                    w.setStyleSheet(f"QPushButton {{{css}color:{c['brand']};}} QPushButton:hover {{text-decoration:underline;}}")
                elif j == 0:
                    w.setStyleSheet("QRadioButton {"+css+" font-weight:600;spacing:8px;}"
                                    "QRadioButton::indicator {width:12px;height:12px;border-radius:7px;border:1px solid "+c['sub']+";}"
                                    "QRadioButton::indicator:checked {background:"+c['button']+";border-color:"+c['button']+";}")
                else:
                    w.setStyleSheet(css)
        self.address.setText("huggingface.co/" + self.spec.repo_id + "   ↗")
        self.copy_url.setToolTip(self.spec.url)
        self.refresh()

    def _candidate(self):
        m = self.spec
        saved = self.prefs.value("files/"+m.key, "", type=str)
        paths = [self.folder/m.name, store.model_dir()/m.name]
        if saved:
            paths.append(Path(saved))
        return next((p for p in paths if _size(p) in {v[0] for v in m.identities}), None)

    def error(self, message):
        self.working = False
        self.status.setText(message)

    def _folder_label(self):
        self.target.setToolTip(str(self.folder))
        self.target.setText(self.target.fontMetrics().elidedText(str(self.folder), Qt.ElideMiddle,
                                                                max(190, self.width()-335)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, 'target'):
            self._folder_label()

    def refresh(self):
        busy = self.c.stage in self.c.BUSY
        m = self.spec
        for b in [*self.choices.values(), self.local, self.location, self.search]:
            b.setEnabled(not busy)
        self.download.setEnabled(not busy)
        self.bar.setVisible(busy)
        self.skip.setText(("Durdur" if self.working else "Kapat") if busy else
                          "Sonra indireceğim" if self.welcome else "Kapat")
        if busy:
            self.status.setText(self.c.detail)
            self.bar.setRange(0, 100 if self.c.progress >= 0 else 0)
            self.bar.setValue(max(0, self.c.progress))
            return
        if self.working and self.c.stage == "ready" and self.c.revision != self._start_revision:
            self.working = False
            self.accept()
            return
        self.working = False
        self._folder_label()
        space = _disk_free(self.folder)
        self.free.setText("" if space is None else f"{space/1e9:.1f} GB boş".replace(".", ","))
        found = self._candidate()
        self.download.setText("Modeli aç" if found else "İndir ve çalıştır" if self.experimental else "Modeli indir")
        self.download.setIcon(icon("folder" if found else "download", "#ffffff"))
        self.download.setToolTip(str(found) if found else "Özel indirme kaynağı" if store.default_url(m) != m.url else m.url)
        self.search.setVisible(not found)
        can_fit = space is None or space >= m.size + 8*1024**2 or store.has_partial(self.folder, m)
        self.download.setEnabled(bool(found) or can_fit)
        if self.c.stage == "error" and self.c.requested == m:
            self.status.setText(self.c.detail)
        elif self.c.stage == "missing" and self.c.requested == m and not found:
            self.status.setText(self.c.detail + (" İndirmeyi başlatabilir veya dosya seçebilirsiniz." if can_fit else " İndirme için boş alanı olan bir konum seçin."))
        elif found:
            self.status.setText("Yerel dosya bulundu. Açmadan önce SHA-256 doğrulaması yapılacak.")
        elif not can_fit:
            self.status.setText("Boş alan yetersiz. Konum düğmesinden başka bir klasör veya disk seçin.")
            self.download.setEnabled(False)
        else:
            self.status.setText("İndirme sonrası dosya doğrulanıp açılır. Özel depolarda yetkili Hugging Face oturumu gerekir.")

    def use(self):
        if self.c.stage in self.c.BUSY:
            return
        self._start_revision = self.c.revision
        self.working = True
        self.prefs.setValue("download_dir", str(self.folder))
        if candidate := self._candidate():
            self.c.transfer("verify", candidate, model=self.spec)
        else:
            self.c.transfer("fetch", store.default_url(self.spec), self.folder, model=self.spec)

    def search_local(self):
        if self.c.stage not in self.c.BUSY:
            self._start_revision = self.c.revision
            self.working = True
            self.c.scan(self.spec.key)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Yerel model dosyasını seçin", str(self.folder),
                                              "GGUF (*.gguf *.GGUF)")
        if path:
            self._start_revision = self.c.revision
            self.working = True
            self.c.transfer("verify", Path(path))

    def change_folder(self):
        path = QFileDialog.getExistingDirectory(self, "İndirme klasörü", str(self.folder))
        if path:
            self.folder = Path(path)
            self.refresh()

    def reject(self):
        if self.working and self.c.stage in self.c.BUSY:
            self.c.cancel()
            return
        super().reject()
