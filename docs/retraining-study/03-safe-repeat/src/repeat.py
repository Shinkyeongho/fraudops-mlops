"""Eight weekly requests, first through the changed copy, then through the unchanged DAG: repeat.py [history|original ...]"""
import subprocess
import sys
import time
from pathlib import Path

for code in sys.argv[1:] or ('history', 'original'):
    for day in range(155, 205, 7):
        started = time.time()
        subprocess.run([sys.executable, str(Path(__file__).with_name('request.py')), code, f'repeat-{code}', f'{code}-day{day}', str(day)], check=True)
        print(code, day, round(time.time() - started), 's', flush=True)
