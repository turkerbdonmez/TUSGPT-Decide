"""TUSGPT-Decide. Offline inference with one selected, verified model."""
import json
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

def worker():
    for key in ("OMP_NUM_THREADS","VECLIB_MAXIMUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS"):
        os.environ[key]="4"
    os.environ.update(TOKENIZERS_PARALLELISM="false", HF_HUB_OFFLINE="1")
    def reply(kind,**obj):
        line=json.dumps(dict(type=kind,**obj),allow_nan=False).encode("ascii")
        sys.stdout.buffer.write(b"TD1 "+line+b"\n")
        sys.stdout.buffer.flush()
    try:
        from catalog import MODELS
        key=sys.argv[4]
        info=MODELS[key]
        if info.kind=="gguf":
            import gguf_engine as api
        else:
            sys.path.insert(0,str(ROOT/"engine"))
            import api
        mode=sys.argv[3]
        options={"expected_key":key}
        model=api.load(sys.argv[2],backend=mode,**options)
        if sys.platform=="win32" and mode=="auto" and info.kind=="reranker":
            from windows_gpu import enable_reranker
            enable_reranker(model)
    except Exception as exc:
        reply("failure",error=type(exc).__name__)
        return 2
    try:
        def compute(data,text):
            n=api.token_count(model,text)
            if data["action"]=="count":
                return "count",dict(n=int(n),serial=data["serial"])
            if n>api.MAX_TOKENS:
                return "invalid",dict(message=f"Bu olgu {n} token içeriyor. Sınır {api.MAX_TOKENS} token.")
            if data["action"]!="rank":
                raise ValueError("Invalid operation")
            obj=api.infer(model,text,include_catalog=True) if info.kind=="reranker" else api.infer(model,text)
            obj["model_key"]=key
            return "result",obj

        reply("ready",backend=model.backend,model_key=key)
        for line in sys.stdin.buffer:
            data={}
            try:
                data=json.loads(line)
                if data.get("action")=="exit":
                    return 0
                text=data["text"]
                if not isinstance(text,str) or not text.strip() or "\0" in text or len(text)>50000:
                    reply("invalid",message="1 ile 50.000 karakter arasında bir olgu girin.")
                    continue
                if data.get("action") not in ("count", "rank"):
                    raise ValueError("Invalid operation")
                retry=False
                try:
                    kind,result=compute(data,text)
                except Exception:
                    if mode!="auto" or model.backend not in ("directml","vulkan","mlx"):
                        raise
                    retry=True
                if retry:
                    # Leave the exception scope before loading a replacement so
                    # its traceback cannot retain the previous model in memory.
                    try:
                        if model.backend=="directml":
                            import directml
                            directml.disable(model.encoder)
                            model.backend=model.encoder.backend
                        else:
                            if hasattr(model,"close"):
                                model.close()
                            model=None
                            model=api.load(sys.argv[2],backend="cpu",**options)
                        if model.backend!="numpy":
                            raise RuntimeError("CPU seçimi doğrulanamadı.")
                    except Exception as exc:
                        reply("failure",error=type(exc).__name__)
                        return 2
                    reply("backend",backend=model.backend)
                    kind,result=compute(data,text)
                reply(kind,**result)
            except Exception as exc:
                if isinstance(data,dict) and data.get("action")=="count":
                    reply("count",n=0,serial=data.get("serial",0))
                else:
                    reply("invalid",message="Geçerli bir sıralama alınamadı. Metni kontrol edin veya modeli yeniden yükleyin.",error=type(exc).__name__)
        return 0
    finally:
        if hasattr(model,"close"):
            model.close()

def run():
    import certifi
    if not os.environ.get("SSL_CERT_FILE"):
        os.environ["SSL_CERT_FILE"]=certifi.where()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QCoreApplication
    from desktop import Window
    QCoreApplication.setApplicationName("TUSGPT-Decide")
    QCoreApplication.setApplicationVersion("1.2.2")
    QCoreApplication.setOrganizationName("TUSGPT")
    QCoreApplication.setOrganizationDomain("tusgpt.local")
    from PySide6.QtGui import QIcon
    app=QApplication(sys.argv)
    # On macOS the signed bundle supplies the native icon to Finder and Dock.
    if sys.platform != "darwin":
        app.setWindowIcon(QIcon(str(ROOT/"assets/icon.png")))
    if sys.platform.startswith("linux"):
        app.setDesktopFileName("tusgpt-decide")
    app.setStyle("Fusion")
    if sys.argv[1:2]==["--self-test"]:
        from diagnostics import self_test
        return self_test(app)
    main=Window()
    main.show()
    return app.exec()

if __name__=="__main__":
    if sys.argv[1:]==["--check-metal"] and sys.platform=="darwin" and getattr(sys,"frozen",False):
        import probe
        raise SystemExit(probe.run())
    raise SystemExit(worker() if sys.argv[1:2]==["--worker"] else run())
