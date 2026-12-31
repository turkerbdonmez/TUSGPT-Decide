"""Startup for the Intel edition with embedded CPython and optional Direct server."""
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import runpy
import ssl
import sys
import tarfile
import tempfile
import urllib.request

RES = Path(__file__).resolve().parent
APP = RES/'app'
PIN = json.loads((RES/'llama.json').read_text())['x86_64']
CACHE = Path.home()/'Library/Application Support/TUSGPT-Decide/runtime'/PIN['filename']


def checked(data):
    if len(data) != PIN['size'] or hashlib.sha256(data).hexdigest() != PIN['sha256']:
        raise ValueError('Arşiv boyutu ya da SHA-256 özeti doğrulanamadı.')
    return data


def acquire():
    """Use a verified local copy, or ask before any outbound request."""
    bundled = RES / PIN['filename']
    if bundled.is_file():
        return checked(bundled.read_bytes())
    if CACHE.is_file() and CACHE.stat().st_size == PIN['size']:
        try:
            return checked(CACHE.read_bytes())
        except (OSError, ValueError):
            pass
    from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
    ui = QApplication.instance() or QApplication([])
    prompt = QMessageBox()
    prompt.setWindowTitle('TUSGPT-Decide · Intel')
    prompt.setText('Direct için llama.cpp b12359 işlemci sunucusu gerekiyor.')
    prompt.setInformativeText('GitHub’dan 12,7 MB indirin veya Intel Mac arşivini seçin. Dosya SHA-256 ile doğrulanır ve sonraki kullanımlar için saklanır. Olgu metni ve model dosyası gönderilmez.')
    select = prompt.addButton('Arşiv seç', QMessageBox.ActionRole)
    download = prompt.addButton('İndir', QMessageBox.AcceptRole)
    cancel = prompt.addButton('Vazgeç', QMessageBox.RejectRole)
    prompt.setDefaultButton(select)
    prompt.exec()
    try:
        if prompt.clickedButton() == select:
            path, _ = QFileDialog.getOpenFileName(None, 'Intel llama.cpp arşivi', str(Path.home()/'Downloads'), '*.tar.gz')
            if not path: raise SystemExit(2)
            with open(path, 'rb') as stream:
                data = checked(stream.read(PIN['size'] + 1))
        elif prompt.clickedButton() == download:
            import certifi
            with urllib.request.urlopen(PIN['url'], timeout=40, context=ssl.create_default_context(cafile=certifi.where())) as stream:
                if not stream.url.startswith('https://'): raise ValueError('HTTPS gerekli.')
                data = checked(stream.read(PIN['size'] + 1))
        else:
            raise SystemExit(2)
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=CACHE.parent, delete=False) as f:
            f.write(data)
        os.replace(f.name, CACHE)
        return data
    except (OSError, ValueError):
        QMessageBox.warning(None, 'Direct motoru kurulamadı',
                            'İndirmeyi ya da arşivin sürümünü kontrol edin. Reranker modelleri sunucu gerektirmez.')
        raise SystemExit(2)


def extract(data, folder):
    # Keep only the server and sibling libraries. The digest covers all members.
    with tarfile.open(fileobj=io.BytesIO(checked(data)), mode='r:gz') as archive:
        members = [m for m in archive if Path(m.name).name=='llama-server' or m.name.endswith('.dylib')]
        archive.extractall(folder, members=members, filter='data')
    root = folder/'llama-b12359'
    if not os.access(root/'llama-server', os.X_OK):
        raise RuntimeError('llama-server')
    root.rename(folder/'runtime')


def main():
    # Both the GUI and the model worker must run exclusively from this bundle.
    if (sys.version_info[:2] != (3, 12) or platform.machine() != 'x86_64'
            or Path(sys.prefix).resolve() != RES/'python'
            or not all(Path(p).resolve().is_relative_to(RES/'python') for p in sys.path)
            or not sys.flags.isolated or not sys.flags.no_site):
        raise SystemExit('Paket içindeki çalışma ortamı doğrulanamadı.')
    sys.path[:0] = [str(APP), str(APP/'engine'), str(RES/'site')]
    sys.frozen = True
    sys._MEIPASS = str(RES)
    os.environ['QT_PLUGIN_PATH'] = str(RES/'site/PySide6/Qt/plugins')
    os.environ.pop('QT_QPA_PLATFORM_PLUGIN_PATH', None)
    os.environ['HF_HUB_OFFLINE'] = '1'
    if sys.argv[1:] == ['--check-host']:
        from PySide6 import QtCore, QtWidgets, QtSvg
        import lightgbm, tokenizers, numpy, scipy.special, scipy.sparse, gguf, catalog
        import certifi
        ssl.create_default_context(cafile=certifi.where())
        print(json.dumps(dict(embedded=True, limit=catalog.MODELS['reranker'].limit, cpu=platform.machine(), python=platform.python_version(),
                              models=list(catalog.MODELS), qt=QtCore.qVersion())))
        return
    if sys.argv[1:2] == ['--worker'] and len(sys.argv) == 5:
        from catalog import MODELS
        if MODELS[sys.argv[4]].kind == 'gguf':
            # This process owns its temporary directory through the worker's lifetime.
            with tempfile.TemporaryDirectory(prefix='TUSGPT-Direct-') as tmp:
                extract(acquire(), Path(tmp))
                sys._MEIPASS = tmp
                runpy.run_path(str(APP/'app.py'), run_name='__main__')
            return
    runpy.run_path(str(APP/'app.py'), run_name='__main__')


if __name__ == '__main__':
    main()
