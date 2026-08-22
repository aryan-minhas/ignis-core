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

    G13 fills in the actual animated line-by-line logic here; at G1 this
    is a structural stub that reserves the hook and holds the overlay in
    the right z-order without interfering with resize events.
    """

    _BOOT_LINES = [
        "IGNISCORE ENGINE v1.0",
        "INITIALIZING TERRAIN MODEL...",
        "GRAPH: NODES LOADED",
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

        from PySide6.QtWidgets import QLabel, QVBoxLayout
        from PySide6.QtCore import QPropertyAnimation
        from gui.design_tokens import Motion

        self._labels: list[QLabel] = []
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.setContentsMargins(Spacing.XL * 2, Spacing.XL * 2, 0, 0)
        layout.setSpacing(Spacing.SM)

        for line in self._BOOT_LINES:
            lbl = QLabel(line, self)
            lbl.setFont(Fonts.mono(13))
            palette = lbl.palette()
            palette.setColor(lbl.foregroundRole(), Colors.TEXT_PRIMARY)
            lbl.setPalette(palette)
            lbl.setVisible(False)
            layout.addWidget(lbl)
            self._labels.append(lbl)

        # Chain single-shot timers to reveal each line in sequence
        self._schedule_lines()

    def _schedule_lines(self) -> None:
        from gui.design_tokens import Motion
        from PySide6.QtCore import QPropertyAnimation
        from PySide6.QtWidgets import QGraphicsOpacityEffect
        delay = 200  # ms before first line
        stagger = 280

        self._line_anims = []

        def reveal(index: int) -> None:
            if index < len(self._labels):
                lbl = self._labels[index]
                lbl.setVisible(True)
                effect = QGraphicsOpacityEffect(lbl)
                lbl.setGraphicsEffect(effect)
                anim = QPropertyAnimation(effect, b"opacity", lbl)
                anim.setDuration(Motion.BOOT_LINE_IN.duration_ms)
                anim.setEasingCurve(Motion.BOOT_LINE_IN.easing)
                anim.setStartValue(0.0)
                anim.setEndValue(1.0)
                anim.start()
                self._line_anims.append(anim)

        for i in range(len(self._labels)):
            QTimer.singleShot(delay + i * stagger, lambda idx=i: reveal(idx))

        # Schedule fade-out after all lines have appeared
        total_duration = delay + len(self._labels) * stagger + 600
        QTimer.singleShot(total_duration, self._fade_out)

    def _fade_out(self) -> None:
        from PySide6.QtCore import QPropertyAnimation
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)

        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(500)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.finished.connect(self.deleteLater)
        anim.start()
        self._anim = anim  # keep reference alive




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

    # ------------------------------------------------------------------
    # Resize — keep all floating panels glued to their intended corners
    # ------------------------------------------------------------------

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
        central = self.centralWidget()
        if central is None:
            return

        w = central.width()
        h = central.height()
        sidebar_w = 280

        # Sidebar — pinned right edge, full height (G9)
        if self._sidebar is not None:
            sidebar_actual_w = self._sidebar.width()
            self._sidebar.setGeometry(w - sidebar_actual_w, 0, sidebar_actual_w, h)

        # Metrics overlay — top-right corner, above sidebar (G10)
        if self._metrics is not None:
            mw = self._metrics.width()
            mh = self._metrics.height()
            self._metrics.setGeometry(w - mw - Spacing.MD, Spacing.MD, mw, mh)

        # Decision log — bottom, full width minus sidebar (G11)
        if self._decision_log is not None:
            log_h = self._decision_log.height()
            log_w = w - (sidebar_w if self._sidebar else 0)
            self._decision_log.setGeometry(0, h - log_h, log_w, log_h)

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
