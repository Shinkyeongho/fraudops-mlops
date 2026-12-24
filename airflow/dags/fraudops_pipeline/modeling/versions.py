"""Which code, libraries and CPU made a result.

The same data can give other numbers after a library change or on another CPU. The comparison key and the
record kept with each result use the functions below, so both name the same code and the same libraries.
"""

import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform

import numpy as np

from fraudops_pipeline.core.files import sha256

PACKAGE = Path(__file__).resolve().parents[1]
ML_FILES = ('config.py', 'training/candidates.py', 'training/evaluate.py',
            'preprocessing/features.py', 'preprocessing/silver.py')
# The libraries that calculate features, models and metrics.
LIBRARIES = ('lightgbm', 'xgboost-cpu', 'scikit-learn', 'pandas', 'numpy')


def code_hashes(ml_source: Path | str | None) -> dict[str, str]:
    # All files of this package: hashing too much only repeats a training, missing one reuses a wrong result.
    files = {f'airflow/{path.relative_to(PACKAGE).as_posix()}': path for path in PACKAGE.rglob('*.py')}
    if ml_source:
        files.update({f'ml/{name}': Path(ml_source) / name for name in ML_FILES})
    return {name: sha256(path) for name, path in files.items()}


def library_versions() -> dict[str, str]:
    return {name: metadata.version(name) for name in LIBRARIES}


def run_versions(ml_source: Path | str | None) -> dict:
    """The record for result.json. The data is not repeated here; the result has its hashes as input_sha256."""
    code = json.dumps(code_hashes(ml_source), sort_keys=True)
    return {
        # Set when the image is built. The hash below identifies the code also without it.
        'code_commit': os.getenv('FRAUDOPS_CODE_VERSION') or None,
        'code_sha256': hashlib.sha256(code.encode()).hexdigest(),
        'python': platform.python_version(),
        'libraries': library_versions(),
        # NumPy orders equal values differently with AVX-512; that alone changed the approval of a candidate
        # (docs/refactoring.md).
        'cpu_features': np.show_config(mode='dicts').get('SIMD Extensions', {}).get('found', []),
    }


def mlflow_tags(result: dict) -> dict[str, str]:
    """The same record as tags of the MLflow run. A result from before the record existed has no tags."""
    versions = result.get('versions')
    if versions is None:
        return {}
    values = {**versions, 'data_sha256': result['input_sha256']}
    return {f'fraudops.{name}': value if isinstance(value, str) else json.dumps(value, sort_keys=True)
            for name, value in values.items() if value is not None}
