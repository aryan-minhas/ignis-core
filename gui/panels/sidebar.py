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


class Sidebar(QFrame):
    """
    Translucent right-docked control panel. Collapses to a slim icon rail
    by animating maximumWidth (not visibility, so the animation works).

    Emits signals that main_gui.py connects to the SimulationWorker.
    """

    # Playback signals → wired to SimulationWorker slots
    play_clicked  = Signal()
    pause_clicked = Signal()
    step_clicked  = Signal()
    speed_changed = Signal(int)    # ms per tick

    # Scenario/resource signals → handled in main_gui.py (restart engine)
    seed_changed   = Signal(int)
    size_changed   = Signal(int)
    budget_changed = Signal(float)
    rpt_changed    = Signal(int)   # resource_budget_per_turn

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(_EXPANDED_WIDTH)
        self.setStyleSheet(_BASE_QSS)

        self._expanded = True
        self._anim: QPropertyAnimation | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, Spacing.LG, 0, Spacing.LG)
        root.setSpacing(Spacing.SM)

        # --- Collapse toggle ---
        self._collapse_btn = QPushButton("◀")
        self._collapse_btn.setObjectName("action_btn")
        self._collapse_btn.setFixedSize(32, 32)
        self._collapse_btn.setFont(Fonts.ui(11))
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.clicked.connect(self.toggle_collapse)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self._collapse_btn)
        row.setContentsMargins(0, 0, Spacing.SM, 0)
        root.addLayout(row)

        # --- Playback section ---
        play_section = CollapsibleSection("Playback")

        self._play_btn  = QPushButton("▶  Play")
        self._play_btn.setObjectName("action_btn")
        self._play_btn.setFont(Fonts.mono(12))
        self._play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._play_btn.clicked.connect(self._on_play)

        self._pause_btn = QPushButton("⏸  Pause")
        self._pause_btn.setObjectName("action_btn")
        self._pause_btn.setFont(Fonts.mono(12))
        self._pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pause_btn.clicked.connect(self.pause_clicked)

        self._step_btn  = QPushButton("⏭  Step")
        self._step_btn.setObjectName("action_btn")
        self._step_btn.setFont(Fonts.mono(12))
        self._step_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._step_btn.clicked.connect(self.step_clicked)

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
        sr_layout.addWidget(_label("Speed"))
        sr_layout.addWidget(self._speed_slider)
        sr_layout.addWidget(self._speed_label)

        play_section.add_widget(self._play_btn)
        play_section.add_widget(self._pause_btn)
        play_section.add_widget(self._step_btn)
        play_section.add_widget(_divider())
        play_section.add_widget(speed_row)
        root.addWidget(play_section)

        # --- Scenario section (collapsed by default) ---
        scenario_section = CollapsibleSection("Scenario")
        scenario_section._header.setChecked(False)

        seed_row = QWidget()
        seed_l   = QHBoxLayout(seed_row)
        seed_l.setContentsMargins(0, 0, 0, 0)
        self._seed_spin = QSpinBox()
        self._seed_spin.setRange(0, 99999)
        self._seed_spin.setValue(42)
        self._seed_spin.setFont(Fonts.mono(11))
        self._seed_spin.valueChanged.connect(self.seed_changed)
        seed_l.addWidget(_label("Seed"))
        seed_l.addWidget(self._seed_spin)

        self._regen_btn = QPushButton("↺  Regenerate")
        self._regen_btn.setObjectName("action_btn")
        self._regen_btn.setFont(Fonts.ui(11))
        self._regen_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        scenario_section.add_widget(seed_row)
        scenario_section.add_widget(self._regen_btn)
        root.addWidget(scenario_section)

        # --- Resource section (collapsed by default) ---
        resource_section = CollapsibleSection("Resources")
        resource_section._header.setChecked(False)

        budget_row = QWidget()
        br_layout  = QHBoxLayout(budget_row)
        br_layout.setContentsMargins(0, 0, 0, 0)
        self._budget_label  = QLabel("$5,000,000")
        self._budget_label.setObjectName("value_label")
        self._budget_label.setFont(Fonts.mono(11))
        self._budget_slider = QSlider(Qt.Orientation.Horizontal)
        self._budget_slider.setRange(1, 100)      # 1–100 × $100k
        self._budget_slider.setValue(50)
        self._budget_slider.valueChanged.connect(self._on_budget_changed)
        br_layout.addWidget(_label("Budget"))
        br_layout.addWidget(self._budget_slider)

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

        resource_section.add_widget(budget_row)
        resource_section.add_widget(self._budget_label)
        resource_section.add_widget(rpt_row)
        root.addWidget(resource_section)

        root.addStretch()

        # Version stamp at the bottom
        ver = _label("IGNISCORE v1.0", Fonts.mono(9))
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(ver)

    # ------------------------------------------------------------------
    # Expand / collapse animation
    # ------------------------------------------------------------------

    def toggle_collapse(self) -> None:
        target = _COLLAPSED_WIDTH if self._expanded else _EXPANDED_WIDTH
        self._expanded = not self._expanded
        self._collapse_btn.setText("▶" if not self._expanded else "◀")

        if self._anim:
            self._anim.stop()

        self._anim = QPropertyAnimation(self, b"maximumWidth", self)
        self._anim.setDuration(Motion.PANEL_SLIDE.duration_ms)
        self._anim.setEasingCurve(Motion.PANEL_SLIDE.easing)
        self._anim.setStartValue(self.width())
        self._anim.setEndValue(target)
        self._anim.valueChanged.connect(
            lambda _: self.window()._reposition_panels() if hasattr(self.window(), "_reposition_panels") else None
        )
        self._anim.start()

    # ------------------------------------------------------------------
    # Internal slot handlers
    # ------------------------------------------------------------------

    def _on_play(self) -> None:
        self.play_clicked.emit()

    def _on_speed_changed(self, value: int) -> None:
        self._speed_label.setText(f"{value}ms")
        self.speed_changed.emit(value)

    def _on_budget_changed(self, value: int) -> None:
        dollars = value * 100_000
        self._budget_label.setText(f"${dollars:,.0f}")
        self.budget_changed.emit(float(dollars))

    # ------------------------------------------------------------------
    # Public accessors for main_gui.py wiring
    # ------------------------------------------------------------------

    @property
    def regen_btn(self) -> QPushButton:
        return self._regen_btn

    @property
    def seed(self) -> int:
        return self._seed_spin.value()
