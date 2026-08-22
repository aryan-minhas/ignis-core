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


def _marching_squares_all_levels(field: list[list[float | None]], interval: float) -> dict[float, list[tuple]]:
    """
    Run marching squares on a 2D array in a single pass for all contour levels.
    Returns a dict mapping threshold -> list of (x1, y1, x2, y2) segment tuples.
    """
    h = len(field)
    w = len(field[0])
    segs_by_level = {}

    for row in range(h - 1):
        row0 = field[row]
        row1 = field[row + 1]
        for col in range(w - 1):
            tl = row0[col]
            if tl is None: continue
            tr = row0[col + 1]
            if tr is None: continue
            bl = row1[col]
            if bl is None: continue
            br = row1[col + 1]
            if br is None: continue

            min_t = min(tl, tr, bl, br)
            max_t = max(tl, tr, bl, br)

            start_idx = int(min_t // interval)
            end_idx = int(max_t // interval)

            for i in range(start_idx, end_idx + 1):
                threshold = i * interval
                if threshold <= 0:
                    continue

                inside_tl = 1 if tl <= threshold else 0
                inside_tr = 1 if tr <= threshold else 0
                inside_br = 1 if br <= threshold else 0
                inside_bl = 1 if bl <= threshold else 0
                
                idx = inside_tl | (inside_tr << 1) | (inside_br << 2) | (inside_bl << 3)
                
                if idx == 0 or idx == 15:
                    continue

                d = tr - tl
                t_n = 0.5 if d == 0 else (threshold - tl) / d
                if t_n < 0.0: t_n = 0.0
                elif t_n > 1.0: t_n = 1.0

                d = br - tr
                t_e = 0.5 if d == 0 else (threshold - tr) / d
                if t_e < 0.0: t_e = 0.0
                elif t_e > 1.0: t_e = 1.0

                d = br - bl
                t_s = 0.5 if d == 0 else (threshold - bl) / d
                if t_s < 0.0: t_s = 0.0
                elif t_s > 1.0: t_s = 1.0

                d = bl - tl
                t_w = 0.5 if d == 0 else (threshold - tl) / d
                if t_w < 0.0: t_w = 0.0
                elif t_w > 1.0: t_w = 1.0

                pts = (
                    (col + t_n,  row),
                    (col + 1,    row + t_e),
                    (col + t_s,  row + 1),
                    (col,        row + t_w)
                )

                if threshold not in segs_by_level:
                    segs_by_level[threshold] = []

                lst = segs_by_level[threshold]
                for e1, e2 in _MS_TABLE[idx]:
                    p1, p2 = pts[e1], pts[e2]
                    lst.append((p1[0], p1[1], p2[0], p2[1]))

    return segs_by_level


class WavefrontLayer:

    def __init__(self, grid_size: int) -> None:
        self._size = grid_size
        self._prev_paths: list[tuple[QPainterPath, QColor, float]] = []
        self._curr_paths: list[tuple[QPainterPath, QColor, float]] = []
        self._crossfade_timer: float = 1.0
        self._crossfade_duration: float = 0.3
        self._max_arrival: float = 0.0

    def update(self, grid: list) -> None:
        """
        Recompute all isochrone contours from the arrival_time grid.
        Called when a new StateSnapshot arrives — not every render frame.
        """
        sz = self._size
        # Build arrival_time field (None where unreached) directly as list of lists
        # field[row][col] corresponds to y, x
        field = [[None] * sz for _ in range(sz)]
        max_t = 0.0
        for x in range(sz):
            for y in range(sz):
                t = grid[x][y].arrival_time
                if t is not None:
                    field[y][x] = t
                    max_t = max(max_t, t)

        self._prev_paths = self._curr_paths
        
        self._max_arrival = max_t
        if max_t <= 0:
            self._curr_paths = []
            self._crossfade_timer = 0.0
            return

        # Single-pass marching squares for all levels
        segs_by_level = _marching_squares_all_levels(field, _BAND_INTERVAL)

        # Determine expected contour levels to maintain color mapping
        # and ensure empty levels don't break the age calculation
        levels = []
        t_level = _BAND_INTERVAL
        while t_level <= max_t + _BAND_INTERVAL:
            levels.append(t_level)
            t_level += _BAND_INTERVAL
            
        n_levels = len(levels)

        contours = []
        for i, threshold in enumerate(levels):
            segs = segs_by_level.get(threshold, [])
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

        self._curr_paths = contours
        self._crossfade_timer = 0.0

    def tick(self, dt_s: float) -> None:
        self._crossfade_timer = min(1.0, self._crossfade_timer + dt_s / self._crossfade_duration)

    def paint(self, painter: QPainter, w: int, h: int) -> None:
        if not self._prev_paths and not self._curr_paths:
            return

        cw = w / self._size
        ch = h / self._size

        painter.save()
        # Scale transform: grid coords → screen coords
        painter.scale(cw, ch)
        
        t = self._crossfade_timer

        if self._prev_paths and t < 1.0:
            for path, color, line_width in self._prev_paths:
                c = QColor(color)
                c.setAlpha(int(c.alpha() * (1.0 - t)))
                screen_w = line_width / min(cw, ch)
                pen = QPen(c, screen_w)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawPath(path)

        if self._curr_paths:
            for path, color, line_width in self._curr_paths:
                c = QColor(color)
                c.setAlpha(int(c.alpha() * t))
                # Draw in screen-space width (compensate for scale)
                screen_w = line_width / min(cw, ch)
                pen = QPen(c, screen_w)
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
