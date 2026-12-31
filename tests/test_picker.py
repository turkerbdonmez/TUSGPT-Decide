"""Headless first-launch tests. No system settings, user files or live network."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QDesktopServices
from desktop import Window
from model_picker import ModelPicker
from catalog import MODELS


class PickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"TUSGPT_DECIDE_MODELS":str(self.root)}, clear=True))
        self.enterContext(patch("model_picker._disk_free", return_value=30*10**9))
        self.prefs = QSettings(str(self.root/"t.ini"), QSettings.IniFormat)
        self.w = Window(self.prefs, start=False)
        self.transfer = self.enterContext(patch.object(self.w.c, "transfer"))
        self.w.show()
        self.addCleanup(self.w.close)

    def test_onboarding_and_skip(self):
        w = Window(self.prefs, onboarding=True)
        self.addCleanup(w.close)
        with patch.object(w.c, "transfer") as attempt:
            w.show()
            self.app.processEvents()
            self.assertTrue(w.picker.isVisible())
            self.assertEqual(w.picker.download.text(), "Modeli indir")
            self.assertEqual(w.picker.skip.text(), "Sonra indireceğim")
            w.picker.skip.click()
            self.app.processEvents()
            self.assertTrue(self.prefs.value("welcome_v12", False, type=bool))
            self.assertIsNone(w.picker)
            attempt.assert_not_called()

    def test_all_files_and_links(self):
        for family in ("reranker", "gguf"):
            d = ModelPicker(self.w, family)
            d.show()
            self.assertEqual(len(d.choices), 4)
            for key, radio in d.choices.items():
                radio.click()
                m = MODELS[key]
                self.assertEqual(d.spec, m)
                self.assertIn(m.ram, radio.accessibleName())
                self.assertIn(m.disk, radio.accessibleName())
                with patch.object(QDesktopServices, "openUrl") as visit:
                    d.links[key].click()
                    self.assertEqual(visit.call_args.args[0].toString(), m.url.replace("/resolve/", "/blob/"))
                d.download.click()
                self.transfer.assert_called_once_with("fetch", m.url, self.root, model=m)
                self.transfer.reset_mock()
            d.close()

    def test_low_space_still_allows_scan(self):
        with patch("model_picker._disk_free", return_value=1):
            d = ModelPicker(self.w, "gguf")
            d.choices["q6"].click()
            self.assertFalse(d.download.isEnabled())
            d.search.click()
            self.transfer.assert_called_once_with("scan", False, model=MODELS["q6"])
            d.close()

    def test_open_local_file_and_finish_only_after_ready(self):
        m = MODELS["reranker"]
        p = self.root/m.name
        with patch("model_picker._size", return_value=m.size):
            d = ModelPicker(self.w, welcome=True)
            d.show()
            self.assertEqual(d.download.text(), "Modeli aç")
            d.download.click()
            self.transfer.assert_called_once_with("verify", p, model=m)
            self.w.c.set("verify", "Test", 20)
            self.assertFalse(d.download.isEnabled())
            self.assertTrue(d.isVisible())
            self.w.c.revision += 1
            self.w.c.set("ready", "CPU")
            self.assertFalse(d.isVisible())
            self.assertEqual(d.result(), ModelPicker.DialogCode.Accepted)

    def test_custom_mirror_and_cancel(self):
        with patch.dict(os.environ, {"TUSGPT_DECIDE_URL":"https://mirror.invalid/{filename}"}):
            d = ModelPicker(self.w)
            d.download.click()
            self.transfer.assert_called_once_with("fetch", "https://mirror.invalid/"+d.spec.name,
                                                  self.root, model=d.spec)
            self.w.c.set("fetch", "Test", 40)
            with patch.object(self.w.c, "cancel") as stop:
                d.skip.click()
                stop.assert_called_once()
            self.w.c.set("missing", "İşlem durduruldu")
            d.close()
