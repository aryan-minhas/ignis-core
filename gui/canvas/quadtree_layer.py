"""
Quad-tree wireframe layer with OutBack snap animation.

When a leaf node subdivides (one box → four) or merges (four → one),
the new boxes spring out from their parent's bounds using a Tween driven
by Motion.QUADTREE_SNAP (OutBack, 180ms). The animation runs on the
render clock, independent of the simulation tick rate.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPainter

from gui.animation.timing_controller import Tween
from gui.design_tokens import Colors, Motion


def _leaf_key(leaf) -> tuple:
    return (leaf.x, leaf.y, leaf.size)


def _leaf_rect(leaf, cw: float, ch: float) -> QRectF:
    return QRectF(leaf.x * cw, leaf.y * ch, leaf.size * cw, leaf.size * ch)


class QuadtreeLayer:

    def __init__(self, grid_size: int) -> None:
        self._size         = grid_size
        self._leaves: list = []
        self._prev_keys: set[tuple] = set()

        # key → Tween animating the box from parent bounds to actual bounds
        self._tweens: dict[tuple, Tween] = {}
        # key → (start_rect, end_rect) for interpolating the animated rect
        self._tween_rects: dict[tuple, tuple[QRectF, QRectF]] = {}

    def update(self, leaves: list) -> None:
        self._leaves   = leaves
        new_keys       = {_leaf_key(l) for l in leaves}
        appeared       = new_keys - self._prev_keys

        # For each newly appeared leaf, find approximate parent bounds
        # (a box twice as large centered at the same location)
        for leaf in leaves:
            k = _leaf_key(leaf)
            if k in appeared and k not in self._tweens:
                # Parent box covers 2× size, same top-left (approximation)
                parent_size = leaf.size * 2
                start = QRectF(
                    leaf.x * 1.0,   # will be scaled in paint
                    leaf.y * 1.0,
                    float(parent_size),
                    float(parent_size),
                )
                end = QRectF(
                    float(leaf.x),
                    float(leaf.y),
                    float(leaf.size),
                    float(leaf.size),
                )
                self._tween_rects[k] = (start, end)
                self._tweens[k] = Tween(0.0, 1.0, Motion.QUADTREE_SNAP)

        self._prev_keys = new_keys

        # Clean up tweens for leaves that no longer exist
        gone = set(self._tweens.keys()) - new_keys
        for k in gone:
            del self._tweens[k]
            self._tween_rects.pop(k, None)

    def tick(self, dt_s: float) -> None:
        for tween in self._tweens.values():
            tween.update(dt_s)

    def paint(self, painter: QPainter, w: int, h: int) -> None:
        if not self._leaves:
            return

        cw = w / self._size
        ch = h / self._size

        inactive_c = QColor(Colors.LINE_STRUCTURAL)
        inactive_c.setAlphaF(0.25)
        active_c   = QColor(Colors.FIREBREAK_CYAN)
        active_c.setAlphaF(0.55)

        painter.setBrush(Qt.BrushStyle.NoBrush)

        for leaf in self._leaves:
            k       = _leaf_key(leaf)
            is_active = getattr(leaf, "is_active", False)
            color   = active_c if is_active else inactive_c

            tween = self._tweens.get(k)
            if tween and not tween.finished:
                # Interpolate rect from parent→actual using tween progress
                sr, er = self._tween_rects[k]
                t = tween.value
                rect = QRectF(
                    (sr.x()      + (er.x()      - sr.x())      * t) * cw,
                    (sr.y()      + (er.y()      - sr.y())      * t) * ch,
                    (sr.width()  + (er.width()  - sr.width())  * t) * cw,
                    (sr.height() + (er.height() - sr.height()) * t) * ch,
                )
            else:
                rect = _leaf_rect(leaf, cw, ch)

            painter.setPen(QPen(color, 1.0))
            painter.drawRect(rect)
