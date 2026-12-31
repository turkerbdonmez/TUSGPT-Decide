"""Real opt-in loopback test. Two local HTTPS requests, pause/resume, full checksum and inference.
Usage: python -IB tests/local_https.py /path/to/Reranker.gguf /path/to/temporary/workspace
"""
import sys,os,ssl,socket,threading,secrets,time,subprocess,shutil,tempfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import model_store as s
os.environ["QT_QPA_PLATFORM"]="offscreen"
os.environ["NO_PROXY"]=os.environ["no_proxy"]="127.0.0.1"
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from desktop import Window
from dialogs import Models

def test(src,work):
    assert __debug__ and src.is_file() and src.stat().st_size==s.SIZE
    assert shutil.disk_usage(work).free>s.SIZE+2*2**30
    key=work/"key.pem";cert=work/"test.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-keyout",str(key),"-out",str(cert),"-subj","/CN=127.0.0.1","-days","1","-addext","subjectAltName=IP:127.0.0.1"],check=True,stderr=subprocess.DEVNULL)
    os.environ["SSL_CERT_FILE"]=str(cert)
    reqs=[]
    route='/'+secrets.token_hex(20)
    class Files(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.path!=route:
                return self.send_error(404)
            r=self.headers.get("Range")
            pos=int(r[6:-1]) if r else 0
            reqs.append(pos)
            self.send_response(206 if r else 200)
            self.send_header("Content-Length",str(s.SIZE-pos))
            if r:self.send_header("Content-Range",f"bytes {pos}-{s.SIZE-1}/{s.SIZE}")
            self.end_headers()
            with src.open("rb") as source:
                source.seek(pos)
                try:shutil.copyfileobj(source,self.wfile,1024**2)
                except (OSError,ssl.SSLError):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Files)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert,key)
    server.socket=tls.wrap_socket(server.socket,server_side=True)
    t=threading.Thread(target=server.serve_forever,daemon=True)
    t.start()
    app=QApplication([])
    w=Window(QSettings(str(work/"tmp.ini"),QSettings.IniFormat),start=False)
    w.show()
    d=Models(w)
    d.show()
    d.dir=work/"download"
    d.url.setText(f"https://127.0.0.1:{server.server_port}"+route)
    def wait(fn):
        start=time.monotonic()
        old=-1
        while not fn():
            app.processEvents()
            if w.c.stage=="error" or time.monotonic()-start>720:
                raise RuntimeError(w.c.detail)
            if w.c.progress>=old+10:
                print(time.ctime(),w.c.detail,flush=True);old=w.c.progress
            time.sleep(.015)
    try:
        assert d.download.isEnabled()
        d.download.click()
        wait(lambda:w.c.progress>=2)
        d.stop.click()
        wait(lambda:w.c.job is None)
        assert not (d.dir/s.NAME).exists()
        print("interrupted",w.c.stage,w.c.detail)
        d.download.click()
        wait(lambda:w.c.stage=="ready")
        assert len(reqs)==2 and reqs[0]==0 and reqs[1]>0
        assert w.c.path==d.dir/s.NAME and w.c.path.stat().st_size==s.SIZE
        assert next(s.candidates(str(d.dir)))==w.c.path
        d.close()
        w.example.click()
        w.submit()
        wait(lambda:w.session is not None)
        assert len(w.session["result"]["rows"])==10
        print("PASS local SSL resume",reqs,s.SIZE,w.c.backend,flush=True)
    finally:
        d.close()
        w.close()
        server.shutdown()
        server.server_close()
        t.join()
        if w.c.job:
            w.c.job.wait(30000)
            app.processEvents()
if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=sys.argv[2],prefix='Reranker-loopback-')as temp:
        test(Path(sys.argv[1]),Path(temp))
