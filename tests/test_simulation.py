"""
Tests for simulation.py — integration, monotonicity, and quad-tree efficiency.
"""

import pytest

from igniscore.simulation import SimulationEngine, TickResult, StateSnapshot


# --- Helpers ---

def run_n_ticks(engine: SimulationEngine, n: int) -> list[TickResult]:
    results = []
    for _ in range(n):
        results.append(engine.step())
    return results


# --- Basic smoke tests ---

def test_step_returns_tick_result():
    engine = SimulationEngine(size=20, seed=42, budget=500_000, resource_budget_per_turn=1)
    result = engine.step()
    assert isinstance(result, TickResult)
    assert result.tick == 1
    assert result.cells_total == 20 * 20
    assert isinstance(result.decisions_log, list)


def test_50_ticks_no_exception():
    """Running 50 ticks on a default scenario must not raise any exception."""
    engine = SimulationEngine(size=20, seed=42, budget=500_000, resource_budget_per_turn=1)
    results = run_n_ticks(engine, 50)
    assert len(results) == 50
    assert all(r.tick == i + 1 for i, r in enumerate(results))


def test_get_state_snapshot_returns_snapshot():
    engine = SimulationEngine(size=20, seed=0, budget=100_000, resource_budget_per_turn=1)
    engine.step()
    snap = engine.get_state_snapshot()
    assert isinstance(snap, StateSnapshot)
    assert snap.tick == 1
    assert 0.0 <= snap.total_burned_pct <= 100.0
    assert len(snap.grid) == 20


# --- Spec-mandated correctness assertions ---

def test_cells_recomputed_less_than_total_on_average():
    """
    cells_recomputed must be strictly less than cells_total on average across
    the run — this proves the quad-tree is actively reducing work, not just
    present in name.
    """
    engine = SimulationEngine(size=20, seed=42, budget=500_000, resource_budget_per_turn=1)
    results = run_n_ticks(engine, 50)

    # Average ratio: expect < 1.0 on average (quad-tree skips inactive regions)
    avg_ratio = sum(r.cells_recomputed / r.cells_total for r in results) / len(results)
    assert avg_ratio < 1.0, (
        f"Average cells_recomputed/cells_total = {avg_ratio:.3f}. "
        "Quad-tree optimization does not appear to be reducing work."
    )


def test_total_burned_pct_monotone():
    """
    total_burned_pct must be monotonically non-decreasing tick over tick.
    Fire never un-burns a cell.
    """
    engine = SimulationEngine(size=20, seed=7, budget=500_000, resource_budget_per_turn=1)
    prev_pct = 0.0
    for _ in range(50):
        engine.step()
        snap = engine.get_state_snapshot()
        assert snap.total_burned_pct >= prev_pct - 1e-9, (
            f"Burned pct decreased: {snap.total_burned_pct:.4f} < {prev_pct:.4f}"
        )
        prev_pct = snap.total_burned_pct


def test_total_value_saved_monotone():
    """
    total_value_saved must be monotonically non-decreasing — once value is
    saved by defending a property, that saving is never revoked.
    """
    engine = SimulationEngine(size=20, seed=3, budget=5_000_000, resource_budget_per_turn=2)
    prev_saved = 0.0
    for _ in range(50):
        engine.step()
        snap = engine.get_state_snapshot()
        assert snap.total_value_saved >= prev_saved - 1e-9, (
            f"Value saved decreased: {snap.total_value_saved:.2f} < {prev_saved:.2f}"
        )
        prev_saved = snap.total_value_saved


# --- Additional integration checks ---

def test_tick_counter_increments():
    engine = SimulationEngine(size=20, seed=1, budget=100_000, resource_budget_per_turn=1)
    for expected_tick in range(1, 11):
        result = engine.step()
        assert result.tick == expected_tick


def test_cells_recomputed_leq_cells_total():
    """cells_recomputed must never exceed cells_total on any tick."""
    engine = SimulationEngine(size=20, seed=42, budget=500_000, resource_budget_per_turn=1)
    for result in run_n_ticks(engine, 20):
        assert result.cells_recomputed <= result.cells_total


def test_newly_burned_is_non_negative():
    engine = SimulationEngine(size=20, seed=42, budget=500_000, resource_budget_per_turn=1)
    for result in run_n_ticks(engine, 20):
        assert result.newly_burned >= 0


def test_decisions_log_is_populated():
    """decisions_log must contain at least one entry per tick once fire is moving."""
    engine = SimulationEngine(size=20, seed=42, budget=500_000, resource_budget_per_turn=1)
    results = run_n_ticks(engine, 10)
    # At least some ticks should log decisions
    total_log_entries = sum(len(r.decisions_log) for r in results)
    assert total_log_entries > 0


def test_state_snapshot_grid_dimensions():
    engine = SimulationEngine(size=30, seed=99, budget=100_000, resource_budget_per_turn=1)
    engine.step()
    snap = engine.get_state_snapshot()
    assert len(snap.grid) == 30
    assert all(len(row) == 30 for row in snap.grid)


def test_value_saved_this_tick_non_negative():
    engine = SimulationEngine(size=20, seed=5, budget=5_000_000, resource_budget_per_turn=2)
    for result in run_n_ticks(engine, 30):
        assert result.value_saved_this_tick >= 0.0


# --- Phase 9 integration smoke test ---

def test_full_run_smoke():
    """
    100 ticks on size=80, seed=7 must complete without exception and produce
    a nonzero final burned percentage. This is the spec-mandated end-to-end
    integration test covering all engine modules simultaneously.
    """
    engine = SimulationEngine(size=80, seed=7, budget=5_000_000, resource_budget_per_turn=3)
    for _ in range(100):
        engine.step()
    snap = engine.get_state_snapshot()
    assert snap.total_burned_pct > 0.0, (
        f"Expected nonzero burned pct after 100 ticks, got {snap.total_burned_pct}"
    )
    assert snap.tick == 100
