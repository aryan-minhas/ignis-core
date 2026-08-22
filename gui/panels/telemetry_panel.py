from __future__ import annotations

import math
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QBrush
from PySide6.QtWidgets import QWidget

from gui.design_tokens import Colors, Fonts, Spacing

class TelemetryPanel(QWidget):
    def __init__(self, canvas, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._canvas = canvas
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedHeight(180) # Matches DecisionLog height
        self._scale = 1.0
        self._wind_angle = 0.0
        self._wind_speed = 0.0

    def set_ui_scale(self, scale: float) -> None:
        self._scale = scale
        self.update()

    def update_wind(self, angle_degrees: float) -> None:
        self._wind_angle = angle_degrees
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        if not p.isActive():
            return
            
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)

            # Translucent background
            bg = QColor(Colors.BG_PANEL)
            bg.setAlpha(int(Colors.BG_PANEL_ALPHA * 255))
            p.fillRect(self.rect(), bg)

            # Top and left border
            p.fillRect(0, 0, self.width(), 1, QColor(Colors.LINE_STRUCTURAL))
            p.fillRect(0, 0, 1, self.height(), QColor(Colors.LINE_STRUCTURAL))

            w, h = self.width(), self.height()
            pad = Spacing.LG

            # --- Section A: Tactical Legend ---
            p.setFont(Fonts.mono(int(9 * self._scale), weight=QFont.Weight.Bold))
            p.setPen(Colors.TEXT_DIM)
            p.drawText(QRectF(pad, pad, w/2 - pad, 20), Qt.AlignmentFlag.AlignLeft, "TACTICAL LEGEND")

            legend_y = pad + int(24 * self._scale)
            item_h = int(22 * self._scale)
            items = [
                ("Fire", Colors.FIRE_PEAK),
                ("Firebreak", Colors.FIREBREAK_CYAN),
                ("High Value", Colors.DEFEND_NEON),
                ("Low Value", Colors.TEXT_DIM)
            ]
            
            p.setFont(Fonts.mono(int(10 * self._scale)))
            for label, color in items:
                box_size = int(12 * self._scale)
                # Center the box vertically with the text
                p.fillRect(pad, legend_y + (item_h - box_size) // 2, box_size, box_size, QColor(color))
                p.setPen(Colors.TEXT_PRIMARY)
                text_x = pad + box_size + int(8 * self._scale)
                p.drawText(QRectF(text_x, legend_y, w/2 - text_x, item_h), Qt.AlignmentFlag.AlignVCenter, label)
                legend_y += item_h

            # --- Section B: Wind Compass ---
            p.setFont(Fonts.mono(int(9 * self._scale), weight=QFont.Weight.Bold))
            p.setPen(Colors.TEXT_DIM)
            p.drawText(QRectF(w/2, pad, w/2 - pad, 20), Qt.AlignmentFlag.AlignCenter, "WIND VECTOR")

            cx = w * 0.75
            cy = h / 2 + 10
            r = int(30 * self._scale)

            # Compass background dial (solid to prevent bleed-through)
            dial_bg = QColor(Colors.BG_PANEL)
            dial_bg.setAlpha(220) # Mostly opaque to hide terrain lines
            p.setBrush(QBrush(dial_bg))
            p.setPen(QPen(QColor(Colors.LINE_STRUCTURAL), 1))
            p.drawEllipse(cx - r, cy - r, r*2, r*2)

            # Crosshairs
            p.setPen(QPen(QColor(Colors.LINE_STRUCTURAL), 1, Qt.PenStyle.DashLine))
            p.drawLine(cx - r - 5, cy, cx + r + 5, cy)
            p.drawLine(cx, cy - r - 5, cx, cy + r + 5)

            # Draw actual wind vector from simulation
            rad = math.radians(self._wind_angle - 90) # 0 is up
            nx = cx + math.cos(rad) * r
            ny = cy + math.sin(rad) * r
            
            pen = QPen(QColor(Colors.FIREBREAK_CYAN), 3) # Thick, bright Cyan pen
            p.setPen(pen)
            p.drawLine(cx, cy, nx, ny)

            # Needle head
            p.setBrush(QBrush(QColor(Colors.FIREBREAK_CYAN)))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(nx - 3, ny - 3, 6, 6)

            # Distinct pivot dot at dead center
            p.drawEllipse(cx - 3, cy - 3, 6, 6)
        except Exception as e:
            import traceback
            traceback.print_exc()
        finally:
            p.end()
