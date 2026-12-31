"""Transfer, file verification and supervised persistent engine, all off the GUI thread."""
import platform, sys, threading, json, time
from pathlib import Path
from PySide6.QtCore import QObject, QThread, Signal, QProcess, QProcessEnvironment, QTimer
import model_store as store

ROOT = Path(__file__).resolve().parent

def direct_supported():
    """The packaged local server needs macOS 13.3. Other systems have separate runtimes."""
    if sys.platform != "darwin":
        return True
    try:
        return tuple(map(int, platform.mac_ver()[0].split(".")[:2])) >= (13, 3)
    except ValueError:
        return False


def _worker_mode(settings, override=None):
    """On a fresh install, try acceleration only where a backend is shipped."""
    windows = sys.platform == "win32"
    if not windows and not (sys.platform == "darwin" and platform.machine().lower() == "arm64"):
        return "cpu"
    preference = "windows_backend" if windows else "backend"
    selected = override or settings.value(preference, "auto", type=str)
    return "cpu" if selected == "cpu" else "auto"

class Transfer(QThread):
    update = Signal(object, object, str)
    def __init__(self, owner, action, args):
        super().__init__(owner)
        self.action, self.args = action, args
        self.model=owner.requested
        self.preferred={k:owner.settings.value("files/"+k, "", type=str) for k in store.MODELS}
        self.cancel = threading.Event()
        self.path = None
        self.error = ""
        self.last = 0

    def progress(self, done, total, phase):
        t = time.monotonic()
        if t - self.last > 0.09 or done == total:
            self.update.emit(done, total, phase)
            self.last = t

    def run(self):
        try:
            if self.model.kind == "gguf" and not direct_supported() and self.action != "verify":
                if self.action == "scan" and self.args and self.args[0]:
                    self.model = store.MODELS["reranker"]
                else:
                    self.error = "Direct GGUF için macOS 13.3 veya üzeri gerekiyor. Bir Reranker modeli seçin."
                    return
            if self.action=="verify":
                self.path,self.model=store.detect(self.args[0],progress=self.progress,cancel=self.cancel)
                if self.model.kind == "gguf" and not direct_supported():
                    self.path = None
                    self.error = "Direct GGUF için macOS 13.3 veya üzeri gerekiyor. Bir Reranker modeli seçin."
                return
            if self.action=="fetch":
                self.path=store.download(*self.args,progress=self.progress,cancel=self.cancel,model=self.model)
                return
            order=[self.model]
            if self.action=="scan" and self.args and self.args[0]:
                order.extend(m for m in store.MODELS.values() if m!=self.model)
            for choice in order:
                if choice.kind == "gguf" and not direct_supported():
                    continue
                for path in store.candidates(self.preferred[choice.key],model=choice):
                    if self.cancel.is_set():
                        return
                    try:
                        self.path=store.verify(path,progress=self.progress,cancel=self.cancel,model=choice)
                        self.model=choice
                        self.error=""
                        return
                    except store.Cancelled:
                        raise
                    except store.StoreError:
                        self.error="Bulunan dosya bu modelle eşleşmiyor. Doğru dosyayı seçin."
        except store.Cancelled:
            self.cancel.set()
        except Exception as exc:
            self.error = str(exc)

