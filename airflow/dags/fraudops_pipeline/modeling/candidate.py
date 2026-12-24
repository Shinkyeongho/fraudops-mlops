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
from fraudops_pipeline.rules.score_policy import resolve_policy
from fraudops_pipeline.rules.settings import MIN_NEW_LABELS, MIN_TRAIN_FRAUD
from fraudops_pipeline.rules.team_ml import use_ml_source

LOGGER = logging.getLogger(__name__)


def run_candidate(snapshot, output, as_of_day, *, min_new_labels=MIN_NEW_LABELS, min_new_fraud=MIN_TRAIN_FRAUD,
                  ml_source=None, candidate_model=None, score_policy=None):
    """Train and compare one run. score_policy is the policy fixed when the run started; a direct
    call without one reads it now (database, or the default points without a database)."""
    score_policy = score_policy or resolve_policy()
    output = Path(output)
    snapshot = Path(snapshot)
    team_gold = is_team_gold(snapshot)
    kind = candidate_model or ('lightgbm' if team_gold else 'legacy_pytorch')
    if kind == 'both' and not team_gold:
        raise ValueError('Two-candidate comparison requires a team Gold snapshot')
    ml_configured = False
    if team_gold and (ml_source or os.getenv('FRAUDOPS_ML_SOURCE')):
        use_ml_source(ml_source or os.environ['FRAUDOPS_ML_SOURCE'])
        from config import RETRAIN_MIN_NEW_FRAUD, RETRAIN_MIN_NEW_LABELS

        if (min_new_labels, min_new_fraud) != (MIN_NEW_LABELS, MIN_TRAIN_FRAUD):
            raise ValueError('Use team configuration for Gold retraining minimums')
        min_new_labels, min_new_fraud = RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD
        ml_configured = True
    # The existing min_new_fraud keyword supplies the training-set fraud threshold.
    summary, inputs = prepare_inputs(snapshot, as_of_day, min_new_labels, min_new_fraud)
    summary['candidate_model'] = kind
    summary['score_policy'] = score_policy
    report = output / 'result.json'
    if output.exists():
        existing = read_json(report)
        if any(existing.get(key) != summary[key] for key in (
            'as_of_day', 'input_sha256', 'min_new_labels', 'min_train_fraud', 'candidate_model', 'score_policy'
        )):
            raise ValueError('Existing run has different inputs; use a new output path')
        return existing

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='candidate-', dir=output.parent) as staging:
        bundle = Path(staging)
        if inputs is not None:
            if team_gold:
                if not ml_configured:
                    raise ValueError('Team Gold training requires FRAUDOPS_ML_SOURCE or --ml-source')
                if kind == 'both':
                    summary.update(fit_candidate_group(snapshot, inputs, bundle, as_of_day, summary, score_policy))
                else:
                    summary.update(fit_team_candidate(snapshot, inputs, bundle, as_of_day, kind, score_policy))
            else:
                if kind != 'legacy_pytorch':
                    raise ValueError('Select a team Gold snapshot to use a team candidate algorithm')
                summary['metrics'] = fit_candidate(inputs, bundle, score_policy)
                summary['comparison'] = compare_reference(snapshot, inputs[1], summary['metrics'],
                                                          inputs[3] is not None, as_of_day, score_policy)
            summary['status'] = 'candidate_ready'
        current_files, _ = snapshot_paths(snapshot)
        if current_files.keys() != summary['input_sha256'].keys() or any(
            sha256(snapshot / name) != digest for name, digest in summary['input_sha256'].items()
        ):
            raise ValueError('The input snapshot changed during the candidate run')
        (bundle / 'result.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        bundle.rename(output)
    LOGGER.info('status=%s as_of_day=%s score_policy=%s counts=%s audit=%s comparison_status=%s',
                summary['status'], as_of_day, score_policy['policy_version'], summary['counts'],
                {split: {k: v for k, v in audit.items() if k != 'feature_null_counts'}
                 for split, audit in summary['audit'].items()},
                summary.get('comparison', {}).get('status'))
    return summary
