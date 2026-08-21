"""
Tests for terrain.py and the core data model.

Phase 1 tests: dataclass import and instantiation.
Phase 2 tests: terrain generation determinism, bounds, and property placement.
"""

from igniscore.models import Cell, Property, Resource, WindState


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
    # Direction edges: 0 (north) and 360 (also north)
    w1 = WindState(direction_deg=0.0, speed=0.0)
    w2 = WindState(direction_deg=360.0, speed=1.0)
    assert w1.direction_deg == 0.0
    assert w2.speed == 1.0


def test_resource_instantiation():
    res = Resource(id="R1", name="Water Bomber", unit_cost=5000.0)
    assert res.id == "R1"
    assert res.name == "Water Bomber"
    assert res.unit_cost == 5000.0
