"""
Graph search engine — Dijkstra wavefront for fire spread arrival times.
"""

from __future__ import annotations

import heapq
import math

from igniscore.models import Cell, WindState


def _direction_to_unit_vec(bearing_deg: float) -> tuple[float, float]:
    """Convert a compass bearing (0=North, clockwise) to a unit (dx, dy) vector
    in grid coordinates where +x is East and +y is South."""
    rad = math.radians(bearing_deg)
    return math.sin(rad), -math.cos(rad)


def edge_weight(cell_a: Cell, cell_b: Cell, wind: WindState) -> float:
    """
    Compute the fire spread time from cell_a to adjacent cell_b.

    Lower weight means fire spreads faster. Accounts for grid distance,
    fuel load at the destination, wind alignment, and terrain slope.
    Uphill terrain accelerates fire; downhill decelerates it.
    """
    dx = cell_b.x - cell_a.x
    dy = cell_b.y - cell_a.y
    base_time = 1.0 if (dx == 0 or dy == 0) else math.sqrt(2)

    fuel_factor = 0.2 + cell_b.fuel_load

    # Project movement direction onto wind direction via dot product
    move_vec = (float(dx), float(dy))
    wind_vec = _direction_to_unit_vec(wind.direction_deg)
    dot = move_vec[0] * wind_vec[0] + move_vec[1] * wind_vec[1]
    move_mag = math.sqrt(dx * dx + dy * dy)
    cos_angle = dot / move_mag  # wind_vec is already a unit vector
    wind_factor = max(0.3, 1.0 + wind.speed * cos_angle * 0.5)

    # Adjust edge weight for uphill terrain gradient
    if cell_b.elevation > cell_a.elevation:
        slope_factor = 1.0 + (cell_b.elevation - cell_a.elevation) * 1.5
    else:
        slope_factor = 1.0 / (1.0 + (cell_a.elevation - cell_b.elevation) * 1.5)

    spread_factor = fuel_factor * wind_factor * slope_factor
    return base_time / max(spread_factor, 0.05)


def compute_arrival_times(
    grid: list[list[Cell]],
    ignition_points: list[tuple[int, int]],
    wind: WindState,
) -> dict[tuple[int, int], float]:
    """
    Multi-source Dijkstra over an 8-connected grid.
    All ignition_points start at distance 0.0. Returns a dict mapping
    (x, y) -> arrival_time for every cell reachable from any ignition point.
    """
    size_x = len(grid)
    size_y = len(grid[0]) if size_x > 0 else 0

    dist: dict[tuple[int, int], float] = {}
    heap: list[tuple[float, int, int]] = []

    for ix, iy in ignition_points:
        dist[(ix, iy)] = 0.0
        heapq.heappush(heap, (0.0, ix, iy))

    while heap:
        d, x, y = heapq.heappop(heap)

        # Stale heap entry — a shorter path to this cell was already settled
        if d > dist.get((x, y), math.inf):
            continue

        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = x + dx, y + dy
                if not (0 <= nx < size_x and 0 <= ny < size_y):
                    continue
                if grid[nx][ny].state == "defended":
                    continue

                w = edge_weight(grid[x][y], grid[nx][ny], wind)
                new_dist = d + w

                if new_dist < dist.get((nx, ny), math.inf):
                    dist[(nx, ny)] = new_dist
                    heapq.heappush(heap, (new_dist, nx, ny))

    return dist
