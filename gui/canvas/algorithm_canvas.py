"""
AlgorithmCanvas — layered raster + vector compositing surface.

Composes five layer objects (G3–G7). Each layer owns its own state and
animation logic; this class is purely the orchestrator that calls them
in z-order inside paintEvent and forwards public update calls.

Layer z-order (bottom → top):
  1. Terrain base raster   — TerrainLayer (static QImage)
  2. Cell-state raster     — TerrainLayer (incremental QImage)
  3. Fire glow overlay     — TerrainLayer (PulseTween bloom)
  4. Quad-tree wireframe   — QuadtreeLayer (OutBack snap tweens)
  5. Wavefront isochrones  — WavefrontLayer (marching squares)
  6. Property markers      — PropertyLayer (pulse + confirm tweens)
  7. Firebreak lines       — FirebreakLayer (draw-on OutCubic tween)
  8. Hover highlight       — inline (cursor feedback)
"""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from gui.canvas.terrain_layer   import TerrainLayer
from gui.canvas.quadtree_layer  import QuadtreeLayer
from gui.canvas.wavefront_layer import WavefrontLayer
from gui.canvas.property_layer  import PropertyLayer
from gui.canvas.firebreak_layer import FirebreakLayer


class AlgorithmCanvas(QWidget):
    """
    The central rendering surface. All layer state is stored here;
    paintEvent composites everything at 60fps driven by the render clock.
    """

    def __init__(self, grid_size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        
        from PySide6.QtWidgets import QSizePolicy
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._grid_size = grid_size

        # Last snapshot grid reference — needed by property layer threat check
        self._last_grid: list | None = None

        # Composed layer objects
        self._terrain   = TerrainLayer(grid_size)
        self._quadtree  = QuadtreeLayer(grid_size)
        self._wavefront = WavefrontLayer(grid_size)
        self._property  = PropertyLayer(grid_size)
        self._firebreak = FirebreakLayer(grid_size)

        # Hover state
        self._hover_cell: tuple[int, int] | None = None

        # Frame timing — used to compute dt for animation ticks
        self._last_paint_time = time.perf_counter()

        # Render clock — drives repaints at ~60fps
        self._render_clock = QTimer(self)
        self._render_clock.setInterval(16)
        self._render_clock.timeout.connect(self._on_render_clock)
        self._render_clock.start()

    before_paint = Signal()

    def _on_render_clock(self) -> None:
        """Emits before_paint so EngineListener can throttle and process snapshots, then triggers repaint."""
        self.before_paint.emit()
        self.update()

        # Dev mode — prints frame time to console
        self._dev_mode = False

    # ------------------------------------------------------------------
    # Public API — called by EngineListener on the UI thread
    # ------------------------------------------------------------------

    def init_terrain(self, grid: list) -> None:
        """Bake the static terrain raster. Called once per scenario."""
        self._terrain.init(grid)
        self._last_grid = grid

    def set_dirty_cells(self, dirty_cells: list, grid: list, prev_tick: int, curr_tick: int) -> None:
        self._terrain.set_dirty_cells(dirty_cells, grid, prev_tick, curr_tick)
        self._last_grid = grid

    def set_render_alpha(self, alpha: float) -> None:
        self._render_alpha = alpha

    def update_quadtree(self, leaves: list) -> None:
        self._quadtree.update(leaves)

    def update_wavefront(self, grid: list) -> None:
        self._wavefront.update(grid)

    def update_properties(self, properties: list, defended_ids: set,
                          lost_ids: set) -> None:
        self._property.update(
            properties, defended_ids, lost_ids, self._last_grid
        )

    def update_firebreaks(self, edges: list) -> None:
        self._firebreak.update(edges)

    def enable_dev_mode(self, enabled: bool = True) -> None:
        self._dev_mode = enabled

    # ------------------------------------------------------------------
    # Grid ↔ screen helpers
    # ------------------------------------------------------------------

    def cell_rect(self, x: int, y: int) -> QRectF:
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
        now = time.perf_counter()
        dt  = min(now - self._last_paint_time, 0.1)
        self._last_paint_time = now

        # Advance all animation state
        self._terrain.tick(dt)
        self._quadtree.tick(dt)
        self._wavefront.tick(dt)
        self._property.tick(dt)
        self._firebreak.tick(dt)

        w, h = self.width(), self.height()
        painter = QPainter(self)
        if not painter.isActive():
            return

        try:
            # Raster layers — no antialiasing (crisp pixel grid)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing,     False)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

            alpha = getattr(self, '_render_alpha', 1.0)
            
            # Layers 1–2: terrain + cell-state rasters
            self._terrain.paint_base(painter, w, h, alpha)

            # Layer 3: fire glow (on top of raster, before vector layers)
            self._terrain.paint_fire_glow(painter, w, h, alpha)

            # Enable antialiasing for all vector layers
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

            # Layer 4: quad-tree wireframe
            self._quadtree.paint(painter, w, h)

            # Layer 5: wavefront isochrones
            self._wavefront.paint(painter, w, h)

            # Layer 6: property markers
            self._property.paint(painter, w, h)

            # Layer 7: firebreak lines
            self._firebreak.paint(painter, w, h)

            # Layer 8: hover highlight
            self._paint_hover(painter)

        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"[AlgorithmCanvas] Exception during paintEvent: {e}")
        finally:
            painter.end()

        if self._dev_mode:
            elapsed_ms = (time.perf_counter() - now) * 1000
            if not hasattr(self, '_frame_times'):
                self._frame_times = []
                self._last_fps_print = now
            
            self._frame_times.append(elapsed_ms)
            if now - self._last_fps_print >= 1.0:
                avg_ms = sum(self._frame_times) / len(self._frame_times)
                print(f"[canvas] avg frame time: {avg_ms:.1f}ms ({len(self._frame_times)} fps)")
                self._frame_times.clear()
                self._last_fps_print = now

    def _paint_hover(self, painter: QPainter) -> None:
        if self._hover_cell is None:
            return
        x, y  = self._hover_cell
        rect  = self.cell_rect(x, y)
        fill  = QColor(255, 255, 255, 30)
        edge  = QColor(255, 255, 255, 120)
        painter.fillRect(rect, fill)
        painter.setPen(QPen(edge, 1.0))
        painter.drawRect(rect)

        # Cell info readout — shown in top-left corner of the canvas
        if self._last_grid:
            sz = self._grid_size
            if 0 <= x < sz and 0 <= y < sz:
                cell = self._last_grid[x][y]
                from gui.design_tokens import Colors, Fonts
                t_str = f"{cell.arrival_time:.1f}" if cell.arrival_time else "—"
                info  = (f"({x},{y})  fuel={cell.fuel_load:.2f}"
                         f"  elev={cell.elevation:.2f}  t={t_str}")
                painter.setFont(Fonts.mono(10))
                painter.setPen(Colors.TEXT_DIM)
                painter.drawText(6, self.height() - 6, info)

    # ------------------------------------------------------------------
    # Mouse
    # ------------------------------------------------------------------

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        gx, gy = self.screen_to_cell(pos.x(), pos.y())
        sz = self._grid_size
        self._hover_cell = (gx, gy) if (0 <= gx < sz and 0 <= gy < sz) else None

    def leaveEvent(self, event) -> None:
        self._hover_cell = None
