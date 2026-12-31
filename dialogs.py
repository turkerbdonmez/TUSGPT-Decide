"""Local settings and verified model acquisition."""
import os, sys, platform
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QSize, QUrl
from PySide6.QtGui import QPainter, QColor, QDesktopServices
from PySide6.QtWidgets import (QDialog, QCheckBox, QSpinBox, QComboBox, QLineEdit,
                               QFileDialog, QProgressBar, QDialogButtonBox, QWidget)
import model_store as store
from theme import label, button, box, frame, mark, recolor

def row(parent):
    r=box(None,True,gap=8)
    parent.addLayout(r)
    return r

def pref(settings,key,default):
    return settings.value(key,default,type=type(default))

class Switch(QCheckBox):
    """Named, keyboard-accessible switch with the same contrast on all platforms."""
    def __init__(self,text,colors):
        super().__init__(text)
        self.colors=colors
        self.setAccessibleName(text)
        self.setMinimumHeight(28)
        self.setMinimumWidth(self.fontMetrics().horizontalAdvance(text)+64)
    def hitButton(self,pos):
        return self.rect().contains(pos)
    def paintEvent(self,_):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(self.colors["fg"]))
        p.drawText(self.rect().adjusted(0,0,-48,0),Qt.AlignVCenter|Qt.AlignLeft,self.text())
        x=self.width()-41
        y=(self.height()-20)/2
        if self.hasFocus():
            p.setPen(QColor(self.colors["brand"]))
            p.drawRoundedRect(QRectF(x-3,y-3,42,26),13,13)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.colors["button"] if self.isChecked() else "#858f95"))
        p.drawRoundedRect(QRectF(x,y,36,20),10,10)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(x+(18 if self.isChecked() else 2),y+2,16,16))
        p.end()

