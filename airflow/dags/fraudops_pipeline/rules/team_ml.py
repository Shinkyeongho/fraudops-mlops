"""The model owner's ml/ folder: preprocessing, candidate settings, approval rules and the predictor.

Its modules (config, preprocessing, training, serving) are imported from that folder instead of being
copied here, so retraining and the first training always use the same rules.
"""

from pathlib import Path
import sys


def use_ml_source(source: Path | str) -> None:
    source = Path(source).resolve()
    if not (source / 'config.py').is_file():
        raise ValueError(f'Expected the team ml directory: {source}')
    sys.path.insert(0, str(source))


def team_minimums() -> tuple[int, int]:
    """New confirmed labels and training frauds that the team requires; call use_ml_source first."""
    from config import RETRAIN_MIN_NEW_FRAUD, RETRAIN_MIN_NEW_LABELS

    return RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD
