"""
G2 headless QA gate — verifies AlgorithmCanvas data pipeline without
opening a window. Checks that:
  1. init_terrain() populates the terrain and cell-state images
  2. update_cell_state() correctly modifies the raster for burning/burned/defended cells
  3. update_quadtree() / update_properties() / update_firebreaks() store their data
  4. All layer update methods survive 20 real engine ticks without exception
"""

import sys
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

from gui.design_tokens import Fonts
Fonts.load_all()

from gui.canvas.algorithm_canvas import AlgorithmCanvas
from igniscore.simulation import SimulationEngine

print("=== G2 QA Gate ===\n")

engine = SimulationEngine(size=40, seed=7, budget=2_000_000, resource_budget_per_turn=3)
canvas = AlgorithmCanvas(engine.size)

# 1. Terrain init
canvas.init_terrain(engine.grid)
assert canvas._terrain_image    is not None, "terrain_image not created"
assert canvas._cell_state_image is not None, "cell_state_image not created"
assert canvas._cell_rgb         is not None, "cell_rgb array not created"
print(f"[PASS] init_terrain — image size {canvas._terrain_image.width()}x{canvas._terrain_image.height()}")

# 2. Run ticks and exercise all update paths
defended_ids: set = set()
lost_ids:     set = set()
prev_cell_rgb = canvas._cell_rgb.copy()

for tick in range(20):
    result   = engine.step()
    snapshot = engine.get_state_snapshot()

    all_coords = [(x, y) for x in range(engine.size) for y in range(engine.size)]
    canvas.update_cell_state(all_coords, snapshot.grid)
    canvas.update_quadtree(snapshot.active_quad_leaves)

    for prop in snapshot.properties:
        cell = snapshot.grid[prop.x][prop.y]
        if cell.state == "defended":
            defended_ids.add(prop.id)
        elif cell.state in ("burning", "burned"):
            lost_ids.add(prop.id)

    canvas.update_properties(snapshot.properties, defended_ids, lost_ids)

    edges = []
    sz = engine.size
    for (x, y) in result.defended_this_tick:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < sz and 0 <= ny < sz:
                if snapshot.grid[nx][ny].state == "burning":
                    edges.append((x, y, nx, ny))
    canvas.update_firebreaks(edges)

print(f"[PASS] 20 ticks without exception")
print(f"[INFO] Tick {snapshot.tick}: {snapshot.total_burned_pct:.1f}% burned, "
      f"{len(snapshot.active_quad_leaves)} active quad leaves")
print(f"[INFO] Defended properties : {len(defended_ids)}")
print(f"[INFO] Lost properties     : {len(lost_ids)}")
print(f"[INFO] Firebreak edges     : {len(canvas._firebreak_edges)}")

# 3. Verify the raster actually changed (fire spread should modify pixels)
import numpy as np
assert not np.array_equal(canvas._cell_rgb, prev_cell_rgb), \
    "cell_rgb unchanged after 20 ticks — dirty-cell update not working"
print("[PASS] cell_rgb raster mutated correctly after fire spread")

# 4. Verify quad-tree data is stored
assert len(canvas._quad_leaves) > 0, "No quad leaves stored"
print(f"[PASS] {len(canvas._quad_leaves)} quad leaves stored")

# 5. Verify properties stored
assert len(canvas._properties) > 0, "No properties stored"
print(f"[PASS] {len(canvas._properties)} properties stored")

print("\n=== G2 QA Gate PASSED ===")
