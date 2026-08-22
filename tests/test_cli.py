"""
Tests for cli.py — all subcommands complete without exception and produce
correct output. Uses types.SimpleNamespace to mock argparse args objects and
contextlib.redirect_stdout to capture printed output.
"""

from __future__ import annotations

import io
from contextlib import redirect_stdout
from types import SimpleNamespace

from igniscore.cli import (
    cmd_run,
    cmd_test_dijkstra,
    cmd_test_knapsack,
    cmd_test_quadtree,
    cmd_test_firefighter,
    cmd_benchmark_firefighter,
)


def capture(fn, *args, **kwargs) -> str:
    """Call fn(*args, **kwargs) with stdout captured; return the output string."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*args, **kwargs)
    return buf.getvalue()


# --- cmd_run ---

def test_cmd_run_no_exception():
    """cmd_run must complete for 5 ticks without raising."""
    args = SimpleNamespace(
        size=20, seed=42, ticks=5, budget=500_000, resource_budget=1, ascii_every=None
    )
    capture(cmd_run, args)


def test_cmd_run_output_contains_tick_lines():
    args = SimpleNamespace(
        size=20, seed=42, ticks=5, budget=500_000, resource_budget=1, ascii_every=None
    )
    out = capture(cmd_run, args)
    assert "Tick" in out
    assert "Final" in out


def test_cmd_run_ascii_every_prints_legend():
    """--ascii-every must produce the fixed legend and grid characters."""
    args = SimpleNamespace(
        size=20, seed=42, ticks=20, budget=500_000, resource_budget=1, ascii_every=10
    )
    out = capture(cmd_run, args)
    assert "Legend:" in out, "ASCII legend must be present"
    assert any(c in out for c in ".:#%+$"), "No grid characters in ASCII output"


def test_cmd_run_ascii_fire_appears():
    """After 40 ticks, burning (#) or burned (%) chars must appear in the ASCII render."""
    args = SimpleNamespace(
        size=20, seed=42, ticks=40, budget=500_000, resource_budget=1, ascii_every=20
    )
    out = capture(cmd_run, args)
    assert "#" in out or "%" in out, "No fire symbols visible after 40 ticks"


def test_cmd_run_legend_count_matches_ascii_every():
    """Legend must appear once per ASCII render (every ascii_every ticks, plus one at burnout)."""
    ticks = 30
    every = 10
    args = SimpleNamespace(
        size=15, seed=1, ticks=ticks, budget=500_000, resource_budget=1,
        ascii_every=every,
    )
    out = capture(cmd_run, args)
    
    # For size=15, seed=1, we know empirically burnout happens at tick 10.
    # The renders will happen at ticks: 10 (burnout final render).
    # If burnout happened at tick 25, renders would be: 10, 20, 25(burnout).
    # Formula for expected renders: (burnout_tick - 1) // every + 1
    burnout_tick = 10 
    expected_renders = (min(ticks, burnout_tick) - 1) // every + 1
    
    assert out.count("Legend:") == expected_renders, (
        f"Expected {expected_renders} Legend lines, got {out.count('Legend:')}"
    )


# --- cmd_test_dijkstra ---

def test_cmd_test_dijkstra_no_exception():
    capture(cmd_test_dijkstra, SimpleNamespace())


def test_cmd_test_dijkstra_all_pass():
    out = capture(cmd_test_dijkstra, SimpleNamespace())
    assert "FAIL" not in out, f"Unexpected FAIL in test-dijkstra:\n{out}"
    assert out.count("PASS") >= 3


# --- cmd_test_knapsack ---

def test_cmd_test_knapsack_no_exception():
    capture(cmd_test_knapsack, SimpleNamespace())


def test_cmd_test_knapsack_all_pass():
    out = capture(cmd_test_knapsack, SimpleNamespace())
    assert "FAIL" not in out, f"Unexpected FAIL in test-knapsack:\n{out}"
    assert out.count("PASS") >= 3


# --- cmd_test_quadtree ---

def test_cmd_test_quadtree_no_exception():
    capture(cmd_test_quadtree, SimpleNamespace())


def test_cmd_test_quadtree_all_pass():
    out = capture(cmd_test_quadtree, SimpleNamespace())
    assert "FAIL" not in out, f"Unexpected FAIL in test-quadtree:\n{out}"
    assert out.count("PASS") >= 3


# --- cmd_test_firefighter ---

def test_cmd_test_firefighter_no_exception():
    capture(cmd_test_firefighter, SimpleNamespace(compare=False))


def test_cmd_test_firefighter_all_pass():
    out = capture(cmd_test_firefighter, SimpleNamespace(compare=False))
    assert "FAIL" not in out, f"Unexpected FAIL in test-firefighter:\n{out}"
    assert "PASS" in out


def test_cmd_test_firefighter_compare_table():
    """--compare must print the solver comparison table with both solver names."""
    out = capture(cmd_test_firefighter, SimpleNamespace(compare=True))
    assert "Firefighter comparison" in out
    assert "Exact B&B" in out
    assert "Greedy heuristic" in out
    assert "Optimality gap" in out


# --- cmd_benchmark_firefighter ---

def test_cmd_benchmark_firefighter_no_exception():
    capture(cmd_benchmark_firefighter, SimpleNamespace(sizes="8,12,16"))


def test_cmd_benchmark_firefighter_output_format():
    out = capture(cmd_benchmark_firefighter, SimpleNamespace(sizes="8,12,16"))
    assert "Nodes" in out
    assert "Edges" in out
    assert "Exact" in out
    # All requested sizes appear in the output
    for size in ("8", "12", "16"):
        assert size in out, f"Size {size} missing from benchmark output"


def test_cmd_benchmark_firefighter_observation_line():
    """Benchmark output must include the NP-hardness observation paragraph."""
    out = capture(cmd_benchmark_firefighter, SimpleNamespace(sizes="8,12"))
    assert "super-polynomially" in out or "Observation" in out
