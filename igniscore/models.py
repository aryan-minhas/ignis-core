"""
Core data model — pure dataclasses, zero computation.
All engine modules import from here; nothing here imports from the engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Cell:
    x: int
    y: int
    elevation: float       # 0.0–1.0 normalized terrain height
    fuel_load: float       # 0.0–1.0 normalized combustible material
    state: str             # "unburned" | "burning" | "burned" | "defended"
    arrival_time: float | None = None   # set by Dijkstra; None until fire reaches this cell


@dataclass
class Property:
    id: str
    x: int
    y: int
    value: float           # monetary value in dollars
    cost_to_defend: float  # resource cost to defend this property


@dataclass
class WindState:
    direction_deg: float   # compass bearing 0–360, where 0/360 = north
    speed: float           # 0.0–1.0 normalized wind speed


@dataclass
class Resource:
    id: str
    name: str
    unit_cost: float       # cost per unit of this resource type
