from __future__ import annotations

from threading import Event

import qrcode
from PySide6.QtCore import Qt, QThread, QTime, Signal, QSize, QRectF, QPointF
from PySide6.QtGui import QPainter, QPixmap, QColor, QPalette, QIcon, QPen, QPainterPath, QLinearGradient
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox, QPushButton, QFrame,
    QDialog, QTimeEdit, QScrollArea, QMessageBox, QStyleFactory
)

from art import pix, app_icon, avatar, portrait, colors, DAY, NIGHT
from checkin import scan
from daily import GAMES, safe_error, OK
from miyouqian.core import device


STYLE = """
QWidget {font-family:'Microsoft YaHei UI'; font-size:14px; color:$text;}
QWidget#main,QDialog,QMessageBox {background:$base;}
QWidget#content {background:transparent;}
QLabel {background:transparent;}
QFrame#panel {background:$surface; border:1px solid $edge; border-radius:17px;}
QLabel#h1 {font-size:28px; font-weight:700;}
QLabel#h2 {font-size:20px; font-weight:700;}
QLabel#title {font-size:15px; font-weight:600;}
QLabel#small {font-size:13px; color:$sub;}
QLabel#note {font-size:12px; color:$sub;}
QLabel#caption {font-size:13px; font-weight:600; color:$icon;}
QLabel#summary {font-size:13px; color:$sub;}
QLabel#danger {font-size:13px; color:$error;}
QLabel#active {font-size:13px; color:$active; font-weight:600;}
QLabel#portrait {font-size:23px; font-weight:700; color:white;}
QLabel#detail {font-size:12px; color:#eff2ff;}
QLabel#muted, QLabel#good, QLabel#bad {font-size:12px; font-weight:600; padding:4px 10px; border-radius:11px;}
QLabel#muted {background:rgba(245,248,255,38); color:#fafaff;}
QLabel#good {background:#c1f5d7; color:#154737;}
QLabel#bad {background:#ffe4c0; color:#743411;}
QLabel#appIcon {background:$iconbg; border-radius:13px;}
QFrame#sep {background:$line; border:0;}
QPushButton {font-size:14px; font-weight:600; color:$soft; border:1px solid $edge; background:$field; border-radius:12px; padding:0 16px; min-height:38px;}
QPushButton:hover {background:$hover; border-color:$highlight;}
QPushButton:pressed {background:$press;}
QPushButton#primary {color:#312411; font-size:15px; font-weight:700; border-radius:13px;
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ffe2a1,stop:1 #ffbe5a);
    border:1px solid #ffda92; padding:0 23px;}
QPushButton#primary:hover {background:#ffdf93;}
QPushButton#primary:pressed {background:#efb55b;}
QPushButton#link {font-size:13px; font-weight:500; color:$soft; background:transparent; border:1px solid transparent; padding:0 8px;}
QPushButton#link:hover {background:$field;}
QPushButton#icon {background:$surface; padding:0; border-radius:12px;}
QPushButton#icon:hover {background:$hover;}
QPushButton:focus {border-color:$highlight;}
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#link:disabled {color:$muted; background:$field; border-color:transparent;}
QTimeEdit {background:$field; border:1px solid $edge; padding:6px 10px; font-family:'Segoe UI'; font-size:18px; font-weight:600; border-radius:9px;}
QTimeEdit:focus {border-color:$highlight;}
QTimeEdit:disabled {color:$muted;}
QCheckBox {spacing:9px; min-height:38px;}
QCheckBox::indicator {width:18px; height:18px;}
QScrollArea {background:transparent; border:0;}
QScrollBar:vertical {background:transparent; width:6px;}
QScrollBar::handle:vertical {background:$edge; min-height:32px; border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QToolTip {background:$surface; color:$text; padding:6px; border:1px solid $edge;}
"""


def theme(app, light=False):
    if app.style().objectName().lower() != 'fusion':
        app.setStyle(QStyleFactory.create("Fusion"))
    colors.update(DAY if light else NIGHT)
    palette = app.style().standardPalette()
    for attr, token in [("Window", "base"), ("Base", "surface"), ("Text", "text"),
                        ("WindowText", "text"), ("Highlight", "highlight"), ("Button", "field"),
                        ("ButtonText", "text"), ("Accent", "icon")]:
        palette.setColor(getattr(QPalette, attr), QColor(colors[token]))
    css = STYLE
    for token in sorted(colors, key=len, reverse=True):
        css = css.replace("$" + token, colors[token])
    app.setPalette(palette)
    app.setStyleSheet(css)
    app.setWindowIcon(app_icon())
    app.setApplicationName("米游社签到助手")


