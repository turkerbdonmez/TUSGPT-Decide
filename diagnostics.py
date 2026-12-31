"""Explicit local package acceptance check. No uploads or writes to normal preferences."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, QSettings
from desktop import Window, formatted
from dialogs import Options, Models
from catalog import MODELS

def self_test(app):
    with TemporaryDirectory() as temp:
        prefs=QSettings(str(Path(temp)/"check.ini"),QSettings.IniFormat)
        key=sys.argv[2] if len(sys.argv)>2 else "reranker"
        if key not in MODELS:
            return 5
        prefs.setValue("selection",key)
        w=Window(prefs,start=False)
        QTimer.singleShot(0,lambda:w.c.scan(key))
        w.show()
        state=["load"]
        def end(code,info):
            if state[0]=="finished":
                return
            state[0]="finished"
            if sys.stdout:
                print(json.dumps(info),flush=True)
            w.close()
            app.exit(code)
        def step():
            try:
                if w.c.stage in ("missing","error") or w.alert.isVisible():
                    return end(2,{"step":state[0],"engine":w.c.stage})
                if state[0]=="load" and w.c.stage=="ready":
                    state[0]="rank"
                    d=Models(w)
                    assert d.stop.isEnabled() and w.c.model.key==key
                    assert {d.edition.itemData(i) for i in range(d.edition.count())}==set(MODELS)
                    d.deleteLater()
                    w.example.click()
                    w.send.click()
                elif state[0]=="rank" and w.session:
                    data=w.session["result"]
                    assert data["model_key"]==key and data["backend"]==w.c.backend
                    assert len(data["rows"])==10 and all(r["title"]!=r["code"] for r in data["rows"])
                    assert len(formatted(data,5,True).splitlines())==5
                    assert not w.unfiltered
                    w.scope_btn.click()
                    assert w.unfiltered and len({r["code"] for r in w.shown()["rows"]})==10
                    assert w.shown()["unfiltered"] and w.shown()["scope_ms"]>0
                    if MODELS[key].kind=="reranker":
                        assert len(data["atlas"])==64
                    w.scope_btn.click()
                    assert w.shown() is data
                    dlg=Options(w)
                    dlg.n.setValue(10)
                    w.change_number(dlg.n.value())
                    dlg.deleteLater()
                    w.toggle_icd.click()
                    assert len(formatted(data,w.top,w.icd).splitlines())==10 and not w.icd
                    w.new_btn.click()
                    assert not w.session and len(w.sessions)==1
                    w.history.setCurrentRow(0)
                    assert w.session
                    return end(0,dict(ready=True,edition=key,mode=w.c.mode,backend=w.c.backend,
                                      engine=w.c.ready_label(),scope=True,sample=data["rows"][0]["code"],
                                      tokens=data['tokens'],returned=len(data["rows"])))
            except Exception as exc:
                end(3,dict(step=state[0],error=type(exc).__name__))
        tick=QTimer(w)
        tick.timeout.connect(step)
        tick.start(100)
        QTimer.singleShot(840000,lambda:end(4,dict(timeout=state[0])))
        return app.exec()
