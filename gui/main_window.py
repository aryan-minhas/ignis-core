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
    Translucent full-window overlay that plays the terminal-style boot
    sequence. Fades out after the last boot line, then deletes itself.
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

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(parent.rect())

        self._line_opacities = [0.0] * len(self._BOOT_LINES)
        self._global_opacity = 1.0

        import time
        self._start_time = time.perf_counter()

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self.update)
        self._timer.start()

    def paintEvent(self, event) -> None:
        import time
        from PySide6.QtGui import QPainter, QColor
        from PySide6.QtCore import QRectF
        
        now = time.perf_counter()
        elapsed = (now - self._start_time) * 1000

        delay = 200
        stagger = 150
        from gui.design_tokens import Motion
        fade_duration = Motion.BOOT_LINE_IN.duration_ms

        for i in range(len(self._BOOT_LINES)):
            start = delay + i * stagger
            if elapsed < start:
                self._line_opacities[i] = 0.0
            elif elapsed > start + fade_duration:
                self._line_opacities[i] = 1.0
            else:
                self._line_opacities[i] = (elapsed - start) / fade_duration

        fade_out_start = delay + len(self._BOOT_LINES) * stagger + 400
        fade_out_duration = 500

        if elapsed > fade_out_start:
            if elapsed > fade_out_start + fade_out_duration:
                self._global_opacity = 0.0
                self._timer.stop()
                self.deleteLater()
                return
            else:
                self._global_opacity = 1.0 - ((elapsed - fade_out_start) / fade_out_duration)

        p = QPainter(self)
        if not p.isActive():
            return
            
        try:
            p.setOpacity(self._global_opacity)
            p.fillRect(self.rect(), Colors.BG_BASE)

            p.setFont(Fonts.mono(13))
            y_offset = Spacing.XL * 2

            for i, line in enumerate(self._BOOT_LINES):
                op = self._line_opacities[i]
                if op > 0:
                    c = QColor(Colors.TEXT_PRIMARY)
                    c.setAlphaF(op)
                    p.setPen(c)
                    p.drawText(QRectF(Spacing.XL * 2, y_offset, self.width(), 30), Qt.AlignmentFlag.AlignLeft, line)
                y_offset += 30 + Spacing.SM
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
        self._sidebar      = None   # Phase G9
        self._metrics      = None   # Phase G10
        self._decision_log = None   # Phase G11
        self._tl_over      = None
        self._sparkline    = None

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

    def set_sidebar(self, sidebar: QWidget) -> None:
        self._sidebar = sidebar
        self._reposition_panels()

    def set_metrics(self, metrics: QWidget) -> None:
        self._metrics = metrics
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

    # ------------------------------------------------------------------
    # Resize — keep all floating panels glued to their intended corners
    # ------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._reposition_panels()

    def resizeEvent(self, event) -> None:
        if event is not None:
            super().resizeEvent(event)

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
        sidebar_w = 0

        # Metrics overlay — top-right corner
        metrics_bottom = 0
        if self._metrics is not None:
            mw = self._metrics.width()
            mh = self._metrics.height()
            self._metrics.setGeometry(w - mw - Spacing.MD, Spacing.MD, max(0, mw), max(0, mh))
            metrics_bottom = self._metrics.y() + mh

        # Top-left overlay
        if self._tl_over is not None:
            self._tl_over.setGeometry(Spacing.MD, Spacing.MD, max(0, self._tl_over.width()), max(0, self._tl_over.height()))

        # Sidebar — right edge, below metrics
        if self._sidebar is not None:
            sidebar_actual_w = self._sidebar.width()
            sidebar_w = sidebar_actual_w
            sidebar_y = metrics_bottom + Spacing.MD if metrics_bottom > 0 else Spacing.MD
            self._sidebar.setGeometry(w - sidebar_actual_w - Spacing.MD, sidebar_y, max(0, sidebar_actual_w), max(0, h - sidebar_y - Spacing.MD))

        # Decision log — bottom, full width minus sidebar
        log_h = 0
        if self._decision_log is not None:
            log_h = self._decision_log.height()
            log_w = w - sidebar_w - (Spacing.MD * 3 if sidebar_w > 0 else Spacing.MD * 2)
            self._decision_log.setGeometry(Spacing.MD, h - log_h - Spacing.MD, max(0, log_w), max(0, log_h))

        # Sparkline — immediately above the decision log
        if self._sparkline is not None:
            sw = w - sidebar_w - (Spacing.MD * 3 if sidebar_w > 0 else Spacing.MD * 2)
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
