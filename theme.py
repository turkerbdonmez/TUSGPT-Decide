"""Small Qt widget kit, all symbols drawn locally."""
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QHBoxLayout, QVBoxLayout,
                                QPushButton, QDialog, QAbstractButton, QComboBox, QSpinBox,
                                QStyle, QStyleOptionComboBox, QStyleOptionSpinBox, QStyledItemDelegate)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPainterPath, QPen, QPalette
ROOT=Path(__file__).resolve().parent
PROFILE = ROOT / ("packaging/mac/DecideIcon.png" if sys.platform == "darwin" else "assets/icon.png")
ICONS={
 "plus":"M12 5V19M5 12H19",
 "edit":"M13 4H6Q3 4 3 7V18Q3 21 6 21H17Q20 21 20 18V12M9 15L10 11 18 3Q19 2 20 3L21 4Q22 5 21 6L13 14Z",
 "sliders":"M3 7H8M12 7H21M3 17H13M17 17H21 M8 7a2 2 0 1 0 4 0a2 2 0 1 0 -4 0M13 17a2 2 0 1 0 4 0a2 2 0 1 0 -4 0",
 "sun":"M12 2V4M12 20V22M2 12H4M20 12H22M5 5L6.5 6.5M17.5 17.5L19 19M19 5L17.5 6.5M6.5 17.5L5 19M8 12a4 4 0 1 0 8 0a4 4 0 1 0 -8 0",
 "moon":"M20 14A9 9 0 1 1 10 3Q8 16 20 14Z",
 "panel":"M6 4H18Q21 4 21 7V17Q21 20 18 20H6Q3 20 3 17V7Q3 4 6 4ZM9 4V20",
 "cube":"M12 2L21 7V17L12 22 3 17V7ZM3 7L12 12 21 7M12 12V22M7 5L16 10",
 "down":"M6 9L12 15 18 9",
 "arrow":"M12 19V5M5 12L12 5 19 12",
 "file":"M6 3H14L19 8V19Q19 21 17 21H6Q4 21 4 19V5Q4 3 6 3ZM13 3V9H19M8 13H15M8 17H13",
 "chat":"M9 19L4 22 5 17C-1 7 9 2 14 4C25 5 23 22 9 19Z",
 "copy":"M5 15Q3 15 3 13V5Q3 3 5 3H13Q15 3 15 5 M10 9H19Q21 9 21 11V19Q21 21 19 21H10Q8 21 8 19V11Q8 9 10 9Z",
 "check":"M4 12L9 17 20 6",
 "trash":"M4 6H20M9 6V3H15V6M6 6L7 19Q7 21 9 21H15Q17 21 17 19L18 6M10 10V17M14 10V17",
 "download":"M12 3V15M7 10L12 15 17 10 M4 15V19Q4 21 6 21H18Q20 21 20 19V15",
 "folder":"M3 18V6Q3 4 5 4H10L13 7H19Q21 7 21 9V18Q21 20 19 20H5Q3 20 3 18ZM3 10H21",
 "close":"M6 6L18 18M6 18L18 6",
 "shield":"M12 2L20 5V11Q20 18 12 22Q4 18 4 11V5ZM8 11L11 14 16 9",
 "stop":"M6 6H18V18H6Z",
 "refresh":"M4 10A8 8 0 0 1 18 6L20 8M20 3V8H15M20 14A8 8 0 0 1 6 18L4 16M4 21V16H9",
 "rank":"M5 6H8M5 12H8M5 18H8M12 6H20M12 12H18M12 18H16",
 "dot":"M7.5 12a4.5 4.5 0 1 0 9 0a4.5 4.5 0 1 0 -9 0",
 "clock":"M12 6V12L16 14M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0"
}
def colors(dark):
    if dark:
        return dict(bg="#1b1d20",side="#151719",box="#23262a",surface="#2c3034",line="#393d42",fg="#f0f2f3",sub="#a9b0b5",brand="#55d6be",soft="#183d38",hover="#303539",button="#0c8979",hot="#ec897b")
    return dict(bg="#ffffff",side="#f6f7f8",box="#ffffff",surface="#f3f5f6",line="#dfe3e6",fg="#1c2427",sub="#647078",brand="#087e70",soft="#e7f6f2",hover="#e9edef",button="#087d70",hot="#ad483c")
def icon(kind,color):
    svg='<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="'+ICONS[kind]+'" stroke="'+color+'" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" fill="'+(color if kind in ('dot','stop') else 'none')+'"/></svg>'
    pm=QPixmap(72,72)
    pm.fill(Qt.transparent)
    p=QPainter(pm)
    QSvgRenderer(svg.encode()).render(p,QRectF(0,0,72,72))
    p.end()
    return QIcon(pm)


