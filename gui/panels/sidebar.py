"""
Control sidebar — collapsible right panel, translucent bg.panel fill,
animates via maximumWidth to avoid snap. All controls forward their
changes to SimulationWorker exclusively via signals.

Default state shows only playback controls. Scenario and resource
sections are collapsible sub-headers.
"""

from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gui.design_tokens import Colors, Fonts, Motion, Radii, Spacing

_EXPANDED_WIDTH  = 280
_COLLAPSED_WIDTH = 48   # icon rail width


_BASE_QSS = f"""
/* Sidebar frame */
QFrame#sidebar {{
    background-color: rgba(17, 21, 28, 185);
    border-left: 1px solid {Colors.LINE_STRUCTURAL.name()};
}}

/* Section headers */
QPushButton#section_header {{
    background: transparent;
    color: {Colors.TEXT_DIM.name()};
    border: none;
    text-align: left;
    padding: {Spacing.SM}px {Spacing.MD}px;
    font-size: 10px;
    letter-spacing: 1px;
}}
QPushButton#section_header:hover {{
    color: {Colors.TEXT_PRIMARY.name()};
}}

/* Primary action buttons */
QPushButton#action_btn {{
    background: rgba(27, 39, 51, 220);
    color: {Colors.TEXT_PRIMARY.name()};
    border: 1px solid {Colors.LINE_STRUCTURAL.name()};
    border-radius: {Radii.SM}px;
    padding: {Spacing.SM}px {Spacing.MD}px;
    min-height: 32px;
}}
QPushButton#action_btn:hover {{
    border-color: {Colors.FIREBREAK_CYAN.name()};
    color: {Colors.FIREBREAK_CYAN.name()};
}}
QPushButton#action_btn:pressed {{
    background: rgba(34, 232, 255, 30);
}}
QPushButton#action_btn:checked {{
    background: rgba(34, 232, 255, 40);
    border-color: {Colors.FIREBREAK_CYAN.name()};
    color: {Colors.FIREBREAK_CYAN.name()};
}}

/* Sliders */
QSlider::groove:horizontal {{
    height: 3px;
    background: {Colors.LINE_STRUCTURAL.name()};
    border-radius: 1px;
}}
QSlider::handle:horizontal {{
    background: {Colors.FIREBREAK_CYAN.name()};
    border: none;
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 6px;
}}
QSlider::sub-page:horizontal {{
    background: {Colors.FIREBREAK_CYAN.name()};
    border-radius: 1px;
}}

/* Labels */
QLabel {{
    color: {Colors.TEXT_DIM.name()};
    background: transparent;
}}
QLabel#value_label {{
    color: {Colors.TEXT_PRIMARY.name()};
}}

/* SpinBox */
QSpinBox {{
    background: rgba(27, 39, 51, 200);
    color: {Colors.TEXT_PRIMARY.name()};
    border: 1px solid {Colors.LINE_STRUCTURAL.name()};
    border-radius: {Radii.SM}px;
    padding: 4px 8px;
}}
"""


def _label(text: str, font: QFont | None = None) -> QLabel:
    lbl = QLabel(text)
    lbl.setFont(font or Fonts.ui(10))
    return lbl


def _section_btn(title: str) -> QPushButton:
    btn = QPushButton(f"▸  {title.upper()}")
    btn.setObjectName("section_header")
    btn.setCheckable(True)
    btn.setChecked(True)
    btn.setFont(Fonts.ui(9, QFont.Weight.Bold))
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def _divider() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    p = line.palette()
    p.setColor(QPalette.ColorRole.WindowText, Colors.LINE_STRUCTURAL)
    line.setPalette(p)
    return line


