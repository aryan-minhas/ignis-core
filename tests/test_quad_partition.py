"""
Tests for quad_partition.py — tree structure, active leaf flagging, and rebuild.
"""

from igniscore.models import Cell
from igniscore.terrain import generate_terrain
from igniscore.quad_partition import (
    QuadNode,
    build_quadtree,
    get_active_leaves,
    rebuild_active_flags,
    _get_all_leaves,
    _regions_adjacent,
)


# --- Helpers ---

def all_leaves(root: QuadNode) -> list[QuadNode]:
    return _get_all_leaves(root)


def make_uniform_grid(size: int, state: str = "unburned") -> list[list[Cell]]:
    return [
        [Cell(x=x, y=y, elevation=0.5, fuel_load=0.5, state=state) for y in range(size)]
        for x in range(size)
    ]


# --- Structure tests ---

def test_allunburned_single_leaf():
    """Homogeneous grid must produce exactly one leaf and it must not be active."""
    grid = generate_terrain(size=8, seed=0)
    root = build_quadtree(grid, min_leaf_size=2)
    assert root.children is None, "All-unburned grid should produce a single root leaf"
    assert not root.is_active


def test_allburned_single_leaf_active():
    """Fully burning grid is also homogeneous — one leaf, but active."""
    grid = make_uniform_grid(size=8, state="burning")
    root = build_quadtree(grid, min_leaf_size=2)
    assert root.children is None
    assert root.is_active


def test_burning_center_subdivides():
    """
    A single burning cell in an otherwise unburned 8×8 grid forces subdivision.

    Hand-traced tree (tree_size=8, min_leaf_size=2):
      Root (0,0,8) splits at half=4:
        (0,0,4)  — all unburned, leaf
        (4,0,4)  — all unburned, leaf; BUT adjacent to burning leaf → active
        (0,4,4)  — all unburned, leaf; adjacent to burning leaf → active
        (4,4,4)  — not homogeneous, splits at half=2:
            (4,4,2) — contains burning cell → active
            (6,4,2) — unburned, adjacent to (4,4,2) → active
            (4,6,2) — unburned, adjacent to (4,4,2) → active
            (6,6,2) — unburned, shares only CORNER with (4,4,2) → NOT active
    Total leaves: 7. Active leaves: 5. Inactive: (0,0,4), (6,6,2).
    """
    grid = generate_terrain(size=8, seed=0)
    grid[4][4].state = "burning"
    root = build_quadtree(grid, min_leaf_size=2)

    all_l = all_leaves(root)
    active_l = get_active_leaves(root)

    assert root.children is not None, "Tree must have subdivided"
    assert len(all_l) == 7, f"Expected 7 leaves, got {len(all_l)}"
    assert len(active_l) == 5, f"Expected 5 active leaves, got {len(active_l)}"


def test_burning_leaf_at_min_leaf_size():
    """The leaf containing the burning cell must be at most min_leaf_size in size."""
    grid = generate_terrain(size=8, seed=0)
    grid[4][4].state = "burning"
    min_size = 2
    root = build_quadtree(grid, min_leaf_size=min_size)

    burning_leaf = None
    for leaf in all_leaves(root):
        if leaf.x <= 4 < leaf.x + leaf.size and leaf.y <= 4 < leaf.y + leaf.size:
            burning_leaf = leaf
            break

    assert burning_leaf is not None
    assert burning_leaf.size <= min_size
    assert burning_leaf.is_active


def test_inactive_leaves_do_not_touch_fire():
    """
    Inactive leaves must not directly border the burning leaf.

    Note: an inactive leaf CAN be adjacent to an active border leaf — that
    second-hop relationship is intentionally not propagated (the active
    boundary is one leaf thick, not two). Here we only verify that inactive
    leaves are not adjacent to the leaf that actually CONTAINS fire.
    """
    grid = generate_terrain(size=8, seed=0)
    grid[4][4].state = "burning"
    root = build_quadtree(grid, min_leaf_size=2)

    inactive_l = [l for l in all_leaves(root) if not l.is_active]
    burning_l = [l for l in all_leaves(root) if l.is_active and
                 l.x <= 4 < l.x + l.size and l.y <= 4 < l.y + l.size]

    assert burning_l, "No burning leaf found"
    for inactive in inactive_l:
        for burning in burning_l:
            assert not _regions_adjacent(inactive, burning), (
                f"Inactive leaf ({inactive.x},{inactive.y},{inactive.size}) "
                f"is adjacent to the burning leaf ({burning.x},{burning.y},{burning.size})"
            )


