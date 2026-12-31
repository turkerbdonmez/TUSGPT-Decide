"""Synthetic integration checks of both scopes. No clinical accuracy claims."""
import os,sys,unittest,json
from pathlib import Path
import tempfile
import time
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from scope_data import load
from scope_rank import rerank
from desktop import Window,formatted
from dialogs import Options
from model_store import MODELS

EXPLICIT="Meme kanseri nedeniyle izlenen hastanın patoloji raporunda infiltre duktal karsinom saptanmış."
GENERAL="Meme kanseri nedeniyle izlenen hasta değerlendirme için başvurmuş. Patoloji raporu mevcut değil."
NEGATED="Hasta kontrole geldi. Biyopside adenokarsinom saptanmadı."


class Scopes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.labels,index=load()
        cls.base={"rows":[{"code":r["code"],"title":r["title"]} for r in cls.labels if r["visible"]][:10]}

    def test_catalog(self):
        labels,index=load()
        self.assertEqual(index.shape,(262144,15799))
        self.assertEqual(len({r["code"] for r in labels}),15799)
        self.assertEqual(sum(bool(r["visible"]) for r in labels),10317)
        self.assertEqual(index.nnz,15799*320)
        self.assertTrue(all(set(r)=={"code","title","task","visible"} for r in labels))

    def test_families(self):
        for code in ["R05","Z00.0","W10","B95.0","M8500/3","A00"]:
            with self.subTest(code=code):
                data=rerank("Kod " + code, self.base)
                self.assertEqual(data["rows"][0]["code"],code)
                self.assertEqual(data["rows"][0]["source"],"catalog")

    def test_native(self):
        before=json.dumps(self.base)
        data=rerank(EXPLICIT,self.base)
        self.assertEqual(before,json.dumps(self.base))
        self.assertEqual(len({r["code"] for r in data["rows"]}),10)
        native=[r for r in data["rows"] if "kind" not in r]
        self.assertEqual(native,self.base["rows"][:len(native)])
        self.assertIn("M8500/3",[r["code"] for r in data["rows"][:5]])
        self.assertIn("Ek arama",formatted(data,10,True))
        self.assertNotIn("M8500/3",formatted(data,10,False))

    def test_no_detail(self):
        for text in (GENERAL,NEGATED,"Karaciğerde kitle.",""):
            self.assertFalse(any(row.get("kind")=="Morfoloji" for row in rerank(text,self.base)["rows"]))


def live(model,spec):
    with tempfile.TemporaryDirectory() as d:
        app=QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        settings=QSettings(str(Path(d)/"state.ini"),QSettings.IniFormat)
        settings.setValue("files/"+spec.key,str(model))
        settings.setValue("selection",spec.key)
        w=Window(settings)
        w.show()
        def wait(predicate):
            start=time.monotonic()
            while not predicate():
                app.processEvents()
                if w.c.stage in ("missing","error") or w.alert.isVisible() or time.monotonic()-start>600:
                    raise RuntimeError(w.c.stage+" "+w.c.detail+" "+w.alert.text())
                time.sleep(.014)
            QTest.qWait(50)
        def ask(text):
            count=len(w.sessions)
            w.new()
            w.editor.setPlainText(text)
            w.submit()
            wait(lambda:len(w.sessions)==count+1)
        def shot(name,widget=None):
            if os.getenv("DECIDE_SHOTS"):
                QTest.qWait(100)
                (widget or w).grab().save(str(root/".work"/(name+".png")))
        try:
            wait(lambda:w.c.stage=="ready")
            assert not w.unfiltered and w.c.model==spec
            ask(EXPLICIT)
            original=formatted(w.shown(),10,True)
            assert "M8500/3" not in original
            w.scope_btn.click()
            assert settings.value("unfiltered",type=bool)
            filtered=w.shown()
            codes=[r["code"] for r in filtered["rows"]]
            assert "M8500/3" in codes[:5] and len(set(codes))==10
            print(spec.key,"full scope, rank",codes.index("M8500/3")+1)
            shot("expanded-"+spec.key)
            w.copy.click()
            assert QApplication.clipboard().text()==formatted(filtered,5,True)
            assert "Morfoloji" in QApplication.clipboard().text()
            panel=Options(w)
            panel.show()
            assert panel.flags["unfiltered"].isChecked()
            panel.reset()
            assert not panel.flags["unfiltered"].isChecked()
            panel.close()
            w.scope_btn.click()
            assert formatted(w.shown(),10,True)==original
            w.scope_btn.click()
            for text in (GENERAL,NEGATED):
                ask(text)
                assert not any(r.get("kind")=="Morfoloji" for r in w.shown()["rows"])
            w.history.setCurrentRow(2)
            assert formatted(w.shown(),10,True)==formatted(filtered,10,True)
            w.toggle_icd.click()
            w.copy.click()
            assert "M8500/3" not in QApplication.clipboard().text()
            w.change_number(1)
            assert len(formatted(w.shown(),w.top,False).splitlines())==1
            w.change_number(10)
            assert len(formatted(w.shown(),w.top,False).splitlines())==10
            w.scope_btn.click()
            assert not w.unfiltered
            print(spec.key,"UI PASS")
        finally:
            w.close()
            app.processEvents()


if __name__=="__main__":
    if sys.argv[1:2]==["--live"]:
        assert __debug__
        for i in range(2,len(sys.argv),2):
            live(Path(sys.argv[i+1]),MODELS[sys.argv[i]])
    else:
        unittest.main()
