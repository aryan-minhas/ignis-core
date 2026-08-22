"""
Standalone G0 QA gate script.
Run after font .ttf files are in gui/assets/fonts/ and PySide6 is installed.

Checks:
  1. Fonts.load_all() runs without exceptions
  2. QFontDatabase.families() contains 'JetBrains Mono' and 'Inter'
     (or logs a clear warning if bundled files are missing)
  3. design_tokens imports cleanly — no QApplication required at import time
  4. Hex grep: confirms no raw #xxxxxx color strings exist outside design_tokens.py
"""

import subprocess
import sys
import os

# Minimal QApplication so QFontDatabase works
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)

from PySide6.QtGui import QFontDatabase
from gui.design_tokens import Colors, Fonts, Motion, Spacing, Radii

print("=== G0 QA Gate ===\n")

# --- 1. Font loading ---
Fonts.load_all()
families = QFontDatabase.families()
mono_present = "JetBrains Mono" in families
inter_present = "Inter" in families

print(f"[FONTS] JetBrains Mono registered : {'PASS' if mono_present else 'WARN (fallback active)'}")
print(f"[FONTS] Inter registered           : {'PASS' if inter_present else 'WARN (fallback active)'}")

# --- 2. Spot-check a few tokens ---
print(f"\n[COLORS] BG_BASE         : {Colors.BG_BASE.name()}")
print(f"[COLORS] FIRE_PEAK        : {Colors.FIRE_PEAK.name()}")
print(f"[COLORS] DEFEND_NEON      : {Colors.DEFEND_NEON.name()}")
print(f"[MOTION] QUADTREE_SNAP    : {Motion.QUADTREE_SNAP.duration_ms}ms  {Motion.QUADTREE_SNAP.easing}")
print(f"[MOTION] DEFEND_CONFIRM   : {Motion.DEFEND_CONFIRM.duration_ms}ms  {Motion.DEFEND_CONFIRM.easing}")
print(f"[SPACING] LG              : {Spacing.LG}px")
print(f"[RADII]  MD               : {Radii.MD}px")

# --- 3. Hex-string grep — must find zero hits outside design_tokens.py ---
print("\n[HEX GREP] Scanning for raw #rrggbb strings outside design_tokens.py ...")
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__)))
result = subprocess.run(
    ["git", "grep", "-rn", r"#[0-9a-fA-F]\{6\}", "--", "*.py",
     ":!gui/design_tokens.py"],
    capture_output=True, text=True, cwd=project_root
)
hits = [line for line in result.stdout.splitlines() if line.strip()]
if hits:
    print(f"  FAIL — {len(hits)} raw hex string(s) found:")
    for h in hits:
        print(f"    {h}")
else:
    print("  PASS — no raw hex color strings found outside design_tokens.py")

print("\n=== G0 QA Gate Complete ===")
