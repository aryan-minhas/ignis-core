"""
Tests for graph_search.py — Dijkstra arrival times, wind effect, slope effect.
"""

import math

from igniscore.models import Cell, WindState
from igniscore.graph_search import compute_arrival_times, edge_weight


# --- Helpers ---

def flat_cell(x: int, y: int, fuel: float = 0.5, elev: float = 0.5) -> Cell:
    return Cell(x=x, y=y, elevation=elev, fuel_load=fuel, state="unburned")


def make_row(length: int, fuel: float = 0.5, elev: float = 0.5) -> list[list[Cell]]:
    """Return a length×1 grid (single column in y) for 1-D tests."""
    return [[flat_cell(x, 0, fuel=fuel, elev=elev)] for x in range(length)]


def zero_wind() -> WindState:
    return WindState(direction_deg=0.0, speed=0.0)


# --- edge_weight unit tests ---

def test_edge_weight_orthogonal_base():
    """Orthogonal neighbors have base_time 1.0; diagonal have sqrt(2)."""
    a = flat_cell(0, 0)
    b_ortho = flat_cell(1, 0)
    b_diag = flat_cell(1, 1)
    w = zero_wind()

    weight_ortho = edge_weight(a, b_ortho, w)
    weight_diag = edge_weight(a, b_diag, w)

    # On flat, uniform, zero-wind terrain the only difference is base_time
    assert math.isclose(weight_ortho * math.sqrt(2), weight_diag, rel_tol=1e-9)


def test_edge_weight_fuel_effect():
    """Higher fuel load at destination → lower weight (fire spreads faster)."""
    a = flat_cell(0, 0)
    b_low = flat_cell(1, 0, fuel=0.1)
    b_high = flat_cell(1, 0, fuel=0.9)
    w = zero_wind()
    assert edge_weight(a, b_low, w) > edge_weight(a, b_high, w)


def test_edge_weight_uphill_faster():
    """Uphill spread is faster than flat (weight is lower)."""
    a = flat_cell(0, 0, elev=0.0)
    b_uphill = flat_cell(1, 0, elev=0.5)
    b_flat = flat_cell(1, 0, elev=0.0)
    w = zero_wind()
    assert edge_weight(a, b_uphill, w) < edge_weight(a, b_flat, w)


def test_edge_weight_downhill_slower():
    """Downhill spread is slower than flat (weight is higher)."""
    a = flat_cell(0, 0, elev=0.5)
    b_downhill = flat_cell(1, 0, elev=0.0)
    b_flat = flat_cell(1, 0, elev=0.5)
    w = zero_wind()
    assert edge_weight(a, b_downhill, w) > edge_weight(a, b_flat, w)


def test_edge_weight_tailwind_faster():
    """Tailwind (wind aligned with spread) reduces edge weight."""
    a = flat_cell(0, 0)
    b = flat_cell(1, 0)
    # Wind blows East (90°) — same direction as movement from x=0 to x=1
    w_tail = WindState(direction_deg=90.0, speed=0.8)
    w_none = zero_wind()
    assert edge_weight(a, b, w_tail) < edge_weight(a, b, w_none)


def test_edge_weight_headwind_slower():
    """Headwind (wind opposing spread) increases edge weight."""
    a = flat_cell(0, 0)
    b = flat_cell(1, 0)
    # Wind blows West (270°) — opposing movement from x=0 to x=1
    w_head = WindState(direction_deg=270.0, speed=0.8)
    w_none = zero_wind()
    assert edge_weight(a, b, w_head) > edge_weight(a, b, w_none)


# --- compute_arrival_times tests ---

def test_1d_flat_monotonic_arrival():
    """
    1-D flat terrain, zero wind: arrival times must be strictly monotonically
    increasing from the ignition point.
    """
    grid = make_row(5)
    wind = zero_wind()
    times = compute_arrival_times(grid, [(0, 0)], wind)

    for i in range(4):
        assert times[(i, 0)] < times[(i + 1, 0)], (
            f"Non-monotonic: t[{i}]={times[(i,0)]:.4f} >= t[{i+1}]={times[(i+1,0)]:.4f}"
        )


