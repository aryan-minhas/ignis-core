import subprocess
import time
import sys

print("Launching ignis-core GUI...")
p = subprocess.Popen([r".\.venv\Scripts\python", "main_gui.py"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

try:
    print("Waiting 95 seconds for simulation to run...")
    p.wait(timeout=95)
except subprocess.TimeoutExpired:
    print("95 seconds elapsed, terminating the app.")
    p.kill()

out, _ = p.communicate()
print("--- APP CONSOLE OUTPUT ---")
print(out)
print("--- END OF OUTPUT ---")
