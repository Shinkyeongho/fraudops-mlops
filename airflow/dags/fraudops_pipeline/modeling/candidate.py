"""Train the candidate of one run on a prepared snapshot and compare it with the serving model."""

import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fraudops_pipeline.core.files import read_json, sha256
from fraudops_pipeline.data.snapshot import is_team_gold, prepare_inputs, snapshot_paths
from fraudops_pipeline.modeling.evaluation import compare_reference
from fraudops_pipeline.modeling.pytorch_baseline import fit_candidate
from fraudops_pipeline.modeling.team_candidate import fit_candidate_group, fit_team_candidate
from fraudops_pipeline.modeling.versions import run_versions
from fraudops_pipeline.rules.score_policy import resolve_policy
from fraudops_pipeline.rules.settings import MIN_NEW_LABELS, MIN_TRAIN_FRAUD
from fraudops_pipeline.rules.team_ml import team_minimums, use_ml_source

LOGGER = logging.getLogger(__name__)
# What must be equal before an existing output folder counts as the result of the same run.
RUN_IDENTITY = ('as_of_day', 'input_sha256', 'min_new_labels', 'min_train_fraud', 'candidate_model', 'score_policy')


def run_candidate(snapshot, output, as_of_day, *, min_new_labels=MIN_NEW_LABELS, min_new_fraud=MIN_TRAIN_FRAUD,
                  ml_source=None, candidate_model=None, score_policy=None):
    """Train and compare one run, or return its stored result when the output folder already exists.

    score_policy is the policy fixed when the run started; a direct call without one reads it now
    (database, or the default points without a database). min_new_fraud is the number of frauds in the
    whole training period; the keyword keeps its first name.
    """
    score_policy = score_policy or resolve_policy()
    output, snapshot = Path(output), Path(snapshot)
    team_gold = is_team_gold(snapshot)
    kind = candidate_model or ('lightgbm' if team_gold else 'legacy_pytorch')
    if kind == 'both' and not team_gold:
        raise ValueError('Two-candidate comparison requires a team Gold snapshot')
    ml_source = (ml_source or os.getenv('FRAUDOPS_ML_SOURCE')) if team_gold else None
    if ml_source:
        use_ml_source(ml_source)
        if (min_new_labels, min_new_fraud) != (MIN_NEW_LABELS, MIN_TRAIN_FRAUD):
            raise ValueError('Use team configuration for Gold retraining minimums')
        min_new_labels, min_new_fraud = team_minimums()
    summary, inputs = prepare_inputs(snapshot, as_of_day, min_new_labels, min_new_fraud)
    summary.update(candidate_model=kind, score_policy=score_policy)
    if output.exists():
        return stored_result(output, summary)

    summary['versions'] = run_versions(ml_source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='candidate-', dir=output.parent) as staging:
        bundle = Path(staging)
        if inputs is not None:
            if team_gold and not ml_source:
                raise ValueError('Team Gold training requires FRAUDOPS_ML_SOURCE or --ml-source')
            train = train_team_candidate if team_gold else train_csv_candidate
            summary.update(train(snapshot, inputs, bundle, summary))
            summary['status'] = 'candidate_ready'
        require_unchanged(snapshot, summary['input_sha256'])
        (bundle / 'result.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        bundle.rename(output)
    LOGGER.info('status=%s as_of_day=%s score_policy=%s counts=%s audit=%s comparison_status=%s',
                summary['status'], as_of_day, score_policy['policy_version'], summary['counts'],
                {split: {k: v for k, v in audit.items() if k != 'feature_null_counts'}
                 for split, audit in summary['audit'].items()},
                summary.get('comparison', {}).get('status'))
    return summary


def stored_result(output: Path, summary: dict) -> dict:
    """The result of an earlier attempt of the same run. The same folder with other inputs is an error."""
    existing = read_json(output / 'result.json')
    if any(existing.get(key) != summary[key] for key in RUN_IDENTITY):
        raise ValueError('Existing run has different inputs; use a new output path')
    return existing


def train_team_candidate(snapshot: Path, inputs, bundle: Path, summary: dict) -> dict:
    as_of_day, kind, score_policy = summary['as_of_day'], summary['candidate_model'], summary['score_policy']
    if kind == 'both':
        return fit_candidate_group(snapshot, inputs, bundle, as_of_day, summary, score_policy)
    return fit_team_candidate(snapshot, inputs, bundle, as_of_day, kind, score_policy)


def train_csv_candidate(snapshot: Path, inputs, bundle: Path, summary: dict) -> dict:
    """The small PyTorch network; the only candidate for snapshots without the team's features."""
    if summary['candidate_model'] != 'legacy_pytorch':
        raise ValueError('Select a team Gold snapshot to use a team candidate algorithm')
    _, validation, _, calibration = inputs
    metrics = fit_candidate(inputs, bundle, summary['score_policy'])
    return {'metrics': metrics,
            'comparison': compare_reference(snapshot, validation, metrics, calibration is not None,
                                            summary['as_of_day'], summary['score_policy'])}


def require_unchanged(snapshot: Path, expected: dict) -> None:
    """The result names the hashes of its inputs, so the inputs must still be those files at the end."""
    current, _ = snapshot_paths(snapshot)
    if current.keys() != expected.keys() or any(sha256(snapshot / name) != digest
                                                for name, digest in expected.items()):
        raise ValueError('The input snapshot changed during the candidate run')
