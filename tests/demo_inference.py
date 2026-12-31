"""Opt-in regression check using the real desktop UI and local models.

Run with python -IB tests/demo_inference.py MODEL.gguf [MODEL.gguf ...].
The cases were selected using model outputs. This is not a benchmark.
"""
import os
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from catalog import MODELS
from demo_cases import EXAMPLES
from desktop import Window

# The application never imports this file. Only the original case text is submitted.
CODES = (
    "G54.6", "G56.0", "G43.1", "G47.3", "H81.1", "J05.0", "K22.0", "K90.0",
    "Q40.0", "E27.1", "A38", "A69.2", "B02.9", "B86", "D51.0", "H40.2", "L40.0",
    "M65.4", "N30.0", "N44",
)


def exercise(app, file):
    size = file.stat().st_size
    model, = [m for m in MODELS.values() if any(s == size for s, _ in m.identities)]
    targets = dict(zip(EXAMPLES, CODES, strict=True))
    assert len(targets) == 20
    with tempfile.TemporaryDirectory() as work:
        settings = QSettings(str(Path(work) / "session.ini"), QSettings.IniFormat)
        w = Window(settings, start=False)
        w.show()

        def wait(done):
            deadline = time.monotonic() + 720
            while not done():
                app.processEvents()
                if w.alert.isVisible() or w.c.stage == "error" or time.monotonic() > deadline:
                    raise RuntimeError(w.c.stage, w.c.detail, w.alert.text())
                time.sleep(0.012)
            app.processEvents()

        try:
            w.set_language("en")
            w.c.transfer("verify", file, model=model)
            wait(lambda: w.c.stage == "ready")
            assert w.c.model.key == model.key and w.c.path.samefile(file)
            assert not w.unfiltered
            correct = 0
            for i in range(len(CODES)):
                assert w.example.isVisible()
                w.example.click()
                text = w.editor.toPlainText()
                expected = targets.pop(text)
                wait(lambda: w.n > 0 and w.send.isEnabled())
                w.set_language("en" if i % 2 == 0 else "tr")
                assert w.editor.toPlainText() == text
                QTest.keyClick(w.editor, Qt.Key_Return)
                wait(lambda: len(w.sessions) == i + 1)
                result = w.session["result"]
                assert result["model_key"] == model.key
                assert w.session["text"] == text and len(result["rows"]) == 10
                actual = result["rows"][0]["code"]
                if expected == actual:
                    correct += 1
                else:
                    print(f"{model.key} expected {expected}, got {actual}", flush=True)
            print(model.key, w.c.backend, f"{correct}/{len(CODES)} selected examples", flush=True)
            return not targets and correct == len(CODES)
        finally:
            w.close()
            app.processEvents()


if __name__ == "__main__":
    if len(sys.argv) < 2 or not __debug__:
        sys.exit(__doc__)
    app = QApplication([])
    app.setStyle("Fusion")
    results = [exercise(app, Path(file).resolve(strict=True)) for file in sys.argv[1:]]
    sys.exit(0 if all(results) else 1)
