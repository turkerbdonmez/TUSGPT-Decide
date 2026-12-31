"""Local settings and verified model acquisition."""
import os, sys, platform
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QSize, QUrl
from PySide6.QtGui import QPainter, QColor, QDesktopServices
from PySide6.QtWidgets import (QDialog, QCheckBox, QLineEdit,
                               QFileDialog, QProgressBar, QDialogButtonBox, QWidget)
import model_store as store
from ui_language import tr, localize
from theme import label, button, box, frame, mark, recolor, SelectBox, CountBox

def row(parent):
    r=box(None,True,gap=8)
    parent.addLayout(r)
    return r

def pref(settings,key,default):
    return settings.value(key,default,type=type(default))

def language_choice(current):
    choice=SelectBox()
    choice.setAccessibleName("Dil / Language")
    choice.setToolTip("Dil / Language")
    choice.addItem("Türkçe","tr")
    choice.addItem("English","en")
    choice.setCurrentIndex(1 if current=="en" else 0)
    return choice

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
        self.setWindowTitle(tr("Ayarlar","Settings"))
        self.open_family=None
        self.setMinimumWidth(414)
        l=box(self,margins=(22,18,22,19),gap=11)
        header=row(l)
        header.addWidget(label(tr("Ayarlar","Settings"),"head"))
        header.addStretch()
        header.addWidget(label("Dil / Language","small"))
        self.language=language_choice(parent.language)
        header.addWidget(self.language)
        models=row(l)
        self.rerank=button(tr("  Reranker modelleri","  Reranker models"), lambda: self._show("reranker"), "outline", "cube")
        self.experimental=button(tr("  Deneysel ayarlar","  Experimental"), lambda: self._show("gguf"), "outline", "sliders")
        models.addWidget(self.rerank,1)
        models.addWidget(self.experimental,1)
        l.addWidget(label(tr("Bağımsız GGUF sürümleri için Deneysel ayarlar’ı açın.","Select Experimental to use a standalone GGUF model."),"small",True))
        recolor(self,parent.colors)
        l.addWidget(frame("line"))
        l.addWidget(label(tr("Çıktı ayarları","Output settings"),"semibold"))
        l.addWidget(label(tr("Değişiklikler açık olgulara da uygulanır.","Changes also apply to open cases."),"secondary",True))
        r=row(l)
        r.addWidget(label(tr("Sonuç sayısı","Number of results")))
        r.addStretch()
        self.n=CountBox()
        self.n.setRange(1,10)
        self.n.setFixedWidth(85)
        self.n.setValue(parent.top)
        self.n.setAccessibleName(tr("Tanı sayısı","Number of diagnoses"))
        r.addWidget(self.n)
        self.flags={}
        for key,title in [
            ("unfiltered",tr("Filtre yok · 15.799 kodu tara","All codes · Search 15,799 entries")),
            ("icd",tr("ICD kodlarını göster","Show ICD codes")),
            ("stats",tr("Yanıt süresini ve token sayısını göster","Show response time and token count")),
            ("memory",tr("Motorun tepe bellek kullanımını göster","Show peak engine memory usage")),
            ("compact",tr("Listeyi sıkı aralıkla göster","Use compact list spacing")),
        ]:
            t=Switch(title,parent.colors)
            t.setCursor(Qt.PointingHandCursor)
            t.setChecked(getattr(parent,key))
            self.flags[key]=t
            l.addWidget(t)
            if key=="unfiltered":
                l.addWidget(label(tr("Morfoloji, belirti, kategori, ikincil kod, dış neden ve başvuru kayıtlarını da aynı listede gösterir.","Also includes morphology, symptoms, categories, secondary codes, external causes and reasons for encounter."),"small",True))
        l.addWidget(frame("line"))
        l.addWidget(label(tr("Öneriler sıralı adaylardır. Sıralama, hastalık olasılığını göstermez.","The order of candidates does not indicate the probability of disease."),"small",True))
        r=row(l)
        r.addWidget(button(tr("Varsayılanlar","Defaults"),self.reset))
        r.addStretch()
        r.addWidget(button(tr("Vazgeç","Cancel"),self.reject))
        done=button(tr("Uygula","Apply"),self.accept,"solid")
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
        self.setWindowTitle(tr("Model yönetimi","Manage models"))
        self.setMinimumWidth(532)
        self.resize(600,580)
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
        title.addWidget(label(tr("Model yönetimi","Manage models"),"small"))
        header.addLayout(title)
        header.addStretch()
        license_url="https://bilge.gov.tr/license"
        self.attribution=button("Built with Bilge  ↗",lambda:QDesktopServices.openUrl(QUrl(license_url)),
                                "attribution",tip=license_url)
        self.attribution.setAccessibleName(tr("Built with Bilge · Bilge lisansını tarayıcıda aç","Built with Bilge · Open the Bilge license in your browser"))
        header.addWidget(self.attribution)
        header.addWidget(button("",self.accept,"icon","close",tr("Kapat","Close")))
        plate=frame("panel")
        L=box(plate,margins=(15,14,15,14),gap=10)
        r=row(L)
        self.edition=SelectBox()
        self.edition.setAccessibleName(tr("Model sürümü","Model version"))
        for key,m in store.MODELS.items():
            self.edition.addItem(m.label + (tr("  (Deneysel)","  (Experimental)") if m.kind=="gguf" else ""),key)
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
        self.find=button(tr("Modeli yükle","Load model"),self.use,"solid","refresh")
        self.local=button(tr("Dosya seç","Choose file"),self.choose,"outline","folder")
        self.stop=button(tr("Durdur","Stop"),self.c.cancel,"")
        r.addWidget(self.find)
        r.addWidget(self.local)
        r.addStretch()
        r.addWidget(self.stop)
        l.addWidget(plate)
        self.choice=SelectBox(self)
        self.choice.hide()
        windows=sys.platform=="win32"
        self.backend_pref="windows_backend" if windows else "backend"
        self.choice.addItems([tr("Otomatik · NVIDIA / AMD","Auto · NVIDIA / AMD") if windows else tr("Otomatik · Metal öncelikli","Auto · Prefer Metal"),tr("Yalnızca CPU","CPU only")])
        self.choice.setCurrentIndex(1 if pref(self.prefs,self.backend_pref,"auto")=="cpu" else 0)
        self.choice.activated.connect(self.set_backend)
        if windows or (sys.platform=="darwin" and platform.machine().lower()=="arm64"):
            r=row(l)
            r.addWidget(label(tr("Hesaplama","Compute")))
            r.addStretch()
            r.addWidget(self.choice)
            self.choice.show()
            if windows:
                l.addWidget(label(tr("NVIDIA veya AMD · Reranker için DirectML, GGUF için Vulkan denenir. Uygun değilse CPU kullanılır.","On NVIDIA or AMD, the app tries DirectML for Reranker and Vulkan for GGUF. It uses the CPU if acceleration is unavailable."),"small",True))
        else:
            l.addWidget(label(tr("Hesaplama  ·  CPU","Compute  ·  CPU"), "caption"))
        l.addWidget(frame("line"))
        l.addWidget(label(tr("Uygulama içinden indir","Download in the app"),"semibold"))
        self.url=QLineEdit()
        self.url.setAccessibleName(tr("Model bağlantısı","Model URL"))
        self.url.setPlaceholderText(tr("Hugging Face kullanıcı/depo veya HTTPS adresi","Hugging Face owner/repository or HTTPS URL"))
        self.url.textChanged.connect(self.refresh)
        l.addWidget(self.url)
        self.dir=Path(pref(self.prefs,"download_dir",str(store.model_dir())))
        r=row(l)
        self.target=label("","small")
        r.addWidget(self.target,1)
        self.choose_dir=button(tr("Konum","Location"),self.location,"","folder",tr("İndirme klasörünü seçin","Choose a download folder"))
        r.addWidget(self.choose_dir)
        self.download=button(tr("İndir ve çalıştır","Download and run"),self.fetch,"solid","download")
        r.addWidget(self.download)
        self.note=label(tr("Yalnızca listedeki modeller kabul edilir. İndirme kesilirse aynı klasörü seçerek devam edebilirsiniz. Dosyanın SHA-256 özeti doğrulanır.","Only listed models are supported. To resume an interrupted download, choose the same folder. The app verifies the SHA-256 checksum."),"small",True)
        l.addWidget(self.note)
        self.alert=label("","problem",True)
        l.addWidget(self.alert)
        l.addStretch()
        l.addWidget(label(tr("Aynı anda yalnızca bir model bellekte tutulur. Olgular cihazınızda işlenir.","The app keeps one model in memory at a time. Cases are processed on your device."),"small",True))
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
        self.url.setCursorPosition(0)
        self.refresh()

    def use(self):
        self.c.scan(self.spec.key)

    def message(self,s):
        self.alert.setText(localize(s))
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
        limit=localize(f"{m.limit:,}".replace(",",".")+" token")
        self.specs.setText(f"{localize(m.disk)}  ·  {localize(m.ram)} RAM  ·  {limit}")
        self.specs.setMinimumWidth(self.specs.sizeHint().width())
        if ok:
            status=tr("Kullanıma hazır  ·  ","Ready  ·  ")+c.ready_label() if chosen else tr("Şu an açık  ·  ","Active  ·  ")+c.model.label
        elif busy or chosen:
            status=localize(c.detail)
        else:
            status=tr("Mevcut dosyayı bulmak için Modeli yükle’yi seçin.","Select Load model to locate an existing file.")
        self.status.setText(status)
        self.path.setText(m.name)
        self.bar.setVisible(busy)
        self.bar.setRange(0,100 if c.progress>=0 else 0)
        self.bar.setValue(max(0,c.progress))
        self.stop.setVisible(c.stage not in ("missing","error","idle","rank") and (not ok or chosen))
        self.stop.setText(tr("Bellekten çıkar","Unload") if ok else tr("Durdur","Stop"))
        self.find.setText(tr("Yeniden tara","Rescan") if ok and chosen else tr("Modeli yükle","Load model"))
        for b in [self.edition,self.find,self.local,self.choice,self.url,self.choose_dir]:
            b.setEnabled(not busy)
        self.download.setEnabled(bool(self.url.text().strip()) and not busy)
        self.target.setText(tr("Uygulama klasörü","App folder") if self.dir==store.model_dir() else self.target.fontMetrics().elidedText(str(self.dir),Qt.ElideMiddle,246))
        self.target.setToolTip(str(self.dir))
        if busy or ok or c.stage=="missing":
            self.message("")
        elif c.stage=="error":
            self.message(c.detail)

    def fetch(self):
        self.prefs.setValue("download_dir",str(self.dir))
        self.c.transfer("fetch",self.url.text().strip(),self.dir,model=self.spec)

    def choose(self):
        p,_=QFileDialog.getOpenFileName(self,tr("TUSGPT-Decide modelini seçin","Choose a TUSGPT-Decide model"),str(Path.home()),tr("GGUF (*.gguf *.GGUF);;Tüm dosyalar (*)","GGUF (*.gguf *.GGUF);;All files (*)"))
        if p:
            self.c.transfer("verify",Path(p),model=self.spec)

    def location(self):
        p=QFileDialog.getExistingDirectory(self,tr("İndirme klasörü","Download folder"),str(self.dir if self.dir.is_dir() else Path.home()))
        if p:
            self.dir=Path(p)
            self.refresh()
