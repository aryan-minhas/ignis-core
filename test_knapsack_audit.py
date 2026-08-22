import sys
import os

sys.path.insert(0, os.path.abspath('.'))

from igniscore.simulation import SimulationEngine

engine = SimulationEngine(size=100, seed=99, budget=8_000_000, resource_budget_per_turn=3)

print("Starting knapsack stress test...")
while True:
    result = engine.step()
    for log in result.decisions_log:
        if "Knapsack" in log:
            print(f"Tick {result.tick}: {log}")
    if result.is_burnout:
        print("Burnout reached.")
        break
