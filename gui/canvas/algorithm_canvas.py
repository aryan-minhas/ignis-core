"""
AlgorithmCanvas — the layered raster + vector compositing surface.

Every visual element the simulation produces is painted here in a fixed
z-order inside paintEvent. Raster layers (terrain base, cell-state) are
maintained as QImage buffers rebuilt only from dirty cells. Vector layers
(quad-tree, wavefront, properties, firebreaks, hover) run as QPainterPath
operations on top with antialiasing enabled.

Layer z-order (bottom to top):
  1. Terrain base raster   — static QImage, rebuilt only on new scenario
  2. Cell-state raster     — incremental QImage, dirty-cell updates only
  3. Quad-tree wireframe   — vector rects (G4)
  4. Wavefront isochrones  — vector paths (G5)
  5. Property markers      — vector polygons (G6)
  6. Firebreak lines       — vector strokes (G7)
  7. Hover highlight       — vector cursor feedback
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from PySide6.QtCore import QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from gui.design_tokens import Colors, Fonts, Spacing

if TYPE_CHECKING:
    from igniscore.models import Cell, Property
    from igniscore.quad_partition import QuadNode
    from igniscore.simulation import StateSnapshot, TickResult


# How many ticks of burn we map to the full ignition→peak color range
_BURN_INTENSITY_CAP = 8


def _lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    """Linear interpolation between two QColors, t in [0, 1]."""
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red()   + (b.red()   - a.red())   * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue()  + (b.blue()  - a.blue())  * t),
    )


def _terrain_cell_color(cell: Cell) -> QColor:
    """Blend terrain low/high fuel, with slight brightness for elevation."""
    base = _lerp_color(Colors.TERRAIN_LOW_FUEL, Colors.TERRAIN_HIGH_FUEL, cell.fuel_load)
    # Elevation brightens the cell slightly (additive on all channels)
    boost = int(cell.elevation * 18)
    return QColor(
        min(255, base.red()   + boost),
        min(255, base.green() + boost),
        min(255, base.blue()  + boost),
    )


class AlgorithmCanvas(QWidget):
    """
    The central rendering surface. Owns all layer state and exposes
    update methods that later phases call to push new engine data in.
    paintEvent composites everything in the correct z-order each frame.
    """

    def __init__(self, grid_size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

        self._grid_size = grid_size

        # --- Raster layer state ---
        self._terrain_image:    QImage | None = None
        self._cell_state_image: QImage | None = None

        # numpy arrays driving the cell-state image (uint8 RGB channels)
        self._cell_rgb: np.ndarray | None = None

        # Track burn age per cell for intensity blending
        self._burn_age: np.ndarray = np.zeros((grid_size, grid_size), dtype=np.uint8)

        # --- Vector layer state (filled by G3–G7 update methods) ---
        self._quad_leaves:     list = []   # QuadNode list (G4)
        self._arrival_times:   list = []   # (x, y, t) tuples (G5)
        self._properties:      list = []   # Property list (G6)
        self._defended_ids:    set  = set()
        self._lost_ids:        set  = set()
        self._firebreak_edges: list = []   # (x0, y0, x1, y1) tuples (G7)

        # --- Hover state ---
        self._hover_cell: tuple[int, int] | None = None

        # --- Render clock (16ms ≈ 60fps) ---
        self._render_clock = QTimer(self)
        self._render_clock.setInterval(16)
        self._render_clock.timeout.connect(self.update)
        self._render_clock.start()

        # --- Frame time tracking for G14 perf gate ---
        self._dev_mode   = False
        self._last_paint_ns: int = 0

    # ------------------------------------------------------------------
    # Public API — called by engine bridge / later layer phases
    # ------------------------------------------------------------------

    def init_terrain(self, grid: list[list[Cell]]) -> None:
        """
        Bake the static terrain base raster from the full grid.
        Also initialises the cell-state raster to match.
        Called once per scenario.
        """
        sz = self._grid_size
        terrain_buf = np.zeros((sz, sz, 3), dtype=np.uint8)
        cell_buf    = np.zeros((sz, sz, 3), dtype=np.uint8)

        for x in range(sz):
            for y in range(sz):
                cell  = grid[x][y]
                color = _terrain_cell_color(cell)
                terrain_buf[y, x] = [color.red(), color.green(), color.blue()]
                cell_buf[y, x]    = [color.red(), color.green(), color.blue()]

        self._terrain_image    = self._numpy_to_qimage(terrain_buf)
        self._cell_rgb         = cell_buf
        self._cell_state_image = self._numpy_to_qimage(cell_buf)

    def update_cell_state(self, dirty_cells: list[tuple[int, int]], grid: list[list[Cell]]) -> None:
        """
        Incrementally repaint only the dirty cells into the cell-state QImage.
        Unburned → terrain color; burning → ignition→peak by burn age;
        burned → ember; defended → neon at 60% opacity blended into terrain.
        """
        if self._cell_rgb is None:
            return

        sz = self._grid_size
        for x, y in dirty_cells:
            if not (0 <= x < sz and 0 <= y < sz):
                continue
            cell  = grid[x][y]
            state = cell.state

            if state == "unburned":
                tc = _terrain_cell_color(cell)
                self._cell_rgb[y, x] = [tc.red(), tc.green(), tc.blue()]
                self._burn_age[x, y] = 0

            elif state == "burning":
                self._burn_age[x, y] = min(self._burn_age[x, y] + 1, _BURN_INTENSITY_CAP)
                t      = self._burn_age[x, y] / _BURN_INTENSITY_CAP
                color  = _lerp_color(Colors.FIRE_IGNITION, Colors.FIRE_PEAK, t)
                self._cell_rgb[y, x] = [color.red(), color.green(), color.blue()]

            elif state == "burned":
                c = Colors.FIRE_EMBER
                self._cell_rgb[y, x] = [c.red(), c.green(), c.blue()]

            elif state == "defended":
                # Blend neon at 60% over the terrain base color
                tc = _terrain_cell_color(cell)
                dn = Colors.DEFEND_NEON
                self._cell_rgb[y, x] = [
                    int(tc.red()   * 0.4 + dn.red()   * 0.6),
                    int(tc.green() * 0.4 + dn.green() * 0.6),
                    int(tc.blue()  * 0.4 + dn.blue()  * 0.6),
                ]

        self._cell_state_image = self._numpy_to_qimage(self._cell_rgb)

    def update_quadtree(self, leaves: list) -> None:
        self._quad_leaves = leaves

    def update_wavefront(self, arrival_times: list) -> None:
        self._arrival_times = arrival_times

    def update_properties(self, properties: list, defended_ids: set, lost_ids: set) -> None:
        self._properties   = properties
        self._defended_ids = defended_ids
        self._lost_ids     = lost_ids

    def update_firebreaks(self, edges: list) -> None:
        self._firebreak_edges = edges

    def enable_dev_mode(self, enabled: bool = True) -> None:
        self._dev_mode = enabled

    # ------------------------------------------------------------------
    # Grid ↔ screen coordinate mapping
    # ------------------------------------------------------------------

    def cell_rect(self, x: int, y: int) -> QRectF:
        """Return the screen-space QRectF for grid cell (x, y)."""
        cw = self.width()  / self._grid_size
        ch = self.height() / self._grid_size
        return QRectF(x * cw, y * ch, cw, ch)

    def screen_to_cell(self, sx: float, sy: float) -> tuple[int, int]:
        cw = self.width()  / self._grid_size
        ch = self.height() / self._grid_size
        return int(sx / cw), int(sy / ch)

    # ------------------------------------------------------------------
    # Paint pipeline
    # ------------------------------------------------------------------

    def paintEvent(self, event) -> None:
        import time
        t0 = time.perf_counter_ns()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing,     False)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # --- Layer 1: terrain base ---
        self._paint_terrain(painter)

        # --- Layer 2: cell-state raster ---
        self._paint_cell_state(painter)

        # Enable antialiasing for all vector layers above
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # --- Layer 3: quad-tree wireframe (G4) ---
        self._paint_quadtree(painter)

        # --- Layer 4: wavefront isochrones (G5) ---
        self._paint_wavefront(painter)

        # --- Layer 5: property markers (G6) ---
        self._paint_properties(painter)

        # --- Layer 6: firebreak lines (G7) ---
        self._paint_firebreaks(painter)

        # --- Layer 7: hover highlight ---
        self._paint_hover(painter)

        painter.end()

        if self._dev_mode:
            dt_ms = (time.perf_counter_ns() - t0) / 1_000_000
            print(f"[canvas] frame {dt_ms:.1f}ms")

    # ------------------------------------------------------------------
    # Individual layer painters
    # (G3–G7 phases will replace these stubs with full implementations)
    # ------------------------------------------------------------------

    def _paint_terrain(self, painter: QPainter) -> None:
        if self._terrain_image is None:
            # No scenario loaded — fill with base background
            painter.fillRect(self.rect(), Colors.BG_BASE)
            return
        # Nearest-neighbor scaling: crisp pixel grid, deliberate choice
        painter.drawImage(
            self.rect(),
            self._terrain_image,
        )

    def _paint_cell_state(self, painter: QPainter) -> None:
        if self._cell_state_image is None:
            return
        painter.drawImage(self.rect(), self._cell_state_image)

    def _paint_quadtree(self, painter: QPainter) -> None:
        if not self._quad_leaves:
            return

        cw = self.width()  / self._grid_size
        ch = self.height() / self._grid_size

        # Inactive-adjacent boxes: structural line at low alpha
        inactive_color = QColor(Colors.LINE_STRUCTURAL)
        inactive_color.setAlphaF(0.25)
        painter.setPen(QPen(inactive_color, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        active_color = QColor(Colors.FIREBREAK_CYAN)
        active_color.setAlphaF(0.55)
        active_pen = QPen(active_color, 1.0)

        for leaf in self._quad_leaves:
            rect = QRectF(leaf.x * cw, leaf.y * ch, leaf.size * cw, leaf.size * ch)
            if getattr(leaf, "is_active", False):
                painter.setPen(active_pen)
            else:
                painter.setPen(QPen(inactive_color, 1.0))
            painter.drawRect(rect)

    def _paint_wavefront(self, painter: QPainter) -> None:
        # Stub — Phase G5 replaces this with marching-squares isochrones
        pass

    def _paint_properties(self, painter: QPainter) -> None:
        if not self._properties:
            return

        cw = self.width()  / self._grid_size
        ch = self.height() / self._grid_size

        for prop in self._properties:
            cx = (prop.x + 0.5) * cw
            cy = (prop.y + 0.5) * ch

            # Size scaled by value, clamped between 6 and 14 px half-extent
            max_val = max((p.value for p in self._properties), default=1.0)
            half = 6 + 8 * (prop.value / max_val)

            if prop.id in self._defended_ids:
                fill  = QColor(Colors.DEFEND_NEON)
                pen   = QPen(fill, 1.5)
            elif prop.id in self._lost_ids:
                fill  = QColor(Colors.FIRE_EMBER)
                fill.setAlphaF(0.6)
                pen   = Qt.PenStyle.NoPen
            else:
                fill  = Qt.BrushStyle.NoBrush
                pen   = QPen(Colors.TEXT_DIM, 1.0)

            # Diamond polygon for all properties (G6 adds hex for high-value)
            path = QPainterPath()
            path.moveTo(cx,         cy - half)
            path.lineTo(cx + half,  cy)
            path.lineTo(cx,         cy + half)
            path.lineTo(cx - half,  cy)
            path.closeSubpath()

            painter.setPen(pen)
            if fill is not Qt.BrushStyle.NoBrush:
                painter.fillPath(path, fill)
            painter.drawPath(path)

    def _paint_firebreaks(self, painter: QPainter) -> None:
        if not self._firebreak_edges:
            return

        cw = self.width()  / self._grid_size
        ch = self.height() / self._grid_size

        pen = QPen(Colors.FIREBREAK_CYAN, 3.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        for x0, y0, x1, y1 in self._firebreak_edges:
            sx0 = (x0 + 0.5) * cw
            sy0 = (y0 + 0.5) * ch
            sx1 = (x1 + 0.5) * cw
            sy1 = (y1 + 0.5) * ch
            painter.drawLine(QRectF(sx0, sy0, 0, 0).topLeft(),
                             QRectF(sx1, sy1, 0, 0).topLeft())

    def _paint_hover(self, painter: QPainter) -> None:
        if self._hover_cell is None:
            return

        x, y = self._hover_cell
        rect = self.cell_rect(x, y)

        highlight = QColor(Colors.TEXT_PRIMARY)
        highlight.setAlphaF(0.15)
        painter.fillRect(rect, highlight)

        outline = QColor(Colors.TEXT_PRIMARY)
        outline.setAlphaF(0.5)
        painter.setPen(QPen(outline, 1.0))
        painter.drawRect(rect)

    # ------------------------------------------------------------------
    # Mouse interaction
    # ------------------------------------------------------------------

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        gx, gy = self.screen_to_cell(pos.x(), pos.y())
        sz = self._grid_size
        if 0 <= gx < sz and 0 <= gy < sz:
            self._hover_cell = (gx, gy)
        else:
            self._hover_cell = None

    def leaveEvent(self, event) -> None:
        self._hover_cell = None

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    def _numpy_to_qimage(rgb: np.ndarray) -> QImage:
        """
        Zero-copy conversion of a (H, W, 3) uint8 numpy array to QImage.
        We use Format_RGB888 which maps directly to packed 24-bit RGB rows.
        A copy is made via .tobytes() to ensure the buffer outlives the array
        reference — required because QImage doesn't own the numpy memory.
        """
        h, w = rgb.shape[:2]
        # Ensure C-contiguous row layout required by QImage
        rgb_c = np.ascontiguousarray(rgb)
        img = QImage(rgb_c.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
        return img.copy()  # detach from numpy buffer lifetime
