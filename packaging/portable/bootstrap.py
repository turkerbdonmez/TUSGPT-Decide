"""Bundled runtime start. Never send or log case text."""
from pathlib import Path
import os
import runpy
import sys

src=Path(__file__).resolve().parent
os.environ['TUSGPT_APP_ROOT']=str(src.parent)
sys.path.insert(0,str(src))
if sys.platform=='win32':
    for key in ('QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','QML2_IMPORT_PATH'):
        os.environ.pop(key,None)
    os.environ['SSL_CERT_FILE']=str(src.parent/'python'/'Lib'/'site-packages'/'certifi'/'cacert.pem')
    if sys.stdout is None:sys.stdout=open(os.devnull,'w')
    if sys.stderr is None:sys.stderr=open(os.devnull,'w')

try:
    runpy.run_path(str(src/'app.py'),run_name='__main__')
except Exception as exc:
    if sys.platform!='win32':raise
    import ctypes
    ctypes.windll.user32.MessageBoxW(None,
        'Başlatma hatası ('+type(exc).__name__+'). Arşivi bütünüyle çıkardığınızı '
        've Visual C++ x64 çalışma zamanının kurulu olduğunu doğrulayın.',
        'TUSGPT-Decide',0x10)
    raise SystemExit(1)
