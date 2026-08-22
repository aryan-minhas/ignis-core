import sys
import os

sys.path.insert(0, os.path.abspath('.'))

from igniscore.simulation import SimulationEngine

engine = SimulationEngine(size=80, seed=42, budget=5_000_000, resource_budget_per_turn=3)

print("Starting audit run...")
while True:
    result = engine.step()
    for log in result.decisions_log:
        if "Firefighter" in log:
            print(f"Tick {result.tick}: {log}")
    if result.is_burnout:
        print("Burnout reached.")
        break
