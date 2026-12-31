"""Chat-style desktop surface for the local, single-case rankers."""
from __future__ import annotations
import sys
from PySide6.QtCore import Qt, QSettings, QTimer, Signal, QEvent, QSize
from PySide6.QtGui import QAction, QShortcut, QKeySequence, QIcon, QColor, QPalette
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QSizePolicy,QLabel,QMenu,QDialog,
    QScrollArea,QListWidget,QListWidgetItem,QPlainTextEdit,QGraphicsDropShadowEffect,QMessageBox)
from theme import frame,box,label,button,mark,icon,style,colors,recolor,ROOT
from dialogs import pref, Options, Models
from model_picker import ModelPicker
from controller import Controller
from catalog import MODELS
from model_store import backend_name
from ui_language import tr, localize, set_language as select_language
from demo_cases import EXAMPLES, next_example

# A fixed fixture for the reproducible chat-format checks.
EXAMPLE=EXAMPLES[0]

class Input(QPlainTextEdit):
    submit=Signal()
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Return,Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
            if not event.isAutoRepeat():
                self.submit.emit()
            event.accept()
        else:
            super().keyPressEvent(event)

def clear_layout(layout):
    while layout.count():
        item=layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())

def display(row):
    return row["title"].strip()

def formatted(result,top,icd):
    return "\n".join(f"{i}. "+(r["code"]+" — " if icd else "")+display(r)
                     +(tr(" [Ek arama · "," [Additional search · ")+localize(r["kind"])+"]" if "kind" in r else "")
                     for i,r in enumerate(result['rows'][:top],1))