class Controller(QObject):
    changed = Signal()
    ranked = Signal(dict)
    counted = Signal(int, int)
    problem = Signal(str)
    BUSY = ("scan", "verify", "fetch", "load", "rank")
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.proc = self.job = self.path = None
        self.stage, self.detail, self.progress = "idle", "Model bekleniyor", -1
        self.backend = ""
        self._rank_message = None
        self.closing = False
        key=settings.value('selection','reranker',type=str)
        self.model=self.requested=store.MODELS.get(key,store.MODELS['reranker'])
        self.revision=0

    @property
    def limit(self):
        return self.model.limit

    def set(self, stage, msg, progress=-1):
        self.stage, self.detail, self.progress = stage, msg, progress
        self.changed.emit()

    def scan(self, key=None, *, fallback=False):
        self.transfer("scan",fallback,model=store.MODELS.get(key,self.model))

    def transfer(self, action, *args,model=None):
        if self.stage in self.BUSY or self.job or self.closing:
            return
        self.requested=model or self.model
        self.job = j = Transfer(self, action, args)
        j.update.connect(self._progress)
        j.finished.connect(self._end)
        self.set(action, {"scan":"Model aranıyor","verify":"Dosya doğrulanıyor","fetch":"İndirme hazırlanıyor"}[action])
        j.start()

    def _progress(self, done, total, phase):
        if self.job and not self.closing:
            mb = f"  {done/1e9:.2f} / {total/1e9:.2f} GB".replace(".", ",") if total else ""
            self.set(self.job.action, phase + mb, int(done * 100 / total) if total else -1)

    def _end(self):
        j, self.job = self.job, None
        j.deleteLater()
        if self.closing:
            self.changed.emit()
            return
        if j.cancel.is_set() or not j.path:
            if self.proc:
                self.set("ready", self.ready_label())
                if not j.cancel.is_set():
                    self.problem.emit(j.error or (j.model.label+" bulunamadı. Dosyayı seçin veya indirin."))
            elif j.cancel.is_set():
                self.set("missing", "İşlem durduruldu")
            elif j.error:
                self.set("error", j.error)
            else:
                self.model=j.model
                self.set("missing",j.model.label+" bulunamadı.")
            return
        self.model=j.model
        self.launch(j.path)

    def launch(self, path, override=None, *, replay=None):
        self.stop_worker()
        self.path = Path(path)
        self._rank_message = replay
        self.revision+=1
        if replay:
            # Remain busy and keep the editor locked until this exact request
            # finishes or is cancelled. Neither text nor results go to disk.
            self.set("rank","GPU durdu. Sıralama CPU ile yeniden başlatılıyor…")
        else:
            self.set("load",self.model.label+" yükleniyor…")
        self.buffer = b""
        self.proc = p = QProcess(self)
        p.setStandardErrorFile(QProcess.nullDevice())
        p.readyReadStandardOutput.connect(lambda: self.read(p))
        p.finished.connect(lambda *unused: self.ended(p))
        p.errorOccurred.connect(lambda err: self.ended(p) if err == QProcess.FailedToStart else None)
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").is_file():
            exe = exe.with_name("python.exe")
        args = [] if getattr(sys, "frozen", False) else ["-I","-B","-X","utf8","-u",str(ROOT/"app.py")]
        self.mode = _worker_mode(self.settings, override)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONNOUSERSITE", "1")
        env.insert("PYTHONUTF8", "1")
        p.setProcessEnvironment(env)
        p.start(str(exe), args+["--worker",str(path),self.mode,self.model.key])

    def ready_label(self):
        return store.backend_name(self.backend)

    def read(self, p):
        if p != self.proc:
            return
        self.buffer += bytes(p.readAllStandardOutput())
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n",1)
            if not line.startswith(b"TD1 "):
                continue
            try:
                obj = json.loads(line[4:])
                kind = obj["type"]
            except (KeyError, ValueError):
                continue
            if kind=="ready":
                self.backend = obj["backend"]
                self.settings.setValue("files/"+self.model.key,str(self.path))
                self.settings.setValue("selection",self.model.key)
                self.settings.sync()
                if self._rank_message:
                    if p.write(self._rank_message) < 0:
                        self.ended(p)
                        return
                    self.set("rank","Tanılar CPU ile sıralanıyor…")
                else:
                    self.set("ready",self.ready_label())
            elif kind=="backend":
                self.backend = obj["backend"]
                if self.stage=="ready":
                    self.set("ready",self.ready_label())
            elif kind=="count":
                self.counted.emit(obj["serial"],obj["n"])
            elif kind=="result":
                self._rank_message = None
                self.set("ready",self.ready_label())
                self.ranked.emit(obj)
            elif kind=="invalid" and self.stage=="rank":
                self._rank_message = None
                self.set("ready",self.ready_label())
                self.problem.emit(obj["message"])
            elif kind=="failure":
                self.ended(p, obj.get("error",""))
                return

    def ended(self, p, error=""):
        if self.proc != p or self.closing:
            return
        old = self.stage
        replay = self._rank_message if old == "rank" else None
        retry = self.mode == "auto" and (
            old == "load" or (old in ("rank", "ready") and
                              self.backend in ("mlx", "vulkan", "directml")))
        self.stop_worker()
        if retry:
            self.launch(self.path,"cpu",replay=replay)
            return
        if old=="rank":
            self.problem.emit("Sıralama yarıda kaldı. Olgu metni korundu.")
        if not self.job:
            msg = "Model açılamadı. Dosyayı ve boş belleği kontrol edin." if old=="load" else "Yerel motor durdu. Modeli yeniden yükleyin."
            if error and error.isidentifier():
                msg += " ("+error+")"
            self.set("error",msg)

    def send(self, action, text, serial=0):
        if self.stage!="ready" or not self.proc:
            return False
        msg=json.dumps(dict(action=action,text=text,serial=serial)).encode("ascii")+b"\n"
        if action=="rank":
            self._rank_message = msg
            self.set("rank","Tanılar sıralanıyor")
        if self.proc.write(msg)<0:
            self.ended(self.proc)
            return bool(action == "rank" and self._rank_message)
        return True

    def stop_worker(self):
        p, self.proc = self.proc, None
        self.backend = ""
        self._rank_message = None
        if p:
            if p.state() != QProcess.NotRunning:
                p.write(b'{"action":"exit"}\n')
                p.closeWriteChannel()
                if not p.waitForFinished(1400):
                    p.kill()
                    p.waitForFinished(2000)
            p.deleteLater()

    def cancel(self):
        if self.job:
            self.job.cancel.set()
        elif self.stage in ("load","rank","ready"):
            self.stop_worker()
            self.set("idle","Model bellekten çıkarıldı")
