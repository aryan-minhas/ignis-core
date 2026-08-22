"""
Master animation clock and interpolation utilities.

RenderClock drives AlgorithmCanvas.update() at ~60fps independently of
the simulation tick rate. All per-frame animation progress is computed
from elapsed wall time, not from tick count, so animations run smoothly
regardless of simulation speed.

SnapshotInterpolator holds the last two StateSnapshots and provides
interpolated cell arrival-time values between ticks for wavefront easing.
"""

from __future__ import annotations

import math
import time
from collections import deque
from typing import Callable

from PySide6.QtCore import QEasingCurve, QObject, QTimer, Signal

from gui.design_tokens import Motion, MotionToken


# ---------------------------------------------------------------------------
# Easing helpers
# ---------------------------------------------------------------------------

def ease(token: MotionToken, t: float) -> float:
    """
    Map a linear progress value t ∈ [0, 1] through the token's easing curve.
    Uses QEasingCurve for consistency with Qt's own animation system.
    """
    curve = QEasingCurve(token.easing)
    return curve.valueForProgress(max(0.0, min(1.0, t)))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


# ---------------------------------------------------------------------------
# Active tween — tracks a single in-flight animation
# ---------------------------------------------------------------------------

class Tween:
    """
    Lightweight fire-and-forget tween. Construct, store in a list,
    call update(dt_s) every frame, read .value when you need the current
    eased value, discard when .finished is True.
    """

    def __init__(
        self,
        start: float,
        end: float,
        token: MotionToken,
        on_finish: Callable | None = None,
    ) -> None:
        self.start    = start
        self.end      = end
        self._token   = token
        self._elapsed = 0.0
        self._on_finish = on_finish
        self.value    = start
        self.finished = False

    def update(self, dt_s: float) -> None:
        if self.finished:
            return
        duration_s = self._token.duration_ms / 1000.0
        if duration_s <= 0:
            self.value    = self.end
            self.finished = True
            if self._on_finish:
                self._on_finish()
            return
        self._elapsed = min(self._elapsed + dt_s, duration_s)
        t             = self._elapsed / duration_s
        self.value    = lerp(self.start, self.end, ease(self._token, t))
        if self._elapsed >= duration_s:
            self.value    = self.end
            self.finished = True
            if self._on_finish:
                self._on_finish()


# ---------------------------------------------------------------------------
# Looping pulse — used for THREAT_PULSE and ambient glow
# ---------------------------------------------------------------------------

class PulseTween:
    """
    Continuously oscillates between 0.0 and 1.0 using a looping sine curve.
    Faster to evaluate than a full Tween for effects that run forever.
    """

    def __init__(self, period_ms: int, phase_offset: float = 0.0) -> None:
        self._period  = period_ms / 1000.0
        self._elapsed = phase_offset * self._period
        self.value    = 0.0

    def update(self, dt_s: float) -> None:
        self._elapsed = (self._elapsed + dt_s) % self._period
        t             = self._elapsed / self._period
        # InOutSine: smooth start and end, symmetric
        self.value = 0.5 - 0.5 * math.cos(2 * math.pi * t)


# ---------------------------------------------------------------------------
# RenderClock — drives AlgorithmCanvas repaints at ~60fps
# ---------------------------------------------------------------------------

class RenderClock(QObject):
    """
    Single QTimer at 16ms connected to AlgorithmCanvas.update().
    Also tracks elapsed frame time for all per-frame interpolation.
    """

    tick = Signal(float)   # emits dt in seconds each frame

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._last_time = time.perf_counter()
        self._timer     = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)

    def start(self) -> None:
        self._last_time = time.perf_counter()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _on_tick(self) -> None:
        now    = time.perf_counter()
        dt     = now - self._last_time
        self._last_time = now
        # Cap dt to avoid huge jumps after system sleep/suspend
        self.tick.emit(min(dt, 0.1))


# ---------------------------------------------------------------------------
# SnapshotInterpolator — smooth wavefront between discrete engine ticks
# ---------------------------------------------------------------------------

class SnapshotInterpolator:
    """
    Holds the last two StateSnapshots and the wall-clock timestamps at
    which they arrived. get_alpha() returns how far we are between the
    two snapshots, for use by G5's wavefront layer.
    """

    def __init__(self) -> None:
        self._prev_snapshot  = None
        self._curr_snapshot  = None
        self._prev_time: float = 0.0
        self._curr_time: float = 0.0
        self._tick_interval: float = 0.5   # default 500ms, updated by speed slider

    def push_snapshot(self, snapshot) -> None:
        self._prev_snapshot = self._curr_snapshot
        self._prev_time     = self._curr_time
        self._curr_snapshot = snapshot
        self._curr_time     = time.perf_counter()

    def set_tick_interval(self, interval_ms: int) -> None:
        self._tick_interval = interval_ms / 1000.0

    def get_alpha(self) -> float:
        """
        Returns interpolation alpha ∈ [0, 1] between the previous and
        current snapshot. 0 = just received prev, 1 = just received curr.
        """
        if self._curr_snapshot is None:
            return 1.0
        elapsed = time.perf_counter() - self._curr_time
        if self._tick_interval <= 0:
            return 1.0
        return clamp01(elapsed / self._tick_interval)

    @property
    def current(self):
        return self._curr_snapshot

    @property
    def previous(self):
        return self._prev_snapshot


# ---------------------------------------------------------------------------
# Glow painter helper — reusable across all layers (G3, G6, G7)
# ---------------------------------------------------------------------------

def paint_glow(painter, path_or_rect, color, intensity: float = 1.0) -> None:
    """
    Fake bloom effect: stroke the same shape three times with increasing
    width and decreasing alpha, back-to-front, before the solid shape.

    Args:
        painter:       active QPainter
        path_or_rect:  QPainterPath or QRectF to glow
        color:         QColor base glow color
        intensity:     0.0–1.0 scale for all alpha values
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    glow_layers = [
        (12.0, 0.12 * intensity),
        (6.0,  0.30 * intensity),
        (2.0,  1.00 * intensity),
    ]

    from PySide6.QtGui import QPainterPath
    from PySide6.QtCore import QRectF

    is_path = isinstance(path_or_rect, QPainterPath)

    for width, alpha in glow_layers:
        c = QColor(color)
        c.setAlphaF(alpha)
        pen = QPen(c, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if is_path:
            painter.drawPath(path_or_rect)
        else:
            painter.drawRect(path_or_rect)
