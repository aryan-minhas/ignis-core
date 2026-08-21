"""
Tests for terrain.py and the core data model.

Phase 1 tests: dataclass import and instantiation.
Phase 2 tests: terrain generation determinism, bounds, and property placement.
"""

from igniscore.models import Cell, Property, Resource, WindState
from igniscore.terrain import generate_properties, generate_terrain, generate_wind


# --- Phase 1: dataclass smoke tests ---

def test_cell_instantiation():
    cell = Cell(x=0, y=0, elevation=0.5, fuel_load=0.8, state="unburned")
    assert cell.x == 0
    assert cell.y == 0
    assert cell.elevation == 0.5
    assert cell.fuel_load == 0.8
    assert cell.state == "unburned"
    assert cell.arrival_time is None


def test_cell_with_arrival_time():
    cell = Cell(x=3, y=7, elevation=0.1, fuel_load=0.9, state="burning", arrival_time=4.2)
    assert cell.arrival_time == 4.2
    assert cell.state == "burning"


def test_cell_all_states():
    for state in ("unburned", "burning", "burned", "defended"):
        cell = Cell(x=0, y=0, elevation=0.0, fuel_load=0.0, state=state)
        assert cell.state == state


def test_property_instantiation():
    prop = Property(id="P1", x=10, y=20, value=500_000.0, cost_to_defend=12_000.0)
    assert prop.id == "P1"
    assert prop.x == 10
    assert prop.y == 20
    assert prop.value == 500_000.0
    assert prop.cost_to_defend == 12_000.0


def test_wind_state_instantiation():
    wind = WindState(direction_deg=270.0, speed=0.6)
    assert wind.direction_deg == 270.0
    assert wind.speed == 0.6


def test_wind_state_boundary_values():
    w1 = WindState(direction_deg=0.0, speed=0.0)
    w2 = WindState(direction_deg=360.0, speed=1.0)
    assert w1.direction_deg == 0.0
    assert w2.speed == 1.0


def test_resource_instantiation():
    res = Resource(id="R1", name="Water Bomber", unit_cost=5000.0)
    assert res.id == "R1"
    assert res.name == "Water Bomber"
    assert res.unit_cost == 5000.0


# --- Phase 2: terrain generation tests ---

def test_terrain_determinism():
    """Same seed and size must produce a bit-for-bit identical grid."""
    grid_a = generate_terrain(size=20, seed=42)
    grid_b = generate_terrain(size=20, seed=42)
    for x in range(20):
        for y in range(20):
            assert grid_a[x][y].elevation == grid_b[x][y].elevation
            assert grid_a[x][y].fuel_load == grid_b[x][y].fuel_load
            assert grid_a[x][y].state == grid_b[x][y].state


def test_terrain_different_seeds_differ():
    """Different seeds must produce at least one cell that differs."""
    grid_a = generate_terrain(size=20, seed=1)
    grid_b = generate_terrain(size=20, seed=2)
    found_difference = False
    for x in range(20):
        for y in range(20):
            if grid_a[x][y].elevation != grid_b[x][y].elevation:
                found_difference = True
                break
        if found_difference:
            break
    assert found_difference


def test_terrain_value_bounds():
    """All elevation and fuel_load values must lie within [0.0, 1.0]."""
    grid = generate_terrain(size=30, seed=99)
    for row in grid:
        for cell in row:
            assert 0.0 <= cell.elevation <= 1.0, f"elevation out of range: {cell.elevation}"
            assert 0.0 <= cell.fuel_load <= 1.0, f"fuel_load out of range: {cell.fuel_load}"


def test_terrain_grid_dimensions():
    size = 15
    grid = generate_terrain(size=size, seed=7)
    assert len(grid) == size
    for row in grid:
        assert len(row) == size


def test_terrain_cell_coordinates():
    """Cell x,y must match their position in the grid."""
    grid = generate_terrain(size=10, seed=3)
    for x in range(10):
        for y in range(10):
            assert grid[x][y].x == x
            assert grid[x][y].y == y


def test_terrain_initial_state():
    """All cells start as unburned with no arrival time."""
    grid = generate_terrain(size=10, seed=5)
    for row in grid:
        for cell in row:
            assert cell.state == "unburned"
            assert cell.arrival_time is None


def test_properties_no_duplicates():
    """generate_properties must never place two properties at the same (x, y)."""
    grid = generate_terrain(size=20, seed=42)
    props = generate_properties(grid, count=15, seed=42)
    coords = [(p.x, p.y) for p in props]
    assert len(coords) == len(set(coords))


def test_properties_count():
    grid = generate_terrain(size=20, seed=42)
    props = generate_properties(grid, count=10, seed=42)
    assert len(props) == 10


def test_properties_value_range():
    """Property values must fall within the documented 50k–2M range."""
    grid = generate_terrain(size=30, seed=7)
    props = generate_properties(grid, count=20, seed=7)
    for p in props:
        assert 50_000 <= p.value <= 2_000_000, f"value out of range: {p.value}"


def test_properties_cost_positive():
    """cost_to_defend must be strictly positive."""
    grid = generate_terrain(size=20, seed=11)
    props = generate_properties(grid, count=10, seed=11)
    for p in props:
        assert p.cost_to_defend > 0


def test_properties_determinism():
    """Same (grid, count, seed) must always produce identical property lists."""
    grid = generate_terrain(size=20, seed=42)
    props_a = generate_properties(grid, count=10, seed=42)
    props_b = generate_properties(grid, count=10, seed=42)
    for a, b in zip(props_a, props_b):
        assert a.x == b.x and a.y == b.y
        assert a.value == b.value
        assert a.cost_to_defend == b.cost_to_defend


def test_wind_determinism():
    w1 = generate_wind(seed=17)
    w2 = generate_wind(seed=17)
    assert w1.direction_deg == w2.direction_deg
    assert w1.speed == w2.speed


def test_wind_value_bounds():
    for seed in range(20):
        w = generate_wind(seed=seed)
        assert 0.0 <= w.direction_deg <= 360.0
        assert 0.0 <= w.speed <= 1.0
