"""
Metrics overlay panels — hand-rolled QPainter widgets, no matplotlib.

TopLeftOverlay  : tick counter + elapsed sim time (top-left corner)
TopRightOverlay : value saved + burned % (top-right corner)
SparklinePanel  : rolling value_saved / burned_pct traces (bottom)
"""

from __future__ import annotations

import math
from collections import deque

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from gui.design_tokens import Colors, Fonts, Spacing

_PANEL_BG_ALPHA = int(Colors.BG_PANEL_ALPHA * 255)


def _panel_bg() -> QColor:
    c = QColor(Colors.BG_PANEL)
    c.setAlpha(_PANEL_BG_ALPHA)
    return c


class TopLeftOverlay(QWidget):
    """Tick counter and sim-time readout — top-left corner."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(220, 72)
        self._tick = 0
        self._sim_time_s = 0.0

    def update_data(self, tick: int, sim_time_s: float) -> None:
        self._tick       = tick
        self._sim_time_s = sim_time_s

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        # Translucent background panel
        p.fillRect(self.rect(), _panel_bg())

        # Left accent bar
        accent = QColor(Colors.FIREBREAK_CYAN)
        accent.setAlphaF(0.7)
        p.fillRect(0, 0, 2, self.height(), accent)

        p.setFont(Fonts.mono(10))
        p.setPen(Colors.TEXT_DIM)
        p.drawText(QRectF(12, 8, self.width() - 16, 16),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "SIMULATION CLOCK")

        p.setFont(Fonts.mono(22, weight=QFont.Weight.Bold))
        p.setPen(Colors.TEXT_PRIMARY)
        p.drawText(QRectF(12, 26, self.width() - 16, 28),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"TICK  {self._tick:04d}")

        minutes = int(self._sim_time_s // 60)
        seconds = int(self._sim_time_s % 60)
        p.setFont(Fonts.mono(11))
        p.setPen(Colors.TEXT_DIM)
        p.drawText(QRectF(12, 54, self.width() - 16, 14),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{minutes:02d}:{seconds:02d}  SIM-TIME")

        p.end()


class TopRightOverlay(QWidget):
    """Value saved and burned percentage readout — top-right corner."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(240, 110)
        self._value_saved = 0.0
        self._burned_pct  = 0.0
        self._is_burnout  = False

    def update_data(self, value_saved: float, burned_pct: float, is_burnout: bool = False) -> None:
        self._value_saved = value_saved
        self._burned_pct  = burned_pct
        self._is_burnout  = is_burnout

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        p.fillRect(self.rect(), _panel_bg())

        # Right accent bar
        accent = QColor(Colors.DEFEND_NEON) if not self._is_burnout else QColor(Colors.LINE_STRUCTURAL)
        accent.setAlphaF(0.7)
        p.fillRect(self.width() - 2, 0, 2, self.height(), accent)

        import math
        bp_val = 0.0 if math.isnan(self._burned_pct) else self._burned_pct

        if self._is_burnout:
            p.setFont(Fonts.mono(10, weight=QFont.Weight.Bold))
            p.setPen(Colors.TEXT_PRIMARY)
            p.drawText(QRectF(Spacing.MD, 12, self.width() - 24, 20),
                       Qt.AlignmentFlag.AlignLeft, "BURNOUT REACHED")
            
            p.setFont(Fonts.mono(9))
            p.setPen(Colors.TEXT_DIM)
            p.drawText(QRectF(Spacing.MD, 36, self.width() - 24, 60),
                       Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                       f"{bp_val:.1f}% burned\nSimulation complete.")
            p.end()
            return

        rows = [
            ("VALUE SAVED",   f"${self._value_saved:>12,.0f}", Colors.DEFEND_NEON),
            ("CELLS BURNED",  f"{bp_val:>10.1f} %",  Colors.FIRE_PEAK),
        ]

        y_offset = 12
        for label, value, color in rows:
            p.setFont(Fonts.mono(9))
            p.setPen(Colors.TEXT_DIM)
            p.drawText(QRectF(Spacing.MD, y_offset, self.width() - 24, 14),
                       Qt.AlignmentFlag.AlignLeft, label)
            y_offset += 14

            p.setFont(Fonts.mono(22, weight=QFont.Weight.Bold))
            p.setPen(color)
            p.drawText(QRectF(Spacing.MD, y_offset, self.width() - 24, 26),
                       Qt.AlignmentFlag.AlignLeft, value)
            y_offset += 30

            if label != rows[-1][0]:
                line_color = QColor(Colors.LINE_STRUCTURAL)
                p.fillRect(Spacing.MD, y_offset, self.width() - 24, 1, line_color)
                y_offset += 8

        p.end()


class SparklinePanel(QWidget):
    """
    Rolling sparkline strip showing value_saved and burned_pct over the
    last N ticks. Drawn as QPainterPaths — no external charting library.
    """

    _HISTORY = 60    # number of ticks to show
    _HEIGHT   = 80

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedHeight(self._HEIGHT)
        self._value_history: deque[float] = deque(maxlen=self._HISTORY)
        self._burned_history: deque[float] = deque(maxlen=self._HISTORY)

    def push_data(self, value_saved: float, burned_pct: float) -> None:
        self._value_history.append(value_saved)
        self._burned_history.append(burned_pct)

    def paintEvent(self, event) -> None:
        if not self._value_history:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Semi-transparent backing
        bg = QColor(Colors.BG_PANEL)
        bg.setAlphaF(0.85)
        p.fillRect(self.rect(), bg)

        w, h = self.width(), self.height()
        pad  = Spacing.MD

        def draw_trace(history: deque, color: QColor, max_val: float) -> None:
            if len(history) < 2 or max_val <= 0:
                return
            path = QPainterPath()
            n    = len(history)
            for i, v in enumerate(history):
                x = pad + (w - 2 * pad) * i / (self._HISTORY - 1)
                y = (h - pad) - (h - 2 * pad) * min(v / max_val, 1.0)
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)

            glow_color = QColor(color)
            glow_color.setAlphaF(0.15)
            glow_pen = QPen(glow_color, 6)
            p.setPen(glow_pen)
            p.drawPath(path)

            main_pen = QPen(color, 1.5)
            p.setPen(main_pen)
            p.drawPath(path)

        max_value = max(self._value_history) if self._value_history else 1.0
        draw_trace(self._value_history,  Colors.DEFEND_NEON, max(max_value, 1.0))
        draw_trace(self._burned_history, Colors.FIRE_PEAK,   100.0)

        # Legend
        p.setFont(Fonts.mono(9))
        p.setPen(Colors.DEFEND_NEON)
        p.drawText(pad, h - 4, "VALUE SAVED")
        p.setPen(Colors.FIRE_PEAK)
        p.drawText(pad + 110, h - 4, "BURNED %")

        p.end()
