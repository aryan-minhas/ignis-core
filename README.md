# IgnisCore

IgnisCore is a high-performance 2D wildfire propagation and resource triage engine. It models fire spread across procedurally generated terrain using a Dijkstra wavefront algorithm with anisotropic edge weights accounting for slope, fuel load, and wind. A divide-and-conquer quad-tree narrows computation to the active fire boundary each tick. Resource allocation at each tick is solved as a 0/1 knapsack problem, and cell defense sequencing is handled via an exact branch-and-bound firefighter solver with a greedy heuristic fallback for large graphs.

## Setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

## Running Tests

```bash
pytest -v
```

## Running the CLI

```bash
python -m igniscore.cli --help
python -m igniscore.cli run --size 60 --seed 42 --ticks 80 --budget 500000 --resource-budget 3
python -m igniscore.cli run --size 60 --seed 42 --ticks 80 --ascii-every 10
python -m igniscore.cli test-dijkstra
python -m igniscore.cli test-knapsack
python -m igniscore.cli test-quadtree
python -m igniscore.cli test-firefighter --compare
python -m igniscore.cli benchmark-firefighter --sizes 8,12,16,20
```
