"""Compare models on identical, chronologically held-out transactions."""

import json

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, confusion_matrix, precision_recall_curve


def checked_scores(values):
    scores = np.asarray(values, dtype=np.float64)
    if scores.ndim != 1 or not (np.isfinite(scores) & (scores >= 0) & (scores <= 1)).all():
        raise ValueError('Risk scores must be finite numbers between zero and one')
    return scores


def align_scores(transaction_ids, scores):
    """Return scores in evaluation order after checking identity and coverage."""
    if transaction_ids.isna().any() or transaction_ids.duplicated().any():
        raise ValueError('Evaluation transaction IDs must be present and unique')
    indexed = scores.set_index('TransactionID', verify_integrity=True)
    if set(indexed.index) != set(transaction_ids):
        raise ValueError('Scores must cover exactly the same evaluation transaction IDs')
    return checked_scores(indexed.loc[transaction_ids, 'risk_score'])


def pick_threshold(labels, scores):
    precision, recall, thresholds = precision_recall_curve(labels, checked_scores(scores))
    best = np.argmax(np.where(recall[:-1] >= 0.70, precision[:-1], -1))
    return float(thresholds[best])


def evaluate(labels, scores, threshold, score_policy=None):
    from fraudops_retraining_policy import default_policy

    policy = score_policy or default_policy()
    labels = np.asarray(labels)
    scores = checked_scores(scores)
    threshold = float(checked_scores([threshold])[0])
    tn, fp, fn, tp = map(int, confusion_matrix(labels, scores >= threshold, labels=[0, 1]).ravel())
    # Raw score >= points / 100, the comparison ml/training/evaluate.py score_band uses.
    auth, block = policy['auth'] / 100, policy['block'] / 100
    masks = {'below_auth': scores < auth, 'auth_to_below_block': (scores >= auth) & (scores < block),
             'block_or_above': scores >= block}
    bands = {name: {'normal': int((mask & (labels == 0)).sum()), 'fraud': int((mask & (labels == 1)).sum())}
             for name, mask in masks.items()}
    # policy_bands keeps the earlier names, with the same counts, until the screen reads score_bands
    # (request item 4). Its counts follow the run's policy, not the numbers in the names.
    legacy = dict(zip(('below_71', 'pass_71_to_below_81', 'block_81_or_above'), bands.values()))
    return {'pr_auc': float(average_precision_score(labels, scores)), 'threshold': threshold,
            'precision': tp / max(1, tp + fp), 'recall': tp / (tp + fn), 'f1': 2 * tp / (2 * tp + fp + fn),
            'fpr': fp / (fp + tn), 'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp, 'policy_bands': legacy,
            'score_bands': bands, 'score_policy': policy}


def compare_reference(snapshot, validation, candidate, independent_threshold, as_of_day, score_policy=None):
    from fraudops_retraining_candidate import sha256

    score_path = snapshot / 'reference_scores.csv'
    meta_path = snapshot / 'reference.json'
    if not score_path.exists() and not meta_path.exists():
        return {'status': 'not_evaluated', 'reason': 'reference_scores_missing'}
    if not independent_threshold:
        raise ValueError('Reference comparison requires a separate calibration.csv')
    meta = json.loads(meta_path.read_text(encoding='utf-8-sig'))
    if meta['validation_sha256'] != sha256(snapshot / 'validation.csv') or meta['as_of_day'] != as_of_day:
        raise ValueError('Reference was scored on a different validation snapshot')
    kind = meta['kind']
    version = str(meta['model_version'])
    from fraudops_retraining_contract import reference_algorithm

    algorithm = reference_algorithm(meta, allow_offline=True)
    scores = pd.read_csv(score_path, dtype={'TransactionID': 'string'})
    reference = evaluate(validation.isFraud, align_scores(validation.TransactionID, scores), meta['threshold'],
                         score_policy)
    checks = {
        'ap_gain_at_least_0_005': candidate['pr_auc'] - reference['pr_auc'] >= 0.005,
        'recall_at_least_0_70': candidate['recall'] >= 0.70,
        'precision_drop_at_most_0_02': reference['precision'] - candidate['precision'] <= 0.02,
    }
    if kind == 'offline_baseline':
        status = 'offline_comparison_only'
    elif all(checks.values()):
        status = 'serving_review_required'
    else:
        status = 'rejected_metrics'
    return {'status': status, 'source': kind, 'reference_version': version,
            'reference_algorithm': algorithm, 'reference_metrics': reference, 'checks': checks,
            'score_policy': reference['score_policy']}
