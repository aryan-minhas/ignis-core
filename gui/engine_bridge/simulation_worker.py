"""
SimulationWorker — runs engine.step() on a dedicated QThread.

The UI thread never calls engine code directly. Controls (play/pause/step/
speed) talk to the worker exclusively via signals. The worker emits
tick_ready and snapshot_ready back to the UI thread via queued connections.

Setup pattern (in main_gui.py):
    worker = SimulationWorker(engine)
    thread = QThread()
    worker.moveToThread(thread)
    thread.started.connect(worker.on_thread_started)
    thread.start()
    # wire worker signals to canvas/panel slots here
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from igniscore.simulation import SimulationEngine, StateSnapshot, TickResult


class SimulationWorker(QObject):

    tick_ready     = Signal(object)   # TickResult
    snapshot_ready = Signal(object)   # StateSnapshot

    # Control signals sent from the UI thread
    start_requested  = Signal()
    pause_requested  = Signal()
    stop_requested   = Signal()
    step_requested   = Signal()
    speed_changed    = Signal(int)    # new interval in ms

    def __init__(self, engine: SimulationEngine) -> None:
        super().__init__()
        self._engine  = engine
        self._timer   = None          # created on the worker thread in on_thread_started
        self._running = False

    # ------------------------------------------------------------------
    # Thread lifecycle — called when QThread emits started
    # ------------------------------------------------------------------

    @Slot()
    def on_thread_started(self) -> None:
        """
        Create the tick timer here, on the worker thread, so its timeout
        fires on the worker thread rather than the main thread. Never
        construct the timer in __init__ which runs on the main thread.
        """
        self._timer = QTimer(self)
        self._timer.setInterval(400)    # default tick rate: 400ms
        self._timer.timeout.connect(self.run_tick)

        # Wire control signals to slots now that we're on the right thread
        self.start_requested.connect(self._on_start)
        self.pause_requested.connect(self._on_pause)
        self.stop_requested.connect(self._on_stop)
        self.step_requested.connect(self._on_step)
        self.speed_changed.connect(self._on_speed_changed)

        # Emit initial snapshot so the canvas has data before first tick
        snap = self._engine.get_state_snapshot()
        self.snapshot_ready.emit(snap)

    # ------------------------------------------------------------------
    # Core tick — the only place engine.step() is ever called
    # ------------------------------------------------------------------

    @Slot()
    def run_tick(self) -> None:
        """
        Called by the timer on the worker thread. Runs one engine step,
        then emits both signals. Must never be invoked from the UI thread.
        """
        if not self._running:
            return

        result   = self._engine.step()
        snapshot = self._engine.get_state_snapshot()

        self.tick_ready.emit(result)
        self.snapshot_ready.emit(snapshot)

        # Auto-stop when the entire grid has burned or simulation is done
        burned_count = sum(
            1
            for x in range(self._engine.size)
            for y in range(self._engine.size)
            if self._engine.grid[x][y].state in ("burning", "burned")
        )
        if burned_count == self._engine.size ** 2:
            self._on_pause()

    # ------------------------------------------------------------------
    # Control slots — wired from UI signals, run on the worker thread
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
        """Advance exactly one tick regardless of running state."""
        self.run_tick()

    @Slot(int)
    def _on_speed_changed(self, interval_ms: int) -> None:
        if self._timer:
            self._timer.setInterval(max(50, interval_ms))


def setup_worker(engine: SimulationEngine) -> tuple[SimulationWorker, QThread]:
    """
    Create and return a (worker, thread) pair. Caller is responsible for
    wiring the worker's output signals to canvas/panel slots and calling
    thread.start(). On window close, call thread.quit(); thread.wait().
    """
    worker = SimulationWorker(engine)
    thread = QThread()
    worker.moveToThread(thread)
    thread.started.connect(worker.on_thread_started)
    return worker, thread