def _chevron(widget, option, control, part, *, up=False, enabled=True):
    """Draw inside Qt's real hit area in logical pixels, including on Retina."""
    rect = QRectF(widget.style().subControlRect(control, option, part, widget))
    stepper = control == QStyle.CC_SpinBox
    radius = 4 if stepper else 5
    active = widget.isEnabled() and enabled
    highlight = widget.hasFocus() or widget.underMouse()
    color = widget.palette().color(QPalette.Highlight if active and highlight else QPalette.Text)
    color.setAlphaF(1.0 if active and highlight else .72 if active else .26)
    with QPainter(widget) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(rect.center())
        if stepper:
            painter.translate(0, 2 if up else -2)
        painter.setPen(QPen(color, 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        y = -radius / 2 if up else radius / 2
        path = QPainterPath()
        path.moveTo(-radius, -y)
        path.lineTo(0, y)
        path.lineTo(radius, -y)
        painter.drawPath(path)


class SelectBox(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setItemDelegate(QStyledItemDelegate(self))
        self.view().setCursor(Qt.PointingHandCursor)
        self.view().window().setAttribute(Qt.WA_TranslucentBackground)

    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        _chevron(self, option, QStyle.CC_ComboBox, QStyle.SC_ComboBoxArrow,
                  up=bool(option.state & QStyle.State_On))


class CountBox(QSpinBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        _chevron(self, option, QStyle.CC_SpinBox, QStyle.SC_SpinBoxUp,
                  up=True, enabled=bool(option.stepEnabled & self.StepEnabledFlag.StepUpEnabled))
        _chevron(self, option, QStyle.CC_SpinBox, QStyle.SC_SpinBoxDown,
                  enabled=bool(option.stepEnabled & self.StepEnabledFlag.StepDownEnabled))


def frame(name=""):
    w=QFrame()
    w.setObjectName(name)
    return w
def box(w=None, horizontal=False, margins=(0,0,0,0), gap=0):
    b=QHBoxLayout(w) if horizontal else QVBoxLayout(w)
    b.setContentsMargins(*margins)
    b.setSpacing(gap)
    return b
def label(text,name="",wrap=False):
    t=QLabel()
    t.setObjectName(name)
    t.setTextFormat(Qt.PlainText)
    t.setText(text)
    t.setWordWrap(wrap)
    return t
def mark(n):
    t=QLabel()
    edge=n*3
    asset=QPixmap(str(PROFILE))
    pix=QPixmap(edge,edge)
    pix.fill(Qt.transparent)
    p=QPainter(pix)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    path=QPainterPath()
    path.addRoundedRect(QRectF(0,0,edge,edge),edge*.22,edge*.22)
    p.setClipPath(path)
    p.drawPixmap(0,0,edge,edge,asset)
    p.end()
    pix.setDevicePixelRatio(3)
    t.setPixmap(pix)
    t.setFixedSize(n,n)
    return t
def button(text,action,style="",symbol="",tip="",size=18):
    b=QPushButton(text)
    b.setAutoDefault(False)
    b.setObjectName(style)
    b.setCursor(Qt.PointingHandCursor)
    if symbol:
        b.setProperty("symbol",symbol)
        b.setIconSize(QSize(size,size))
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if action:
        b.clicked.connect(lambda _=False:action())
    return b
def recolor(w,c):
    for b in w.findChildren(QAbstractButton):
        symbol=b.property("symbol")
        if symbol:
            tone="#ffffff" if b.objectName() in ("solid","send") else c["brand"] if b.objectName() in ("accent","model","example") else c["fg"]
            b.setIcon(icon(symbol,tone))
def style(dark):
    c=colors(dark)
    return """
    QWidget { background: transparent; color: %(fg)s; font-size: 14px; }
    QMainWindow, QDialog, QMenu, QMessageBox, #canvas, #dialogs {background-color: %(bg)s;}
    QLabel {border:none; padding:0px;}
    #sidebar {background-color:%(side)s;border-right:1px solid %(line)s;}
    #brand {font-size:16px;font-weight:650;}
    #intro {font-size:28px;font-weight:620;}
    #head {font-size:19px;font-weight:640;}
    #semibold, #rowTitle {font-weight:600;}
    #small, #caption, #status {color:%(sub)s; font-size:12px;}
    #caption {font-weight:550;}
    #secondary {color:%(sub)s;font-size:14px;}
    #fine {color:%(sub)s;font-size:12px;}
    #problem {color:%(hot)s;font-size:13px;}
    #chip {color:%(brand)s; background:%(soft)s; font-weight:600; border-radius:6px; padding:4px 7px;font-size:12px;}
    #case {background:%(surface)s; border-radius:18px;}
    #question {font-size:15px;}
    #badge {font-size:12px;color:%(sub)s;background:%(surface)s;border-radius:11px;font-weight:600;}
    #first {color:%(brand)s;background:%(soft)s;font-size:12px;border-radius:11px;font-weight:650;}
    #code {font-size:13px;font-weight:570;color:%(brand)s;}
    #line {background:%(line)s;max-height:1px;min-height:1px;}
    #composer {background-color:%(box)s; border:1px solid %(line)s; border-radius:22px;}
    #panel {background-color:%(side)s; border:1px solid %(line)s; border-radius:13px;}
    QPushButton {border:1px solid transparent; border-radius:8px; padding:7px 10px; font-size:13px; font-weight:500;}
    QPushButton:hover, QPushButton#icon:hover, QPushButton#nav:hover, QPushButton#example:hover {background-color:%(hover)s;}
    QPushButton:focus {border-color:%(brand)s;}
    QPushButton:pressed {background-color:%(line)s;}
    QPushButton:disabled {color:%(sub)s;}
    QPushButton#attribution {color:%(brand)s; padding:6px 8px; font-weight:560;}
    QPushButton#nav, QPushButton#muted {text-align:left;padding:9px 10px; font-weight:470;}
    QPushButton#muted {color:%(sub)s;font-size:12px;}
    QPushButton#icon {padding:5px;min-height:22px;min-width:22px;}
    QPushButton#outline, QPushButton#example {background:%(box)s; border:1px solid %(line)s; border-radius:10px;padding:9px 14px;}
    QPushButton#outline:hover {background:%(hover)s;}
    QPushButton#example {font-size:13px;color:%(sub)s;padding:7px 12px;border-radius:15px;}
    QPushButton#solid, QPushButton#send {background-color:%(button)s; color:white;font-weight:570;padding:9px 16px; border-radius:11px;}
    QPushButton#send {padding:0px;border-radius:18px;min-width:36px;max-width:36px;min-height:36px;max-height:36px;}
    QPushButton#solid:hover, QPushButton#send:hover {background-color:#096859;}
    QPushButton#solid:disabled, QPushButton#send:disabled {background-color:%(line)s; color:%(sub)s;}
    QPushButton#model {font-size:16px; font-weight:620;}
    QPushButton#accent {color:%(brand)s;background:%(soft)s;}
    QPushButton#choice {background:%(surface)s; font-size:13px; border-radius:14px;padding:6px 11px;}
    QPushButton#choice:hover {background:%(hover)s;}
    QPushButton#choice:checked {background:%(soft)s; color:%(brand)s;}
    QPushButton#choice::menu-indicator {image:none;width:0;}
    QPlainTextEdit {border:none;padding:2px 3px; font-size:15px; selection-background-color:%(button)s;selection-color:white;}
    QLineEdit, QComboBox, QSpinBox {background-color:%(box)s; border:1px solid %(line)s; border-radius:8px; padding:8px;min-height:20px;}
    QLineEdit:focus,QComboBox:focus,QSpinBox:focus {border-color:%(brand)s;}
    QComboBox,QSpinBox {padding-left:10px; selection-background-color:%(brand)s;}
    QComboBox:hover,QSpinBox:hover {border-color:%(brand)s;}
    QComboBox::drop-down,QSpinBox::up-button,QSpinBox::down-button {
        subcontrol-origin:padding; width:32px; border:none; background:transparent;
    }
    QComboBox {combobox-popup:0;}
    QComboBox::drop-down {subcontrol-position:center right;}
    QSpinBox::up-button {subcontrol-position:top right;}
    QSpinBox::down-button {subcontrol-position:bottom right;}
    QComboBox::down-arrow,QSpinBox::up-arrow,QSpinBox::down-arrow {image:none; border:none;}
    QCheckBox {spacing:10px;}
    QMenu,QComboBox QAbstractItemView {background-color:%(box)s; border:1px solid %(line)s; padding:5px; border-radius:8px; selection-background-color:%(soft)s;selection-color:%(fg)s;}
    QComboBox QAbstractItemView {outline:none;padding:3px;border-radius:7px;}
    QComboBox QAbstractItemView::item {padding:5px 7px; border-radius:4px; color:%(fg)s;}
    QComboBox QAbstractItemView::item:selected {background:%(soft)s; color:%(fg)s;}
    QMenu::item {background:transparent; padding:6px 18px;border-radius:5px;}
    QMenu::item:selected {background:%(soft)s;}
    QScrollArea, QListWidget {border:none;outline:none;}
    QListWidget::item {padding:10px 9px; border-radius:9px; font-size:13px;}
    QListWidget::item:hover {background-color:%(hover)s;}
    QListWidget::item:selected {background-color:%(soft)s;color:%(brand)s;}
    QScrollBar:vertical {background:transparent;width:8px;margin:0;}
    QScrollBar::handle:vertical {background:%(line)s; border-radius:4px;min-height:24px;}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
    QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:none;}
    QProgressBar {background:%(line)s;border:none;height:6px;border-radius:3px;}
    QProgressBar::chunk {border-radius:3px;background:%(button)s;}
    QToolTip {color:%(fg)s;background:%(box)s;border:1px solid %(line)s;padding:5px;}
    """%c
