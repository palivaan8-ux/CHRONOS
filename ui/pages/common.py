"""Small shared helpers for CHRONOS pages."""
from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QLinearGradient


def alpha(color: QColor | str, value: int) -> QColor:
    out = QColor(color)
    out.setAlpha(max(0, min(255, int(value))))
    return out


def lerp_color(a: QColor | str, b: QColor | str, t: float) -> QColor:
    a, b = QColor(a), QColor(b)
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def vertical_gradient(rect: QRectF, *stops: tuple[float, QColor | str]) -> QLinearGradient:
    grad = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
    for pos, color in stops:
        grad.setColorAt(pos, QColor(color))
    return grad


def fill_rounded_vertical(widget_rect, radius: float, *stops: tuple[float, QColor | str]) -> QLinearGradient:
    rect = QRectF(widget_rect)
    grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
    for pos, color in stops:
        grad.setColorAt(pos, QColor(color))
    return grad
