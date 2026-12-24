"""Isolated synthetic registry round-trip, not an estimate of fraud detection quality.

Run with FRAUDOPS_ML_SOURCE and PYTHONPATH pointing at the checked-out ml/ and dags/.
Uses a temporary SQLite Registry and never contacts the team MLflow or MySQL server.
"""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

import mlflow
from lightgbm import LGBMClassifier
import numpy as np
import pandas as pd
from xgboost import XGBClassifier

from fraudops_pipeline.data.snapshot import prepare_inputs
from fraudops_pipeline.data.gold_snapshot import write_team_gold
from fraudops_pipeline.rules.score_policy import default_policy
from fraudops_pipeline.modeling.registry import register_challenger
from fraudops_pipeline.modeling.reference import score_registered_reference
from fraudops_pipeline.modeling.team_candidate import fit_team_candidate
from fraudops_pipeline.rules.team_ml import use_ml_source
from fraudops_pipeline.rules.model_contract import validate_model_features

use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])
from config import REGISTERED_MODEL_NAME
from preprocessing.silver import build


def small_model(algorithm):
    if algorithm == 'lightgbm':
        return LGBMClassifier(n_estimators=20, learning_rate=.5, min_child_samples=1,
                              verbosity=-1, n_jobs=2, random_state=42)
    return XGBClassifier(n_estimators=20, learning_rate=.5, max_depth=3, n_jobs=2,
                         tree_method='hist', random_state=42)


