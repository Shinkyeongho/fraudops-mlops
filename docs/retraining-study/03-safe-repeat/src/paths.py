"""Folders of topic 3. setup.sh makes them.

HERE/repo      copy of the project code with the changes of this topic
HERE/original  unchanged copy of the retraining DAG
HERE/run       results and logs of every run
"""
import os
from pathlib import Path

HERE = Path(os.environ.get('REPEAT_DIR', Path(__file__).resolve().parents[2] / 'work/03'))
