"""
Terrain and wind generation — procedural grid and property placement.
All functions are pure: same arguments always produce the same output.
"""

from __future__ import annotations

import random

import numpy as np

from igniscore.models import Cell, Property, WindState


def _bilinear_upsample(src: np.ndarray, target_size: int) -> np.ndarray:
    """Bilinearly interpolate a small source grid up to (target_size x target_size)."""
    src_h, src_w = src.shape
    row_coords = np.linspace(0, src_h - 1, target_size)
    col_coords = np.linspace(0, src_w - 1, target_size)
    ri, ci = np.meshgrid(row_coords, col_coords, indexing="ij")

    r0 = np.floor(ri).astype(int)
    c0 = np.floor(ci).astype(int)
    r1 = np.minimum(r0 + 1, src_h - 1)
    c1 = np.minimum(c0 + 1, src_w - 1)

    fr = ri - r0
    fc = ci - c0

    return (
        src[r0, c0] * (1 - fr) * (1 - fc)
        + src[r1, c0] * fr * (1 - fc)
        + src[r0, c1] * (1 - fr) * fc
        + src[r1, c1] * fr * fc
    )


def _fractal_noise(rng: np.random.Generator, size: int, octaves: int) -> np.ndarray:
    """
    Build smooth noise by summing coarse-to-fine random grids, each bilinearly
    upsampled to the target size. Higher octaves add fine detail at half amplitude.
    Result is normalized to [0.0, 1.0].
    """
    result = np.zeros((size, size), dtype=float)
    amplitude = 1.0
    total_amplitude = 0.0

    for i in range(octaves):
        coarse_size = max(2, size // (2 ** i))
        layer = _bilinear_upsample(rng.random((coarse_size, coarse_size)), size)
        result += amplitude * layer
        total_amplitude += amplitude
        amplitude *= 0.5

    result /= total_amplitude

    lo, hi = result.min(), result.max()
    if hi > lo:
        result = (result - lo) / (hi - lo)

    return result


def generate_terrain(size: int, seed: int) -> list[list[Cell]]:
    """
    Build a size×size grid of Cells with procedurally generated elevation and fuel_load.
    Fully deterministic: identical (size, seed) always produces an identical grid.
    Elevation and fuel_load are independent noise passes from the same seeded RNG.
    """
    rng = np.random.default_rng(seed)

    # Two separate fractal passes from the same seeded RNG so elevation and
    # fuel_load are correlated in style but not identical in shape.
    elevation_map = _fractal_noise(rng, size, octaves=5)
    fuel_map = _fractal_noise(rng, size, octaves=4)

    grid = []
    for x in range(size):
        row = []
        for y in range(size):
            cell = Cell(
                x=x,
                y=y,
                elevation=float(elevation_map[x, y]),
                fuel_load=float(fuel_map[x, y]),
                state="unburned",
            )
            row.append(cell)
        grid.append(row)

    return grid


def generate_properties(
    grid: list[list[Cell]], count: int, seed: int
) -> list[Property]:
    """
    Place count Property objects at distinct randomly chosen cells.
    Value range: 50k–2M dollars. cost_to_defend is 1–3% of value, loosely
    correlated so higher-value properties cost more to protect.
    """
    size = len(grid)
    rng = random.Random(seed)

    all_coords = [(x, y) for x in range(size) for y in range(size)]
    chosen = rng.sample(all_coords, count)

    properties = []
    for i, (x, y) in enumerate(chosen):
        value = rng.uniform(50_000, 2_000_000)
        cost_to_defend = value * rng.uniform(0.01, 0.03)
        properties.append(
            Property(
                id=f"P{i + 1}",
                x=x,
                y=y,
                value=round(value, 2),
                cost_to_defend=round(cost_to_defend, 2),
            )
        )

    return properties


def generate_wind(seed: int) -> WindState:
    """Return a deterministic WindState for the given seed."""
    rng = random.Random(seed)
    direction_deg = rng.uniform(0.0, 360.0)
    speed = rng.uniform(0.0, 1.0)
    return WindState(direction_deg=direction_deg, speed=speed)
