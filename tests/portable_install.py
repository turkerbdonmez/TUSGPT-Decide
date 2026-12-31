"""Check an extracted Windows or Linux release with its own interpreter, without model weights.

Run the package's python.exe or python/bin/python3.12 with
-I -B -X utf8 /path/to/tests/portable_install.py /path/to/TUSGPT-Decide.
"""
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile


def main(root):
    root = root.resolve(strict=True)
    windows = sys.platform == 'win32'
    assert windows or sys.platform == 'linux'
    python = root / 'python' / ('python.exe' if windows else 'bin/python3.12')
    assert python.samefile(sys.executable) and sys.version_info[:2] == (3, 12)
    launcher = root / ('TUSGPT-Decide.exe' if windows else 'TUSGPT-Decide')
    assert os.access(launcher, os.X_OK)
    os.environ.update(TUSGPT_APP_ROOT=str(root), QT_QPA_PLATFORM='offscreen',
                      HF_HUB_OFFLINE='1', OPENBLAS_NUM_THREADS='2')
    sys.path[:0] = [str(root / 'src'), str(root / 'src/engine')]
    from PySide6.QtCore import QSettings, qVersion
    from PySide6.QtWidgets import QApplication
    import api
    import gguf_engine
    from desktop import Window
    from dialogs import Options, Models
    from catalog import MODELS
    if windows:
        import onnxruntime
        print('Execution providers', onnxruntime.get_available_providers())
    print('Platform, CPU, Qt', platform.platform(), platform.machine(), qVersion())
    assert len(MODELS) == 8 and api.MAX_TOKENS == 2048
    server = gguf_engine._runtime()
    env = gguf_engine._environment(server, 'offline-version-check')
    probe = subprocess.run([str(server), '--version'], cwd=server.parent, env=env,
                           check=True, timeout=45, capture_output=True, text=True)
    print((probe.stdout + probe.stderr)[:400])
    app = QApplication([])
    app.setStyle('Fusion')
    with tempfile.TemporaryDirectory() as td:
        os.environ['TUSGPT_DECIDE_MODELS'] = td
        prefs = QSettings(str(Path(td) / 'demo.ini'), QSettings.IniFormat)
        w = Window(prefs, onboarding=True)
        try:
            w.show()
            app.processEvents()
            assert w.picker.isVisible() and w.language == 'tr'
            w.picker.language.setCurrentIndex(w.picker.language.findData('en'))
            app.processEvents()
            assert w.language == 'en' and w.picker.download.text() == 'Download model'
            w.picker.skip.click()
            app.processEvents()
            assert w.picker is None and w.c.proc is None
            for cls in (Options, Models):
                d = cls(w)
                d.show()
                app.processEvents()
                assert d.isVisible() and not d.grab().isNull()
                d.close()
            examples = set()
            for i in range(20):
                w.example.click()
                examples.add(w.editor.toPlainText())
            assert len(examples) == 20 and w.example.text().strip() == 'Next example'
            before = w.editor.toPlainText()
            w.set_language('tr')
            assert w.editor.toPlainText() == before
            assert not w.grab().isNull()
        finally:
            w.close()
            app.processEvents()
    # Use the same interaction tests against the packaged sources on both systems.
    import unittest
    sys.path.append(str(Path(__file__).resolve().parent))
    from test_selectors import SelectorTests
    assert Path(sys.modules["desktop"].__file__).resolve().parent == root / "src"
    selector_suite = unittest.defaultTestLoader.loadTestsFromTestCase(SelectorTests)
    assert unittest.TextTestRunner(verbosity=2).run(selector_suite).wasSuccessful()
    print('PASS: bundled interpreter, local engines, Qt onboarding, language switch and 20 examples')


if __name__ == '__main__':
    assert __debug__
    main(Path(sys.argv[1]))