def titlebar(window):
    """Ask Windows for a matching caption without replacing native window controls."""
    import ctypes
    try:
        handle = ctypes.c_void_p(int(window.winId()))
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        color = QColor(colors["base"])
        caption = color.red() + (color.green() << 8) + (color.blue() << 16)
        for attr, value in ((20, int(colors == NIGHT)), (35, caption)):
            flag = ctypes.c_int(value)
            dwm(handle, attr, ctypes.byref(flag), ctypes.sizeof(flag))
    except (OSError, AttributeError):
        pass


def glyph(widget, name, size=18, tint=None):
    widget.setIcon(QIcon(pix(name, size, tint)))
    widget.setIconSize(QSize(size, size))


def face(key, size=40):
    tile = label("")
    tile.setPixmap(avatar(key, size))
    tile.setFixedSize(size, size)
    return tile


def emblem(name, dimension=44, size=23):
    tile = label("", "appIcon")
    tile.setAlignment(Qt.AlignCenter)
    tile.setFixedSize(dimension, dimension)
    tile.setPixmap(pix(name, size, colors["icon"]))
    return tile


class Dialog(QDialog):
    def showEvent(self, event):
        super().showEvent(event)
        titlebar(self)


class Switch(QCheckBox):
    def __init__(self, title):
        super().__init__()
        self.setAccessibleName(title)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(46, 40)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        with QPainter(self) as pen:
            pen.setRenderHint(QPainter.Antialiasing)
            pen.setPen(Qt.NoPen)
            pen.setBrush(QColor("#fbc96d" if self.isChecked() else colors["highlight"] if self.underMouse() else colors["muted"]))
            pen.drawRoundedRect(QRectF(2, 8, 42, 24), 12, 12)
            pen.setBrush(QColor("#282335" if self.isChecked() else "#ffffff"))
            pen.drawEllipse(QPointF(32 if self.isChecked() else 14, 20), 9, 9)
            if self.hasFocus():
                pen.setPen(QPen(QColor(colors["icon"]), 1))
                pen.setBrush(Qt.NoBrush)
                pen.drawRoundedRect(QRectF(0.5, 6, 45, 28), 14, 14)


def box(parent=None, *, h=False, gap=0, margin=0):
    layout = (QHBoxLayout if h else QVBoxLayout)(parent)
    layout.setSpacing(gap)
    padding = margin if isinstance(margin, tuple) else (margin,) * 4
    layout.setContentsMargins(*padding)
    return layout


def label(text, kind="", wrap=False):
    part = QLabel(text)
    part.setTextFormat(Qt.PlainText)
    part.setObjectName(kind)
    part.setWordWrap(wrap)
    return part


def style(widget, kind):
    widget.setObjectName(kind)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def image(name, size):
    part = label("")
    part.setPixmap(pix(name, size))
    part.setFixedSize(size, size)
    return part


def button(title, func=None, kind=""):
    part = QPushButton(title)
    part.setObjectName(kind)
    part.setCursor(Qt.PointingHandCursor)
    if func:
        part.clicked.connect(func)
    return part


def panel():
    part = QFrame()
    part.setObjectName("panel")
    return part


def divider():
    part = QFrame()
    part.setFixedHeight(1)
    part.setObjectName("sep")
    return part


class Job(QThread):
    notify = Signal(str, object)

    def __init__(self, parent, action):
        super().__init__(parent)
        self.action, self.value, self.error = action, None, ""

    def run(self):
        try:
            self.value = self.action(self.notify.emit)
        except Exception as exc:
            self.error = safe_error(exc)
        finally:
            self.action = None


