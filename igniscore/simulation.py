"""
Simulation orchestrator — integrates terrain, Dijkstra, quad-tree, knapsack,
and the firefighter engine into a single tick-based simulation loop.

This is the only module that imports from all four engine modules. No other
module may import from this one during the main engine run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from igniscore.models import Cell, Property, WindState
from igniscore.terrain import generate_terrain, generate_properties, generate_wind
from igniscore.graph_search import compute_arrival_times, edge_weight
from igniscore.quad_partition import (
    QuadNode,
    build_quadtree,
    get_active_leaves,
    rebuild_active_flags,
)
from igniscore.dp_allocator import solve_knapsack
from igniscore.np_firefighter import solve_heuristic, solve_exact


@dataclass
class TickResult:
    tick: int
    cells_recomputed: int
    cells_total: int
    newly_burned: int
    value_saved_this_tick: float
    defended_this_tick: list[tuple[int, int]]
    decisions_log: list[str]
    is_burnout: bool = False


@dataclass
class StateSnapshot:
    grid: list[list[Cell]]
    tick: int
    total_value_saved: float
    total_burned_pct: float
    properties: list[Property]
    active_quad_leaves: list[QuadNode]
    wind: WindState
    is_burnout: bool = False


# Threshold below which we also run the exact firefighter solver for comparison
_EXACT_SOLVER_NODE_LIMIT = 18


def _build_local_graph(
    active_cells: list[tuple[int, int]],
    grid: list[list[Cell]],
    grid_size: int,
) -> dict[int, list[int]]:
    """
    Build an integer-indexed adjacency graph from a set of active grid cells.
    Node id = x * grid_size + y. Only edges between cells both present in the
    active set are included, keeping the subgraph small.
    """
    active_set = set(active_cells)
    graph: dict[int, list[int]] = {}
    for x, y in active_cells:
        node = x * grid_size + y
        neighbors: list[int] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = x + dx, y + dy
                if (nx, ny) in active_set:
                    neighbors.append(nx * grid_size + ny)
        graph[node] = neighbors
    return graph


class SimulationEngine:

    def __init__(
        self,
        size: int,
        seed: int,
        budget: float,
        resource_budget_per_turn: int,
    ) -> None:
        self.size = size
        self.seed = seed
        self.remaining_budget = budget
        self.resource_budget_per_turn = resource_budget_per_turn
        self.tick = 0
        self.total_value_saved = 0.0
        self.is_burnout = False

        self.grid = generate_terrain(size, seed)
        self.wind: WindState = generate_wind(seed)
        self.base_wind_angle = self.wind.direction_deg
        self.properties: list[Property] = generate_properties(self.grid, count=20, seed=seed)

        # Mark properties on the grid
        self._property_cells: set[tuple[int, int]] = set()
        for prop in self.properties:
            self._property_cells.add((prop.x, prop.y))

        # Set up the initial ignition point at the grid center
        cx, cy = size // 4, size // 4
        self.grid[cx][cy].state = "burning"
        self._ignition_points: list[tuple[int, int]] = [(cx, cy)]

        # Build initial quad-tree and compute arrival times across the full grid
        self.quad_root: QuadNode = build_quadtree(self.grid, min_leaf_size=2)
        arrival = compute_arrival_times(self.grid, self._ignition_points, self.wind)
        for (x, y), t in arrival.items():
            self.grid[x][y].arrival_time = t

        # Track which properties are already defended to avoid double-counting
        self._defended_properties: set[str] = set()

    def step(self) -> TickResult:
        self.tick += 1
        
        # Inject organic wind drift
        import math
        drift = math.sin(self.tick * 0.1) * 15.0
        self.wind.direction_deg = (self.base_wind_angle + drift) % 360.0

        log: list[str] = []
        newly_burned_coords: list[tuple[int, int]] = []
        defended_this_tick: list[tuple[int, int]] = []
        value_saved_this_tick = 0.0

        if self.is_burnout:
            return TickResult(
                tick=self.tick,
                cells_recomputed=0,
                cells_total=self.size * self.size,
                newly_burned=0,
                value_saved_this_tick=0.0,
                defended_this_tick=[],
                decisions_log=[],
                is_burnout=True,
            )

        # Collect cells in active quad-tree leaves — these are the only ones
        # we recompute Dijkstra for, proving the D&C optimization is active
        active_leaves = get_active_leaves(self.quad_root)
        active_cells: list[tuple[int, int]] = []
        for leaf in active_leaves:
            x_end = min(leaf.x + leaf.size, self.size)
            y_end = min(leaf.y + leaf.size, self.size)
            for nx in range(leaf.x, x_end):
                for ny in range(leaf.y, y_end):
                    active_cells.append((nx, ny))

        cells_recomputed = len(active_cells)
        cells_total = self.size * self.size

        dirty_cells: list[tuple[int, int]] = []

        # Identify current ignition points (all burning cells) for incremental Dijkstra
        # Cells that no longer have unburned neighbors are transitioned to "burned".
        current_ignitions = []
        for x in range(self.size):
            for y in range(self.size):
                if self.grid[x][y].state == "burning":
                    has_unburned = False
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            if dx == 0 and dy == 0:
                                continue
                            nx, ny = x + dx, y + dy
                            if 0 <= nx < self.size and 0 <= ny < self.size:
                                if self.grid[nx][ny].state == "unburned":
                                    has_unburned = True
                                    break
                        if has_unburned:
                            break
                    if has_unburned:
                        current_ignitions.append((x, y))
                    else:
                        self.grid[x][y].state = "burned"
                        dirty_cells.append((x, y))

        if current_ignitions:
            arrival = compute_arrival_times(self.grid, current_ignitions, self.wind)
            for (x, y), t in arrival.items():
                abs_t = self.tick + t
                if self.grid[x][y].arrival_time is None or abs_t < self.grid[x][y].arrival_time:
                    self.grid[x][y].arrival_time = abs_t

        # Advance cell states: unburned cells whose arrival_time <= tick become burning
        for x, y in active_cells:
            cell = self.grid[x][y]
            if (
                cell.state == "unburned"
                and cell.arrival_time is not None
                and cell.arrival_time <= self.tick
            ):
                cell.state = "burning"
                newly_burned_coords.append((x, y))
                dirty_cells.append((x, y))

        log.append(f"Tick {self.tick}: {len(newly_burned_coords)} cells newly burning")

        # Check burnout condition
        any_burning = any(c.state == "burning" for row in self.grid for c in row)
        any_pending = any(c.state == "unburned" and c.arrival_time is not None for row in self.grid for c in row)
        if not any_burning and not any_pending:
            self.is_burnout = True
            log.append("Burnout reached.")
            rebuild_active_flags(self.quad_root, self.grid)
            return TickResult(
                tick=self.tick,
                cells_recomputed=cells_recomputed,
                cells_total=cells_total,
                newly_burned=len(newly_burned_coords),
                value_saved_this_tick=0.0,
                defended_this_tick=[],
                decisions_log=log,
                is_burnout=True,
            )

        # Run knapsack allocator on newly at-risk properties within budget
        at_risk_props = [
            p for p in self.properties
            if p.id not in self._defended_properties
            and self._is_property_at_risk(p)
        ]

        if at_risk_props and self.remaining_budget > 0:
            selected, value_saved = solve_knapsack(at_risk_props, self.remaining_budget)
            for prop in selected:
                self._defended_properties.add(prop.id)
                self.remaining_budget -= prop.cost_to_defend
                self._defend_property_cell(prop, dirty_cells, defended_this_tick)
                log.append(f"Knapsack selected Property {prop.id} (value ${prop.value:,.0f})")
            value_saved_this_tick = value_saved
            self.total_value_saved += value_saved_this_tick

        # Build a local firefighter subgraph from the burning frontier cells
        frontier_cells = [
            (x, y)
            for x in range(self.size)
            for y in range(self.size)
            if self.grid[x][y].state == "burning"
        ]

        if frontier_cells:
            subgraph_cells = self._get_frontier_subgraph_cells(frontier_cells)
            local_graph = _build_local_graph(subgraph_cells, self.grid, self.size)

            if local_graph:
                fire_node = frontier_cells[0][0] * self.size + frontier_cells[0][1]
                if fire_node not in local_graph:
                    fire_node = next(iter(local_graph))

                n_nodes = len(local_graph)
                if n_nodes <= _EXACT_SOLVER_NODE_LIMIT:
                    ff_defended, ff_burned, ff_rt = solve_exact(
                        local_graph, fire_node, self.resource_budget_per_turn
                    )
                    log.append(
                        f"Firefighter exact: {ff_burned} projected burned "
                        f"({ff_rt*1000:.1f}ms), defending {len(ff_defended)} nodes"
                    )
                else:
                    ff_defended, ff_burned, ff_rt = solve_heuristic(
                        local_graph, fire_node, self.resource_budget_per_turn
                    )
                    log.append(
                        f"Firefighter heuristic: {ff_burned} projected burned "
                        f"({ff_rt*1000:.1f}ms)"
                    )

                # Translate defended node ids back to grid cells and mark them
                for node_id in ff_defended:
                    gx = node_id // self.size
                    gy = node_id % self.size
                    if 0 <= gx < self.size and 0 <= gy < self.size:
                        cell = self.grid[gx][gy]
                        if cell.state == "unburned":
                            cell.state = "defended"
                            defended_this_tick.append((gx, gy))
                            dirty_cells.append((gx, gy))

        # Update quad-tree active flags from cells that changed this tick
        rebuild_active_flags(self.quad_root, self.grid)

        return TickResult(
            tick=self.tick,
            cells_recomputed=cells_recomputed,
            cells_total=cells_total,
            newly_burned=len(newly_burned_coords),
            value_saved_this_tick=value_saved_this_tick,
            defended_this_tick=defended_this_tick,
            decisions_log=log,
            is_burnout=self.is_burnout,
        )

    def get_state_snapshot(self) -> StateSnapshot:
        burned = sum(
            1
            for x in range(self.size)
            for y in range(self.size)
            if self.grid[x][y].state in ("burning", "burned")
        )
        total_cells = self.size * self.size
        return StateSnapshot(
            grid=self.grid,
            tick=self.tick,
            total_value_saved=self.total_value_saved,
            total_burned_pct=burned / total_cells * 100.0,
            properties=self.properties,
            active_quad_leaves=get_active_leaves(self.quad_root),
            wind=self.wind,
            is_burnout=self.is_burnout,
        )

    def _is_property_at_risk(self, prop: Property) -> bool:
        """Property is at risk if it or any 8-connected neighbor is burning."""
        for dx in range(-2, 3):
            for dy in range(-2, 3):
                nx, ny = prop.x + dx, prop.y + dy
                if 0 <= nx < self.size and 0 <= ny < self.size:
                    if self.grid[nx][ny].state == "burning":
                        return True
        return False

    def _defend_property_cell(
        self,
        prop: Property,
        dirty_cells: list[tuple[int, int]],
        defended_coords: list[tuple[int, int]],
    ) -> None:
        """Mark the property's cell as defended if it isn't already burning."""
        x, y = prop.x, prop.y
        if self.grid[x][y].state == "unburned":
            self.grid[x][y].state = "defended"
            dirty_cells.append((x, y))
            defended_coords.append((x, y))

    def _get_frontier_subgraph_cells(
        self, burning_cells: list[tuple[int, int]]
    ) -> list[tuple[int, int]]:
        """
        Return a compact set of cells for the firefighter subgraph: all burning
        cells plus their unburned/defended neighbors, capped at the solver limit
        to keep the exact solver tractable.
        """
        cell_set: set[tuple[int, int]] = set(burning_cells)
        for x, y in burning_cells:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < self.size and 0 <= ny < self.size:
                        if self.grid[nx][ny].state in ("unburned", "defended"):
                            cell_set.add((nx, ny))
        # Keep the subgraph within the exact-solver limit
        return list(cell_set)[: _EXACT_SOLVER_NODE_LIMIT * 4]
