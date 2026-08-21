"""
Tests for np_firefighter.py — exact optimality, heuristic bound, pruning timing.
"""

import time
import random

from igniscore.np_firefighter import solve_exact, solve_heuristic


# --- Graph factories ---

def make_path_graph(n: int) -> dict[int, list[int]]:
    """Linear chain 0-1-2-..-(n-1)."""
    g: dict[int, list[int]] = {i: [] for i in range(n)}
    for i in range(n - 1):
        g[i].append(i + 1)
        g[i + 1].append(i)
    return g


def make_star_graph(n_leaves: int) -> dict[int, list[int]]:
    """Node 0 is the center; nodes 1..n_leaves are leaves."""
    g: dict[int, list[int]] = {0: list(range(1, n_leaves + 1))}
    for i in range(1, n_leaves + 1):
        g[i] = [0]
    return g


def make_random_connected_graph(
    n: int, seed: int, extra_edges: int = 8
) -> dict[int, list[int]]:
    """Random connected graph: spanning tree + extra random edges."""
    rng = random.Random(seed)
    g: dict[int, list[int]] = {i: [] for i in range(n)}
    nodes = list(range(n))
    rng.shuffle(nodes)
    for i in range(1, n):
        parent = nodes[rng.randint(0, i - 1)]
        child = nodes[i]
        g[parent].append(child)
        g[child].append(parent)
    for _ in range(extra_edges):
        a = rng.randint(0, n - 1)
        b = rng.randint(0, n - 1)
        if a != b and b not in g[a]:
            g[a].append(b)
            g[b].append(a)
    return g


# --- Exact solver correctness ---

def test_exact_path_stops_at_first_node():
    """
    Path 0-1-2-3-4, fire at 0, budget=1.
    Hand-traced optimal: defend node 1 in turn 1 → fire is immediately contained.
    burned_count = 1 (only fire_start).
    """
    graph = make_path_graph(5)
    defended, burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
    assert burned == 1, f"Expected 1, got {burned}"
    assert 1 in defended, "Node 1 must be defended to contain fire"


def test_exact_star_saves_one_leaf():
    """
    Star (center=0, leaves=1,2,3), fire at center, budget=1.
    Turn 1: all 3 leaves are immediately threatened. We save exactly 1.
    burned = center + 2 undefended leaves = 3.
    """
    graph = make_star_graph(3)
    defended, burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
    assert burned == 3, f"Expected 3, got {burned}"
    assert len(defended) == 1


def test_exact_budget2_contains_fire_on_path3():
    """
    Path 0-1-2, fire at center (1), budget=2.
    Both endpoints threatened simultaneously; budget=2 defends both → fire stops.
    burned = 1 (only fire_start node 1).
    """
    graph = {0: [1], 1: [0, 2], 2: [1]}
    defended, burned, _ = solve_exact(graph, fire_start=1, budget_per_turn=2)
    assert burned == 1
    assert 0 in defended and 2 in defended


def test_exact_isolated_fire_start():
    """Fire_start has no neighbors — nothing else can burn, no defense needed."""
    graph = {0: [], 1: [2], 2: [1]}
    defended, burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
    assert burned == 1
    assert len(defended) == 0


def test_exact_returns_correct_types():
    graph = make_path_graph(4)
    defended, burned, runtime = solve_exact(graph, fire_start=0, budget_per_turn=1)
    assert isinstance(defended, set)
    assert isinstance(burned, int)
    assert isinstance(runtime, float)
    assert burned >= 1  # fire_start always burns
    assert runtime >= 0.0


def test_exact_defended_disjoint_from_burning():
    """
    Defended nodes must be safe (not burning). Verify indirectly: the union of
    defended nodes and (burned - {fire_start}) cannot exceed total nodes - 1.
    """
    graph = make_random_connected_graph(n=10, seed=5, extra_edges=4)
    defended, burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
    n = len(graph)
    assert burned + len(defended) <= n


# --- Heuristic correctness ---

def test_heuristic_path_graph():
    """Heuristic on a path graph: only 1 threatened node per turn, always optimal."""
    graph = make_path_graph(5)
    defended, burned, runtime = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
    assert burned == 1
    assert isinstance(runtime, float)


def test_heuristic_returns_correct_types():
    graph = make_path_graph(4)
    defended, burned, runtime = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
    assert isinstance(defended, set)
    assert isinstance(burned, int)
    assert isinstance(runtime, float)
    assert burned >= 1


def test_heuristic_deterministic():
    """Same inputs must always produce identical results."""
    graph = make_random_connected_graph(n=12, seed=7, extra_edges=5)
    r1 = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
    r2 = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
    assert r1[0] == r2[0]  # defended set
    assert r1[1] == r2[1]  # burned count


def test_heuristic_fire_start_never_defended():
    """fire_start is already burning — it must not appear in the defended set."""
    graph = make_random_connected_graph(n=10, seed=3, extra_edges=4)
    defended, _, _ = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
    assert 0 not in defended


# --- Heuristic >= exact (fundamental correctness property) ---

def test_heuristic_geq_exact_on_path():
    graph = make_path_graph(5)
    _, exact_burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
    _, heuristic_burned, _ = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
    assert heuristic_burned >= exact_burned


def test_heuristic_geq_exact_on_star():
    graph = make_star_graph(4)
    _, exact_burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
    _, heuristic_burned, _ = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
    assert heuristic_burned >= exact_burned


def test_heuristic_geq_exact_on_multiple_random_graphs():
    """
    The heuristic can never beat the exact optimal — it can only tie or lose.
    Verified across 6 random small graphs.
    """
    for seed in range(6):
        graph = make_random_connected_graph(n=10, seed=seed, extra_edges=4)
        _, exact_burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
        _, heuristic_burned, _ = solve_heuristic(graph, fire_start=0, budget_per_turn=1)
        assert heuristic_burned >= exact_burned, (
            f"seed={seed}: heuristic ({heuristic_burned}) < exact ({exact_burned})"
        )


# --- Pruning speed test ---

def test_exact_16node_graph_completes_within_time_limit():
    """
    solve_exact on a 16-node random graph must finish within 5 seconds.

    Without branch-and-bound pruning, the search tree can have O(C(n,b)^turns)
    branches — intractable for this size. Passing this test proves that pruning
    (`len(burning) >= best_ref[0]`) is actively cutting branches, not just present
    in the code.
    """
    graph = make_random_connected_graph(n=16, seed=42, extra_edges=10)
    t0 = time.perf_counter()
    defended, burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
    elapsed = time.perf_counter() - t0

    assert elapsed < 5.0, f"solve_exact took {elapsed:.2f}s — pruning may not be effective"
    assert 1 <= burned <= 16
