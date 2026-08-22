"""
CLI entry point for IgnisCore — wildfire propagation and resource triage engine.

Subcommands:
    run                 Run the simulation tick-by-tick with optional ASCII renders.
    test-dijkstra       Verify the Dijkstra wavefront engine with PASS/FAIL output.
    test-knapsack       Verify the 0/1 knapsack allocator.
    test-quadtree       Verify the quad-tree partitioner.
    test-firefighter    Verify firefighter solvers; --compare prints a side-by-side table.
    benchmark-firefighter  Runtime scaling table across graph sizes.
"""

from __future__ import annotations

import argparse
import random

from igniscore.models import Cell, Property, WindState
from igniscore.simulation import SimulationEngine
from igniscore.terrain import generate_terrain, generate_properties, generate_wind
from igniscore.graph_search import compute_arrival_times, edge_weight
from igniscore.quad_partition import (
    build_quadtree,
    get_active_leaves,
    _get_all_leaves,
)
from igniscore.dp_allocator import solve_knapsack
from igniscore.np_firefighter import solve_exact, solve_heuristic


_LEGEND = (
    "Legend: . low-fuel  : high-fuel  # burning  % burned  + defended  $ property"
)


def _render_ascii(
    grid: list[list[Cell]], properties: list[Property], size: int
) -> None:
    """Print the full grid as a fixed-symbol ASCII map with the spec legend above it."""
    prop_cells = {(p.x, p.y) for p in properties}
    print(_LEGEND)
    for y in range(size):
        row = []
        for x in range(size):
            cell = grid[x][y]
            if (x, y) in prop_cells:
                row.append("$")
            elif cell.state == "burning":
                row.append("#")
            elif cell.state == "burned":
                row.append("%")
            elif cell.state == "defended":
                row.append("+")
            elif cell.fuel_load >= 0.5:
                row.append(":")
            else:
                row.append(".")
        print("".join(row))


def _run_check(label: str, fn) -> bool:
    """Execute fn; print '  PASS' or '  FAIL' with label. Returns True on pass."""
    try:
        fn()
        print(f"  PASS  {label}")
        return True
    except AssertionError as exc:
        print(f"  FAIL  {label}: {exc}")
        return False
    except Exception as exc:
        print(f"  FAIL  {label}: {type(exc).__name__}: {exc}")
        return False


# --- Subcommand handlers ---

def cmd_run(args) -> None:
    engine = SimulationEngine(
        size=args.size,
        seed=args.seed,
        budget=args.budget,
        resource_budget_per_turn=args.resource_budget,
    )
    print(f"IgnisCore run | size={args.size}  seed={args.seed}  ticks={args.ticks}")
    print(f"Budget: ${args.budget:,.0f}  Resource budget/tick: {args.resource_budget}")
    print("-" * 72)

    for _ in range(args.ticks):
        result = engine.step()
        print(
            f"Tick {result.tick:3d} | "
            f"new fire: {result.newly_burned:4d} cells | "
            f"saved: ${result.value_saved_this_tick:>12,.0f} | "
            f"cells: {result.cells_recomputed}/{result.cells_total}"
        )

        if result.is_burnout:
            print("--- Burnout reached ---")
            if args.ascii_every:
                snap = engine.get_state_snapshot()
                print(
                    f"\n--- Final Burnout State | burned: {snap.total_burned_pct:.1f}% ---"
                )
                _render_ascii(snap.grid, snap.properties, args.size)
                print()
            break

        if args.ascii_every and result.tick % args.ascii_every == 0:
            snap = engine.get_state_snapshot()
            print(
                f"\n--- Tick {result.tick} | burned: {snap.total_burned_pct:.1f}% ---"
            )
            _render_ascii(snap.grid, snap.properties, args.size)
            print()

    snap = engine.get_state_snapshot()
    print("-" * 72)
    print(
        f"Final | burned: {snap.total_burned_pct:.1f}%  "
        f"value saved: ${snap.total_value_saved:,.0f}"
    )


