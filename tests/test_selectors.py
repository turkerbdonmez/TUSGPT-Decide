"""Exercise the visible arrow areas with real Qt mouse and keyboard events."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

if __name__ == "__main__" or "desktop" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionComboBox, QStyleOptionSpinBox
from desktop import Window
from dialogs import Options, Models


class SelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.window = Window(QSettings(tmp + "/prefs.ini", QSettings.IniFormat), start=False)
        self.addCleanup(self.window.close)
        self.window.show()

    def test_click_dropdown_and_select_with_keyboard(self):
        for dark, lang in [(False, "tr"), (True, "en")]:
            self.window.set_language(lang)
            if self.window.dark != dark:
                self.window.toggle_dark()
            d = Options(self.window)
            d.show()
            self.app.processEvents()
            combo = d.language
            opt = QStyleOptionComboBox()
            combo.initStyleOption(opt)
            arrow = combo.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxArrow, combo)
            edit = combo.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, combo)
            self.assertFalse(arrow.intersects(edit))
            self.assertGreaterEqual(arrow.width(), 28)
            QTest.mouseClick(combo, Qt.LeftButton, pos=arrow.center())
            self.assertTrue(combo.view().isVisible())
            QTest.keyClick(combo.view(), Qt.Key_End if lang == "tr" else Qt.Key_Home)
            QTest.keyClick(combo.view(), Qt.Key_Return)
            self.assertEqual(combo.currentData(), "en" if lang == "tr" else "tr")
            self.assertFalse(combo.view().isVisible())
            d.close()

    def test_result_stepper_mouse_limits_and_keys(self):
        d = Options(self.window)
        d.show()
        self.app.processEvents()
        count = d.n
        opt = QStyleOptionSpinBox()
        count.initStyleOption(opt)
        def area(part):
            return count.style().subControlRect(QStyle.CC_SpinBox, opt, part, count)
        up, down = area(QStyle.SC_SpinBoxUp), area(QStyle.SC_SpinBoxDown)
        self.assertFalse(up.intersects(down))
        for rect in (up, down):
            self.assertGreaterEqual(rect.width(), 28)
            self.assertFalse(rect.intersects(area(QStyle.SC_SpinBoxEditField)))
        for start, rect, value in [(1, down, 1), (1, up, 2), (10, up, 10), (10, down, 9)]:
            count.setValue(start)
            QTest.mouseClick(count, Qt.LeftButton, pos=rect.center())
            self.assertEqual(count.value(), value)
        QTest.keyClick(count, Qt.Key_Up)
        self.assertEqual(count.value(), 10)
        QTest.keyClick(count, Qt.Key_Down)
        self.assertEqual(count.value(), 9)
        d.close()

    def test_model_list_and_escape(self):
        d = Models(self.window)
        d.show()
        self.app.processEvents()
        box = d.edition
        key = box.currentData()
        QTest.mouseClick(box, Qt.LeftButton, pos=box.rect().center())
        self.assertTrue(box.view().isVisible())
        QTest.keyClick(box.view(), Qt.Key_Down)
        QTest.keyClick(box.view(), Qt.Key_Escape)
        self.assertEqual(box.currentData(), key)
        self.assertFalse(box.view().isVisible())
        d.close()


if __name__ == "__main__":
    unittest.main()