def test_1d_flat_hand_computed_values():
    """
    1-D flat terrain (fuel=0.5, elev=0.5, zero wind), ignition at (0,0).

    Hand computation:
      fuel_factor  = 0.2 + 0.5 = 0.7
      wind_factor  = 1.0  (zero wind)
      slope_factor = 1.0  (uniform elevation)
      weight       = 1.0 / 0.7

    Expected arrival times: k * (1.0 / 0.7) for k in 0..4.
    """
    grid = make_row(5)
    wind = zero_wind()
    times = compute_arrival_times(grid, [(0, 0)], wind)

    step = 1.0 / 0.7
    for k in range(5):
        expected = k * step
        assert math.isclose(times[(k, 0)], expected, rel_tol=1e-9), (
            f"Cell {k}: expected {expected:.6f}, got {times[(k,0)]:.6f}"
        )


def test_ignition_point_zero_arrival():
    """Ignition points always have arrival time 0.0."""
    grid = make_row(5)
    wind = zero_wind()
    times = compute_arrival_times(grid, [(0, 0), (4, 0)], wind)
    assert times[(0, 0)] == 0.0
    assert times[(4, 0)] == 0.0


def test_multi_source_closer_than_single():
    """Multi-source ignition reaches off-center cells faster than single-source.

    10-cell row, ignition at both ends (0,0) and (9,0).
    Cell (7,0) is 7 steps from (0,0) but only 2 steps from (9,0),
    so multi-source arrival must be strictly faster than single-source from (0,0).
    """
    grid = make_row(10)
    wind = zero_wind()
    times_single = compute_arrival_times(grid, [(0, 0)], wind)
    times_multi = compute_arrival_times(grid, [(0, 0), (9, 0)], wind)
    assert times_multi[(7, 0)] < times_single[(7, 0)]


def test_wind_accelerates_downwind_cell():
    """
    Tailwind toward the target must produce a strictly lower arrival time
    than zero wind for the same cell.
    """
    grid = make_row(5)
    wind_zero = zero_wind()
    # Wind blowing East (90°) — in the direction of increasing x
    wind_east = WindState(direction_deg=90.0, speed=0.8)

    times_zero = compute_arrival_times(grid, [(0, 0)], wind_zero)
    times_wind = compute_arrival_times(grid, [(0, 0)], wind_east)

    assert times_wind[(4, 0)] < times_zero[(4, 0)], (
        f"Expected downwind to be faster: {times_wind[(4,0)]:.4f} vs {times_zero[(4,0)]:.4f}"
    )


def test_uphill_arrival_lower_than_flat():
    """
    Fire spreading uphill reaches the target faster than on flat terrain
    (slope_factor > 1 for uphill → lower weight → earlier arrival).
    """
    # Flat scenario: both cells at the same elevation
    grid_flat = [[flat_cell(0, 0, elev=0.5)], [flat_cell(1, 0, elev=0.5)]]
    # Uphill scenario: destination cell is higher
    grid_uphill = [[flat_cell(0, 0, elev=0.0)], [flat_cell(1, 0, elev=0.5)]]

    wind = zero_wind()
    times_flat = compute_arrival_times(grid_flat, [(0, 0)], wind)
    times_uphill = compute_arrival_times(grid_uphill, [(0, 0)], wind)

    assert times_uphill[(1, 0)] < times_flat[(1, 0)], (
        f"Expected uphill to be faster: {times_uphill[(1,0)]:.4f} vs {times_flat[(1,0)]:.4f}"
    )


def test_all_cells_reachable_on_small_grid():
    """Every cell in a fully connected grid must appear in the result."""
    from igniscore.terrain import generate_terrain
    grid = generate_terrain(size=5, seed=0)
    wind = WindState(direction_deg=45.0, speed=0.3)
    times = compute_arrival_times(grid, [(0, 0)], wind)
    assert len(times) == 5 * 5
