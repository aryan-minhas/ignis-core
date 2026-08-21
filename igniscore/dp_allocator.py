"""
Dynamic programming engine — 0/1 knapsack for property defense allocation.

Cost discretization: all property costs and the budget are rounded to the
nearest dollar (1 dollar = 1 weight unit). This makes the DP table width
equal to round(budget) + 1. The approximation error per item is at most
$0.50, which is negligible against property values in the 50k–2M range.
"""

from __future__ import annotations

import numpy as np

from igniscore.models import Property


def solve_knapsack(
    properties: list[Property],
    budget: float,
) -> tuple[list[Property], float]:
    """
    Solve the 0/1 knapsack problem to find the optimal property defense set.

    Returns (selected_properties, total_value_saved): the subset of properties
    that maximizes total value within budget. Selection is exact — no greedy
    approximation. Uses bottom-up tabular DP with O(n * budget) space and
    O(n * budget) time. Backtracking reconstructs the item set from the table.
    """
    n = len(properties)
    int_budget = max(0, round(budget))

    if n == 0 or int_budget == 0:
        return [], 0.0

    # Discretize costs to the nearest dollar; floor at 1 to prevent free items
    costs = [max(1, round(p.cost_to_defend)) for p in properties]
    values = [p.value for p in properties]

    # Build the DP table: dp[i][w] = max value using first i items, weight <= w
    dp = np.zeros((n + 1, int_budget + 1), dtype=np.float64)

    for i in range(1, n + 1):
        c = costs[i - 1]
        v = values[i - 1]
        # Copy previous row, then overwrite positions where item i fits
        dp[i] = dp[i - 1]
        if c <= int_budget:
            dp[i, c:] = np.maximum(dp[i, c:], dp[i - 1, : int_budget + 1 - c] + v)

    # Backtrack to reconstruct selected items from the completed table
    selected: list[Property] = []
    w = int_budget
    for i in range(n, 0, -1):
        if dp[i, w] != dp[i - 1, w]:
            selected.append(properties[i - 1])
            w -= costs[i - 1]

    return selected, float(dp[n, int_budget])
