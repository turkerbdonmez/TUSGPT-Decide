"""Offline desktop tests, with no user settings, model downloads or saved case text."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QLabel
from demo_cases import EXAMPLES, next_example
from desktop import Window, formatted
from ui_language import localize, set_language


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"TUSGPT_DECIDE_MODELS": str(self.temp)}))
        self.settings = QSettings(str(self.temp / "prefs.ini"), QSettings.IniFormat)
        self.addCleanup(set_language, "tr")
        self.w = Window(self.settings, start=False)
        self.addCleanup(self.w.close)
        self.w.show()
        self.app.processEvents()

    def test_two_decks_and_boundaries(self):
        w = self.w
        examples = []
        for _ in range(40):
            self.assertTrue(w.example.isVisible())
            w.example.click()
            examples.append(w.editor.toPlainText())
            self.assertEqual(w.example.text().strip(), "Başka örnek")
        self.assertEqual(len(set(EXAMPLES)), 20)
        self.assertEqual(set(examples[:20]), set(EXAMPLES))
        self.assertEqual(set(examples[20:]), set(EXAMPLES))
        self.assertNotEqual(examples[19], examples[20])

    def test_persist_progress_without_case_text(self):
        first = [next_example(self.settings) for _ in range(7)]
        self.settings.sync()
        saved = Path(self.settings.fileName()).read_text()
        self.assertNotIn(first[0][:15], saved)
        other = QSettings(self.settings.fileName(), QSettings.IniFormat)
        rest = [next_example(other) for _ in range(13)]
        self.assertEqual(set(first + rest), set(EXAMPLES))

    def test_bad_saved_progress(self):
        for value in ("x", "9,9", "0,5000", "-1", "3,8,8", ""):
            self.settings.setValue("examples/remaining_v1", value)
            self.assertIn(next_example(self.settings), EXAMPLES)

    def test_draft_and_inflight_are_safe(self):
        w = self.w
        w.example.click()
        w.editor.insertPlainText(" Ek bulgu.")
        draft = w.editor.toPlainText()
        self.assertFalse(w.example.isVisible())
        w.example_case()
        self.assertEqual(w.editor.toPlainText(), draft)
        w.editor.clear()
        w.c.set("rank", "Tanılar sıralanıyor")
        self.assertFalse(w.example.isVisible())
        w.example_case()
        self.assertFalse(w.editor.toPlainText())

    def test_picker_in_place(self):
        w = self.w
        w.pick_family(welcome=True)
        picker = w.picker
        picker.choices["reranker_q4"].click()
        picker.language.setCurrentIndex(picker.language.findData("en"))
        self.app.processEvents()
        self.assertEqual(w.language, "en")
        self.assertIs(w.picker, picker)
        self.assertEqual(picker.spec.key, "reranker_q4")
        self.assertIn("Download", picker.download.text())
        self.assertEqual(w.settings_btn.text().strip(), "Settings")
        self.assertIn("Turkish", w.editor.placeholderText())
        picker.skip.click()
        self.settings.sync()
        fresh = Window(QSettings(self.settings.fileName(), QSettings.IniFormat), start=False)
        self.addCleanup(fresh.close)
        self.assertEqual(fresh.language, "en")

    def test_settings_apply_cancel_and_preserve_active_case(self):
        w = self.w
        w.pending = EXAMPLES[0]
        rows = [{"code": "G54.6", "title": "AĞRILI FANTOM EKSTREMİTE SENDROMU"}]
        w.response(dict(rows=rows, model_key="reranker", backend="numpy", ms=12, tokens=61))
        w.editor.setPlainText("Üç gündür ateş.")
        session = w.session
        def change(accept):
            opt = self.app.activeModalWidget()
            opt.language.setCurrentIndex(opt.language.findData("en"))
            (opt.accept if accept else opt.reject)()
        for accept, expected in ((False,"tr"), (True,"en")):
            QTimer.singleShot(0, lambda: change(accept))
            w.options()
            self.assertEqual(w.language, expected)
        self.assertIs(w.session, session)
        self.assertEqual(w.editor.toPlainText(), "Üç gündür ateş.")
        self.assertIn("Top matches", [x.text() for x in w.results.findChildren(QLabel)])
        self.assertIn(rows[0]["title"], formatted(w.shown(), 1, True))
        w.set_language("tr")
        self.assertEqual(w.settings_btn.text().strip(), "Ayarlar")

    def test_dynamic_translation(self):
        self.w.set_language("en")
        self.assertEqual(localize("2.048 token"), "2,048 tokens")
        self.assertIn("0.50 / 2.94 GB", localize("İndiriliyor  0,50 / 2,94 GB"))
        self.assertIn("Q6_K", localize("Reranker · Q6_K yükleniyor…"))
        self.assertEqual(localize(EXAMPLES[0]), EXAMPLES[0])
        self.w.counted(self.w.generation, 2049)
        self.assertIn("2,048", self.w.send.toolTip())


if __name__ == "__main__":
    unittest.main()
