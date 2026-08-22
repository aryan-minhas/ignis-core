"""
Entry point for the IgnisCore GUI.

Run as:
    python main_gui.py

Threading rule: engine.step() only ever runs inside
SimulationWorker.run_tick() on the worker thread. The UI thread never
calls engine code after thread.start().

Worker → UI signal dispatch: EngineListener is a QObject that lives on
the main thread. AutoConnection to its @Slot methods resolves to a
QueuedConnection across threads, guaranteeing slots run on the UI event
loop. Plain Python callables lack thread affinity, so QueuedConnection
with them silently falls back to direct calls on the worker thread —
this was the root cause of the QObject::setParent crash.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QObject, QTimer, Slot
from PySide6.QtWidgets import QApplication

# Qt6 enables high-DPI scaling automatically — no attribute flags needed


class EngineListener(QObject):
    """
    QObject receiver that lives on the main (UI) thread.
    Slots connected to SimulationWorker signals are dispatched here
    via AutoConnection, which resolves to QueuedConnection across threads.
    All widget/layout mutations are therefore safe.
    """

    def __init__(
        self,
        engine,
        canvas,
        tl_over,
        right_panel,
        sparkline,
        log_panel,
        telemetry_panel,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._engine    = engine
        self._canvas    = canvas
        self._tl_over     = tl_over
        self._right_panel = right_panel
        self._sparkline   = sparkline
        self._log_panel   = log_panel
        self._telemetry   = telemetry_panel
        self._defended_ids: set = set()
        self._lost_ids:     set = set()

        self._prev_snapshot = None
        self._curr_snapshot = None
        self._prev_time = 0.0
        self._curr_time = 0.0
        self._curr_dirty_cells:    list[tuple[int, int]] = []
        self._last_known_state:    list[list[str]] | None = None

    @Slot(object)
    def on_tick_ready(self, result) -> None:
        """Dispatched on the UI thread via AutoConnection queued call."""
        self._log_panel.append_entries(result.decisions_log)
        for entry in result.decisions_log:
            print(f"[DECISION] {entry}")
        self._sparkline.update()

    @Slot(object)
    def on_snapshot_ready(self, snapshot) -> None:
        """Store the latest snapshot (throttling intermediate frames)."""
        import time
        now = time.perf_counter()
        old_curr = self._curr_snapshot
        self._prev_snapshot, self._prev_time = self._curr_snapshot, self._curr_time
        self._curr_snapshot, self._curr_time = snapshot, now

        if self._last_known_state is None:
            self._curr_dirty_cells = []
        else:
            sz = self._engine.size
            self._curr_dirty_cells = [
                (x, y)
                for x in range(sz) for y in range(sz)
                if self._last_known_state[x][y] != snapshot.grid[x][y].state
            ]
            
        sz = self._engine.size
        self._last_known_state = [
            [snapshot.grid[x][y].state for y in range(sz)]
            for x in range(sz)
        ]
        
        if self._prev_snapshot is None:
            # bootstrap: nothing to interpolate from yet, apply directly once
            self._apply_frame(snapshot, self._curr_dirty_cells, alpha=1.0, prev=None, is_new_snapshot=True)
        else:
            self._apply_frame(snapshot, self._curr_dirty_cells, alpha=0.0, prev=self._prev_snapshot, is_new_snapshot=True)
            
        self._sparkline.push_data(
            snapshot.total_value_saved, snapshot.total_burned_pct
        )

    @Slot()
    def process_render_frame(self) -> None:
        """Pulled by the canvas render clock via AutoConnection."""
        if self._curr_snapshot is None or self._prev_snapshot is None:
            return
        import time
        now = time.perf_counter()
        duration = max(self._curr_time - self._prev_time, 1e-3)
        alpha = min(max((now - self._curr_time) / duration, 0.0), 1.0)
        self._apply_frame(self._curr_snapshot, self._curr_dirty_cells, alpha, self._prev_snapshot, is_new_snapshot=False)

    def _apply_frame(self, snapshot, dirty_cells, alpha, prev, is_new_snapshot: bool = False) -> None:
        import time
        t0 = time.perf_counter()
        
        if is_new_snapshot:
            prev_tick = prev.tick if prev else snapshot.tick
            self._canvas.set_dirty_cells(dirty_cells, snapshot.grid, prev_tick, snapshot.tick)
            
            t1 = time.perf_counter()
            self._canvas.update_quadtree(snapshot.active_quad_leaves)
            
            t2 = time.perf_counter()
            self._canvas.update_wavefront(snapshot.grid)
            
            t3 = time.perf_counter()
            for prop in snapshot.properties:
                cell = snapshot.grid[prop.x][prop.y]
                if cell.state == "defended":
                    self._defended_ids.add(prop.id)
                elif cell.state in ("burning", "burned"):
                    if prop.id not in self._defended_ids:
                        self._lost_ids.add(prop.id)

            self._canvas.update_properties(
                snapshot.properties, self._defended_ids, self._lost_ids
            )

            if snapshot.wind:
                self._telemetry.update_wind(snapshot.wind.direction_deg)
                
            t4 = time.perf_counter()
        else:
            # Not a new snapshot, so only terrain alpha changes (handled by set_render_alpha)
            t1 = t2 = t3 = t4 = time.perf_counter()
                
            # Unrelated fix from Phase 6: Use engine worker's actual speed or default, we'll just keep the 0.4 fix if convenient.
            # Assuming we can just leave it as snapshot.tick * 0.4 for now or pass actual dt.
            
        self._canvas.set_render_alpha(alpha)
        
        prev_saved  = prev.total_value_saved  if prev else snapshot.total_value_saved
        prev_burned = prev.total_burned_pct   if prev else snapshot.total_burned_pct
        tw_saved  = prev_saved  + (snapshot.total_value_saved - prev_saved)  * alpha
        tw_burned = prev_burned + (snapshot.total_burned_pct  - prev_burned) * alpha
        self._right_panel.update_metrics(tw_saved, tw_burned, snapshot.is_burnout)
        
        self._tl_over.update_data(snapshot.tick, snapshot.tick * 0.4)
        
        t5 = time.perf_counter()
        
        if not hasattr(self, '_timing_accum'):
            self._timing_accum = [0.0, 0.0, 0.0, 0.0, 0.0]
            self._timing_count = 0
            self._last_timing_print = t0
            
        self._timing_accum[0] += (t1 - t0)
        self._timing_accum[1] += (t2 - t1)
        self._timing_accum[2] += (t3 - t2)
        self._timing_accum[3] += (t4 - t3)
        self._timing_accum[4] += (t5 - t4)
        self._timing_count += 1
        
        if t0 - self._last_timing_print >= 1.0:
            avg = [v / self._timing_count * 1000 for v in self._timing_accum]
            print(f"[apply_frame] {self._timing_count} frames: terrain={avg[0]:.2f}ms, quadtree={avg[1]:.2f}ms, wavefront={avg[2]:.2f}ms, prop/fb={avg[3]:.2f}ms, tween={avg[4]:.2f}ms")
            self._timing_accum = [0.0, 0.0, 0.0, 0.0, 0.0]
            self._timing_count = 0
            self._last_timing_print = t0


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("IgnisCore")
    app.setOrganizationName("IgnisCore")

    from gui.design_tokens import Fonts, Colors, Spacing
    Fonts.load_all()

    bg = Colors.BG_BASE.name()
    app.setStyleSheet(f"QMainWindow, QWidget {{ background-color: {bg}; }}")

    # --- Engine ---
    from igniscore.simulation import SimulationEngine
    engine = SimulationEngine(
        size=80, seed=42, budget=5_000_000, resource_budget_per_turn=3
    )

    # --- Main window + canvas ---
    from gui.main_window import MainWindow
    window = MainWindow()
    canvas = window.canvas()
    canvas.init_terrain(engine.grid)

    # --- Panels ---
    from gui.panels.sidebar         import RightControlPanel
    from gui.panels.metrics_overlay import TopLeftOverlay, SparklinePanel
    from gui.panels.decision_log    import DecisionLog
    from gui.panels.telemetry_panel import TelemetryPanel

    right_panel = RightControlPanel(canvas)
    tl_over   = TopLeftOverlay(canvas)
    sparkline = SparklinePanel(canvas)
    log_panel = DecisionLog(canvas)
    telemetry_panel = TelemetryPanel(canvas, canvas)

    window.set_right_panel(right_panel)
    window.set_decision_log(log_panel)
    window.set_tl_overlay(tl_over)
    window.set_sparkline(sparkline)
    window.set_telemetry_panel(telemetry_panel)

    # --- SimulationWorker on its own QThread ---
    from gui.engine_bridge.simulation_worker import setup_worker
    worker, thread = setup_worker(engine)
    window.attach_worker(worker, thread)

    # --- EngineListener lives on the main thread ---
    # AutoConnection to its @Slot methods resolves to QueuedConnection
    # because the listener's thread affinity != worker's thread.
    listener = EngineListener(engine, canvas, tl_over, right_panel, sparkline, log_panel, telemetry_panel)
    worker.tick_ready.connect(listener.on_tick_ready)
    worker.snapshot_ready.connect(listener.on_snapshot_ready)
    canvas.before_paint.connect(listener.process_render_frame)

    # --- RightControlPanel → worker (signal-to-signal, safe from UI thread) ---
    right_panel.play_clicked.connect(worker.start_requested)
    right_panel.pause_clicked.connect(worker.pause_requested)
    right_panel.speed_changed.connect(worker.speed_changed)

    def restart_simulation(new_seed: int, auto_start: bool = False) -> None:
        nonlocal engine, worker, thread, listener
        
        if thread and thread.isRunning():
            worker.shutdown_requested.emit()
            thread.wait(5000)
            
        budget = right_panel._budget_slider.value() * 100_000
        rpt = right_panel._rpt_spin.value()
        engine = SimulationEngine(
            size=80, seed=new_seed, budget=budget, resource_budget_per_turn=rpt
        )
        
        while log_panel._entries_layout.count() > 1:
            item = log_panel._entries_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        log_panel._entry_count = 0
                
        tl_over.update_data(0, 0.0)
        right_panel.update_metrics(0.0, 0.0, False)
        
        if auto_start:
            right_panel._btn_state = "running"
            right_panel._start_stop_btn.setText("Stop")
            right_panel._start_stop_btn.setStyleSheet(f"background: {Colors.FIRE_PEAK.name()}; color: white; border: none;")
        else:
            right_panel._btn_state = "initial"
            right_panel._start_stop_btn.setText("Start")
            right_panel._start_stop_btn.setStyleSheet("")
            
        sparkline._value_history.clear()
        sparkline._burned_history.clear()
        sparkline.update()
        
        canvas.init_terrain(engine.grid)
        canvas.update()
        
        try:
            right_panel.play_clicked.disconnect(worker.start_requested)
            right_panel.pause_clicked.disconnect(worker.pause_requested)
            right_panel.speed_changed.disconnect(worker.speed_changed)
            canvas.before_paint.disconnect(listener.process_render_frame)
        except Exception:
            pass
            
        worker, thread = setup_worker(engine)
        window.attach_worker(worker, thread)
        
        listener = EngineListener(engine, canvas, tl_over, right_panel, sparkline, log_panel, telemetry_panel)
        worker.tick_ready.connect(listener.on_tick_ready)
        worker.snapshot_ready.connect(listener.on_snapshot_ready)
        canvas.before_paint.connect(listener.process_render_frame)
        
        right_panel.play_clicked.connect(worker.start_requested)
        right_panel.pause_clicked.connect(worker.pause_requested)
        right_panel.speed_changed.connect(worker.speed_changed)
        
        thread.start()
        if auto_start:
            worker.start_requested.emit()

    right_panel.restart_clicked.connect(lambda seed: restart_simulation(seed, auto_start=True))
    right_panel.regen_btn.clicked.connect(lambda: restart_simulation(right_panel.seed, auto_start=False))

    # --- Layout panels after window has a real size ---
    def do_initial_layout() -> None:
        for widget in (right_panel, tl_over, sparkline, log_panel, telemetry_panel):
            widget.show()
            widget.raise_()
        window._reposition_panels()
        canvas.update()

    window.show()
    QTimer.singleShot(80, do_initial_layout)

    # Start worker last — after all signal connections are in place
    thread.start()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
