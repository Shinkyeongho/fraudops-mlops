"""Reuse a finished comparison when another request has exactly the same inputs."""

import hashlib
import json
import os
from pathlib import Path

from filelock import FileLock

from fraudops_pipeline.core.files import read_json, sha256
from fraudops_pipeline.data.snapshot import snapshot_paths
from fraudops_pipeline.modeling.candidate import run_candidate
from fraudops_pipeline.rules.settings import min_evaluation_fraud


def train_or_reuse(snapshot, output_root, as_of, candidate_model, reference_version, counts, score_policy):
    """Return (result, its path, the comparison key, whether it was reused)."""
    paths, _ = snapshot_paths(snapshot)
    inputs = {name: sha256(path) for name, path in paths.items()}
    key = comparison_key(inputs, as_of, candidate_model, reference_version, score_policy)
    history = Path(output_root) / 'candidate-comparisons'
    history.mkdir(parents=True, exist_ok=True)
    destination = history / key
    result_path = destination / 'result.json'
    with FileLock(str(history / f'{key}.lock'), timeout=0):
        reused = result_path.is_file()
        if reused:
            result = read_json(result_path)
        else:
            result = run_candidate(snapshot, destination, as_of, candidate_model=candidate_model,
                                   score_policy=score_policy)
        if (result['input_sha256'] != inputs or result.get('score_policy') != score_policy
                or result['status'] not in ('candidate_ready', 'skipped_insufficient_evaluation_labels')
                or result['candidate_model'] != candidate_model or result['as_of_day'] != as_of
                or any(result['counts'][k] != counts[k] for k in
                       ('new_confirmed', 'new_fraud', 'train_rows', 'train_fraud'))):
            raise ValueError('Comparison artifact differs from the prepared snapshot or eligibility counts')
    return result, result_path, key, reused


def comparison_key(inputs, as_of, candidate_model, reference_version, score_policy):
    """One key for everything that can change the numbers: data, settings, score points, code, libraries."""
    from importlib.metadata import version

    ml_source = Path(os.environ['FRAUDOPS_ML_SOURCE'])
    package = Path(__file__).resolve().parents[1]
    # All files of this package: hashing too much only repeats a training, missing one reuses a wrong result.
    code = {f'airflow/{path.relative_to(package).as_posix()}': path for path in package.rglob('*.py')}
    code.update({f'ml/{name}': ml_source / name for name in
                 ('config.py', 'training/candidates.py', 'training/evaluate.py',
                  'preprocessing/features.py', 'preprocessing/silver.py')})
    identity = {
        'inputs': inputs, 'as_of_day': as_of, 'candidate_model': candidate_model,
        'reference_version': reference_version, 'score_policy': score_policy,
        'min_evaluation_fraud': min_evaluation_fraud(),
        'code': {name: sha256(path) for name, path in code.items()},
        'runtime': {name: version(name) for name in
                    ('lightgbm', 'xgboost-cpu', 'scikit-learn', 'pandas', 'numpy')},
    }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
