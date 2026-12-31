"""Full local UI/inference round-trip using an isolated settings file."""
import os,sys,time,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QSettings,Qt,QTimer
from PySide6.QtWidgets import QApplication,QDialog,QLabel
from PySide6.QtTest import QTest
from desktop import Window,formatted,EXAMPLES
from dialogs import Options,Models

app=QApplication([])
app.setStyle("Fusion")
folder=tempfile.TemporaryDirectory()
prefs=QSettings(str(Path(folder.name)/"test.ini"),QSettings.IniFormat)
w=Window(prefs)
w.show()
def wait(ok,t=60):
    start=time.monotonic()
    while not ok():
        app.processEvents()
        if w.c.stage=="error" or time.monotonic()-start>t:
            raise RuntimeError((w.c.stage,w.c.detail,w.alert.text()))
        time.sleep(0.01)
    app.processEvents()
def shot(w,name):
    QTest.qWait(120)
    if os.getenv("DECIDE_SHOTS"):
        w.grab().save(str(ROOT/".work"/(name+".png")))
try:
    wait(lambda:w.c.stage=="ready")
    print("ready",w.c.detail)
    shot(w,"home")
    d=Models(w)
    d.show()
    shot(d,"models")
    d.close()
    w.example.click()
    example=w.editor.toPlainText()
    assert example in EXAMPLES
    wait(lambda:w.n>0)
    assert w.send.isEnabled()
    QTest.keyClick(w.editor,Qt.Key_Return)
    wait(lambda:w.session is not None)
    assert w.session["text"]==example and len(w.session["result"]["rows"])==10
    print(w.session["result"]["rows"][0],w.session["result"]["ms"])
    shot(w,"answer")
    w.copy.click()
    assert QApplication.clipboard().text()==formatted(w.session['result'],5,True)
    w.change_number(3)
    w.toggle_icd.click()
    w.copy.click()
    assert QApplication.clipboard().text()==formatted(w.session['result'],3,False)
    w.toggle_dark()
    w.resize(850,610)
    shot(w,"dark")
    o=Options(w)
    o.show()
    shot(o,"opts")
    o.close()
    w.new_btn.click()
    assert not w.session
    assert w.c.limit==2048
    w.editor.setPlainText("ve" + " ve"*2046)
    wait(lambda:w.n==2048)
    assert w.send.isEnabled() and "2048 / 2048" in w.meter.text()
    w.editor.setPlainText("ve" + " ve"*2047)
    wait(lambda:w.n==2049)
    assert not w.send.isEnabled() and "2.048" in w.send.toolTip()
    w.editor.setPlainText("Beş gündür ateş ve kuru öksürük.")
    w.submit()
    wait(lambda:len(w.sessions)==2)
    w.history.setCurrentRow(1)
    assert w.session['text']==example
    w.edit_case()
    assert w.editor.toPlainText()==example
    w.clear_btn.setEnabled(True)
    w.c.cancel()
    wait(lambda:w.c.stage=="idle")
    assert w.c.proc is None
    w.c.scan()
    wait(lambda:w.c.stage=="ready")
    w.close()
    prefs.sync()
    assert example[:24] not in Path(prefs.fileName()).read_text()
    print("UI PASS")
finally:
    w.close()
    app.processEvents()
