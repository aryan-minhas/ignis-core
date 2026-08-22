"""
Dijkstra wavefront isochrone layer — marching squares contour lines.

Contour lines connect cells of equal arrival_time at a fixed interval,
traced via a hand-rolled marching squares pass (no scikit-image).
Bands closer to the current fire front are brighter; older bands fade
toward text.dim.

The contour QPainterPaths are recomputed on each snapshot update and
cached for the render clock to draw without recomputation every frame.
"""

from __future__ import annotations

import math
from typing import List, Tuple

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from gui.design_tokens import Colors

# How many ticks between each isochrone contour line
_BAND_INTERVAL = 2.0

# Marching squares lookup: index = TL|TR<<1|BR<<2|BL<<3
# Each entry: list of (edge_a, edge_b) pairs.
# Edges: 0=N(top), 1=E(right), 2=S(bottom), 3=W(left)
_MS_TABLE: list[list[tuple[int, int]]] = [
    [],              # 0:  none
    [(3, 0)],        # 1:  TL
    [(0, 1)],        # 2:  TR
    [(3, 1)],        # 3:  TL+TR
    [(1, 2)],        # 4:  BR
    [(3, 0), (1, 2)], # 5:  TL+BR saddle
    [(0, 2)],        # 6:  TR+BR
    [(3, 2)],        # 7:  TL+TR+BR
    [(2, 3)],        # 8:  BL
    [(0, 2)],        # 9:  TL+BL
    [(0, 1), (2, 3)], # 10: TR+BL saddle
    [(1, 2)],        # 11: TL+TR+BL
    [(3, 1)],        # 12: BR+BL
    [(0, 1)],        # 13: TL+BR+BL
    [(3, 0)],        # 14: TR+BR+BL
    [],              # 15: all
]


def _interp(v0: float, v1: float, threshold: float) -> float:
    """Linear interpolation coefficient where field crosses threshold."""
    d = v1 - v0
    if abs(d) < 1e-9:
        return 0.5
    return max(0.0, min(1.0, (threshold - v0) / d))


def _marching_squares(field: np.ndarray, threshold: float) -> list[tuple]:
    """
    Run marching squares on a 2D float array.
    Returns a list of (x1, y1, x2, y2) segment tuples in grid coordinates.
    NaN values are treated as outside (not reached yet).
    """
    h, w = field.shape
    segs = []

    for row in range(h - 1):
        for col in range(w - 1):
            tl = field[row,     col]
            tr = field[row,     col + 1]
            br = field[row + 1, col + 1]
            bl = field[row + 1, col]

            if np.isnan(tl) or np.isnan(tr) or np.isnan(br) or np.isnan(bl):
                continue

            inside_tl = int(tl <= threshold)
            inside_tr = int(tr <= threshold)
            inside_br = int(br <= threshold)
            inside_bl = int(bl <= threshold)
            idx = inside_tl | (inside_tr << 1) | (inside_br << 2) | (inside_bl << 3)

            if not _MS_TABLE[idx]:
                continue

            t_n = _interp(tl, tr, threshold)
            t_e = _interp(tr, br, threshold)
            t_s = _interp(bl, br, threshold)
            t_w = _interp(tl, bl, threshold)

            # Edge midpoints in grid space (x = col axis, y = row axis)
            pts = {
                0: (col + t_n,  row),           # N
                1: (col + 1,    row + t_e),      # E
                2: (col + t_s,  row + 1),        # S
                3: (col,        row + t_w),      # W
            }

            for e1, e2 in _MS_TABLE[idx]:
                p1, p2 = pts[e1], pts[e2]
                segs.append((p1[0], p1[1], p2[0], p2[1]))

    return segs


class WavefrontLayer:

    def __init__(self, grid_size: int) -> None:
        self._size = grid_size
        # List of (QPainterPath, color, line_width) tuples, newest band first
        self._contours: list[tuple[QPainterPath, QColor, float]] = []
        self._max_arrival: float = 0.0

    def update(self, grid: list) -> None:
        """
        Recompute all isochrone contours from the arrival_time grid.
        Called when a new StateSnapshot arrives — not every render frame.
        """
        sz = self._size
        # Build arrival_time field (NaN where unreached)
        field = np.full((sz, sz), np.nan)
        max_t = 0.0
        for x in range(sz):
            for y in range(sz):
                t = grid[x][y].arrival_time
                if t is not None:
                    field[y, x] = t     # field is (row, col) = (y, x)
                    max_t = max(max_t, t)

        self._max_arrival = max_t
        if max_t <= 0:
            self._contours = []
            return

        # Determine contour levels
        levels = np.arange(_BAND_INTERVAL, max_t + _BAND_INTERVAL, _BAND_INTERVAL)
        n_levels = len(levels)

        contours = []
        for i, threshold in enumerate(levels):
            segs = _marching_squares(field, threshold)
            if not segs:
                continue

            path = QPainterPath()
            for x1, y1, x2, y2 in segs:
                path.moveTo(x1, y1)
                path.lineTo(x2, y2)

            # Band age: 0 = oldest (at low threshold), 1 = newest (at max_t)
            age = i / max(n_levels - 1, 1)
            color = self._band_color(age)
            width = 1.2 + age * 0.8   # newer bands slightly thicker
            contours.append((path, color, width))

        self._contours = contours

    def paint(self, painter: QPainter, w: int, h: int) -> None:
        if not self._contours:
            return

        cw = w / self._size
        ch = h / self._size

        painter.save()
        # Scale transform: grid coords → screen coords
        painter.scale(cw, ch)

        for path, color, line_width in self._contours:
            # Draw in screen-space width (compensate for scale)
            screen_w = line_width / min(cw, ch)
            pen = QPen(color, screen_w)
            pen.setCosmetic(True)   # width stays constant regardless of transform
            painter.setPen(pen)
            painter.drawPath(path)

        painter.restore()

    @staticmethod
    def _band_color(age: float) -> QColor:
        """
        age=1 (newest band, nearest to fire front) → bright firebreak_cyan
        age=0 (oldest band) → text.dim
        """
        a = QColor(Colors.TEXT_DIM)
        b = QColor(Colors.FIREBREAK_CYAN)
        t = age
        color = QColor(
            int(a.red()   + (b.red()   - a.red())   * t),
            int(a.green() + (b.green() - a.green()) * t),
            int(a.blue()  + (b.blue()  - a.blue())  * t),
        )
        alpha = int(80 + 140 * age)
        color.setAlpha(alpha)
        return color
