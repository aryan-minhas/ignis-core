"""
NP-complete engine — exact branch-and-bound and greedy heuristic
for the firefighter problem on graph subsets.
"""

from __future__ import annotations

import time
from itertools import combinations


def _firefighter_bb(
    graph: dict[int, list[int]],
    burning: set[int],
    defended: set[int],
    budget: int,
    best_ref: list[int],
) -> tuple[int, set[int]]:
    """
    Recursive branch-and-bound for the firefighter problem.

    Each call represents one game turn: choose up to budget nodes from the
    threatened set to defend, then let fire spread to the rest. Prunes any
    branch where the current burned count already meets or exceeds the best
    complete solution found so far.

    Returns (min_burned_count, defended_set_for_that_outcome).
    """
    threatened = {
        nbr
        for node in burning
        for nbr in graph[node]
        if nbr not in burning and nbr not in defended
    }

    # Terminal: fire has no more cells to spread to
    if not threatened:
        count = len(burning)
        if count < best_ref[0]:
            best_ref[0] = count
        return count, set(defended)

    # Prune: burning can only grow; no branch from here can beat the current best
    if len(burning) >= best_ref[0]:
        return len(burning), set(defended)

    k = min(budget, len(threatened))
    # Try higher-degree defenses first — tighter upper bound sooner means more pruning
    threatened_ordered = sorted(threatened, key=lambda n: -len(graph[n]))

    best_count = best_ref[0]
    best_def: set[int] = set(defended)

    for to_defend in combinations(threatened_ordered, k):
        new_defended = defended | set(to_defend)
        new_burning = burning | (threatened - new_defended)

        if len(new_burning) >= best_ref[0]:
            continue

        count, final_def = _firefighter_bb(
            graph, new_burning, new_defended, budget, best_ref
        )
        if count < best_count:
            best_count = count
            best_def = final_def

    return best_count, best_def


def solve_exact(
    graph: dict[int, list[int]],
    fire_start: int,
    budget_per_turn: int,
) -> tuple[set[int], int, float]:
    """
    Exact solution to the firefighter problem via branch-and-bound.

    Returns (defended_nodes, burned_count, runtime_seconds).
    burned_count is the minimum achievable across all defense strategies.
    Exhaustive within the pruned search tree — guaranteed optimal.
    Only practical on graphs with <= ~18 nodes.
    """
    t0 = time.perf_counter()
    best_ref = [len(graph)]  # upper bound: worst case is all nodes burning
    burned, defended_set = _firefighter_bb(
        graph, {fire_start}, set(), budget_per_turn, best_ref
    )
    return defended_set, burned, time.perf_counter() - t0


def solve_heuristic(
    graph: dict[int, list[int]],
    fire_start: int,
    budget_per_turn: int,
) -> tuple[set[int], int, float]:
    """
    Greedy solution to the firefighter problem.

    Each turn, defends the budget_per_turn threatened nodes (adjacent to fire,
    not yet defended) with the highest degree. Ties broken by ascending node id
    for fully deterministic output.
    Returns (defended_nodes, burned_count, runtime_seconds).
    """
    t0 = time.perf_counter()
    burning: set[int] = {fire_start}
    defended: set[int] = set()

    while True:
        threatened = {
            nbr
            for node in burning
            for nbr in graph[node]
            if nbr not in burning and nbr not in defended
        }

        if not threatened:
            break

        # Defend the most-connected threatened nodes first; id breaks ties
        candidates = sorted(threatened, key=lambda n: (-len(graph[n]), n))
        newly_defended = set(candidates[:budget_per_turn])
        defended |= newly_defended

        new_burning = threatened - defended
        burning |= new_burning

    return defended, len(burning), time.perf_counter() - t0
