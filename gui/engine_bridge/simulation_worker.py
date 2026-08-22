"""
SimulationWorker — runs engine.step() on a dedicated QThread.

The UI thread never calls engine code directly. Controls (play/pause/step/
speed) talk to the worker exclusively via signals. The worker emits
tick_ready and snapshot_ready back to the UI thread via AutoConnection
(which resolves to QueuedConnection when the receiver is a QObject on a
different thread).

Setup pattern (in main_gui.py via setup_worker()):
    worker = SimulationWorker(engine)
    thread = QThread()
    worker.moveToThread(thread)
    thread.started.connect(worker.on_thread_started)
    thread.start()
    # connect worker.tick_ready / snapshot_ready to EngineListener slots
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from igniscore.simulation import SimulationEngine, StateSnapshot, TickResult


class SimulationWorker(QObject):

    tick_ready     = Signal(object)   # TickResult
    snapshot_ready = Signal(object)   # StateSnapshot

    # Control signals — emitted by UI thread, handled on worker thread
    start_requested  = Signal()
    pause_requested  = Signal()
    stop_requested   = Signal()
    step_requested   = Signal()
    speed_changed    = Signal(int)    # new interval in ms
    shutdown_requested = Signal()     # clean shutdown

    def __init__(self, engine: SimulationEngine) -> None:
        super().__init__()
        self._engine  = engine
        self._timer   = None     # created on the worker thread in on_thread_started
        self._running = False

        # Wire control signals to internal slots here, before moveToThread.
        # Because both the worker and the signals are on the same object,
        # these connections work correctly regardless of thread. AutoConnection
        # will dispatch as DirectConnection since receiver == sender object.
        self.start_requested.connect(self._on_start)
        self.pause_requested.connect(self._on_pause)
        self.stop_requested.connect(self._on_stop)
        self.step_requested.connect(self._on_step)
        self.speed_changed.connect(self._on_speed_changed)
        self.shutdown_requested.connect(self._on_shutdown)

    # ------------------------------------------------------------------
    # Thread lifecycle
    # ------------------------------------------------------------------

    @Slot()
    def on_thread_started(self) -> None:
        """
        Called when QThread emits started — runs on the worker thread.
        Create the tick timer here so its timeout fires on the worker thread.
        """
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self.run_tick)

        # Emit the initial snapshot so the canvas has terrain+state before
        # the first tick fires
        snap = self._engine.get_state_snapshot()
        self.snapshot_ready.emit(snap)

    # ------------------------------------------------------------------
    # Core tick — the ONLY place engine.step() is ever called
    # ------------------------------------------------------------------

    @Slot()
    def run_tick(self) -> None:
        """
        Called by the timer on the worker thread. Never invoke from the
        UI thread — doing so would call engine.step() on the UI thread.
        """
        if not self._running:
            return

        result   = self._engine.step()
        snapshot = self._engine.get_state_snapshot()

        self.tick_ready.emit(result)
        self.snapshot_ready.emit(snapshot)

        # Auto-pause when every cell has burned
        total = self._engine.size ** 2
        burned = sum(
            1
            for x in range(self._engine.size)
            for y in range(self._engine.size)
            if self._engine.grid[x][y].state in ("burning", "burned")
        )
        if burned >= total:
            self._on_pause()

    # ------------------------------------------------------------------
    # Control slots — always called on the worker thread via AutoConnection
    # ------------------------------------------------------------------

    @Slot()
    def _on_start(self) -> None:
        if self._timer and not self._running:
            self._running = True
            self._timer.start()

    @Slot()
    def _on_pause(self) -> None:
        self._running = False
        if self._timer:
            self._timer.stop()

    @Slot()
    def _on_stop(self) -> None:
        self._running = False
        if self._timer:
            self._timer.stop()

    @Slot()
    def _on_step(self) -> None:
        """Single manual step regardless of running state."""
        # Temporarily set running so run_tick doesn't early-exit
        was_running   = self._running
        self._running = True
        self.run_tick()
        self._running = was_running

    @Slot(int)
    def _on_speed_changed(self, interval_ms: int) -> None:
        if self._timer:
            self._timer.setInterval(max(50, interval_ms))

    @Slot()
    def _on_shutdown(self) -> None:
        """Clean shutdown invoked from the main thread before exit."""
        self._running = False
        if self._timer:
            self._timer.stop()
        if self.thread():
            self.thread().quit()


def setup_worker(engine: SimulationEngine) -> tuple[SimulationWorker, QThread]:
    """
    Factory: create worker + thread, move worker to thread, wire lifecycle.
    Caller must:
      1. Connect worker.tick_ready / snapshot_ready to EngineListener slots.
      2. Call thread.start() after all signal connections are established.
      3. On close: thread.quit(); thread.wait().
    """
    worker = SimulationWorker(engine)
    thread = QThread()
    worker.moveToThread(thread)
    thread.started.connect(worker.on_thread_started)
    return worker, thread
