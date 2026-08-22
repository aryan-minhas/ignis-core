import sys
import os

sys.path.insert(0, os.path.abspath('.'))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from gui.main_window import MainWindow
from gui.design_tokens import Fonts

def grab_screenshots():
    app = QApplication(sys.argv)
    Fonts.load_all()
    
    from igniscore.simulation import SimulationEngine
    engine = SimulationEngine(size=80, seed=42, budget=5_000_000, resource_budget_per_turn=3)
    
    window = MainWindow()
    canvas = window.canvas()
    canvas.init_terrain(engine.grid)
    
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
    window.set_tl_overlay(tl_over)
    window.set_sparkline(sparkline)
    
    window.resize(1920, 1080)
    window.show()
    
    from main_gui import EngineListener
    listener = EngineListener(engine, canvas, tl_over, tr_over, sparkline, log_panel)
    
    # Send an initial snapshot manually to populate 0.0%
    snap = engine.get_state_snapshot()
    listener.on_snapshot_ready(snap)
    
    def take_tick_0():
        pixmap = window._metrics.grab()
        artifact_dir = "C:/Users/aryan/.gemini/antigravity-ide/brain/b3689f14-1aca-4158-b2e1-09074c273498"
        pixmap.save(f"{artifact_dir}/tick_0.png")
        print("Saved tick_0.png")
        
        # Now run some steps
        for _ in range(15):
            res = engine.step()
            listener.on_tick_ready(res)
            
        snap = engine.get_state_snapshot()
        listener.on_snapshot_ready(snap)
        window.repaint()
        
        QTimer.singleShot(500, take_mid_run)
        
    def take_mid_run():
        pixmap = window._metrics.grab()
        artifact_dir = "C:/Users/aryan/.gemini/antigravity-ide/brain/b3689f14-1aca-4158-b2e1-09074c273498"
        pixmap.save(f"{artifact_dir}/mid_run.png")
        print("Saved mid_run.png")
        app.quit()
        
    QTimer.singleShot(1000, take_tick_0)
    sys.exit(app.exec())

if __name__ == "__main__":
    grab_screenshots()
