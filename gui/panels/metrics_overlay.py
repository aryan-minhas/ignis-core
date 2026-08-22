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
        self._scale = 1.0

    def set_ui_scale(self, scale: float) -> None:
        self._scale = scale
        self.update()

    def update_data(self, tick: int, sim_time_s: float) -> None:
        self._tick       = tick
        self._sim_time_s = sim_time_s

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        if not p.isActive():
            return
            
        try:
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

            # Translucent background panel
            p.fillRect(self.rect(), _panel_bg())

            # Left accent bar
            accent = QColor(Colors.FIREBREAK_CYAN)
            accent.setAlphaF(0.7)
            p.fillRect(0, 0, 2, self.height(), accent)

            p.setFont(Fonts.mono(int(10 * self._scale)))
            p.setPen(Colors.TEXT_DIM)
            p.drawText(QRectF(12, 8, self.width() - 16, 16),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "SIMULATION CLOCK")

            p.setFont(Fonts.mono(int(22 * self._scale), weight=QFont.Weight.Bold))
            p.setPen(Colors.TEXT_PRIMARY)
            p.drawText(QRectF(12, 26, self.width() - 16, 28),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"TICK  {int(self._tick):04d}")

            minutes = int(self._sim_time_s // 60)
            seconds = int(self._sim_time_s % 60)
            p.setFont(Fonts.mono(int(11 * self._scale)))
            p.setPen(Colors.TEXT_DIM)
            p.drawText(QRectF(12, 54, self.width() - 16, 14),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"{minutes:02d}:{seconds:02d}  SIM-TIME")
        except Exception as e:
            import traceback
            traceback.print_exc()
        finally:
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
        self._scale = 1.0

    def set_ui_scale(self, scale: float) -> None:
        self._scale = scale
        self.update()

    def push_data(self, value_saved: float, burned_pct: float) -> None:
        self._value_history.append(value_saved)
        self._burned_history.append(burned_pct)

    def paintEvent(self, event) -> None:
        if not self._value_history:
            return

        p = QPainter(self)
        if not p.isActive():
            return
            
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)

            # Semi-transparent backing
            bg = QColor(Colors.BG_PANEL)
            bg.setAlphaF(0.85)
            p.fillRect(self.rect(), bg)

            w, h = self.width(), self.height()
            pad  = Spacing.MD

            # Reserve space for the legend text at the bottom
            text_height = int(18 * self._scale)
            bottom_y = h - pad - text_height
            top_y = pad

            def draw_trace(history: deque, color: QColor, max_val: float) -> None:
                if len(history) < 2 or max_val <= 0:
                    return
                path = QPainterPath()
                n    = len(history)
                for i, v in enumerate(history):
                    x = pad + (w - 2 * pad) * i / (self._HISTORY - 1)
                    y = bottom_y - (bottom_y - top_y) * min(v / max_val, 1.0)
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
            p.setFont(Fonts.mono(int(9 * self._scale)))
            p.setPen(Colors.DEFEND_NEON)
            p.drawText(pad, h - 4, "VALUE SAVED")
            p.setPen(Colors.FIRE_PEAK)
            p.drawText(pad + int(110 * self._scale), h - 4, "BURNED %")
        except Exception as e:
            import traceback
            traceback.print_exc()
        finally:
            p.end()