class Window(QMainWindow):
    def __init__(self, prefs=None, *, start=True, onboarding=None):
        super().__init__()
        self.prefs=prefs if prefs is not None else QSettings()
        self.language="en" if pref(self.prefs,"language","tr")=="en" else "tr"
        select_language(self.language)
        self.setWindowTitle("TUSGPT-Decide")
        self.resize(1110,765)
        self.setMinimumSize(790,582)
        if sys.platform != "darwin":
            self.setWindowIcon(QIcon(str(ROOT/"assets/icon.png")))
        self.c=Controller(self.prefs,self)
        self.top=max(1,min(10,pref(self.prefs,"top",5)))
        for k,d in (("icd",True),("stats",True),("memory",False),("dark",False),("compact",False),("unfiltered",False)):
            setattr(self,k,pref(self.prefs,k,d))
        self.sessions=[]
        self.session=None
        self.pending=""
        self.demo_text=None
        self.generation=0
        self.revision=0
        self.n=0
        self.close_requested=False
        self.setAcceptDrops(True)
        self.debounce=QTimer(self,singleShot=True,interval=210)
        self.debounce.timeout.connect(self.count)
        base=frame("canvas")
        self.setCentralWidget(base)
        root=box(base,True)
        self.sidebar=frame("sidebar")
        self.sidebar.setFixedWidth(230)
        root.addWidget(self.sidebar)
        self.sidebar_content()
        self.right=frame("canvas")
        root.addWidget(self.right,1)
        self.stack=box(self.right)
        self.toolbar()
        self.center=frame()
        self.stack.addWidget(self.center,1)
        outer=box(self.center,True,margins=(26,0,26,0))
        self.body=frame()
        self.body.setMaximumWidth(740)
        self.body.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        outer.addStretch()
        outer.addWidget(self.body,500)
        outer.addStretch()
        self.main=box(self.body)
        self.upper=frame()
        self.main.addWidget(self.upper,12)
        self.welcome=frame()
        intro=box(self.welcome,gap=12)
        intro.addWidget(mark(53),0,Qt.AlignHCenter)
        self.question=label("","intro")
        intro.addWidget(self.question,0,Qt.AlignHCenter)
        self.lead=label("","secondary",True)
        self.lead.setAlignment(Qt.AlignCenter)
        intro.addWidget(self.lead)
        intro.addSpacing(14)
        self.main.addWidget(self.welcome)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results=frame()
        self.cards=box(self.results,margins=(3,14,14,10),gap=20)
        self.scroll.setWidget(self.results)
        self.main.addWidget(self.scroll,1)
        self.alert=label("","problem",True)
        self.alert.hide()
        self.main.addWidget(self.alert)
        self.compose()
        self.main.addSpacing(10)
        self.lower=frame()
        self.main.addWidget(self.lower,15)
        foot=box(None,True,margins=(10,4,10,16),gap=6)
        foot.addStretch()
        self.shield=QLabel()
        foot.addWidget(self.shield)
        self.foot=label("","fine")
        self.foot.setAlignment(Qt.AlignCenter)
        self.foot.setMinimumWidth(400)
        foot.addWidget(self.foot)
        foot.addStretch()
        self.stack.addLayout(foot)
        self.translate_controls()
        self.apply_theme()
        self.c.changed.connect(self.state)
        self.c.counted.connect(self.counted)
        self.c.problem.connect(self.error)
        self.c.ranked.connect(self.response)
        self.refresh_options()
        self.refresh_cases()
        self.state()
        for shortcut,func in [("Ctrl+N",self.new),("Ctrl+,",self.options),("Ctrl+L",self.editor.setFocus)]:
            QShortcut(QKeySequence(shortcut),self,activated=func)
        self.editor.setFocus()
        if start:
            # Isolated diagnostic windows may explicitly opt in with test preferences.
            show_welcome = prefs is None if onboarding is None else onboarding
            if show_welcome and not pref(self.prefs,"welcome_v12",False):
                QTimer.singleShot(0, lambda: self.pick_family(welcome=True))
            else:
                QTimer.singleShot(0, lambda: self.c.scan(fallback=True))

    def pick_family(self, family="reranker", welcome=False):
        if self.close_requested:
            return
        dialog = ModelPicker(self, family, welcome=welcome)
        self.picker = dialog
        def complete(*_):
            if welcome:
                self.prefs.setValue("welcome_v12", True)
                self.prefs.sync()
            if self.picker is dialog:
                self.picker = None
            dialog.deleteLater()
            self.editor.setFocus()
        dialog.finished.connect(complete)
        dialog.open()


    def dragEnterEvent(self,e):
        links=e.mimeData().urls()
        if self.c.stage not in self.c.BUSY and len(links)==1 and links[0].isLocalFile() and links[0].toLocalFile().lower().endswith(".gguf"):
            e.acceptProposedAction()
    def dropEvent(self,e):
        from pathlib import Path
        links=e.mimeData().urls()
        if len(links)==1 and links[0].isLocalFile():
            model=Path(links[0].toLocalFile())
            if model.suffix.lower()==".gguf":
                self.c.transfer("verify",model)
                e.acceptProposedAction()

    def sidebar_content(self):
        side=box(self.sidebar,margins=(14,19,14,14),gap=7)
        r=box(None,True,margins=(6,0,0,0),gap=10)
        r.addWidget(mark(30))
        r.addWidget(label("TUSGPT-Decide","brand"))
        r.addStretch()
        side.addLayout(r)
        side.addSpacing(14)
        self.new_btn=button("",self.new,"outline","plus")
        self.new_btn.setFixedHeight(40)
        side.addWidget(self.new_btn)
        side.addSpacing(17)
        r=box(None,True,margins=(9,0,0,0))
        self.history_label=label("","caption")
        r.addWidget(self.history_label)
        r.addStretch()
        self.clear_btn=button("",self.clear_cases,"icon","trash",size=15)
        r.addWidget(self.clear_btn)
        side.addLayout(r)
        self.history=QListWidget()
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history.setTextElideMode(Qt.ElideRight)
        self.history.currentRowChanged.connect(self.open_case)
        self.history.setSpacing(1)
        side.addWidget(self.history,1)
        self.no_history=label("","small",True)
        self.no_history.setContentsMargins(9,4,10,0)
        side.addWidget(self.no_history)
        self.no_history_pad=frame()
        side.addWidget(self.no_history_pad,1)
        side.addWidget(frame("line"))
        self.manage=button("", self.models,"nav","cube")
        side.addWidget(self.manage)
        self.toggle=button("", self.toggle_dark,"nav","moon")
        side.addWidget(self.toggle)
        r=box(None,True,margins=(11,4,0,1),gap=6)
        self.dot=QLabel()
        r.addWidget(self.dot)
        self.status=label("","status")
        r.addWidget(self.status,1)
        side.addLayout(r)

    def toolbar(self):
        r=box(None,True,margins=(18,14,20,9),gap=7)
        self.stack.addLayout(r)
        self.side_button=button("",lambda:self.sidebar.setVisible(not self.sidebar.isVisible()),"icon","panel")
        r.addWidget(self.side_button)
        self.pick=button("Reranker",self.models,"model","down")
        self.pick.setLayoutDirection(Qt.RightToLeft)
        self.precision=label("BF16","chip")
        r.addWidget(self.pick)
        r.addWidget(self.precision)
        r.addStretch()
        self.settings_btn=button("",self.options,"","sliders")
        r.addWidget(self.settings_btn)
        self.need=frame("panel")
        holder=box(None,True,margins=(23,8,23,6))
        holder.addWidget(self.need)
        self.stack.addLayout(holder)
        l=box(self.need,True,margins=(14,10,14,10),gap=10)
        self.notice=label("","",True)
        l.addWidget(self.notice,1)
        self.get=button("",self.get_model,"solid")
        l.addWidget(self.get)

    def compose(self):
        self.pane=frame("composer")
        self.shadow=QGraphicsDropShadowEffect(self.pane)
        self.shadow.setBlurRadius(21)
        self.shadow.setOffset(0,3)
        self.shadow.setColor(QColor(22,42,46,20))
        self.pane.setGraphicsEffect(self.shadow)
        self.main.addSpacing(9)
        self.main.addWidget(self.pane)
        l=box(self.pane,margins=(15,13,14,12),gap=7)
        self.editor=Input()
        self.editor.setTabChangesFocus(True)
        self.editor.setAcceptDrops(False)
        self.editor.setFixedHeight(65)
        self.editor.submit.connect(self.submit)
        self.editor.textChanged.connect(self.edited)
        l.addWidget(self.editor)
        r=box(None,True,gap=7)
        self.number=button("",None,"choice","rank",size=16)
        self.menu=QMenu(self.number)
        self.menu.aboutToShow.connect(self.make_menu)
        self.number.setMenu(self.menu)
        self.toggle_icd=button("ICD",self.change_icd,"choice")
        self.toggle_icd.setCheckable(True)
        r.addWidget(self.number)
        r.addWidget(self.toggle_icd)
        self.scope_btn=button("",self.change_scope,"choice")
        self.scope_btn.setCheckable(True)
        r.addWidget(self.scope_btn)
        r.addStretch()
        self.example=button("",self.example_case,"example","file",size=15)
        r.addWidget(self.example)
        self.meter=label("","small")
        r.addWidget(self.meter)
        self.send=button("", self.submit, "send","arrow",size=21)
        r.addWidget(self.send)
        l.addLayout(r)
        self.tip=label("","small")
        self.tip.setAlignment(Qt.AlignCenter)
        self.main.addSpacing(13)
        self.main.addWidget(self.tip)
        self.tip.setMinimumHeight(18)

    def set_language(self,code):
        if code not in ("tr","en") or code==self.language:
            return
        self.language=code
        self.prefs.setValue("language",code)
        select_language(code)
        self.translate_controls()
        self.apply_theme()
        self.refresh_options()
        if not self.session:
            self.render()
        self.state()

    def translate_controls(self):
        self.question.setText(tr("Hangi olguyu inceleyelim?","Which case shall we explore?"))
        self.foot.setText(tr("Yerel çalışır. Kişisel sağlık verisi girmeyin. Sonuçlar kesin tanı değildir.",
                             "Runs locally. Use fictional cases only. Results are not diagnoses."))
        self.new_btn.setText(tr("  Yeni olgu","  New case"))
        self.history_label.setText(tr("Bu oturum","This session"))
        self.history.setAccessibleName(tr("Oturumdaki olgular","Cases in this session"))
        self.no_history.setText(tr("Olgularınız yalnızca bu pencere açıkken burada görünür.",
                                   "Your cases stay here until you close this window."))
        self.manage.setText(tr("  Model yönetimi","  Manage models"))
        self.settings_btn.setText(tr("  Ayarlar","  Settings"))
        self.editor.setAccessibleName(tr("Olgu metni","Case description in Turkish"))
        self.scope_btn.setText(tr("Filtre yok","All codes"))
        for widget,tip in (
            (self.new_btn,tr("Yeni olgu","New case")),
            (self.clear_btn,tr("Oturumu temizle","Clear session")),
            (self.side_button,tr("Kenar çubuğunu aç veya kapat","Toggle sidebar")),
            (self.pick,tr("Model seçimi","Choose model")),
            (self.settings_btn,tr("Ayarlar","Settings")),
            (self.number,tr("Gösterilecek tanı sayısı","Number of results")),
            (self.toggle_icd,tr("ICD kodlarını göster veya gizle","Show or hide ICD codes")),
            (self.send,tr("Gönder · Enter","Send · Enter")),
        ):
            widget.setToolTip(tip)
            widget.setAccessibleName(tip)
        if self.alert.property("message"):
            self.alert.setText(localize(self.alert.property("message")))

    def apply_theme(self):
        self.colors=c=colors(self.dark)
        self.setStyleSheet(style(self.dark))
        pal=self.palette()
        for role,k in [(QPalette.Text,"fg"),(QPalette.WindowText,"fg"),(QPalette.ButtonText,"fg"),(QPalette.Base,"box"),(QPalette.Window,"bg"),(QPalette.Highlight,"button"),(QPalette.PlaceholderText,"sub")]:
            pal.setColor(role,QColor(c[k]))
        pal.setColor(QPalette.HighlightedText,Qt.white)
        self.setPalette(pal)
        self.toggle.setText(tr("  Açık tema","  Light mode") if self.dark else tr("  Koyu tema","  Dark mode"))
        self.toggle.setProperty("symbol","sun" if self.dark else "moon")
        self.shield.setPixmap(icon("shield",c["sub"]).pixmap(16,16))
        recolor(self,c)

    def toggle_dark(self):
        self.dark=not self.dark
        self.prefs.setValue("dark",self.dark)
        self.apply_theme()
        self.state()

    def count_label(self,n):
        if self.unfiltered:
            unit=tr("aday","match" if n==1 else "matches")
        else:
            unit=tr("tanı","diagnosis" if n==1 else "diagnoses")
        return f"{n} {unit}"

    def make_menu(self):
        self.menu.clear()
        for i in range(1,11):
            a=self.menu.addAction(self.count_label(i))
            a.setCheckable(True)
            a.setChecked(i==self.top)
            a.triggered.connect(lambda _,n=i:self.change_number(n))

    def change_number(self,n):
        self.top=n
        self.prefs.setValue("top",n)
        self.refresh_options()

    def change_icd(self):
        self.icd=self.toggle_icd.isChecked()
        self.prefs.setValue("icd",self.icd)
        self.refresh_options()

    def change_scope(self):
        self.unfiltered=self.scope_btn.isChecked()
        self.prefs.setValue("unfiltered",self.unfiltered)
        self.refresh_options()

    def options(self):
        o=Options(self)
        if o.exec()==QDialog.Accepted:
            for k,t in o.flags.items():
                setattr(self,k,t.isChecked())
                self.prefs.setValue(k,t.isChecked())
            self.change_number(o.n.value())
            self.set_language(o.language.currentData())
        family = o.open_family
        o.deleteLater()
        if family:
            self.pick_family(family)

    def get_model(self):
        if self.c.stage=="idle" and self.c.path:
            self.c.scan()
        elif self.c.stage in self.c.BUSY or self.c.stage=="error":
            self.models()
        else:
            self.pick_family(self.c.model.kind)

    def models(self):
        self.alert.hide()
        d=Models(self)
        d.exec()
        d.deleteLater()
        self.editor.setFocus()

    def refresh_options(self):
        self.number.setText("  "+self.count_label(self.top))
        self.scope_btn.setChecked(self.unfiltered)
        self.scope_btn.setToolTip(tr("Filtreyi geri aç · Yalnızca tanı ve yaralanma kodları","Limit results to diagnoses and injuries") if self.unfiltered
                                  else tr("Filtreyi kaldır · 15.799 ICD kaydı arasında ara","Search all 15,799 ICD entries"))
        self.scope_btn.setAccessibleName(self.scope_btn.toolTip())
        self.toggle_icd.setChecked(self.icd)
        self.lead.setText(tr("Olgunuza en yakın tanıları "+("ICD kodlarıyla " if self.icd else "")+"sıralayın.",
                             "Write a case in Turkish to see ranked diagnoses"+(" with ICD codes." if self.icd else ".")))
        if self.unfiltered:
            self.lead.setText(tr("15.799 ICD kaydı içinde tanıları, morfoloji ve diğer kodları birlikte sıralayın.",
                                 "Enter a case in Turkish to search all 15,799 ICD entries, including morphology codes."))
        if self.session:
            self.render()

    def error(self, msg):
        self.pending=""
        self.alert.setProperty("message",msg)
        self.alert.setText(localize(msg))
        self.alert.setVisible(bool(msg))
        self.editor.setReadOnly(False)
        self.editor.setFocus()
        self.status_controls()

    def state(self):
        c=self.c
        if self.close_requested:
            if not c.job:
                QTimer.singleShot(0,self.close)
            return
        if c.revision!=self.revision:
            self.revision=c.revision
            self.generation+=1
            self.n=0
            self.alert.hide()
        family,precision=c.model.label.split(" · ")
        self.pick.setText(family+"  ")
        self.precision.setText(precision)
        ready=c.stage in ("ready","rank")
        waiting=c.stage in ("scan","verify","fetch","load")
        self.dot.setPixmap(icon("dot",self.colors["brand" if ready else "sub" if waiting else "hot"]).pixmap(14,14))
        status=tr("Hazır  ·  ","Ready  ·  ")+localize(c.ready_label()) if c.stage=="ready" else localize(c.detail)
        self.status.setText(self.status.fontMetrics().elidedText(status,Qt.ElideRight,156))
        self.status.setToolTip(status)
        self.need.setVisible(not ready)
        self.notice.setText(localize(c.detail))
        self.get.setText(tr("Ayrıntılar","Details") if waiting else tr("Yeniden yükle","Reload") if c.stage=="idle" and c.path else tr("Modeli seç veya indir","Choose or download a model"))
        self.history.setEnabled(c.stage!="rank")
        self.clear_btn.setEnabled(c.stage!="rank")
        self.new_btn.setEnabled(c.stage!="rank")
        self.editor.setReadOnly(c.stage=="rank")
        if c.stage=="idle" and self.pending:
            self.pending=""
        if c.stage=="ready":
            self.debounce.start()
        self.status_controls()

    def status_controls(self):
        text=self.editor.toPlainText().strip()
        running=self.c.stage=="rank"
        too_big=self.n>self.c.limit or len(text)>50000
        demo=self.demo_text is not None
        self.example.setVisible((not text or demo) and not running)
        self.example.setText(tr("  Başka örnek","  Next example") if demo else tr("  Örnek olgu","  Try example"))
        symbol="refresh" if demo else "file"
        if self.example.property("symbol")!=symbol:
            self.example.setProperty("symbol",symbol)
            self.example.setIcon(icon(symbol,self.colors["brand"]))
        tip=tr("Başka bir kurgusal olgu göster","Show another fictional case") if demo else tr("20 kurgusal olgudan birini göster","Show one of 20 fictional cases")
        self.example.setToolTip(tip)
        self.example.setAccessibleName(tip)
        self.meter.setVisible(running or (bool(text) and (not demo or self.body.width()>=655)))
        self.meter.setText(tr("Sıralanıyor…","Ranking…") if running else tr("Metin çok uzun","Text too long") if len(text)>50000 else f"{self.n} / {self.c.limit} "+tr("token","tokens") if self.n else "")
        self.meter.setStyleSheet("color:"+self.colors["hot" if too_big else "sub"])
        self.send.setEnabled(bool(text) and self.c.stage=="ready" and not too_big)
        limit=f"{self.c.limit:,}".replace(",",".")
        hint=tr("En fazla 50.000 karakter girebilirsiniz.","Enter up to 50,000 characters.") if len(text)>50000 else tr(f"Bu model için sınır {limit} token. Metni kısaltın.",f"Shorten the case to {self.c.limit:,} tokens or fewer.")
        self.send.setToolTip(hint if too_big else tr("Gönder · Enter","Send · Enter"))
        self.tip.setText(hint if too_big else tr("Enter ile gönder   ·   Shift + Enter ile yeni satır","Enter to send   ·   Shift + Enter for a new line"))
        self.tip.setVisible(not self.session or too_big)

    def edited(self):
        if self.demo_text is not None and self.editor.toPlainText()!=self.demo_text:
            self.demo_text=None
        self.generation+=1
        self.n=0
        self.alert.hide()
        self.fit()
        self.debounce.start()
        self.status_controls()

    def fit(self):
        lines=sum(max(1,self.editor.document().findBlockByNumber(i).lineCount()) for i in range(min(11,self.editor.blockCount())))
        self.editor.setFixedHeight(min(154,max(55 if self.session else 65,self.editor.fontMetrics().lineSpacing()*lines+22)))

    def count(self):
        text=self.editor.toPlainText().strip()
        if text and len(text)<=50000 and not self.pending:
            self.c.send("count",text,self.generation)

    def counted(self,serial,n):
        if self.generation==serial:
            self.n=n
            self.status_controls()

    def example_case(self):
        text=self.editor.toPlainText()
        if self.pending or self.c.stage=="rank" or (text.strip() and text!=self.demo_text):
            return
        self.demo_text=next_example(self.prefs)
        self.editor.setPlainText(self.demo_text)
        self.editor.setFocus()
        self.editor.moveCursor(self.editor.textCursor().MoveOperation.End)
        QTimer.singleShot(0,self.fit)

    def submit(self):
        text=self.editor.toPlainText().strip()
        if not text or self.c.stage=="rank":
            return
        if self.c.stage!="ready":
            if self.c.stage not in self.c.BUSY:
                self.models()
            return
        if self.n>self.c.limit or len(text)>50000:
            self.error("Metin modelin sınırını aşıyor. Kısaltıp tekrar gönderin.")
            return
        self.debounce.stop()
        self.alert.hide()
        self.pending=text
        if not self.c.send("rank",text):
            self.pending=""

    def response(self,result):
        if not self.pending:
            return
        item={"text":self.pending,"result":result}
        self.pending=""
        self.sessions.insert(0,item)
        self.session=item
        self.editor.clear()
        self.refresh_cases()
        self.editor.setFocus()

    def refresh_cases(self):
        self.history.blockSignals(True)
        self.history.clear()
        for i,item in enumerate(self.sessions):
            title=" ".join(item["text"].split())[:90]
            row=QListWidgetItem(title)
            row.setSizeHint(QSize(180,37))
            self.history.addItem(row)
            if self.session is item:
                self.history.setCurrentRow(i)
        self.history.blockSignals(False)
        has=bool(self.sessions)
        self.history.setVisible(has)
        self.no_history.setVisible(not has)
        self.no_history_pad.setVisible(not has)
        self.clear_btn.setVisible(has)
        self.render()

    def open_case(self,i):
        if 0<=i<len(self.sessions) and not self.pending:
            self.session=self.sessions[i]
            self.render()

    def new(self):
        if self.pending:
            return
        self.session=None
        self.history.setCurrentRow(-1)
        self.editor.clear()
        self.alert.hide()
        self.render()
        self.editor.setFocus()

    def clear_cases(self):
        if self.pending:
            return
        confirm=QMessageBox(QMessageBox.Question,tr("Oturumu temizle","Clear session"),
                            tr("Bu penceredeki tüm olgular ve taslak silinsin mi?","Clear all cases and the draft in this window?"),
                            QMessageBox.Yes|QMessageBox.No,self)
        confirm.setDefaultButton(QMessageBox.No)
        confirm.button(QMessageBox.Yes).setText(tr("Temizle","Clear"))
        confirm.button(QMessageBox.No).setText(tr("Vazgeç","Cancel"))
        if confirm.exec()==QMessageBox.Yes:
            self.sessions.clear()
            self.new()
            self.refresh_cases()

    def edit_case(self):
        if not self.pending:
            self.editor.setPlainText(self.session["text"])
            self.editor.setFocus()
            QTimer.singleShot(0,self.fit)

    def shown(self):
        case=self.session
        if not self.unfiltered:
            return case["result"]
        if "expanded" not in case:
            from scope_rank import rerank
            case["expanded"]=rerank(case["text"],case["result"])
        return case["expanded"]

    def copy_answer(self):
        QApplication.clipboard().setText(formatted(self.shown(),self.top,self.icd))
        self.copy.setText(tr("  Kopyalandı","  Copied"))
        QTimer.singleShot(1500,self.copy,lambda:self.copy.setText(tr("  Kopyala","  Copy")))

    def render(self):
        clear_layout(self.cards)
        show=bool(self.session)
        for w in (self.upper,self.lower,self.welcome):
            w.setVisible(not show)
        self.scroll.setVisible(show)
        self.editor.setPlaceholderText(tr("Yeni bir olgu yazın…","Write a new case in Turkish…") if show else
                                       tr("Yakınmaları, öyküyü ve muayene bulgularını yazın…","Describe symptoms, history and exam findings in Turkish…"))
        self.status_controls()
        self.fit()
        if not show:
            return
        case=self.session
        try:
            data=self.shown()
        except Exception:
            self.cards.addWidget(label(tr("Tüm kodlar taranamadı. Standart sonuçlara dönmek için Filtre yok seçimini kapatın.","Search failed. Turn off All codes to show standard results."),"problem",True))
            return
        wrap=box(None,True)
        wrap.addSpacing(38)
        wrap.addStretch()
        bubble=frame("case")
        bubble.setMaximumWidth(620)
        ins=box(bubble,margins=(17,13,17,13))
        q=label(case["text"],"question",True)
        q.setTextInteractionFlags(Qt.TextSelectableByMouse)
        ins.addWidget(q)
        wrap.addWidget(bubble,50)
        wrap.addWidget(button("",self.edit_case,"icon","edit",tr("Olguyu düzenle","Edit case"),16),0,Qt.AlignBottom)
        self.cards.addLayout(wrap)
        head=box(None,True,gap=9)
        head.addWidget(mark(27))
        heading=(tr("En yakın tanılar","Top matches") if self.top>1 else tr("En yakın tanı","Top match"))
        head.addWidget(label(tr("Tüm ICD kodları","All ICD codes") if self.unfiltered else heading,"semibold"))
        head.addStretch()
        head.addWidget(label(MODELS[data['model_key']].label,"caption"))
        self.copy=button(tr("  Kopyala","  Copy"),self.copy_answer,"","copy",tr("Gösterilen listeyi kopyala","Copy visible results"),15)
        head.addWidget(self.copy)
        self.cards.addLayout(head)
        if self.unfiltered:
            self.cards.addWidget(label(tr("Filtre yok  ·  15.799 kayıt. Etiketli satırlar uygulamanın ek kod aramasından gelir. Morfoloji ve belirtiler tek başına tanı koydurmaz.","All codes  ·  15,799 entries. Badges mark additional search results. Morphology and symptoms alone do not establish a diagnosis."),"small",True))
        ranking=box(None,False,margins=(2,0,0,0),gap=4 if self.compact else 10)
        self.cards.addLayout(ranking)
        for i,d in enumerate(data["rows"][:self.top],1):
            r=box(None,True,gap=12)
            num=label(str(i),"first" if i==1 else "badge")
            num.setAlignment(Qt.AlignCenter)
            num.setFixedSize(23,23)
            r.addWidget(num,0,Qt.AlignTop)
            title=label(display(d),"rowTitle" if i==1 else "",True)
            title.setTextInteractionFlags(Qt.TextSelectableByMouse)
            r.addWidget(title,1)
            if "kind" in d:
                badge=label(localize(d["kind"]),"chip")
                badge.setToolTip(tr("Uygulamanın ek kod araması","Additional code search"))
                r.addWidget(badge,0,Qt.AlignTop)
            if self.icd:
                code=label(d["code"],"code")
                code.setTextInteractionFlags(Qt.TextSelectableByMouse)
                r.addWidget(code,0,Qt.AlignTop)
            ranking.addLayout(r)
            if not self.compact and i!=self.top:
                ranking.addWidget(frame("line"))
        extra=[]
        if self.stats:
            extra+=[backend_name(data["backend"]),f'{data["ms"]:.0f} ms',localize(f'{data["tokens"]} token')]
        if self.stats and "scope_ms" in data:
            extra.append(tr("Ek arama ","Additional search ")+f'{data["scope_ms"]:.0f} ms')
        if self.memory and data.get("peak_gib") is not None:
            extra.append(tr(("Tepe RAM %.2f GiB"%data["peak_gib"]).replace(".",","),"Peak RAM %.2f GiB"%data["peak_gib"]))
        if extra:
            tip=label("   ·   ".join(extra),"small",True)
            tip.setToolTip(tr("Model yükleme hariç sıralama süresi ve motorun gözlenen en yüksek süreç belleği.","Ranking time excludes model loading. Peak RAM refers to the inference process."))
            self.cards.addWidget(tip)
        self.cards.addStretch()

        recolor(self.results,self.colors)
        QTimer.singleShot(0,lambda:self.scroll.verticalScrollBar().setValue(0))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"editor"):
            QTimer.singleShot(0,self.fit)
            if self.demo_text is not None:
                QTimer.singleShot(0,self.status_controls)

    def closeEvent(self,event):
        self.close_requested=True
        c=self.c
        c.closing=True
        self.debounce.stop()
        if c.job:
            c.job.cancel.set()
            self.hide()
            event.ignore()
            return
        c.stop_worker()
        self.prefs.sync()
        event.accept()