def check_algorithm(root, algorithm):
    root.mkdir()
    snapshot, output, artifacts = root / 'data', root / 'candidate', root / 'artifacts'
    output.mkdir()
    first = artifacts / '1'
    first.mkdir(parents=True)
    transactions = pd.DataFrame({
        'TransactionID': np.arange(1, 121),
        'TransactionDT': np.repeat([86400, 172800, 259200], 40),
        'TransactionAmt': np.tile([10., 200.], 60), 'ProductCD': 'W',
        'card1': 1, 'card2': 1, 'addr1': 1, 'D1': 0., 'isFraud': np.tile([0, 1], 60)})
    silver = build(transactions, pd.DataFrame({'TransactionID': [1], 'DeviceType': ['desktop']}))
    write_team_gold(silver, snapshot, days=[1, 1, 2, 3], as_of_day=123, previous_cutoff=120,
                    maturity_days=120, source_hash='synthetic-registry-compatibility', file_format='parquet')
    # Small fixture minimums are used only to prepare this isolated registry test.
    # Operating should_retrain thresholds and configs remain unchanged.
    # The fixture has 20 evaluation frauds; operating keeps FRAUDOPS_MIN_EVALUATION_FRAUD=200.
    os.environ['FRAUDOPS_MIN_EVALUATION_FRAUD'] = '10'
    summary, data = prepare_inputs(snapshot, 123, 20, 10)
    training, evaluation, names, _ = data
    # Inverted labels intentionally produce a weak fixture baseline for approve().
    baseline = small_model(algorithm).fit(training[names], 1 - training.isFraud.to_numpy())
    mlflow.set_tracking_uri('sqlite:///' + str(root / 'tracking.db'))
    os.environ['MLFLOW_TRACKING_URI'] = mlflow.get_tracking_uri()
    mlflow.create_experiment('registry-fixture', artifact_location=(root / 'mlruns').as_uri())
    mlflow.set_experiment('registry-fixture')
    with mlflow.start_run():
        if algorithm == 'lightgbm':
            info = mlflow.lightgbm.log_model(baseline, name='model', registered_model_name=REGISTERED_MODEL_NAME)
        else:
            info = mlflow.sklearn.log_model(baseline, name='model', serialization_format='cloudpickle',
                                            registered_model_name=REGISTERED_MODEL_NAME)
    client = mlflow.MlflowClient()
    assert str(info.registered_model_version) == '1'
    client.set_registered_model_alias(REGISTERED_MODEL_NAME, 'champion', '1')
    for filename in ('feature_builder.pkl', 'feature_list.json', 'input_schema.json'):
        shutil.copyfile(snapshot / filename, first / filename)
    (first / 'meta.json').write_text(json.dumps({'model_name': REGISTERED_MODEL_NAME,
        'algorithm': algorithm, 'model_version': '1'}))
    records = json.loads(pd.read_parquet(snapshot / 'validation_silver.parquet').head(5).to_json(orient='records'))
    expected = baseline.predict_proba(evaluation[names].head(5))[:, 1]
    (first / 'samples.json').write_text(json.dumps([{'input': row, 'expected_score': float(s)}
                                                   for row, s in zip(records, expected)]))
    reference = score_registered_reference(snapshot, 123, '1', artifacts)
    assert reference['scored_rows'] == 40 and reference['algorithm'] == algorithm
    summary, data = prepare_inputs(snapshot, 123, 20, 10)
    with patch('fraudops_pipeline.modeling.team_candidate.make_model', lambda *args: small_model(algorithm)):
        # run_candidate records the policy fixed at the start; registration checks it is still current.
        result = {**summary, 'candidate_model': algorithm, 'score_policy': default_policy(),
                  **fit_team_candidate(snapshot, data, output, 123, algorithm, default_policy())}
    assert result['comparison']['approved'], result['comparison']
    (output / 'result.json').write_text(json.dumps(result))
    import joblib
    import pickle
    from serving.predictor import FraudPredictor

    with (output / 'feature_builder.pkl').open('rb') as stream:
        builder = pickle.load(stream)
    before_contract = validate_model_features(joblib.load(output / 'candidate_model.joblib'), builder, algorithm)
    first_call = register_challenger(snapshot, output, artifacts)
    second_call = register_challenger(snapshot, output, artifacts)
    assert first_call == second_call and first_call['self_check']['n_samples'] == 5
    from serving.predictor import MANIFEST
    manifest = json.loads((artifacts / '2' / MANIFEST).read_text(encoding='utf-8'))
    assert sorted(manifest) == ['feature_builder.pkl', 'feature_list.json', 'input_schema.json',
                                'meta.json', 'samples.json']
    assert str(client.get_model_version_by_alias(REGISTERED_MODEL_NAME, 'champion').version) == '1'
    assert str(client.get_model_version_by_alias(REGISTERED_MODEL_NAME, 'challenger').version) == '2'
    assert len(client.search_model_versions(f"name = '{REGISTERED_MODEL_NAME}'")) == 2
    reloaded = FraudPredictor.load('2', artifacts_root=str(artifacts))
    after_contract = validate_model_features(reloaded.model, reloaded.fb, algorithm)
    assert before_contract == after_contract == first_call['feature_contract']
    serialization = None
    if algorithm == 'xgboost':
        serialization = mlflow.models.get_model_info(f'models:/{REGISTERED_MODEL_NAME}/2').flavors[
            'sklearn']['serialization_format']
        assert serialization == 'cloudpickle'
    # Treat the newly registered candidate as the reference of the next cycle.
    next_snapshot = root / 'next-cycle'
    shutil.copytree(snapshot, next_snapshot, ignore=shutil.ignore_patterns('reference.json', 'reference_scores.csv'))
    next_reference = score_registered_reference(next_snapshot, 123, '2', artifacts)
    next_output = root / 'next-candidate'
    next_output.mkdir()
    with patch('fraudops_pipeline.modeling.team_candidate.make_model', lambda *args: small_model(algorithm)):
        next_result = fit_team_candidate(next_snapshot, data, next_output, 123, algorithm)
    assert next_result['comparison']['reference_algorithm'] == algorithm
    assert not next_result['comparison']['approved']  # Identical candidate has no AP gain.
    return {'algorithm': algorithm, 'reference_rows': reference['scored_rows'],
            'self_check': first_call['self_check'], 'same_version_on_retry': True,
            'bundle_manifest_files': sorted(manifest),
            'champion_unchanged': '1', 'challenger': '2',
            'next_reference_kind': next_reference['kind'],
            'feature_contract_before_registration': before_contract,
            'feature_contract_after_reload': after_contract,
            'serialization_format': serialization,
            'next_comparison_approved': next_result['comparison']['approved'],
            'scope': 'Synthetic 40/40/40 rows; inverted baseline; no production model or DB accessed'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix='fraudops-registry-compat-') as directory:
        results = [check_algorithm(Path(directory) / algo, algo) for algo in ('lightgbm', 'xgboost')]
    report = {'results': results, 'versions': {name: importlib.metadata.version(name)
              for name in ('mlflow', 'scikit-learn', 'xgboost-cpu', 'lightgbm')}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