def cmd_test_dijkstra(args) -> None:
    print("=== test-dijkstra ===")

    def t1():
        c1 = Cell(x=0, y=0, elevation=0.5, fuel_load=0.5, state="unburned")
        c2 = Cell(x=1, y=0, elevation=0.5, fuel_load=0.5, state="unburned")
        wind = WindState(direction_deg=0.0, speed=0.0)
        w = edge_weight(c1, c2, wind)
        # base=1, fuel_factor=0.7, wind=1.0, slope=1.0 → weight=1/0.7
        expected = 1.0 / (0.2 + 0.5)
        assert abs(w - expected) < 1e-9, f"Expected {expected:.6f}, got {w:.6f}"

    _run_check("edge_weight: flat uniform no-wind orthogonal = 1/0.7", t1)

    def t2():
        size = 5
        grid = generate_terrain(size, seed=0)
        for x in range(size):
            for y in range(size):
                grid[x][y].elevation = 0.5
                grid[x][y].fuel_load = 0.5
        wind = WindState(direction_deg=0.0, speed=0.0)
        arr = compute_arrival_times(grid, [(0, 2)], wind)
        for x in range(1, size):
            assert arr[(x, 2)] > arr[(x - 1, 2)], (
                f"Not monotone at x={x}: {arr[(x,2)]:.4f} <= {arr[(x-1,2)]:.4f}"
            )

    _run_check("1-D flat uniform: arrivals monotonically increasing left->right", t2)

    def t3():
        size = 5
        grid = generate_terrain(size, seed=0)
        for x in range(size):
            for y in range(size):
                grid[x][y].elevation = 0.5
                grid[x][y].fuel_load = 0.5
        arr_zero = compute_arrival_times(grid, [(0, 2)], WindState(0.0, 0.0))
        arr_wind = compute_arrival_times(grid, [(0, 2)], WindState(90.0, 0.8))
        assert arr_wind[(4, 2)] < arr_zero[(4, 2)], (
            f"Tailwind should be faster: {arr_wind[(4,2)]:.4f} >= {arr_zero[(4,2)]:.4f}"
        )

    _run_check("tailwind (E, speed=0.8) accelerates fire to eastern target", t3)


def cmd_test_knapsack(args) -> None:
    print("=== test-knapsack ===")

    def t1():
        props = [
            Property("P1", 0, 0, 60.0, 10.0),
            Property("P2", 0, 0, 100.0, 20.0),
            Property("P3", 0, 0, 120.0, 30.0),
        ]
        selected, value = solve_knapsack(props, budget=50.0)
        assert abs(value - 220.0) < 1e-9, f"Expected 220.0, got {value}"
        ids = {p.id for p in selected}
        assert ids == {"P2", "P3"}, f"Expected {{P2, P3}}, got {ids}"

    _run_check("(60,10),(100,20),(120,30) budget=50 -> value=220, items={P2,P3}", t1)

    def t2():
        props = [Property("P1", 0, 0, 100.0, 10.0)]
        sel, val = solve_knapsack(props, budget=0.0)
        assert sel == [] and val == 0.0

    _run_check("budget=0 -> empty selection, value 0", t2)

    def t3():
        props = [
            Property("P1", 0, 0, 60.0, 10.0),
            Property("P2", 0, 0, 100.0, 20.0),
            Property("P3", 0, 0, 120.0, 30.0),
        ]
        sel, val = solve_knapsack(props, budget=70.0)
        assert len(sel) == 3 and abs(val - 280.0) < 1e-9

    _run_check("budget > total cost -> all 3 items selected, value=280", t3)


def cmd_test_quadtree(args) -> None:
    print("=== test-quadtree ===")

    def t1():
        grid = generate_terrain(size=8, seed=0)
        root = build_quadtree(grid, min_leaf_size=2)
        assert root.children is None, "All-unburned grid should be a single leaf"
        assert not root.is_active

    _run_check("all-unburned 8x8 -> single leaf, is_active=False", t1)

    def t2():
        grid = generate_terrain(size=8, seed=0)
        grid[4][4].state = "burning"
        root = build_quadtree(grid, min_leaf_size=2)
        all_leaves = _get_all_leaves(root)
        active_leaves = get_active_leaves(root)
        assert root.children is not None, "Grid must have subdivided"
        assert len(active_leaves) < len(all_leaves), (
            f"Expected active < total, got {len(active_leaves)} == {len(all_leaves)}"
        )

    _run_check("center-burning 8x8 -> subdivides, active < total leaves", t2)

    def t3():
        grid = generate_terrain(size=16, seed=42)
        grid[8][8].state = "burning"
        root = build_quadtree(grid, min_leaf_size=2)
        all_leaves = _get_all_leaves(root)
        active_leaves = get_active_leaves(root)
        assert len(active_leaves) < len(all_leaves)

    _run_check("16x16 partial fire: active_count strictly < total_count", t3)