def qr_pixmap(content):
    qr = qrcode.QRCode(border=4)
    qr.add_data(content)
    qr.make(fit=True)
    cells = qr.get_matrix()
    scale = max(1, 230 // len(cells))
    side = len(cells) * scale
    canvas = QPixmap(side, side)
    canvas.fill(Qt.white)
    with QPainter(canvas) as painter:
        for y, row in enumerate(cells):
            for x, dark in enumerate(row):
                if dark:
                    painter.fillRect(x * scale, y * scale, scale, scale, Qt.black)
    return canvas


class LoginPoster(QFrame):
    def __init__(self):
        super().__init__()
        self.setFixedWidth(220)
        caption = box(self, margin=(17, 18, 17, 22), gap=6)
        caption.addStretch()
        caption.addWidget(image("spark", 22))
        caption.addWidget(label("扫码登录", "portrait"))
        caption.addWidget(label("打开米游社 App，在「我的」左上角点扫一扫。", "detail", True))

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(self.rect())
            path = QPainterPath()
            path.addRoundedRect(rect, 16, 16)
            painter.setClipPath(path)
            portrait(painter, rect, "genshin")
            fade = QLinearGradient(0, 0, 0, self.height())
            fade.setColorAt(.43, QColor(17, 23, 57, 0))
            fade.setColorAt(.87, QColor(17, 23, 57, 230))
            fade.setColorAt(1, QColor(17, 23, 57))
            painter.fillPath(path, fade)


class ScanDialog(Dialog):
    def __init__(self, parent, store, previous_device):
        super().__init__(parent)
        self.store = store
        settings = {"device": dict(previous_device or {})}
        device.normalize_device(settings)
        self.previous = settings["device"]
        self.worker, self.cancel = None, Event()
        self.setWindowTitle("米游社扫码登录")
        self.setFixedWidth(574)
        container = box(self, h=True, margin=16, gap=21)
        container.addWidget(LoginPoster())
        layout = box(margin=(0, 6, 6, 5), gap=10)
        container.addLayout(layout, 1)
        self.code = label("")
        self.code.setFixedSize(252, 252)
        self.code.setStyleSheet("background:white; color:#293451; border-radius:14px;")
        self.code.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.code, 0, Qt.AlignHCenter)
        self.hint = label("", "caption", True)
        self.hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.hint)
        layout.addWidget(divider())
        layout.addWidget(label("设备名   " + device.device_name(self.previous), "small", True))
        layout.addWidget(label("非官方工具，使用预设手机名称。请核对本次请求，切勿分享二维码。凭据在本机加密保存。", "note", True))
        actions = box(h=True, gap=10)
        self.close_btn = button("取消", self.reject)
        self.retry = button("刷新二维码", self.start, "primary")
        actions.addStretch()
        actions.addWidget(self.close_btn)
        actions.addWidget(self.retry)
        layout.addLayout(actions)
        self.retry.hide()

    def start(self):
        self.cancel.clear()
        self.code.setText("正在获取二维码…")
        self.hint.setText("正在连接米游社")
        self.retry.hide()
        self.worker = Job(self, lambda emit: scan(self.cancel, lambda link: emit("code", link),
                                                 lambda state: emit("state", state), self.previous))
        self.worker.notify.connect(self.update_scan)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def update_scan(self, key, value):
        if self.cancel.is_set():
            return
        if key == "code":
            self.code.setPixmap(qr_pixmap(value))
            self.hint.setText("请在两分钟内扫码")
        elif value == "Scanned":
            self.hint.setText("已扫码，请在手机上确认登录")
        elif value == "Confirmed":
            self.code.setText("正在确认账号…")
            self.hint.setText("正在完成登录")

    def complete(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        self.code.clear()
        if self.cancel.is_set():
            super().reject()
            return
        if worker.value:
            try:
                self.store.login(worker.value)
            except Exception as exc:
                self.hint.setText(safe_error(exc))
            else:
                self.accept()
                return
        else:
            self.hint.setText(worker.error or "登录未完成，请重试。")
        self.code.setText("二维码已失效")
        self.retry.show()
        self.adjustSize()

    def reject(self):
        if self.worker is not None:
            self.cancel.set()
            self.close_btn.setDisabled(True)
            self.code.setText("正在取消…")
            self.hint.setText("本次登录不会保存")
        else:
            super().reject()


class Options(Dialog):
    def __init__(self, parent, data):
        super().__init__(parent)
        self.setWindowTitle("签到设置")
        self.setFixedWidth(464)
        layout = box(self, gap=14, margin=(23, 18, 23, 22))
        layout.addWidget(label("选择游戏", "h2"))
        games = panel()
        listing = box(games, margin=(15, 5, 15, 5))
        self.selected = {}
        for key, game in GAMES.items():
            if self.selected:
                listing.addWidget(divider())
            row = box(h=True, gap=12, margin=(0, 6, 0, 6))
            row.addWidget(face(key, 36))
            row.addWidget(label(game["name"], "title"), 1)
            choice = Switch(game["name"])
            choice.setChecked(key in data["games"])
            self.selected[key] = choice
            row.addWidget(choice)
            listing.addLayout(row)
        layout.addWidget(games)
        layout.addWidget(label("查询和签到会覆盖所选游戏的全部国服角色。", "small", True))
        card = panel()
        timer = box(card, margin=(15, 7, 15, 12), gap=5)
        schedule = box(h=True)
        self.enabled = Switch("每日自动签到")
        self.enabled.setChecked(data["auto"])
        schedule.addWidget(label("每日自动签到", "title"))
        schedule.addStretch()
        schedule.addWidget(self.enabled)
        timer.addLayout(schedule)
        time_row = box(h=True, gap=10)
        self.time = QTimeEdit(QTime.fromString(data["time"], "HH:mm"))
        self.time.setAccessibleName("自动签到时间")
        self.time.setDisplayFormat("HH:mm")
        self.time.setAlignment(Qt.AlignCenter)
        self.time.setFixedWidth(90)
        self.time.setButtonSymbols(QTimeEdit.NoButtons)
        self.time.setEnabled(self.enabled.isChecked())
        self.enabled.toggled.connect(self.time.setEnabled)
        time_row.addWidget(label("签到时间（本机时间）", "small"))
        time_row.addStretch()
        time_row.addWidget(self.time)
        timer.addLayout(time_row)
        layout.addWidget(card)
        layout.addWidget(label(
            "开启后由 Windows 定时运行。若错过时间，当天登录电脑后会再检查。今天已过设定时间，可在首页手动签到。", "small", True))
        actions = box(h=True, gap=10)
        actions.addStretch()
        actions.addWidget(button("取消", self.reject))
        actions.addWidget(button("保存设置", self.confirm, "primary"))
        layout.addLayout(actions)

    def confirm(self):
        self.keys = [k for k, check in self.selected.items() if check.isChecked()]
        if not self.keys:
            QMessageBox.information(self, "选择游戏", "请至少选择一款游戏。")
            return
        self.accept()


class History(Dialog):
    def __init__(self, parent, history, selected=None):
        super().__init__(parent)
        self.setWindowTitle("签到记录")
        self.resize(526, 463)
        layout = box(self, margin=22, gap=12)
        heading = box(h=True, gap=12)
        if selected:
            heading.addWidget(face(selected))
        else:
            heading.addWidget(emblem("history"))
        caption = box(gap=3)
        caption.addWidget(label((GAMES[selected]["name"] + " · " if selected else "") + "签到记录", "h2"))
        caption.addWidget(label("最多保留 14 天的记录，每天只显示最后一次结果。", "small"))
        heading.addLayout(caption, 1)
        layout.addLayout(heading)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("content")
        listing = box(content, gap=9, margin=(0, 3, 8, 0))
        filled = False
        for date in sorted(history, reverse=True):
            entries = [(k, history[date][k]) for k in GAMES if k in history[date] and selected in (k, None)]
            if not entries:
                continue
            filled = True
            listing.addWidget(label(date.replace("-", " / "), "caption"))
            frame = panel()
            lines = box(frame, margin=(13, 4, 13, 4))
            for n, (key, entry) in enumerate(entries):
                if n:
                    lines.addWidget(divider())
                row = box(h=True, gap=10, margin=(0, 10, 0, 10))
                if not selected:
                    row.addWidget(face(key, 32))
                name = box(gap=2)
                name.addWidget(label(GAMES[key]["name"] if not selected else entry["action"], "title"))
                name.addWidget(label(entry['at'] + ("  " + entry["action"] if not selected else ""), "note"))
                row.addLayout(name)
                kind = "active" if entry["code"] in OK else "small" if entry["code"]=="pending" else "danger"
                msg = label(entry["detail"], kind, True)
                msg.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                row.addWidget(msg, 1)
                lines.addLayout(row)
            listing.addWidget(frame)
        if not filled:
            listing.addStretch()
            listing.addWidget(image("spark", 32), 0, Qt.AlignCenter)
            listing.addWidget(label("暂无签到记录", "title"), 0, Qt.AlignCenter)
            listing.addWidget(label("查询或签到后，结果会保存在这台电脑上。", "small"), 0, Qt.AlignCenter)
        listing.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        layout.addWidget(button("关闭", self.accept), 0, Qt.AlignRight)
