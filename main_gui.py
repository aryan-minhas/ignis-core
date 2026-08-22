"""
Entry point for the IgnisCore GUI.

Run as:
    python main_gui.py

Or from the project root:
    python -m gui.main_gui   (not recommended — use main_gui.py directly)

Threading setup happens here, not inside MainWindow, so the window class
stays ignorant of the engine. The engine and worker are wired up here,
then handed to the window via attach_worker().
"""

from __future__ import annotations

import sys

# High-DPI flags must be set before QApplication is constructed
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

# Enable per-monitor high-DPI scaling (Qt 6 default, but explicit is clearer)
QApplication.setAttribute(Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)
QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps,   True)


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("IgnisCore")
    app.setOrganizationName("IgnisCore")

    # Load bundled fonts before any widget creates a QFont
    from gui.design_tokens import Fonts
    Fonts.load_all()

    # Apply global stylesheet for the base window background so the
    # OS-drawn portions of the window frame match the app palette
    from gui.design_tokens import Colors
    bg = Colors.BG_BASE.name()
    app.setStyleSheet(f"QMainWindow, QWidget {{ background-color: {bg}; }}")

    from gui.main_window import MainWindow
    window = MainWindow()
    window.show()

    # --- SimulationWorker wiring (Phase G12) ---
    # The worker and thread are created here and handed to the window.
    # At G1 the engine hasn't been integrated yet, so we create a
    # placeholder thread reference so closeEvent works safely.
    #
    # G12 will replace the two lines below with the real worker setup:
    #   engine = SimulationEngine(size=80, seed=42, budget=5_000_000,
    #                             resource_budget_per_turn=3)
    #   worker, thread = setup_worker(engine)
    #   window.attach_worker(worker, thread)
    window.attach_worker(None, None)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
