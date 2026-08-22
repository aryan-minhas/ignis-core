"""
Terrain and cell-state rendering with animated fire glow.

Owns the two raster QImages (terrain base + cell-state) that were
previously managed directly in AlgorithmCanvas. Adds a pulsing glow
overlay for burning cells using the paint_glow helper (G8).
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from gui.animation.timing_controller import PulseTween, paint_glow
from gui.design_tokens import Colors

_BURN_INTENSITY_CAP = 8
_GLOW_PULSE_PERIOD  = 1200  # ms


def _lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red()   + (b.red()   - a.red())   * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue()  + (b.blue()  - a.blue())  * t),
    )


def terrain_cell_color(cell) -> QColor:
    base  = _lerp_color(Colors.TERRAIN_LOW_FUEL, Colors.TERRAIN_HIGH_FUEL, cell.fuel_load)
    boost = int(cell.elevation * 18)
    return QColor(
        min(255, base.red()   + boost),
        min(255, base.green() + boost),
        min(255, base.blue()  + boost),
    )


class TerrainLayer:

    def __init__(self, grid_size: int) -> None:
        self._size          = grid_size
        self._terrain_image: QImage | None = None
        self._terrain_pixmap: QPixmap | None = None
        self._cell_image:    QImage | None = None
        self._cell_pixmap:   QPixmap | None = None
        self._cell_rgb:      np.ndarray | None = None
        self._burn_age       = np.zeros((grid_size, grid_size), dtype=np.uint8)
        self._burning_cells: list[tuple[int, int]] = []
        self._fire_pulse     = PulseTween(_GLOW_PULSE_PERIOD)

    # ------------------------------------------------------------------
    # Data updates
    # ------------------------------------------------------------------

    def init(self, grid: list) -> None:
        sz = self._size
        terrain_buf = np.zeros((sz, sz, 3), dtype=np.uint8)
        cell_buf    = np.zeros((sz, sz, 3), dtype=np.uint8)
        for x in range(sz):
            for y in range(sz):
                c = terrain_cell_color(grid[x][y])
                terrain_buf[y, x] = [c.red(), c.green(), c.blue()]
                cell_buf[y, x]    = [c.red(), c.green(), c.blue()]
        self._terrain_image = self._to_qimage(terrain_buf)
        self._terrain_pixmap = QPixmap.fromImage(self._terrain_image)
        self._cell_rgb      = cell_buf
        self._cell_image    = self._to_qimage(cell_buf)
        self._cell_pixmap   = QPixmap.fromImage(self._cell_image)
        self._burning_cells = []

    def update_cells(self, dirty: list[tuple[int, int]], grid: list) -> None:
        if self._cell_rgb is None:
            return
        sz = self._size
        burning: list[tuple[int, int]] = []
        for x, y in dirty:
            if not (0 <= x < sz and 0 <= y < sz):
                continue
            cell  = grid[x][y]
            state = cell.state
            if state == "unburned":
                tc = terrain_cell_color(cell)
                self._cell_rgb[y, x] = [tc.red(), tc.green(), tc.blue()]
                self._burn_age[x, y] = 0
            elif state == "burning":
                self._burn_age[x, y] = min(self._burn_age[x, y] + 1, _BURN_INTENSITY_CAP)
                t     = self._burn_age[x, y] / _BURN_INTENSITY_CAP
                color = _lerp_color(Colors.FIRE_IGNITION, Colors.FIRE_PEAK, t)
                self._cell_rgb[y, x] = [color.red(), color.green(), color.blue()]
                burning.append((x, y))
            elif state == "burned":
                c = Colors.FIRE_EMBER
                self._cell_rgb[y, x] = [c.red(), c.green(), c.blue()]
            elif state == "defended":
                tc = terrain_cell_color(cell)
                dn = Colors.DEFEND_NEON
                self._cell_rgb[y, x] = [
                    int(tc.red()   * 0.4 + dn.red()   * 0.6),
                    int(tc.green() * 0.4 + dn.green() * 0.6),
                    int(tc.blue()  * 0.4 + dn.blue()  * 0.6),
                ]
        self._cell_image    = self._to_qimage(self._cell_rgb)
        self._cell_pixmap   = QPixmap.fromImage(self._cell_image)
        self._burning_cells = burning

    # ------------------------------------------------------------------
    # Animation tick
    # ------------------------------------------------------------------

    def tick(self, dt_s: float) -> None:
        self._fire_pulse.update(dt_s)

    # ------------------------------------------------------------------
    # Paint
    # ------------------------------------------------------------------

    def paint_base(self, painter: QPainter, w: int, h: int) -> None:
        if self._terrain_pixmap:
            painter.drawPixmap(QRectF(0, 0, w, h), self._terrain_pixmap, QRectF())
        if self._cell_pixmap:
            painter.drawPixmap(QRectF(0, 0, w, h), self._cell_pixmap, QRectF())

    def paint_fire_glow(self, painter: QPainter, w: int, h: int) -> None:
        if not self._burning_cells:
            return
        sz   = self._size
        cw   = w / sz
        ch   = h / sz
        intensity = 0.35 + 0.35 * self._fire_pulse.value  # 0.35 .. 0.70

        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        
        path = QPainterPath()
        for (x, y) in self._burning_cells:
            rect = QRectF(x * cw, y * ch, cw, ch)
            path.addRect(rect)
            
        paint_glow(painter, path, Colors.FIRE_IGNITION, intensity)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_qimage(rgb: np.ndarray) -> QImage:
        h, w = rgb.shape[:2]
        cont = np.ascontiguousarray(rgb)
        img  = QImage(cont.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
        return img.copy()