def cmd_test_firefighter(args) -> None:
    print("=== test-firefighter ===")

    def t1():
        graph = {0: [1], 1: [0, 2], 2: [1, 3], 3: [2, 4], 4: [3]}
        _, burned, _ = solve_exact(graph, fire_start=0, budget_per_turn=1)
        assert burned == 1, f"Expected burned=1, got {burned}"

    _run_check("exact: path graph, defend node 1 -> fire stopped, burned=1", t1)

    def t2():
        graph = {0: [1, 2, 3], 1: [0], 2: [0], 3: [0]}
        _, ex, _ = solve_exact(graph, 0, 1)
        _, h, _ = solve_heuristic(graph, 0, 1)
        assert h >= ex, f"Heuristic ({h}) < exact ({ex})"

    _run_check("heuristic burned >= exact burned (star graph)", t2)

    if not args.compare:
        return

    # Side-by-side comparison table on an 11-node tree
    graph = {
        0: [1, 2, 3, 4],
        1: [0, 5, 6], 2: [0, 7, 8],
        3: [0, 9],    4: [0, 10],
        5: [1], 6: [1], 7: [2], 8: [2], 9: [3], 10: [4],
    }
    def_exact, burned_exact, rt_exact = solve_exact(graph, 0, 1)
    def_heur,  burned_heur,  rt_heur  = solve_heuristic(graph, 0, 1)

    print()
    print("--- Firefighter comparison: 11-node tree, budget=1/turn ---")
    print(f"{'Solver':22s}  {'Burned':>8}  {'Defended':>8}  {'Runtime':>10}")
    print("-" * 56)
    print(f"{'Exact B&B':22s}  {burned_exact:>8d}  {len(def_exact):>8d}  {rt_exact*1000:>8.3f}ms")
    print(f"{'Greedy heuristic':22s}  {burned_heur:>8d}  {len(def_heur):>8d}  {rt_heur*1000:>8.3f}ms")
    gap = burned_heur - burned_exact
    note = "heuristic matches optimal" if gap == 0 else f"heuristic suboptimal by {gap} node(s)"
    print(f"\nOptimality gap: {gap}  ({note})")


def cmd_benchmark_firefighter(args) -> None:
    print("=== benchmark-firefighter ===")
    sizes = [int(s.strip()) for s in args.sizes.split(",")]

    print(
        f"\n{'Nodes':>6}  {'Edges':>6}  {'Exact burned':>14}  "
        f"{'Exact rt':>12}  {'Heur rt':>10}"
    )
    print("-" * 56)

    for n in sizes:
        rng = random.Random(42)
        g: dict[int, list[int]] = {i: [] for i in range(n)}
        nodes = list(range(n))
        rng.shuffle(nodes)
        # Spanning tree for connectivity
        for i in range(1, n):
            parent = nodes[rng.randint(0, i - 1)]
            child = nodes[i]
            g[parent].append(child)
            g[child].append(parent)
        # Extra random edges for density
        for _ in range(max(4, n // 2)):
            a, b = rng.randint(0, n - 1), rng.randint(0, n - 1)
            if a != b and b not in g[a]:
                g[a].append(b)
                g[b].append(a)

        edges = sum(len(v) for v in g.values()) // 2
        _, burned_e, rt_e = solve_exact(g, fire_start=0, budget_per_turn=1)
        _, burned_h, rt_h = solve_heuristic(g, fire_start=0, budget_per_turn=1)

        print(
            f"{n:>6d}  {edges:>6d}  {burned_e:>14d}  "
            f"{rt_e*1000:>10.3f}ms  {rt_h*1000:>8.3f}ms"
        )

    print()
    print("Observation: exact runtime grows super-polynomially with graph size;")
    print("the greedy heuristic stays near-constant - motivating its use for")
    print("scenarios beyond ~18 nodes.")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m igniscore.cli",
        description="IgnisCore — wildfire propagation and resource triage engine",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # run
    p_run = sub.add_parser("run", help="Run the wildfire simulation")
    p_run.add_argument("--size", type=int, default=60)
    p_run.add_argument("--seed", type=int, default=42)
    p_run.add_argument("--ticks", type=int, default=80)
    p_run.add_argument("--budget", type=float, default=500_000)
    p_run.add_argument(
        "--resource-budget", type=int, default=3, dest="resource_budget"
    )
    p_run.add_argument(
        "--ascii-every", type=int, default=None, dest="ascii_every",
        metavar="N", help="Print ASCII grid render every N ticks",
    )

    # test subcommands
    sub.add_parser("test-dijkstra",  help="Verify Dijkstra wavefront engine")
    sub.add_parser("test-knapsack",  help="Verify 0/1 knapsack allocator")
    sub.add_parser("test-quadtree",  help="Verify quad-tree D&C partitioner")

    p_ff = sub.add_parser("test-firefighter", help="Verify firefighter solvers")
    p_ff.add_argument(
        "--compare", action="store_true",
        help="Print exact vs heuristic side-by-side comparison table",
    )

    p_bm = sub.add_parser(
        "benchmark-firefighter", help="Runtime scaling benchmark across graph sizes"
    )
    p_bm.add_argument(
        "--sizes", type=str, default="8,12,16,20",
        metavar="N1,N2,...", help="Comma-separated node counts to benchmark",
    )

    args = parser.parse_args()

    _dispatch = {
        "run":                  cmd_run,
        "test-dijkstra":        cmd_test_dijkstra,
        "test-knapsack":        cmd_test_knapsack,
        "test-quadtree":        cmd_test_quadtree,
        "test-firefighter":     cmd_test_firefighter,
        "benchmark-firefighter": cmd_benchmark_firefighter,
    }
    _dispatch[args.command](args)


if __name__ == "__main__":
    main()