class Options(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Ayarlar")
        self.open_family=None
        self.setMinimumWidth(414)
        l=box(self,margins=(22,18,22,19),gap=11)
        l.addWidget(label("Ayarlar","head"))
        models=row(l)
        self.rerank=button("  Reranker modelleri", lambda: self._show("reranker"), "outline", "cube")
        self.experimental=button("  Deneysel ayarlar", lambda: self._show("gguf"), "outline", "sliders")
        models.addWidget(self.rerank,1)
        models.addWidget(self.experimental,1)
        l.addWidget(label("Bağımsız GGUF sürümleri için Deneysel ayarlar’ı açın.","small",True))
        recolor(self,parent.colors)
        l.addWidget(frame("line"))
        l.addWidget(label("Çıktı ayarları","semibold"))
        l.addWidget(label("Değişiklikler açık olgulara da uygulanır.","secondary",True))
        r=row(l)
        r.addWidget(label("Sonuç sayısı"))
        r.addStretch()
        self.n=QSpinBox()
        self.n.setRange(1,10)
        self.n.setFixedWidth(85)
        self.n.setValue(parent.top)
        self.n.setAccessibleName("Tanı sayısı")
        r.addWidget(self.n)
        self.flags={}
        for key,title in [("unfiltered","Filtre yok · 15.799 kodu tara"),("icd","ICD kodlarını göster"),("stats","Yanıt süresini ve token sayısını göster"),("memory","Motorun tepe bellek kullanımını göster"),("compact","Listeyi sıkı aralıkla göster")]:
            t=Switch(title,parent.colors)
            t.setCursor(Qt.PointingHandCursor)
            t.setChecked(getattr(parent,key))
            self.flags[key]=t
            l.addWidget(t)
            if key=="unfiltered":
                l.addWidget(label("Morfoloji, belirti, kategori, ikincil kod, dış neden ve başvuru kayıtlarını da aynı listede gösterir.","small",True))
        l.addWidget(frame("line"))
        l.addWidget(label("Öneriler sıralı adaylardır. Sıralama, hastalık olasılığını göstermez.","small",True))
        r=row(l)
        r.addWidget(button("Varsayılanlar",self.reset))
        r.addStretch()
        r.addWidget(button("Vazgeç",self.reject))
        done=button("Uygula",self.accept,"solid")
        done.setDefault(True)
        r.addWidget(done)

    def _show(self, family):
        self.open_family=family
        self.accept()

    def reset(self):
        self.n.setValue(5)
        for name,flag in self.flags.items():
            flag.setChecked(name in ("icd","stats"))

class Models(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("Model yönetimi")
        self.setMinimumWidth(532)
        self.resize(560,580)
        self.c=parent.c
        self.prefs=parent.prefs
        self.urls={}
        self.last_key=None
        self._recent=self.c.revision
        l=box(self,margins=(24,20,24,18),gap=12)
        header=row(l)
        header.addWidget(mark(40))
        title=box(gap=2)
        title.addWidget(label("TUSGPT-Decide","head"))
        title.addWidget(label("Model yönetimi","small"))
        header.addLayout(title)
        header.addStretch()
        license_url="https://bilge.gov.tr/license"
        self.attribution=button("Built with Bilge  ↗",lambda:QDesktopServices.openUrl(QUrl(license_url)),
                                "attribution",tip=license_url)
        self.attribution.setAccessibleName("Built with Bilge · Bilge lisansını tarayıcıda aç")
        header.addWidget(self.attribution)
        header.addWidget(button("",self.accept,"icon","close","Kapat"))
        plate=frame("panel")
        L=box(plate,margins=(15,14,15,14),gap=10)
        r=row(L)
        self.edition=QComboBox()
        self.edition.setAccessibleName("Model sürümü")
        for key,m in store.MODELS.items():
            self.edition.addItem(m.label + ("  (Deneysel)" if m.kind=="gguf" else ""),key)
        self.edition.setCurrentIndex(self.edition.findData(self.c.model.key))
        r.addWidget(self.edition,1)
        self.specs=label("","caption")
        r.addWidget(self.specs)
        self.status=label("","semibold",True)
        L.addWidget(self.status)
        self.path=label("","small",True)
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        L.addWidget(self.path)
        self.bar=QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        L.addWidget(self.bar)
        r=row(L)
        self.find=button("Modeli yükle",self.use,"solid","refresh")
        self.local=button("Dosya seç",self.choose,"outline","folder")
        self.stop=button("Durdur",self.c.cancel,"")
        r.addWidget(self.find)
        r.addWidget(self.local)
        r.addStretch()
        r.addWidget(self.stop)
        l.addWidget(plate)
        self.choice=QComboBox(self)
        self.choice.hide()
        windows=sys.platform=="win32"
        self.backend_pref="windows_backend" if windows else "backend"
        self.choice.addItems(["Otomatik · NVIDIA / AMD" if windows else "Otomatik · Metal öncelikli","Yalnızca CPU"])
        self.choice.setCurrentIndex(1 if pref(self.prefs,self.backend_pref,"auto")=="cpu" else 0)
        self.choice.activated.connect(self.set_backend)
        if windows or (sys.platform=="darwin" and platform.machine().lower()=="arm64"):
            r=row(l)
            r.addWidget(label("Hesaplama"))
            r.addStretch()
            r.addWidget(self.choice)
            self.choice.show()
            if windows:
                l.addWidget(label("NVIDIA veya AMD · Reranker için DirectML, GGUF için Vulkan denenir. Uygun değilse CPU kullanılır.","small",True))
        else:
            l.addWidget(label("Hesaplama  ·  CPU", "caption"))
        l.addWidget(frame("line"))
        l.addWidget(label("Uygulama içinden indir","semibold"))
        self.url=QLineEdit()
        self.url.setAccessibleName("Model bağlantısı")
        self.url.setPlaceholderText("Hugging Face kullanıcı/depo veya HTTPS adresi")
        self.url.textChanged.connect(self.refresh)
        l.addWidget(self.url)
        self.dir=Path(pref(self.prefs,"download_dir",str(store.model_dir())))
        r=row(l)
        self.target=label("","small")
        r.addWidget(self.target,1)
        self.choose_dir=button("Konum",self.location,"","folder","İndirme klasörünü seçin")
        r.addWidget(self.choose_dir)
        self.download=button("İndir ve çalıştır",self.fetch,"solid","download")
        r.addWidget(self.download)
        self.note=label("Yalnızca listedeki modeller kabul edilir. İndirme kesilirse aynı klasörü seçerek devam edebilirsiniz. Dosyanın SHA-256 özeti doğrulanır.","small",True)
        l.addWidget(self.note)
        self.alert=label("","problem",True)
        l.addWidget(self.alert)
        l.addStretch()
        l.addWidget(label("Aynı anda yalnızca bir model bellekte tutulur. Olgular cihazınızda işlenir.","small",True))
        self.c.changed.connect(self.refresh)
        self.c.problem.connect(self.message)
        self.edition.currentIndexChanged.connect(self.select)
        recolor(self,parent.colors)
        self.select()

    @property
    def spec(self):
        return store.MODELS[self.edition.currentData()]

    def select(self,*_):
        if self.last_key is not None:
            self.urls[self.last_key]=self.url.text()
        self.last_key=self.spec.key
        self.message("")
        self.url.setText(self.urls.get(self.last_key,store.default_url(self.spec)))
        self.refresh()

    def use(self):
        self.c.scan(self.spec.key)

    def message(self,s):
        self.alert.setText(s)
        self.alert.setVisible(bool(s))

    def set_backend(self,i):
        self.prefs.setValue(self.backend_pref,"cpu" if i else "auto")
        if self.c.stage=="ready" and self.spec==self.c.model:
            self.c.launch(self.c.path)

    def refresh(self,*_):
        c=self.c
        busy=c.stage in c.BUSY
        ok=c.stage=="ready"
        if c.revision!=self._recent:
            self._recent=c.revision
            if self.spec!=c.model:
                self.edition.setCurrentIndex(self.edition.findData(c.model.key))
        m=self.spec
        chosen=c.model==m
        info=f"{m.size/1e9:.2f} GB".replace(".",",")
        self.specs.setText(info+"  ·  "+m.ram+" RAM  ·  "+f"{m.limit:,}".replace(",",".")+" token")
        if ok:
            status="Kullanıma hazır  ·  "+c.ready_label() if chosen else "Şu an açık  ·  "+c.model.label
        elif busy or chosen:
            status=c.detail
        else:
            status="Mevcut dosyayı bulmak için Modeli yükle’yi seçin."
        self.status.setText(status)
        self.path.setText(m.name)
        self.bar.setVisible(busy)
        self.bar.setRange(0,100 if c.progress>=0 else 0)
        self.bar.setValue(max(0,c.progress))
        self.stop.setVisible(c.stage not in ("missing","error","idle","rank") and (not ok or chosen))
        self.stop.setText("Bellekten çıkar" if ok else "Durdur")
        self.find.setText("Yeniden tara" if ok and chosen else "Modeli yükle")
        for b in [self.edition,self.find,self.local,self.choice,self.url,self.choose_dir]:
            b.setEnabled(not busy)
        self.download.setEnabled(bool(self.url.text().strip()) and not busy)
        self.target.setText("Uygulama klasörü" if self.dir==store.model_dir() else self.target.fontMetrics().elidedText(str(self.dir),Qt.ElideMiddle,246))
        self.target.setToolTip(str(self.dir))
        if busy or ok or c.stage=="missing":
            self.message("")
        elif c.stage=="error":
            self.message(c.detail)

    def fetch(self):
        self.prefs.setValue("download_dir",str(self.dir))
        self.c.transfer("fetch",self.url.text().strip(),self.dir,model=self.spec)

    def choose(self):
        p,_=QFileDialog.getOpenFileName(self,"TUSGPT-Decide modelini seçin",str(Path.home()),"GGUF (*.gguf *.GGUF);;Tüm dosyalar (*)")
        if p:
            self.c.transfer("verify",Path(p),model=self.spec)

    def location(self):
        p=QFileDialog.getExistingDirectory(self,"İndirme klasörü",str(self.dir if self.dir.is_dir() else Path.home()))
        if p:
            self.dir=Path(p)
            self.refresh()
