"""The model owner's ml/ folder: preprocessing, candidate settings, approval rules and the predictor.

Its modules (config, preprocessing, training, serving) are imported from that folder instead of being
copied here, so retraining and the first training always use the same rules.
"""

from pathlib import Path
import sys


def use_ml_source(source):
    source = Path(source).resolve()
    if not (source / 'config.py').is_file():
        raise ValueError(f'Expected the team ml directory: {source}')
    sys.path.insert(0, str(source))
