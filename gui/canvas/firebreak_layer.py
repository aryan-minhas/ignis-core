"""
Firebreak draw-on animation layer.

Each firebreak edge "draws itself" from one endpoint to the other over
Motion.FIREBREAK_DRAW (OutCubic, 350ms). While drawing, a small glow
travels at the leading tip to emphasize direction and make it read as
a deliberate algorithmic decision being committed.

Once fully drawn, firebreaks remain as permanent bright cyan lines.
"""

from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from gui.animation.timing_controller import Tween, paint_glow
from gui.design_tokens import Colors, Motion


class _FirebreakEdge:
    __slots__ = ("sx0", "sy0", "sx1", "sy1", "tween", "done")

    def __init__(self, sx0, sy0, sx1, sy1) -> None:
        self.sx0   = sx0
        self.sy0   = sy0
        self.sx1   = sx1
        self.sy1   = sy1
        self.tween = Tween(0.0, 1.0, Motion.FIREBREAK_DRAW)
        self.done  = False


class FirebreakLayer:

    def __init__(self, grid_size: int) -> None:
        self._size   = grid_size
        # key → _FirebreakEdge
        self._edges: dict[tuple, _FirebreakEdge] = {}

    def update(self, raw_edges: list[tuple[int, int, int, int]]) -> None:
        """
        raw_edges: list of (x0, y0, x1, y1) in grid coordinates.
        New edges are added with a fresh draw-on tween; existing edges
        that are already fully drawn are preserved.
        """
        new_keys = {(x0, y0, x1, y1) for (x0, y0, x1, y1) in raw_edges}

        for key in new_keys:
            if key not in self._edges:
                x0, y0, x1, y1 = key
                # Store as grid coords; convert to screen in paint()
                self._edges[key] = _FirebreakEdge(x0, y0, x1, y1)

        # Remove edges that disappeared (shouldn't happen per spec, but be safe)
        gone = set(self._edges.keys()) - new_keys
        for k in gone:
            del self._edges[k]

    def tick(self, dt_s: float) -> None:
        for edge in self._edges.values():
            if not edge.done:
                edge.tween.update(dt_s)
                if edge.tween.finished:
                    edge.done = True

    def paint(self, painter: QPainter, w: int, h: int) -> None:
        if not self._edges:
            return

        sz = self._size
        cw = w / sz
        ch = h / sz

        pen = QPen(Colors.FIREBREAK_CYAN, 3.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)

        for edge in self._edges.values():
            # Convert grid coords to screen-space midpoints
            sx0 = (edge.sx0 + 0.5) * cw
            sy0 = (edge.sy0 + 0.5) * ch
            sx1 = (edge.sx1 + 0.5) * cw
            sy1 = (edge.sy1 + 0.5) * ch

            reveal = edge.tween.value   # 0.0 → 1.0
            cur_x  = sx0 + (sx1 - sx0) * reveal
            cur_y  = sy0 + (sy1 - sy0) * reveal

            # Draw the revealed portion
            painter.setPen(pen)
            painter.drawLine(QPointF(sx0, sy0), QPointF(cur_x, cur_y))

            # Glow tip while still drawing
            if not edge.done:
                tip_path = QPainterPath()
                tip_path.addEllipse(QPointF(cur_x, cur_y), 5.0, 5.0)
                paint_glow(painter, tip_path, Colors.FIREBREAK_CYAN, 0.9)
