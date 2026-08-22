"""
Property markers layer with full state-machine animations.

States and their visual treatment:
  unthreatened — dim outline diamond, no fill, no animation
  threatened   — accent.warn outline, scale pulse 1.0↔1.08 (PulseTween)
  defended     — defend.neon fill + scale punch 1.0→1.25→1.0 (OutBack Tween)
                 + paint_glow halo
  lost         — ember fill, no outline, no animation (deliberately quiet)
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

from gui.animation.timing_controller import PulseTween, Tween, paint_glow
from gui.design_tokens import Colors, Motion

_THREAT_PROXIMITY = 3    # cells — property threatened if burning within this radius


def _is_threatened(prop, grid: list, grid_size: int) -> bool:
    for dx in range(-_THREAT_PROXIMITY, _THREAT_PROXIMITY + 1):
        for dy in range(-_THREAT_PROXIMITY, _THREAT_PROXIMITY + 1):
            nx, ny = prop.x + dx, prop.y + dy
            if 0 <= nx < grid_size and 0 <= ny < grid_size:
                if grid[nx][ny].state == "burning":
                    return True
    return False


def _diamond_path(cx: float, cy: float, half: float) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(cx,          cy - half)
    path.lineTo(cx + half,   cy)
    path.lineTo(cx,          cy + half)
    path.lineTo(cx - half,   cy)
    path.closeSubpath()
    return path


def _hex_path(cx: float, cy: float, r: float) -> QPainterPath:
    import math
    path = QPainterPath()
    for i in range(6):
        angle = math.radians(60 * i - 30)
        x = cx + r * math.cos(angle)
        y = cy + r * math.sin(angle)
        if i == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    path.closeSubpath()
    return path


class PropertyLayer:

    def __init__(self, grid_size: int) -> None:
        self._size          = grid_size
        self._properties    = []
        self._defended_ids: set = set()
        self._lost_ids:     set = set()
        self._threatened_ids: set = set()
        self._max_value     = 1.0

        # Per-property pulse tweens (threatened state)
        self._pulses: dict[str, PulseTween] = {}
        # Per-property defend-confirm tweens (one-shot punch)
        self._confirm_tweens: dict[str, Tween] = {}
        # Track which IDs have been defended so we only create the tween once
        self._confirmed: set = set()

        self._static_pixmap: QPixmap | None = None
        self._cache_dirty = True
        self._cached_w = 0
        self._cached_h = 0

    def update(self, properties: list, defended_ids: set, lost_ids: set,
               grid: list | None = None) -> None:
        self._properties  = properties
        self._defended_ids = defended_ids
        self._lost_ids     = lost_ids
        self._max_value   = max((p.value for p in properties), default=1.0)
        self._cache_dirty = True

        # Determine threatened properties from the grid
        if grid is not None:
            self._threatened_ids = {
                p.id for p in properties
                if p.id not in defended_ids
                and p.id not in lost_ids
                and _is_threatened(p, grid, self._size)
            }
        else:
            self._threatened_ids = set()

        # Create/remove threat pulses
        for prop in properties:
            pid = prop.id
            if pid in self._threatened_ids and pid not in self._pulses:
                # Stagger offset so all threatened properties don't pulse in sync
                import random
                self._pulses[pid] = PulseTween(
                    Motion.THREAT_PULSE.duration_ms,
                    phase_offset=random.random(),
                )
            elif pid not in self._threatened_ids:
                self._pulses.pop(pid, None)

        # Create confirm tweens for newly defended properties
        newly_defended = defended_ids - self._confirmed
        for prop in properties:
            if prop.id in newly_defended:
                # Scale goes 1.0 → 1.25 → 1.0; we encode it as two sequential
                # phases via a 0→1 tween and map in paint()
                self._confirm_tweens[prop.id] = Tween(
                    0.0, 1.0, Motion.DEFEND_CONFIRM
                )
                self._confirmed.add(prop.id)

    def tick(self, dt_s: float) -> None:
        for pulse in self._pulses.values():
            pulse.update(dt_s)
        for tween in self._confirm_tweens.values():
            tween.update(dt_s)
        # Remove finished confirm tweens
        done = [k for k, t in self._confirm_tweens.items() if t.finished]
        for k in done:
            del self._confirm_tweens[k]

    def _rebake_static(self, w: int, h: int) -> None:
        self._static_pixmap = QPixmap(w, h)
        self._static_pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(self._static_pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cw = w / self._size
        ch = h / self._size

        static_defended_path = QPainterPath()

        for prop in self._properties:
            pid = prop.id
            cx  = (prop.x + 0.5) * cw
            cy  = (prop.y + 0.5) * ch
            base_half = 6 + 8 * (prop.value / self._max_value)
            use_hex   = prop.value > 0.75 * self._max_value

            if pid in self._defended_ids:
                tween = self._confirm_tweens.get(pid)
                if not (tween and not tween.finished):
                    half = base_half
                    path = _hex_path(cx, cy, half) if use_hex else _diamond_path(cx, cy, half)
                    static_defended_path.addPath(path)
            elif pid not in self._lost_ids and pid not in self._threatened_ids:
                half = base_half
                path = _hex_path(cx, cy, half) if use_hex else _diamond_path(cx, cy, half)
                dim  = QColor(Colors.TEXT_DIM)
                dim.setAlphaF(0.6)
                p.setPen(QPen(dim, 1.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)

        if not static_defended_path.isEmpty():
            paint_glow(p, static_defended_path, Colors.DEFEND_NEON, 0.6)
            p.fillPath(static_defended_path, Colors.DEFEND_NEON)
            p.setPen(QPen(Colors.DEFEND_NEON, 1.5))
            p.drawPath(static_defended_path)
            
        p.end()

    def paint(self, painter: QPainter, w: int, h: int) -> None:
        if not self._properties:
            return

        if self._cache_dirty or self._cached_w != w or self._cached_h != h:
            self._rebake_static(w, h)
            self._cache_dirty = False
            self._cached_w = w
            self._cached_h = h

        if self._static_pixmap:
            painter.drawPixmap(0, 0, self._static_pixmap)

        cw = w / self._size
        ch = h / self._size

        for prop in self._properties:
            pid = prop.id
            cx  = (prop.x + 0.5) * cw
            cy  = (prop.y + 0.5) * ch
            base_half = 6 + 8 * (prop.value / self._max_value)
            use_hex   = prop.value > 0.75 * self._max_value

            if pid in self._defended_ids:
                tween = self._confirm_tweens.get(pid)
                if tween and not tween.finished:
                    import math
                    t = tween.value
                    scale = 1.0 + 0.25 * math.sin(math.pi * t)
                    half = base_half * scale
                    path = _hex_path(cx, cy, half) if use_hex else _diamond_path(cx, cy, half)
                    paint_glow(painter, path, Colors.DEFEND_NEON, 0.6)
                    painter.fillPath(path, Colors.DEFEND_NEON)
                    painter.setPen(QPen(Colors.DEFEND_NEON, 1.5))
                    painter.drawPath(path)

            elif pid in self._lost_ids:
                half   = base_half * 0.85
                fill   = QColor(Colors.FIRE_EMBER)
                fill.setAlphaF(0.6)
                path   = _diamond_path(cx, cy, half)
                painter.fillPath(path, fill)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPath(path)

            elif pid in self._threatened_ids:
                pulse = self._pulses.get(pid)
                scale = 1.0 + 0.08 * (pulse.value if pulse else 0.0)
                half  = base_half * scale
                path  = _hex_path(cx, cy, half) if use_hex else _diamond_path(cx, cy, half)
                warn  = QColor(Colors.ACCENT_WARN)
                warn.setAlphaF(0.85)
                painter.setPen(QPen(warn, 1.5))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(path)
