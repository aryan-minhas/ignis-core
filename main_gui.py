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
        self._latest_snapshot = snapshot

    @Slot()
    def process_latest_snapshot(self) -> None:
        """Pulled by the canvas render clock via AutoConnection."""
        if getattr(self, '_latest_snapshot', None) is None:
            return
        snapshot = self._latest_snapshot
        self._latest_snapshot = None
        sz = self._engine.size
        all_coords = [(x, y) for x in range(sz) for y in range(sz)]
        self._canvas.update_cell_state(all_coords, snapshot.grid)
        self._canvas.update_quadtree(snapshot.active_quad_leaves)
        self._canvas.update_wavefront(snapshot.grid)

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

        self._tl_over.update_data(snapshot.tick, snapshot.tick * 0.4)
        self._right_panel.update_metrics(
            snapshot.total_value_saved, snapshot.total_burned_pct, snapshot.is_burnout
        )
        self._sparkline.push_data(
            snapshot.total_value_saved, snapshot.total_burned_pct
        )
        if snapshot.wind:
            self._telemetry.update_wind(snapshot.wind.direction_deg, snapshot.wind.speed)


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
    canvas.before_paint.connect(listener.process_latest_snapshot)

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
            canvas.before_paint.disconnect(listener.process_latest_snapshot)
        except Exception:
            pass
            
        worker, thread = setup_worker(engine)
        window.attach_worker(worker, thread)
        
        listener = EngineListener(engine, canvas, tl_over, right_panel, sparkline, log_panel, telemetry_panel)
        worker.tick_ready.connect(listener.on_tick_ready)
        worker.snapshot_ready.connect(listener.on_snapshot_ready)
        canvas.before_paint.connect(listener.process_latest_snapshot)
        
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
