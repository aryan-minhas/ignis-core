"""
Tests for dp_allocator.py — knapsack correctness and edge cases.
"""

import math
import random

from igniscore.models import Property
from igniscore.dp_allocator import solve_knapsack


def make_prop(pid: str, value: float, cost: float) -> Property:
    return Property(id=pid, x=0, y=0, value=value, cost_to_defend=cost)


# --- Spec-mandated cases ---

def test_classic_instance():
    """
    Spec-mandated hand-checkable instance.
    (value, cost) = (60,10), (100,20), (120,30), budget=50.
    Known optimal: items with cost=20 and cost=30 → total value=220.
    """
    props = [
        make_prop("P1", 60.0, 10.0),
        make_prop("P2", 100.0, 20.0),
        make_prop("P3", 120.0, 30.0),
    ]
    selected, total_value = solve_knapsack(props, budget=50.0)
    assert math.isclose(total_value, 220.0), f"Expected 220.0, got {total_value}"
    assert {p.id for p in selected} == {"P2", "P3"}


def test_budget_zero():
    """Budget of 0 must return empty selection, value 0."""
    props = [make_prop("P1", 1000.0, 10.0)]
    selected, total_value = solve_knapsack(props, budget=0.0)
    assert selected == []
    assert total_value == 0.0


def test_budget_exceeds_total_cost():
    """Budget exceeding the sum of all costs must select every item."""
    props = [
        make_prop("P1", 60.0, 10.0),
        make_prop("P2", 100.0, 20.0),
        make_prop("P3", 120.0, 30.0),
    ]
    selected, total_value = solve_knapsack(props, budget=70.0)
    assert len(selected) == 3
    assert math.isclose(total_value, 280.0)


# --- Edge cases ---

def test_empty_properties():
    selected, total_value = solve_knapsack([], budget=10000.0)
    assert selected == []
    assert total_value == 0.0


def test_single_item_fits():
    props = [make_prop("P1", 500.0, 100.0)]
    selected, total_value = solve_knapsack(props, budget=100.0)
    assert len(selected) == 1
    assert selected[0].id == "P1"
    assert math.isclose(total_value, 500.0)


def test_single_item_does_not_fit():
    props = [make_prop("P1", 500.0, 100.0)]
    selected, total_value = solve_knapsack(props, budget=99.0)
    assert selected == []
    assert total_value == 0.0


# --- Optimality proofs ---

def test_beats_greedy_by_density():
    """
    Instance where greedy-by-value-density gives a suboptimal result.

    Greedy (density order 6.0, 5.0, 4.0): takes P1 (cost=1) then P2 (cost=2)
    = value 16. DP must find the true optimal: P2 + P3 = value 22.
    """
    props = [
        make_prop("P1", 6.0, 1.0),   # density 6.0
        make_prop("P2", 10.0, 2.0),  # density 5.0
        make_prop("P3", 12.0, 3.0),  # density 4.0
    ]
    selected, total_value = solve_knapsack(props, budget=5.0)
    assert math.isclose(total_value, 22.0), f"Expected 22.0, got {total_value}"
    assert {p.id for p in selected} == {"P2", "P3"}


def test_selected_items_within_integer_budget():
    """Total discretized cost of selected items must not exceed the integer budget."""
    rng = random.Random(42)
    props = [
        make_prop(f"P{i}", rng.uniform(1000, 100000), rng.uniform(500, 10000))
        for i in range(15)
    ]
    budget = 25000.0
    selected, _ = solve_knapsack(props, budget=budget)
    total_int_cost = sum(max(1, round(p.cost_to_defend)) for p in selected)
    assert total_int_cost <= round(budget)


def test_value_matches_sum_of_selected():
    """Returned total_value must exactly equal the sum of selected properties' values."""
    props = [
        make_prop("P1", 60.0, 10.0),
        make_prop("P2", 100.0, 20.0),
        make_prop("P3", 120.0, 30.0),
    ]
    selected, total_value = solve_knapsack(props, budget=50.0)
    assert math.isclose(total_value, sum(p.value for p in selected), rel_tol=1e-9)


def test_value_nondecreasing_with_budget():
    """Increasing the budget must never decrease the total value saved."""
    props = [make_prop(f"P{i}", float(i * 100), float(i * 10)) for i in range(1, 6)]
    prev_value = 0.0
    for b in range(0, 160, 5):
        _, v = solve_knapsack(props, budget=float(b))
        assert v >= prev_value - 1e-9, (
            f"Value decreased at budget {b}: {v:.2f} < {prev_value:.2f}"
        )
        prev_value = v


def test_no_item_selected_twice():
    """Each property may appear at most once in the selected list."""
    props = [make_prop(f"P{i}", float(i * 50), float(i * 5)) for i in range(1, 8)]
    selected, _ = solve_knapsack(props, budget=100.0)
    selected_ids = [p.id for p in selected]
    assert len(selected_ids) == len(set(selected_ids)), "Duplicate items selected"
