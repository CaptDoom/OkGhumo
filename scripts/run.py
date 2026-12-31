import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
processes = []
try:
    processes.append(subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT,
    ))
    processes.append(subprocess.Popen(
        ["npm", "run", "dev"], cwd=ROOT / "frontend", shell=os.name == "nt",
    ))
    for process in processes:
        process.wait()
finally:
    for process in processes:
        if process.poll() is None:
            process.terminate()
