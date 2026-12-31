"""Desktop acceptance test for two local files and output settings.
Use python -IBu tests/switch_models.py /path/to/reranker.gguf /path/to/gguf-chat.gguf.
"""
import os,sys,tempfile,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QSettings,Qt
from PySide6.QtWidgets import QApplication,QLabel
from PySide6.QtTest import QTest
from desktop import Window,EXAMPLES,formatted
from dialogs import Models
import model_store as store

def run(first,second,work):
    app=QApplication([])
    app.setStyle('Fusion')
    settings=QSettings(str(work/'prefs.ini'),QSettings.IniFormat)
    expected=[]
    for f in [first,second]:
        s=f.stat().st_size
        choice,=[m for m in store.MODELS.values() if s in {n for n,h in m.identities}]
        expected.append(choice)
        settings.setValue('files/'+choice.key,str(f))
    assert [m.kind for m in expected]==['reranker','gguf']
    w=Window(settings)
    w.show()
    def wait(test,limit=660):
        t=time.monotonic()
        while not test():
            app.processEvents()
            if w.c.stage=='error' or time.monotonic()-t>limit:
                raise RuntimeError(w.c.stage+' '+w.c.detail)
            time.sleep(.014)
        app.processEvents()
    def save(name,panel=None):
        QTest.qWait(100)
        if os.getenv('DECIDE_SHOTS'):
            (panel or w).grab().save(str(root/'.work'/('new-'+name+'.png')))
    def ready(spec):
        wait(lambda:w.c.stage=='ready' and w.c.model==spec)
        assert w.pick.text().strip()==spec.label.split(' · ')[0]
        assert w.precision.text()==spec.label.split(' · ')[1]
        print('ready',spec.label,w.c.detail)
    try:
        ready(expected[0])
        assert w.c.limit==2048
        save('home')
        w.example.click()
        first_example=w.editor.toPlainText()
        assert first_example in EXAMPLES
        wait(lambda:w.n>0)
        w.send.click()
        wait(lambda:len(w.sessions)==1)
        assert w.session['result']['model_key']==expected[0].key
        w.editor.setPlainText("ve" + " ve"*2046)
        wait(lambda:w.n==2048)
        assert w.send.isEnabled()
        w.editor.setPlainText("ve" + " ve"*2047)
        wait(lambda:w.n==2049)
        assert not w.send.isEnabled() and "2.048" in w.send.toolTip()
        d=Models(w)
        d.show()
        from catalog import MODELS
        assert d.edition.count()==len(MODELS)
        assert d.attribution.isVisible() and d.attribution.toolTip()=="https://bilge.gov.tr/license"
        from unittest.mock import patch
        with patch("dialogs.QDesktopServices.openUrl") as launch:
            d.attribution.click()
            assert launch.call_count==1 and launch.call_args.args[0].toString()=="https://bilge.gov.tr/license"
        d.edition.setCurrentIndex(d.edition.findData(expected[1].key))
        assert expected[1].name==d.path.text()
        save('manage',d)
        d.find.click()
        ready(expected[1])
        d.close()
        wait(lambda:w.n>2048 and w.send.isEnabled())
        assert w.c.limit==8192
        w.editor.setPlainText("ve" + " ve"*8191)
        wait(lambda:w.n==8193)
        assert not w.send.isEnabled() and "8.192" in w.send.toolTip()
        w.editor.setPlainText("ve" + " ve"*8190)
        wait(lambda:w.n==8192)
        assert w.send.isEnabled()
        assert w.session['result']['model_key']==expected[0].key
        w.new()
        save('gguf-home')
        w.example.click()
        example=w.editor.toPlainText()
        assert example in EXAMPLES and example!=first_example
        w.send.click()
        wait(lambda:len(w.sessions)==2)
        assert w.session['text']==example
        assert w.session['result']['model_key']==expected[1].key
        save('answer')
        for k in [1,5,10]:
            w.change_number(k)
            w.copy.click()
            output=QApplication.clipboard().text()
            assert len(output.splitlines())==k
            assert output==formatted(w.session['result'],k,True)
        w.toggle_icd.click()
        w.copy.click()
        assert QApplication.clipboard().text()==formatted(w.session['result'],10,False)
        w.toggle_dark()
        w.change_number(5)
        save('dark')
        prev=w.c.proc
        bad=work/'bad.gguf'
        bad.write_bytes(b'GGUF')
        w.c.transfer('verify',bad)
        wait(lambda:w.c.stage=='ready' and w.alert.isVisible())
        assert w.c.proc is prev
        w.c.transfer('verify',first)
        ready(expected[0])
        assert w.session['result']['model_key']==expected[1].key and w.c.limit==2048
        assert settings.value('selection')==expected[0].key
        print('SWITCH PASS',[(s['result']['model_key'],s['result']['rows'][0]['code']) for s in w.sessions])
    finally:
        w.close()
        app.processEvents()
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        run(Path(sys.argv[1]),Path(sys.argv[2]),Path(d))