class CollapsibleSection(QWidget):
    """A toggle-header + collapsible content area."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header = _section_btn(title)
        self._header.toggled.connect(self._on_toggle)
        layout.addWidget(self._header)

        self._content = QWidget()
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(Spacing.MD, Spacing.SM, Spacing.MD, Spacing.SM)
        self._content_layout.setSpacing(Spacing.SM)
        layout.addWidget(self._content)

    def add_widget(self, widget: QWidget) -> None:
        self._content_layout.addWidget(widget)

    def _on_toggle(self, checked: bool) -> None:
        self._content.setVisible(checked)
        arrow = "▾" if checked else "▸"
        self._header.setText(f"{arrow}  {self._header.text()[3:]}")


class RightControlPanel(QFrame):
    """
    Unified right control panel containing metrics and commands.
    Collapses vertically.
    """

    play_clicked    = Signal()
    pause_clicked   = Signal()
    restart_clicked = Signal(int)   # seed
    speed_changed   = Signal(int)
    budget_changed  = Signal(float)
    rpt_changed     = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(_EXPANDED_WIDTH)
        self.setStyleSheet(_BASE_QSS)

        self._expanded = True
        self._anim = None
        self._btn_state = "initial" # initial, running, burnout

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # =================================================================
        # HEADER (Always Visible)
        # =================================================================
        self._header = QWidget()
        self._header.setStyleSheet(f"QWidget {{ background-color: {Colors.BG_PANEL.name()}; }}")
        hl = QVBoxLayout(self._header)
        hl.setContentsMargins(Spacing.LG, Spacing.LG, Spacing.LG, Spacing.SM)
        hl.setSpacing(Spacing.SM)

        # Metrics
        self._val_saved_title = _label("VALUE SAVED", Fonts.mono(9))
        self._val_saved_value = _label("$0", Fonts.mono(22, QFont.Weight.Bold))
        self._val_saved_value.setStyleSheet(f"color: {Colors.DEFEND_NEON.name()};")
        
        self._div = _divider()
        
        self._cells_burned_title = _label("CELLS BURNED", Fonts.mono(9))
        self._cells_burned_value = _label("0.0 %", Fonts.mono(22, QFont.Weight.Bold))
        self._cells_burned_value.setStyleSheet(f"color: {Colors.FIRE_PEAK.name()};")

        hl.addWidget(self._val_saved_title)
        hl.addWidget(self._val_saved_value)
        hl.addWidget(self._div)
        hl.addWidget(self._cells_burned_title)
        hl.addWidget(self._cells_burned_value)
        hl.addSpacing(Spacing.MD)

        # Start/Stop Button
        self._start_stop_btn = QPushButton("Start")
        self._start_stop_btn.setObjectName("action_btn")
        self._start_stop_btn.setFont(Fonts.mono(12, QFont.Weight.Bold))
        self._start_stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_stop_btn.clicked.connect(self._on_start_stop)
        hl.addWidget(self._start_stop_btn)

        # Collapse toggle bar
        self._collapse_btn = QPushButton("v")
        self._collapse_btn.setObjectName("section_header")
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.setFixedHeight(24)
        self._collapse_btn.clicked.connect(self.toggle_collapse)
        # Center align the v
        self._collapse_btn.setStyleSheet(f"QPushButton#section_header {{ text-align: center; color: {Colors.TEXT_DIM.name()}; border: none; background: transparent; }} QPushButton#section_header:hover {{ color: {Colors.TEXT_PRIMARY.name()}; }}")
        hl.addWidget(self._collapse_btn)

        root.addWidget(self._header)

        # =================================================================
        # BODY (Collapsible)
        # =================================================================
        self._body = QWidget()
        bl = QVBoxLayout(self._body)
        bl.setContentsMargins(Spacing.LG, Spacing.SM, Spacing.LG, Spacing.LG)
        bl.setSpacing(Spacing.LG)

        # --- Speed ---
        speed_sec = QVBoxLayout()
        speed_sec.setSpacing(Spacing.SM)
        speed_row = QWidget()
        sr_layout = QHBoxLayout(speed_row)
        sr_layout.setContentsMargins(0, 0, 0, 0)
        self._speed_label = QLabel("400ms")
        self._speed_label.setObjectName("value_label")
        self._speed_label.setFont(Fonts.mono(11))
        self._speed_slider = QSlider(Qt.Orientation.Horizontal)
        self._speed_slider.setRange(50, 1500)
        self._speed_slider.setValue(400)
        self._speed_slider.valueChanged.connect(self._on_speed_changed)
        sr_layout.addWidget(_label("SPEED", Fonts.ui(9, QFont.Weight.Bold)))
        sr_layout.addWidget(self._speed_slider)
        sr_layout.addWidget(self._speed_label)
        speed_sec.addWidget(speed_row)
        bl.addLayout(speed_sec)

        # --- Scenario ---
        scenario_sec = QVBoxLayout()
        scenario_sec.setSpacing(Spacing.SM)
        scenario_sec.addWidget(_label("SCENARIO", Fonts.ui(9, QFont.Weight.Bold)))
        
        seed_row = QWidget()
        seed_l   = QHBoxLayout(seed_row)
        seed_l.setContentsMargins(0, 0, 0, 0)
        self._seed_spin = QSpinBox()
        self._seed_spin.setRange(0, 99999)
        self._seed_spin.setValue(42)
        self._seed_spin.setFont(Fonts.mono(11))
        seed_l.addWidget(_label("Seed"))
        seed_l.addWidget(self._seed_spin)
        scenario_sec.addWidget(seed_row)

        self._regen_btn = QPushButton("↺  Regenerate")
        self._regen_btn.setObjectName("action_btn")
        self._regen_btn.setFont(Fonts.ui(11))
        self._regen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        scenario_sec.addWidget(self._regen_btn)
        bl.addLayout(scenario_sec)

        # --- Resources ---
        res_sec = QVBoxLayout()
        res_sec.setSpacing(Spacing.SM)
        res_sec.addWidget(_label("RESOURCES", Fonts.ui(9, QFont.Weight.Bold)))

        budget_row = QWidget()
        br_layout  = QHBoxLayout(budget_row)
        br_layout.setContentsMargins(0, 0, 0, 0)
        self._budget_label  = QLabel("$5,000,000")
        self._budget_label.setObjectName("value_label")
        self._budget_label.setFont(Fonts.mono(11))
        self._budget_slider = QSlider(Qt.Orientation.Horizontal)
        self._budget_slider.setRange(1, 100)
        self._budget_slider.setValue(50)
        self._budget_slider.valueChanged.connect(self._on_budget_changed)
        br_layout.addWidget(_label("Budget"))
        br_layout.addWidget(self._budget_slider)
        res_sec.addWidget(budget_row)
        res_sec.addWidget(self._budget_label)

        rpt_row = QWidget()
        rpt_l   = QHBoxLayout(rpt_row)
        rpt_l.setContentsMargins(0, 0, 0, 0)
        self._rpt_spin = QSpinBox()
        self._rpt_spin.setRange(1, 10)
        self._rpt_spin.setValue(3)
        self._rpt_spin.setFont(Fonts.mono(11))
        self._rpt_spin.valueChanged.connect(self.rpt_changed)
        rpt_l.addWidget(_label("Res/turn"))
        rpt_l.addWidget(self._rpt_spin)
        res_sec.addWidget(rpt_row)
        bl.addLayout(res_sec)

        bl.addStretch()

        # Version stamp
        ver = _label("IGNISCORE v1.0", Fonts.mono(9))
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.addWidget(ver)

        root.addWidget(self._body)
        
        # Save full body height hint for animation
        self._body.setMaximumHeight(16777215)
        self._body_full_height = self._body.sizeHint().height()

    def update_metrics(self, value_saved: float, burned_pct: float, is_burnout: bool = False) -> None:
        if is_burnout:
            self._val_saved_title.setText("VALUE SAVED")
            
            # Use rich text to make the value green but slightly smaller than normal (normal is 22px)
            # Then add the burnout text below it in normal dim text.
            text = (
                f"<span style='color: {Colors.DEFEND_NEON.name()}; font-size: 16px; font-weight: bold;'>"
                f"${value_saved:,.0f}</span><br><br>"
                f"<span style='color: {Colors.TEXT_DIM.name()};'>"
                f"BURNOUT REACHED<br>"
                f"{burned_pct:.1f}% burned<br>"
                f"Simulation complete.</span>"
            )
            self._val_saved_value.setText(text)
            self._val_saved_value.setFont(Fonts.mono(11))
            self._val_saved_value.setStyleSheet(f"color: {Colors.TEXT_DIM.name()};")
            
            self._div.hide()
            self._cells_burned_title.hide()
            self._cells_burned_value.hide()
            
            if self._btn_state == "running":
                self._btn_state = "burnout"
                self._start_stop_btn.setText("Start")
                self._start_stop_btn.setStyleSheet("")
        else:
            self._val_saved_title.setText("VALUE SAVED")
            self._val_saved_value.setText(f"${value_saved:,.0f}")
            self._val_saved_value.setFont(Fonts.mono(22, QFont.Weight.Bold))
            self._val_saved_value.setStyleSheet(f"color: {Colors.DEFEND_NEON.name()};")
            
            self._div.show()
            self._cells_burned_title.show()
            self._cells_burned_value.setText(f"{burned_pct:.1f} %")
            self._cells_burned_value.show()

    def set_ui_scale(self, scale: float) -> None:
        self._val_saved_title.setFont(Fonts.mono(int(9 * scale)))
        self._val_saved_value.setFont(Fonts.mono(int(22 * scale), QFont.Weight.Bold))
        self._cells_burned_title.setFont(Fonts.mono(int(9 * scale)))
        self._cells_burned_value.setFont(Fonts.mono(int(22 * scale), QFont.Weight.Bold))
        self._start_stop_btn.setFont(Fonts.mono(int(12 * scale), QFont.Weight.Bold))
        
        # Scale the body text as well
        self._speed_label.setFont(Fonts.mono(int(11 * scale)))
        self._seed_spin.setFont(Fonts.mono(int(11 * scale)))
        self._budget_label.setFont(Fonts.mono(int(11 * scale)))
        self._rpt_spin.setFont(Fonts.mono(int(11 * scale)))
        self._regen_btn.setFont(Fonts.ui(int(11 * scale)))
        
        # We also need to update the height of the header or adjustSize
        self.adjustSize()

    def toggle_collapse(self) -> None:
        self._expanded = not self._expanded
        self._collapse_btn.setText("v" if self._expanded else "^")

        if self._anim:
            self._anim.stop()

        from PySide6.QtCore import QPropertyAnimation
        self._anim = QPropertyAnimation(self._body, b"maximumHeight", self)
        self._anim.setDuration(Motion.PANEL_SLIDE.duration_ms)
        self._anim.setEasingCurve(Motion.PANEL_SLIDE.easing)
        self._anim.setStartValue(self._body.height())
        target = self._body_full_height if self._expanded else 0
        self._anim.setEndValue(target)
        
        def _on_step(v):
            self.adjustSize()
            if hasattr(self.window(), "_reposition_panels"):
                self.window()._reposition_panels()
                
        self._anim.valueChanged.connect(_on_step)
        self._anim.start()

    def _on_start_stop(self) -> None:
        if self._btn_state == "initial":
            self._btn_state = "running"
            self._start_stop_btn.setText("Stop")
            self._start_stop_btn.setStyleSheet(f"background: {Colors.FIRE_PEAK.name()}; color: white; border: none;")
            self.play_clicked.emit()
        elif self._btn_state == "running":
            self._btn_state = "initial"
            self._start_stop_btn.setText("Start")
            self._start_stop_btn.setStyleSheet("")
            self.pause_clicked.emit()
        elif self._btn_state == "burnout":
            # Just transition to initial visually, restart_clicked handles logic
            self._btn_state = "initial"
            self._start_stop_btn.setText("Start")
            self._start_stop_btn.setStyleSheet("")
            self.restart_clicked.emit(self.seed)

    def _on_speed_changed(self, value: int) -> None:
        self._speed_label.setText(f"{value}ms")
        self.speed_changed.emit(value)

    def _on_budget_changed(self, value: int) -> None:
        dollars = value * 100_000
        self._budget_label.setText(f"${dollars:,.0f}")
        self.budget_changed.emit(float(dollars))

    @property
    def regen_btn(self) -> QPushButton:
        return self._regen_btn

    @property
    def seed(self) -> int:
        return self._seed_spin.value()

