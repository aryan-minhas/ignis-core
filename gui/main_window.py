"""
Application shell — QMainWindow, layout scaffolding, boot sequence hook,
and clean shutdown logic for the worker thread.

Layout philosophy: AlgorithmCanvas is the central widget and fills the
entire window. All panels (sidebar, log, metrics overlays) float on top of
it via resizeEvent-driven absolute positioning, not alongside it in a
splitter. The canvas is always behind everything — it *is* the window.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

from gui.canvas.algorithm_canvas import AlgorithmCanvas
from gui.design_tokens import Colors, Fonts, Spacing

# Default grid size used until the engine bridge configures a real scenario
_DEFAULT_GRID_SIZE = 80

# Minimum size below which floating panels visually collide — documented
# constraint, not a silent cap. Users are informed via the window's minimumSize.
MIN_WIDTH  = 1280
MIN_HEIGHT = 800


class BootOverlay(QWidget):
    """
    Cinematic two-stage startup sequence.
    Stage 1: Progress bar loading.
    Stage 2: Centered terminal boot sequence.
    Stage 3: Fade out to reveal map.
    """

    _BOOT_LINES = [
        "IGNISCORE ENGINE v1.0",
        "INITIALIZING TERRAIN MODEL...",
        "GRAPH: 6400 NODES LOADED",
        "DIJKSTRA WAVEFRONT: READY",
        "QUADTREE PARTITION: READY",
        "KNAPSACK ALLOCATOR: READY",
        "FIREFIGHTER SOLVER: READY",
        "SIMULATION READY",
    ]

    from PySide6.QtCore import Property
    def get_opacity(self) -> float:
        return self._global_opacity
        
    def set_opacity(self, value: float) -> None:
        self._global_opacity = value
        self.update()
        
    overlayOpacity = Property(float, get_opacity, set_opacity)

    def get_intro_opacity(self) -> float:
        return self._intro_opacity
        
    def set_intro_opacity(self, value: float) -> None:
        self._intro_opacity = value
        self.update()
        
    introOpacity = Property(float, get_intro_opacity, set_intro_opacity)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        # Block mouse events from reaching UI underneath
        self.setGeometry(parent.rect())

        self._state = 0
        self._global_opacity = 1.0
        self._intro_opacity = 0.0
        self._fading = False

        import time, random
        self._start_time = time.perf_counter()
        self._stage2_start = 0.0

        # Pre-generate faint terrain background
        self._bg_grid_size = 40
        self._bg_cells = []
        for x in range(self._bg_grid_size):
            for y in range(self._bg_grid_size):
                if random.random() < 0.15: # 15% filled
                    self._bg_cells.append((x, y))

        from PySide6.QtGui import QPainterPath
        self._topo_paths = []
        for _ in range(6):
            path = QPainterPath()
            start_y = random.uniform(0.1, 0.9)
            path.moveTo(0, start_y)
            path.cubicTo(
                random.uniform(0.2, 0.4), start_y + random.uniform(-0.3, 0.3),
                random.uniform(0.6, 0.8), start_y + random.uniform(-0.3, 0.3),
                1.0, start_y + random.uniform(-0.2, 0.2)
            )
            self._topo_paths.append(path)

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

        # Start the intro fade-in
        from PySide6.QtCore import QPropertyAnimation
        self._intro_anim = QPropertyAnimation(self, b"introOpacity")
        self._intro_anim.setDuration(3500)
        self._intro_anim.setStartValue(0.0)
        self._intro_anim.setEndValue(1.0)
        self._intro_anim.finished.connect(self._start_loading)
        self._intro_anim.start()

    def _start_loading(self) -> None:
        import time
        self._state = 1
        self._start_time = time.perf_counter()

    def _on_tick(self) -> None:
        if self._state < 3:
            self.raise_() # Force overlay to top, blocking panels raised by main_gui
        self.update()
        
    def _on_fade_finished(self) -> None:
        self._timer.stop()
        self.deleteLater()

    def paintEvent(self, event) -> None:
        import time
        from PySide6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics
        from PySide6.QtCore import QRectF, Qt, QPropertyAnimation
        from gui.design_tokens import Motion
        
        now = time.perf_counter()
        elapsed = (now - self._start_time) * 1000

        p = QPainter(self)
        if not p.isActive():
            return
            
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            
            w, h = self.width(), self.height()
            scale = max(1.0, w / 1280.0)

            # Global Base Background (blocks the UI underneath at all times)
            p.fillRect(self.rect(), Colors.BG_BASE)
            
            p.save()
            # Apply fade opacity for the overlay contents
            if self._state == 0:
                p.setOpacity(self._intro_opacity)
            else:
                p.setOpacity(self._global_opacity)
                
            # Draw the darker overlay background
            p.fillRect(self.rect(), QColor("#060B08"))
            
            cell_w = w / self._bg_grid_size
            cell_h = h / self._bg_grid_size
            
            # Grid cells and lines
            p.setPen(QPen(QColor("#0A140F"), 1, Qt.PenStyle.SolidLine))
            p.setBrush(QColor("#0A140F"))
            for i in range(self._bg_grid_size + 1):
                p.drawLine(int(i * cell_w), 0, int(i * cell_w), h)
                p.drawLine(0, int(i * cell_h), w, int(i * cell_h))
                
            for cx, cy in self._bg_cells:
                p.drawRect(QRectF(cx * cell_w, cy * cell_h, cell_w, cell_h))
                
            # Topography lines
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(34, 232, 255, 30), 1))
            from PySide6.QtGui import QTransform
            t = QTransform()
            t.scale(w, h)
            for norm_path in self._topo_paths:
                p.drawPath(t.map(norm_path))
                
            p.restore()

            if self._state == 1:
                # Stage 1: Loading Bar
                duration = 2800 # 2.8s to load (well-paced)
                progress = min(1.0, elapsed / duration)
                
                # Title: IGNIS (Inter font, massive, letter spacing)
                font_title = Fonts.ui(int(60 * scale), weight=QFont.Weight.Bold)
                font_title.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 15 * scale)
                p.setFont(font_title)
                p.setPen(QColor(255, 255, 255))
                title_y = h/2 - int(40 * scale)
                p.drawText(QRectF(0, title_y - int(60 * scale), w, int(80 * scale)), Qt.AlignmentFlag.AlignCenter, "IGNIS")
                
                # Subtitle: WILDFIRE PROPAGATION & TERRAIN INTELLIGENCE
                font_sub = Fonts.ui(int(14 * scale), weight=QFont.Weight.Medium)
                font_sub.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2 * scale)
                p.setFont(font_sub)
                p.setPen(Colors.TEXT_DIM)
                p.drawText(QRectF(0, title_y + int(10 * scale), w, int(30 * scale)), Qt.AlignmentFlag.AlignCenter, "WILDFIRE PROPAGATION & TERRAIN INTELLIGENCE")

                # New Solid + Dot Matrix Loading Bar
                bar_w = int(400 * scale)
                bar_h = int(18 * scale)
                
                bx = w/2 - bar_w/2
                by = title_y + int(60 * scale)
                
                # Draw Bracket Outlines [ ]
                bracket_w = int(8 * scale)
                bracket_color = Colors.TEXT_PRIMARY
                p.setPen(QPen(bracket_color, max(2, int(3*scale))))
                
                # Left bracket [
                p.drawLine(int(bx - bracket_w), int(by), int(bx - bracket_w), int(by + bar_h))
                p.drawLine(int(bx - bracket_w), int(by), int(bx - bracket_w + bracket_w), int(by))
                p.drawLine(int(bx - bracket_w), int(by + bar_h), int(bx - bracket_w + bracket_w), int(by + bar_h))
                
                # Right bracket ]
                rx = bx + bar_w + bracket_w
                p.drawLine(int(rx), int(by), int(rx), int(by + bar_h))
                p.drawLine(int(rx), int(by), int(rx - bracket_w), int(by))
                p.drawLine(int(rx), int(by + bar_h), int(rx - bracket_w), int(by + bar_h))
                
                # Active Solid Fill
                active_w = int(bar_w * progress)
                if active_w > 0:
                    p.fillRect(QRectF(bx, by, active_w, bar_h), bracket_color)
                    
                # Inactive Dot Pattern (Checkerboard)
                if progress < 1.0:
                    dot_size = max(1, int(2 * scale))
                    dot_spacing = max(2, int(5 * scale))
                    
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(bracket_color))
                    
                    num_cols = int(bar_w / dot_spacing) + 1
                    num_rows = int(bar_h / dot_spacing) + 1
                    
                    for col in range(num_cols):
                        dot_x = bx + col * dot_spacing
                        if dot_x < bx + active_w:
                            continue
                        if dot_x + dot_size > bx + bar_w:
                            continue
                            
                        for row in range(num_rows):
                            dot_y = by + row * dot_spacing
                            if dot_y + dot_size > by + bar_h:
                                continue
                                
                            if (col + row) % 2 == 0:
                                p.drawRect(QRectF(dot_x, dot_y, dot_size, dot_size))

                if progress >= 1.0:
                    if self._stage2_start == 0.0:
                        self._stage2_start = elapsed + 300 # Wait 300ms before switching
                    elif elapsed > self._stage2_start:
                        self._state = 2
                        self._stage2_start = elapsed

            elif self._state >= 2:
                # Stage 2: Centered Terminal Boot Sequence
                # (Background is already drawn globally)
                
                stage2_elapsed = elapsed - self._stage2_start
                stagger = 150
                fade_duration = Motion.BOOT_LINE_IN.duration_ms
                
                font_size = int(14 * scale)
                line_height = int(30 * scale)
                total_height = len(self._BOOT_LINES) * line_height
                y_offset = h/2 - total_height/2

                # Must use JetBrains Mono for terminal text
                p.setFont(Fonts.mono(font_size))
                
                all_done = True
                for i, line in enumerate(self._BOOT_LINES):
                    start = i * stagger
                    op = 0.0
                    if stage2_elapsed > start + fade_duration:
                        op = 1.0
                    elif stage2_elapsed > start:
                        op = (stage2_elapsed - start) / fade_duration
                        all_done = False
                    else:
                        all_done = False
                        
                    if op > 0:
                        c = QColor(Colors.TEXT_PRIMARY)
                        c.setAlphaF(op)
                        p.setPen(c)
                        p.drawText(QRectF(0, y_offset, w, line_height), Qt.AlignmentFlag.AlignCenter, line)
                    
                    y_offset += line_height

                if all_done and not self._fading:
                    self._fading = True
                    self._state = 3
                    
                    self._anim = QPropertyAnimation(self, b"overlayOpacity")
                    self._anim.setDuration(800) # Smooth 800ms reveal
                    self._anim.setStartValue(1.0)
                    self._anim.setEndValue(0.0)
                    self._anim.finished.connect(self._on_fade_finished)
                    self._anim.start()

        finally:
            p.end()





class MainWindow(QMainWindow):

    def __init__(self) -> None:
        super().__init__()

        self._worker = None
        self._worker_thread = None

        self._setup_window()
        self._build_layout()
        self._play_boot_sequence()

    # ------------------------------------------------------------------
    # Window setup
    # ------------------------------------------------------------------

    def _setup_window(self) -> None:
        self.setWindowTitle("IgnisCore — Wildfire Propagation & Triage Engine")
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)

        # Dark window background so OS chrome area matches the app palette
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, Colors.BG_BASE)
        self.setPalette(palette)
        self.setAutoFillBackground(True)

        # Start at a comfortable default size
        self.resize(1440, 900)

    # ------------------------------------------------------------------
    # Layout — canvas fills center, floating panels layered on top via
    # resizeEvent geometry updates (see G9, G10, G11 for panel classes)
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        self._canvas = AlgorithmCanvas(_DEFAULT_GRID_SIZE, self)
        self.setCentralWidget(self._canvas)

        # Floating panel references — set by each panel phase when it
        # attaches itself. resizeEvent keeps their geometry in sync.
        self._right_panel  = None
        self._decision_log = None   # Phase G11
        self._tl_over      = None
        self._sparkline    = None
        self._telemetry_panel = None

    def _play_boot_sequence(self) -> None:
        """Reserve the hook — G13 populates real animation; stub plays now."""
        self._boot_overlay = BootOverlay(self._canvas)
        self._boot_overlay.raise_()
        self._boot_overlay.show()

    # ------------------------------------------------------------------
    # Worker thread registration (called by main_gui.py after setup)
    # ------------------------------------------------------------------

    def attach_worker(self, worker, thread) -> None:
        """
        Store references to the SimulationWorker and its QThread so
        closeEvent can perform a clean joined shutdown.
        """
        self._worker = worker
        self._worker_thread = thread

    # ------------------------------------------------------------------
    # Canvas / panel accessors for later phases
    # ------------------------------------------------------------------

    def canvas(self) -> QWidget:
        return self._canvas

    def set_canvas(self, canvas: QWidget) -> None:
        """Phase G2 calls this to swap in the real AlgorithmCanvas."""
        self._canvas = canvas
        self.setCentralWidget(canvas)
        # Re-parent any existing floating panels
        self.resizeEvent(None)

    def set_right_panel(self, panel: QWidget) -> None:
        self._right_panel = panel
        self._reposition_panels()

    def set_decision_log(self, log: QWidget) -> None:
        self._decision_log = log
        self._reposition_panels()

    def set_tl_overlay(self, tl_over: QWidget) -> None:
        self._tl_over = tl_over
        self._reposition_panels()

    def set_sparkline(self, sparkline: QWidget) -> None:
        self._sparkline = sparkline
        self._reposition_panels()

    def set_telemetry_panel(self, panel: QWidget) -> None:
        self._telemetry_panel = panel
        self._reposition_panels()

    # ------------------------------------------------------------------
    # Resize — keep all floating panels glued to their intended corners
    # ------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._reposition_panels()

    def resizeEvent(self, event) -> None:
        if self._canvas is not None:
            self._canvas.setGeometry(self.rect())
            
        base_width = 1280.0
        scale = max(1.0, min(self.width() / base_width, 1.35))
        
        if self._right_panel and hasattr(self._right_panel, "set_ui_scale"):
            self._right_panel.set_ui_scale(scale)
        if self._decision_log and hasattr(self._decision_log, "set_ui_scale"):
            self._decision_log.set_ui_scale(scale)
        if self._sparkline and hasattr(self._sparkline, "set_ui_scale"):
            self._sparkline.set_ui_scale(scale)
        if self._tl_over and hasattr(self._tl_over, "set_ui_scale"):
            self._tl_over.set_ui_scale(scale)
        if self._telemetry_panel and hasattr(self._telemetry_panel, "set_ui_scale"):
            self._telemetry_panel.set_ui_scale(scale)

        w = self.centralWidget().width()  if self.centralWidget() else self.width()
        h = self.centralWidget().height() if self.centralWidget() else self.height()

        # Boot overlay always tracks the canvas rect
        if hasattr(self, "_boot_overlay") and self._boot_overlay is not None:
            try:
                self._boot_overlay.setGeometry(0, 0, w, h)
            except RuntimeError:
                # overlay was deleted after its fade-out animation
                self._boot_overlay = None

        self._reposition_panels()

    def _reposition_panels(self) -> None:
        """
        Absolute-position every floating panel relative to the central widget.
        Called on every resize so panels track window size changes.
        Panels are children of centralWidget(), not of MainWindow, so their
        coordinates are already in central-widget space.
        """
        if not self.isVisible():
            return

        central = self.centralWidget()
        if central is None:
            return

        w = central.width()
        h = central.height()
        panel_w = 0

        # Top-left overlay
        if self._tl_over is not None:
            self._tl_over.setGeometry(Spacing.MD, Spacing.MD, max(0, self._tl_over.width()), max(0, self._tl_over.height()))

        # Right Control Panel — right edge
        if self._right_panel is not None:
            panel_w = self._right_panel.width()
            panel_h = self._right_panel.height()
            self._right_panel.setGeometry(w - panel_w, Spacing.MD, max(0, panel_w), max(0, panel_h))

        # Decision log — bottom, full width minus right panel
        log_h = 0
        if self._decision_log is not None:
            log_h = self._decision_log.height()
            log_w = w - panel_w - (Spacing.MD * 3 if panel_w > 0 else Spacing.MD * 2)
            self._decision_log.setGeometry(Spacing.MD, h - log_h - Spacing.MD, max(0, log_w), max(0, log_h))

        # Telemetry Panel — bottom right of the gap
        if self._telemetry_panel is not None:
            tw = panel_w if panel_w > 0 else 260
            tx = w - tw
            ty = h - log_h - Spacing.MD
            self._telemetry_panel.setGeometry(tx, ty, max(0, tw), max(0, log_h))

        # Sparkline — immediately above the decision log
        if self._sparkline is not None:
            sw = w - panel_w - (Spacing.MD * 3 if panel_w > 0 else Spacing.MD * 2)
            sh = self._sparkline.height()
            sy = h - log_h - sh - Spacing.MD * 2
            self._sparkline.setGeometry(Spacing.MD, sy, max(0, sw), max(0, sh))

    # ------------------------------------------------------------------
    # Shutdown — signal worker to stop and wait for the thread to exit
    # before the process tears down. Prevents QThread orphan warnings.
    # ------------------------------------------------------------------

    def closeEvent(self, event) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            # Emit shutdown_requested to the worker thread. It will stop its internal
            # timer cleanly, then call quit() on its own thread.
            if self._worker is not None and hasattr(self._worker, "shutdown_requested"):
                self._worker.shutdown_requested.emit()
            else:
                self._worker_thread.quit()

            finished = self._worker_thread.wait(5000)  # 5-second grace period
            if not finished:
                print("[MainWindow] WARNING: worker thread did not exit cleanly in 5s")

        event.accept()