# --- get_active_leaves tests ---

def test_get_active_leaves_count_leq_total():
    """Active leaf count is always <= total leaf count."""
    grid = generate_terrain(size=16, seed=42)
    grid[8][8].state = "burning"
    root = build_quadtree(grid, min_leaf_size=2)
    assert len(get_active_leaves(root)) <= len(all_leaves(root))


def test_get_active_leaves_strictly_less_on_partial_fire():
    """When not fully on fire, at least one leaf is inactive."""
    grid = generate_terrain(size=16, seed=42)
    grid[8][8].state = "burning"
    root = build_quadtree(grid, min_leaf_size=2)
    assert len(get_active_leaves(root)) < len(all_leaves(root))


def test_get_active_leaves_all_flagged():
    """Every node returned by get_active_leaves must have is_active=True."""
    grid = generate_terrain(size=8, seed=7)
    grid[3][3].state = "burning"
    root = build_quadtree(grid, min_leaf_size=2)
    for leaf in get_active_leaves(root):
        assert leaf.is_active
        assert leaf.children is None  # must be a leaf, not an internal node


def test_no_active_leaves_when_no_fire():
    """With no burning cells, get_active_leaves returns an empty list."""
    grid = generate_terrain(size=8, seed=0)
    root = build_quadtree(grid, min_leaf_size=2)
    assert get_active_leaves(root) == []


# --- rebuild_active_flags tests ---

def test_rebuild_flags_when_cell_ignites():
    """After a cell is set to burning, rebuild_active_flags makes the root active."""
    grid = generate_terrain(size=8, seed=0)
    root = build_quadtree(grid, min_leaf_size=2)
    assert not root.is_active

    # Simulate a cell igniting; root is a single leaf — flags update in place
    grid[0][0].state = "burning"
    rebuild_active_flags(root, grid)
    assert root.is_active


def test_rebuild_flags_deactivates_when_fire_gone():
    """After all burning cells are marked burned, is_active should drop to False."""
    grid = make_uniform_grid(size=4, state="unburned")
    grid[2][2].state = "burning"
    root = build_quadtree(grid, min_leaf_size=2)
    assert root.is_active

    # Fire is out — mark the cell as burned
    grid[2][2].state = "burned"
    rebuild_active_flags(root, grid)
    assert not root.is_active


# --- regions_adjacent tests ---

def test_regions_adjacent_horizontal():
    a = QuadNode(x=0, y=0, size=4, children=None, is_active=False)
    b = QuadNode(x=4, y=0, size=4, children=None, is_active=False)
    assert _regions_adjacent(a, b)
    assert _regions_adjacent(b, a)


def test_regions_adjacent_vertical():
    a = QuadNode(x=0, y=0, size=4, children=None, is_active=False)
    b = QuadNode(x=0, y=4, size=4, children=None, is_active=False)
    assert _regions_adjacent(a, b)
    assert _regions_adjacent(b, a)


def test_regions_not_adjacent_diagonal():
    """Corner-only contact is NOT considered adjacent (4-connectivity of regions)."""
    a = QuadNode(x=0, y=0, size=4, children=None, is_active=False)
    b = QuadNode(x=4, y=4, size=4, children=None, is_active=False)
    assert not _regions_adjacent(a, b)


def test_regions_not_adjacent_separated():
    a = QuadNode(x=0, y=0, size=2, children=None, is_active=False)
    b = QuadNode(x=4, y=0, size=2, children=None, is_active=False)
    assert not _regions_adjacent(a, b)
