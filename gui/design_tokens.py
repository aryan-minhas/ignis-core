"""
Design system — single source of truth for all visual constants.
No raw hex color strings, font names, or animation durations may
appear anywhere else in this codebase.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve
from PySide6.QtGui import QColor, QFont, QFontDatabase


# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------

class Colors:
    # Window / panel backgrounds
    BG_BASE         = QColor("#090c10")
    BG_PANEL        = QColor("#11151c")
    BG_PANEL_ALPHA  = 0.72          # opacity for floating overlay panels

    # Structural chrome
    LINE_STRUCTURAL = QColor("#1b2733")

    # Terrain
    TERRAIN_LOW_FUEL  = QColor("#1e2b23")
    TERRAIN_HIGH_FUEL = QColor("#2f4a34")

    # Fire states
    FIRE_IGNITION = QColor("#ffcf5c")
    FIRE_PEAK     = QColor("#ff5a1f")
    FIRE_EMBER    = QColor("#7a1f0d")

    # Algorithm decision states
    DEFEND_NEON    = QColor("#39ff9c")
    FIREBREAK_CYAN = QColor("#22e8ff")

    # Typography
    TEXT_PRIMARY = QColor("#e8edf3")
    TEXT_DIM     = QColor("#6b7684")

    # Alerts
    ACCENT_WARN = QColor("#ff3b3b")


# ---------------------------------------------------------------------------
# Motion tokens
# Each entry is a (duration_ms, QEasingCurve.Type) pair.
# WAVEFRONT_EXPAND duration is deliberately 0 here; the timing_controller
# fills it in at runtime to match the current simulation tick interval.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MotionToken:
    duration_ms: int
    easing: QEasingCurve.Type


class Motion:
    QUADTREE_SNAP   = MotionToken(180,  QEasingCurve.Type.OutBack)
    WAVEFRONT_EXPAND = MotionToken(0,   QEasingCurve.Type.InOutSine)   # tick-matched
    THREAT_PULSE    = MotionToken(900,  QEasingCurve.Type.InOutSine)    # looping
    DEFEND_CONFIRM  = MotionToken(200,  QEasingCurve.Type.OutBack)
    FIREBREAK_DRAW  = MotionToken(350,  QEasingCurve.Type.OutCubic)
    PANEL_SLIDE     = MotionToken(260,  QEasingCurve.Type.OutCubic)
    LOG_ENTRY_IN    = MotionToken(200,  QEasingCurve.Type.OutCubic)
    BOOT_LINE_IN    = MotionToken(120,  QEasingCurve.Type.Linear)


# ---------------------------------------------------------------------------
# Spacing scale (px)
# ---------------------------------------------------------------------------

class Spacing:
    XS  = 4
    SM  = 8
    MD  = 12
    LG  = 16
    XL  = 24


# ---------------------------------------------------------------------------
# Corner radii (px)
# ---------------------------------------------------------------------------

class Radii:
    SM = 4
    MD = 8
    LG = 12


# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------

_FONTS_DIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")

_MONO_FAMILY = "JetBrains Mono"
_UI_FAMILY   = "Inter"

# Fallbacks when the bundled .ttf files are absent (e.g. first-run without download)
_MONO_FALLBACK = "Courier New"
_UI_FALLBACK   = "Segoe UI"

_loaded = False
_mono_family_resolved = _MONO_FALLBACK
_ui_family_resolved   = _UI_FALLBACK


def _try_load_font(filename: str) -> int:
    path = os.path.join(_FONTS_DIR, filename)
    if not os.path.isfile(path):
        return -1
    return QFontDatabase.addApplicationFont(path)


class Fonts:

    @staticmethod
    def load_all() -> None:
        """
        Register bundled .ttf files with Qt's font database.
        Must be called once, after QApplication is constructed but before
        any QFont objects are created. Safe to call multiple times (idempotent).
        """
        global _loaded, _mono_family_resolved, _ui_family_resolved

        if _loaded:
            return

        mono_candidates = [
            "JetBrainsMono-Regular.ttf",
            "JetBrainsMono-Bold.ttf",
        ]
        ui_candidates = [
            "Inter-Regular.ttf",
            "Inter-Bold.ttf",
            "InterVariable.ttf",
        ]

        mono_ok = any(_try_load_font(f) != -1 for f in mono_candidates)
        ui_ok   = any(_try_load_font(f) != -1 for f in ui_candidates)

        families = QFontDatabase.families()
        if mono_ok and _MONO_FAMILY in families:
            _mono_family_resolved = _MONO_FAMILY
        else:
            print(
                f"[design_tokens] WARNING: '{_MONO_FAMILY}' not found after font load. "
                f"Falling back to '{_MONO_FALLBACK}'. "
                f"Place JetBrainsMono-Regular.ttf in gui/assets/fonts/ to fix this."
            )

        if ui_ok and _UI_FAMILY in families:
            _ui_family_resolved = _UI_FAMILY
        else:
            print(
                f"[design_tokens] WARNING: '{_UI_FAMILY}' not found after font load. "
                f"Falling back to '{_UI_FALLBACK}'."
            )

        _loaded = True

    @staticmethod
    def mono(size: int = 12, weight: QFont.Weight | int = QFont.Weight.Normal) -> QFont:
        """Return a QFont in the mono voice (JetBrains Mono / fallback)."""
        font = QFont(_mono_family_resolved)
        font.setPixelSize(size)
        # Qt6 requires QFont.Weight enum — coerce plain int if caller passes one
        font.setWeight(QFont.Weight(weight) if isinstance(weight, int) else weight)
        return font

    @staticmethod
    def ui(size: int = 12, weight: QFont.Weight | int = QFont.Weight.Normal) -> QFont:
        """Return a QFont in the UI voice (Inter / fallback)."""
        font = QFont(_ui_family_resolved)
        font.setPixelSize(size)
        font.setWeight(QFont.Weight(weight) if isinstance(weight, int) else weight)
        return font

    @staticmethod
    def mono_family() -> str:
        return _mono_family_resolved

    @staticmethod
    def ui_family() -> str:
        return _ui_family_resolved
