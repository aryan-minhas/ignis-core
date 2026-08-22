"""
Entry point for the IgnisCore GUI.

Run as:
    python main_gui.py

All worker→UI signal connections explicitly use QueuedConnection so
the slots are always dispatched on the UI thread's event loop, regardless
of whether the receiver is a QObject or a plain Python callable.

Threading rule: engine.step() only ever runs inside
SimulationWorker.run_tick() on the worker thread. The UI thread never
calls engine code after thread.start().
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

# Qt6 enables high-DPI scaling automatically — no attribute flags needed


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("IgnisCore")
    app.setOrganizationName("IgnisCore")

    from gui.design_tokens import Fonts, Colors, Spacing
    Fonts.load_all()

    bg = Colors.BG_BASE.name()
    app.setStyleSheet(f"QMainWindow, QWidget {{ background-color: {bg}; }}")

    # --- Build engine on the main thread before handing it to the worker ---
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
    from gui.panels.sidebar         import Sidebar
    from gui.panels.metrics_overlay import TopLeftOverlay, TopRightOverlay, SparklinePanel
    from gui.panels.decision_log    import DecisionLog

    sidebar   = Sidebar(canvas)
    tl_over   = TopLeftOverlay(canvas)
    tr_over   = TopRightOverlay(canvas)
    sparkline = SparklinePanel(canvas)
    log_panel = DecisionLog(canvas)

    window.set_sidebar(sidebar)
    window.set_metrics(tr_over)
    window.set_decision_log(log_panel)

    # --- SimulationWorker on its own QThread ---
    from gui.engine_bridge.simulation_worker import setup_worker
    worker, thread = setup_worker(engine)
    window.attach_worker(worker, thread)

    # Mutable UI state (only touched on the UI thread, in the queued slots below)
    defended_ids: set = set()
    lost_ids:     set = set()

    # ------------------------------------------------------------------
    # Worker signal receivers — MUST use Qt.ConnectionType.QueuedConnection
    # because the receivers are plain Python callables (not QObjects).
    # Without this, AutoConnection calls them directly on the worker thread,
    # causing cross-thread widget creation / reparenting crashes.
    # ------------------------------------------------------------------

    def on_tick_ready(result) -> None:
        """Runs on the UI thread (queued). Forwards log entries to panel."""
        log_panel.append_entries(result.decisions_log)
        sparkline.update()

    def on_snapshot_ready(snapshot) -> None:
        """Runs on the UI thread (queued). Updates all visual state."""
        nonlocal defended_ids, lost_ids

        # Build full dirty-cell list from the snapshot grid
        sz = engine.size
        all_coords = [(x, y) for x in range(sz) for y in range(sz)]
        canvas.update_cell_state(all_coords, snapshot.grid)
        canvas.update_quadtree(snapshot.active_quad_leaves)

        for prop in snapshot.properties:
            cell = snapshot.grid[prop.x][prop.y]
            if cell.state == "defended":
                defended_ids.add(prop.id)
            elif cell.state in ("burning", "burned"):
                if prop.id not in defended_ids:
                    lost_ids.add(prop.id)
        canvas.update_properties(snapshot.properties, defended_ids, lost_ids)

        # Overlays
        tl_over.update_data(snapshot.tick, snapshot.tick * 0.4)
        tr_over.update_data(snapshot.total_value_saved, snapshot.total_burned_pct)
        sparkline.push_data(snapshot.total_value_saved, snapshot.total_burned_pct)

    # QueuedConnection forces dispatch on UI thread's event loop
    _Q = Qt.ConnectionType.QueuedConnection
    worker.tick_ready.connect(on_tick_ready,       _Q)
    worker.snapshot_ready.connect(on_snapshot_ready, _Q)

    # --- Sidebar → worker signal wiring (all direct signals, UI thread only) ---
    sidebar.play_clicked.connect(worker.start_requested)
    sidebar.pause_clicked.connect(worker.pause_requested)
    sidebar.step_clicked.connect(worker.step_requested)
    sidebar.speed_changed.connect(worker.speed_changed)

    # --- Initial panel layout after window has rendered ---
    def do_initial_layout() -> None:
        w = canvas.width()
        h = canvas.height()
        sw = sidebar.width()

        tl_over.move(Spacing.MD, Spacing.MD)

        sl_w = max(w - sw, 200)
        sparkline.setFixedWidth(sl_w)
        log_panel.setFixedWidth(sl_w)

        log_h = log_panel.height()
        sl_h  = sparkline.height()
        sparkline.move(0, h - sl_h - log_h)
        log_panel.move(0, h - log_h)

        for widget in (sidebar, tl_over, tr_over, sparkline, log_panel):
            widget.show()
            widget.raise_()

        # Kick the render clock so the canvas starts painting immediately
        canvas.update()

    window.show()
    QTimer.singleShot(80, do_initial_layout)

    # Start the worker thread last — after all signal connections are established
    thread.start()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
