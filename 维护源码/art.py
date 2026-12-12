"""Offline artwork, scalable glyphs and the two window colour schemes."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import Qt, QRectF, QPointF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import (QPainter, QPixmap, QIcon, QColor, QPainterPath, QPen,
                           QLinearGradient, QRadialGradient)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QWidget

NIGHT = dict(
    base="#111521", wash="#292e4a", glow="#28233e", surface="#202537", field="#2a3147",
    edge="#333b52", hover="#343e57", press="#3e4966", text="#f6f7ff", sub="#acb7ce",
    soft="#cbd3ec", accent="#ffcf79", muted="#808ca6", line="#323a50", active="#86e2bf",
    icon="#b8caff", error="#ffbb9b", iconbg="#313d61", highlight="#5a6e99"
)
DAY = dict(
    base="#f5f6fc", wash="#e1e8ff", glow="#efe4fa", surface="#ffffff", field="#f0f3fc",
    edge="#dae0ee", hover="#e7ecfc", press="#dde5fb", text="#202840", sub="#596682",
    soft="#434f70", accent="#985813", muted="#76829e", line="#e1e6f1", active="#167259",
    icon="#4b60ae", error="#a44228", iconbg="#e5ebff", highlight="#637fc7"
)
colors = NIGHT.copy()

# Each glyph uses a 24-unit grid and an explicit stroke colour for high-DPI Windows.
GLYPHS = {
    "app": '<rect width="24" height="24" rx="6.5" fill="#242945"/>'
           '<path d="M11 3Q12 11 20 12Q12 13 11 21Q10 13 2 12Q10 11 11 3" fill="#ffd484"/>'
           '<path d="M18 2Q18.7 5.3 22 6Q18.7 6.7 18 10Q17.3 6.7 14 6Q17.3 5.3 18 2" fill="#fff9de"/>',
    "spark": '<path d="M9 3Q10 11 18 12Q10 13 9 21Q8 13 0 12Q8 11 9 3M19 0Q19.5 4 24 5Q19.5 5.5 19 10Q18 5.5 14 5Q18 4 19 0" fill="#f4b74e"/>',
    "user": '<circle cx="12" cy="8" r="3.5"/><path d="M5 20v-1.5a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5V20"/>',
    "scan": '<path d="M3 8V5a2 2 0 0 1 2-2h3m8 0h3a2 2 0 0 1 2 2v3m0 8v3a2 2 0 0 1-2 2h-3M3 16v3a2 2 0 0 0 2 2h3M2 12h20"/>',
    "check": '<path d="m5 12 4 4 10-10"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 6.5V12l4 2.5"/>',
    "history": '<path d="M3.5 9a9 9 0 1 1 .8 8M3 4v5h5M12 7v5l3.6 2.1"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5"/>',
    "moon": '<path d="M21 14A9.2 9.2 0 0 1 10 3a9.2 9.2 0 1 0 11 11Z"/>',
    "options": '<path d="M3 7h3m6 0h9M3 17h9m6 0h3"/><circle cx="9" cy="7" r="2.8"/><circle cx="15" cy="17" r="2.8"/>',
    "search": '<circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/>',
    "shield": '<path d="m12 2 8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5Z"/><path d="m8.5 11.5 2.5 2.5 4.5-5"/>',
    "exit": '<path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M10 12h11m-4-4 4 4-4 4"/>',
}


def pix(name, size, tint=None):
    color = tint or colors["soft"]
    shape = GLYPHS[name]
    if name not in ("app", "spark"):
        shape = f'<g fill="none" stroke="{color}" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">{shape}</g>'
    renderer = QSvgRenderer(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{shape}</svg>'.encode())
    image = QPixmap(size * 2, size * 2)
    image.fill(Qt.transparent)
    with QPainter(image) as pen:
        renderer.render(pen)
    image.setDevicePixelRatio(2)
    return image


def app_icon():
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128):
        icon.addPixmap(pix("app", size))
    return icon


@lru_cache(maxsize=1)
def artwork():
    return QPixmap(str(Path(__file__).with_name("assets") / "portraits.png"))


# Keep the artwork intact. Each control shows a different region of the shared illustration.
GAMES_ART = {
    "genshin": (0, "#101e43", "#b0ddff"),
    "zzz": (1, "#251939", "#e5d0ff"),
    "planet": (2, "#242817", "#fff0b7"),
}


def portrait(painter, bounds, key, zoom=0, face=False):
    source = artwork()
    if source.isNull():
        painter.fillRect(bounds, QColor(GAMES_ART[key][1]))
        return
    width = source.width() / 3
    left = GAMES_ART[key][0] * width
    ratio = bounds.width() / bounds.height()
    sw = min(width - 6, source.height() * ratio) / (1 + zoom)
    sh = sw / ratio
    top = max(0, min(source.height() - sh, source.height() * .415 - sh * (.50 if face else .40)))
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawPixmap(bounds, source, QRectF(left + (width - sw) / 2, top, sw, sh))


def avatar(key, size=42):
    image = QPixmap(size * 2, size * 2)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        rect = QRectF(image.rect())
        path.addRoundedRect(rect, size * .55, size * .55)
        painter.setClipPath(path)
        portrait(painter, rect, key, .10, True)
    image.setDevicePixelRatio(2)
    return image


class Canvas(QWidget):
    def paintEvent(self, event):
        w, h = self.width(), self.height()
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor(colors["base"]))
            for x, y, size, shade in [(.12, -.09, .67, "wash"), (1.03, .36, .61, "glow")]:
                gradient = QRadialGradient(QPointF(w*x, h*y), w*size)
                stop = QColor(colors[shade])
                gradient.setColorAt(0, stop)
                stop.setAlpha(0)
                gradient.setColorAt(1, stop)
                painter.fillRect(self.rect(), gradient)


class PortraitButton(QAbstractButton):
    """A keyboard-accessible button opening the game's recent history."""
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(246)
        self.hover = 0.
        self.inactive = False
        self.effect = QVariantAnimation(self, duration=170)
        self.effect.setEasingCurve(QEasingCurve.OutCubic)
        self.effect.valueChanged.connect(self._frame)

    def _frame(self, value):
        self.hover = float(value)
        self.update()

    def animate(self, target):
        self.effect.stop()
        self.effect.setStartValue(self.hover)
        self.effect.setEndValue(target)
        self.effect.start()

    def enterEvent(self, event):
        self.animate(1.)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.animate(0.)
        super().leaveEvent(event)

    def paintEvent(self, event):
        _, ink, _ = GAMES_ART[self.key]
        with QPainter(self) as pen:
            pen.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            path = QPainterPath()
            path.addRoundedRect(rect, 19, 19)
            pen.setClipPath(path)
            portrait(pen, rect, self.key, self.hover * .035)
            gradient = QLinearGradient(0, 0, 0, rect.height())
            for point, alpha in [(0.,0), (.46,0), (.60,58), (.77,186), (.92,239), (1.,253)]:
                shade = QColor(ink)
                shade.setAlpha(alpha)
                gradient.setColorAt(point, shade)
            pen.fillPath(path, gradient)
            if self.inactive or self.isDown():
                pen.fillPath(path, QColor(11, 15, 28, 145 if self.inactive else 55))
            pen.setClipping(False)
            border = QColor(255, 255, 255, int(48 + self.hover * 113))
            focused = self.hasFocus() and self.window().focusWidget() is self
            pen.setPen(QPen(QColor(colors["accent"]) if focused else border, 2 if focused else 1))
            pen.drawPath(path)
