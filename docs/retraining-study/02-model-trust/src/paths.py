"""Topic 2 uses the folders and settings of topic 1 (01-retraining-timing/src/common.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / '01-retraining-timing/src'))
from common import *
