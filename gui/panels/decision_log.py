"""
Decision log panel — scrolling feed of decisions_log strings from TickResult.

Zero string formatting of its own: the engine already produces the log
entries; this panel is a direct passthrough. Color-codes entries by which
engine module produced them based on prefix keywords in the log string.

Entry animation: each new line slides up ~8px and fades in via a
QPropertyAnimation driving opacity, timed to Motion.LOG_ENTRY_IN.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QSize,
    Qt,
    Signal,
    QTimer,
)
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui.design_tokens import Colors, Fonts, Motion, Spacing

_PANEL_HEIGHT   = 180
_EXPANDED_WIDTH = -1    # full width — set by parent's resizeEvent
_LOG_BG_ALPHA   = int(0.88 * 255)

# Keyword → accent color mapping (left border)
_MODULE_COLORS: dict[str, QColor] = {
    "tick":        Colors.LINE_STRUCTURAL,
    "knapsack":    Colors.DEFEND_NEON,
    "firefighter": Colors.FIREBREAK_CYAN,
    "exact":       Colors.FIREBREAK_CYAN,
    "heuristic":   Colors.FIREBREAK_CYAN,
}

_PANEL_QSS = f"""
QFrame#log_panel {{
    background-color: rgba(17, 21, 28, {_LOG_BG_ALPHA});
    border-top: 1px solid {Colors.LINE_STRUCTURAL.name()};
}}
QScrollArea, QScrollArea > QWidget > QWidget {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: {Colors.BG_BASE.name()};
    width: 6px;
    border: none;
}}
QScrollBar::handle:vertical {{
    background: {Colors.LINE_STRUCTURAL.name()};
    border-radius: 3px;
    min-height: 20px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QPushButton#log_toggle {{
    background: transparent;
    color: {Colors.TEXT_DIM.name()};
    border: none;
    font-size: 10px;
}}
QPushButton#log_toggle:hover {{
    color: {Colors.TEXT_PRIMARY.name()};
}}
"""


def _entry_color(text: str) -> QColor:
    lower = text.lower()
    for keyword, color in _MODULE_COLORS.items():
        if keyword in lower:
            return color
    return QColor(Colors.TEXT_DIM)


class LogEntry(QFrame):
    """Single log line widget with left-border accent and fade-in animation."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        color = _entry_color(text)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.MD, 2, Spacing.MD, 2)

        self._lbl = QLabel(text)
        self._lbl.setFont(Fonts.mono(10))
        self._lbl.setWordWrap(True)
        self._lbl.setStyleSheet(f"color: {Colors.TEXT_PRIMARY.name()};")
        p = self._lbl.palette()
        p.setColor(self._lbl.foregroundRole(), Colors.TEXT_PRIMARY)
        self._lbl.setPalette(p)
        layout.addWidget(self._lbl)

        # Left accent border via stylesheet
        border_color = color.name()
        self.setStyleSheet(
            f"QFrame {{ border-left: 2px solid {border_color}; background: transparent; }}"
        )

        # Fade-in animation
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)

        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(Motion.LOG_ENTRY_IN.duration_ms)
        self._anim.setEasingCurve(Motion.LOG_ENTRY_IN.easing)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def set_ui_scale(self, scale: float) -> None:
        self._lbl.setFont(Fonts.mono(int(10 * scale)))


class DecisionLog(QFrame):
    """
    Collapsible bottom panel showing the engine's decisions_log stream.
    Auto-scrolls to newest unless the user has manually scrolled up.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("log_panel")
        self.setStyleSheet(_PANEL_QSS)
        self.setFixedHeight(_PANEL_HEIGHT)

        self._user_scrolled = False
        self._entry_count   = 0
        self._scale         = 1.0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header bar with title and collapse toggle
        header = QWidget()
        header.setFixedHeight(28)
        header_style = (
            f"background: rgba(17,21,28,200); "
            f"border-top: 1px solid {Colors.LINE_STRUCTURAL.name()};"
        )
        header.setStyleSheet(f"QWidget{{ {header_style} }}")
        hl = QVBoxLayout(header)
        hl.setContentsMargins(Spacing.MD, 4, Spacing.MD, 4)

        self._title = QLabel("DECISION LOG")
        self._title.setFont(Fonts.ui(9, QFont.Weight.Bold))
        p = self._title.palette()
        p.setColor(self._title.foregroundRole(), Colors.TEXT_DIM)
        self._title.setPalette(p)
        hl.addWidget(self._title)
        root.addWidget(header)

        # Scroll area
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.verticalScrollBar().valueChanged.connect(self._on_scroll_change)

        self._entries_widget = QWidget()
        self._entries_layout = QVBoxLayout(self._entries_widget)
        self._entries_layout.setContentsMargins(0, Spacing.SM, 0, Spacing.SM)
        self._entries_layout.setSpacing(0)
        self._entries_layout.addStretch()

        self._scroll.setWidget(self._entries_widget)
        root.addWidget(self._scroll)

    def append_entries(self, entries: list[str]) -> None:
        """Add new log entries from the engine's decisions_log list."""
        for text in entries:
            entry = LogEntry(text, self._entries_widget)
            entry.set_ui_scale(self._scale)
            # Insert before the trailing stretch
            insert_idx = self._entries_layout.count() - 1
            self._entries_layout.insertWidget(insert_idx, entry)
            self._entry_count += 1

        if not self._user_scrolled:
            QTimer.singleShot(0, self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> None:
        sb = self._scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_scroll_change(self, value: int) -> None:
        sb = self._scroll.verticalScrollBar()
        # If user scrolled away from the bottom, suppress auto-scroll
        self._user_scrolled = value < sb.maximum() - 10

    def set_ui_scale(self, scale: float) -> None:
        self._scale = scale
        self._title.setFont(Fonts.ui(int(9 * scale), QFont.Weight.Bold))
        
        for i in range(self._entries_layout.count()):
            item = self._entries_layout.itemAt(i)
            if item.widget() and isinstance(item.widget(), LogEntry):
                item.widget().set_ui_scale(scale)
