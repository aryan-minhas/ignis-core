"""
Divide-and-conquer engine — quad-tree spatial partitioning for the fire boundary.
"""

from __future__ import annotations

from dataclasses import dataclass

from igniscore.models import Cell


@dataclass
class QuadNode:
    x: int
    y: int
    size: int
    children: list["QuadNode"] | None
    is_active: bool  # True if this leaf contains or borders a burning region


def _next_pow2(n: int) -> int:
    """Smallest power of 2 that is >= n, ensuring clean equal splits at every level."""
    p = 1
    while p < n:
        p <<= 1
    return p


def _all_same_state(
    grid: list[list[Cell]], x: int, y: int, size: int, grid_size: int
) -> bool:
    """Return True if every real cell in [x, x+size) × [y, y+size) shares the same state."""
    x_end = min(x + size, grid_size)
    y_end = min(y + size, grid_size)
    if x >= grid_size or y >= grid_size or x_end <= x or y_end <= y:
        return True
    first = grid[x][y].state
    for nx in range(x, x_end):
        for ny in range(y, y_end):
            if grid[nx][ny].state != first:
                return False
    return True


def _has_burning(
    grid: list[list[Cell]], x: int, y: int, size: int, grid_size: int
) -> bool:
    """Return True if any real cell in [x, x+size) × [y, y+size) is burning."""
    x_end = min(x + size, grid_size)
    y_end = min(y + size, grid_size)
    for nx in range(x, x_end):
        for ny in range(y, y_end):
            if grid[nx][ny].state == "burning":
                return True
    return False


def _build_node(
    grid: list[list[Cell]],
    x: int,
    y: int,
    size: int,
    min_leaf_size: int,
    grid_size: int,
) -> QuadNode:
    """Recursively partition [x, x+size) × [y, y+size) into a QuadNode."""
    # Region entirely outside the real grid — empty, inactive leaf
    if x >= grid_size or y >= grid_size:
        return QuadNode(x=x, y=y, size=size, children=None, is_active=False)

    if _all_same_state(grid, x, y, size, grid_size) or size <= min_leaf_size:
        return QuadNode(
            x=x, y=y, size=size, children=None,
            is_active=_has_burning(grid, x, y, size, grid_size),
        )

    half = size // 2
    children = [
        _build_node(grid, x,        y,        half, min_leaf_size, grid_size),
        _build_node(grid, x + half, y,        half, min_leaf_size, grid_size),
        _build_node(grid, x,        y + half, half, min_leaf_size, grid_size),
        _build_node(grid, x + half, y + half, half, min_leaf_size, grid_size),
    ]
    return QuadNode(
        x=x, y=y, size=size, children=children,
        is_active=any(c.is_active for c in children),
    )


def _get_all_leaves(root: QuadNode) -> list[QuadNode]:
    """Iterative traversal collecting all leaf nodes."""
    leaves: list[QuadNode] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.children is None:
            leaves.append(node)
        else:
            stack.extend(node.children)
    return leaves


def _regions_adjacent(a: QuadNode, b: QuadNode) -> bool:
    """
    True if node a and node b share an edge boundary (4-connectivity of regions).
    Uses nominal sizes — correct for power-of-2 trees where sizes are consistent.
    """
    ax0, ay0 = a.x, a.y
    ax1, ay1 = a.x + a.size, a.y + a.size
    bx0, by0 = b.x, b.y
    bx1, by1 = b.x + b.size, b.y + b.size

    # Right edge of a == left edge of b, y ranges overlap (strict)
    if ax1 == bx0 and ay0 < by1 and ay1 > by0:
        return True
    # Left edge of a == right edge of b
    if ax0 == bx1 and ay0 < by1 and ay1 > by0:
        return True
    # Bottom edge of a == top edge of b
    if ay1 == by0 and ax0 < bx1 and ax1 > bx0:
        return True
    # Top edge of a == bottom edge of b
    if ay0 == by1 and ax0 < bx1 and ax1 > bx0:
        return True

    return False


def _propagate_up(node: QuadNode) -> bool:
    """Post-order pass: set internal node is_active from children (visits all, no short-circuit)."""
    if node.children is None:
        return node.is_active
    results = [_propagate_up(c) for c in node.children]
    node.is_active = any(results)
    return node.is_active


def _apply_adjacency(root: QuadNode) -> None:
    """
    Second pass after building: mark any leaf adjacent to a burning leaf as active,
    then propagate the change up to all internal nodes.
    """
    leaves = _get_all_leaves(root)
    burning_leaves = [leaf for leaf in leaves if leaf.is_active]
    if not burning_leaves:
        return

    for leaf in leaves:
        if not leaf.is_active:
            for burning in burning_leaves:
                if _regions_adjacent(leaf, burning):
                    leaf.is_active = True
                    break

    _propagate_up(root)


def _reset_burning_flags(
    node: QuadNode, grid: list[list[Cell]], grid_size: int
) -> bool:
    """Recursively reset is_active: True only if the region contains burning cells."""
    if node.children is None:
        node.is_active = _has_burning(grid, node.x, node.y, node.size, grid_size)
        return node.is_active
    # Evaluate all children — do not short-circuit
    results = [_reset_burning_flags(c, grid, grid_size) for c in node.children]
    node.is_active = any(results)
    return node.is_active


def build_quadtree(grid: list[list[Cell]], min_leaf_size: int = 2) -> QuadNode:
    """
    Build a spatial quad-tree over the grid.

    Stops subdividing when a region is homogeneous (all cells share one state)
    or when it reaches min_leaf_size. Root size is the next power-of-2 above
    grid_size for clean, equal-area splits. Leaves that contain or border
    burning regions are flagged is_active=True.
    """
    grid_size = len(grid)
    tree_size = _next_pow2(grid_size)
    root = _build_node(grid, 0, 0, tree_size, min_leaf_size, grid_size)
    _apply_adjacency(root)
    return root


def get_active_leaves(root: QuadNode) -> list[QuadNode]:
    """Return all leaf nodes flagged is_active=True (fire zone and its boundary)."""
    result: list[QuadNode] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.children is None:
            if node.is_active:
                result.append(node)
        else:
            stack.extend(node.children)
    return result


def rebuild_active_flags(root: QuadNode, grid: list[list[Cell]]) -> None:
    """
    Recompute all is_active flags on the existing tree from current cell states.
    The tree structure is preserved — only the boolean flags are updated.
    Called each simulation tick after cell states have advanced.
    """
    grid_size = len(grid)
    _reset_burning_flags(root, grid, grid_size)
    _apply_adjacency(root)
