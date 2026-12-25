import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pandas as pd

sys.path.insert(0, '/repo/ml')
sys.path.insert(0, '/repo/airflow/dags')
from fraudops_pipeline.modeling.team_candidate import compare_policy
from training.evaluate import approve

out = Path('/results')
out.mkdir(exist_ok=True)
reference_path = Path('/downloads/v1_scores_day162-182.csv')
bundle_path = Path('/downloads/fraudops-model-v1.zip')
def digest(path):
    return hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()
assert digest(reference_path) == '2de8a143681731010c247bd6c5113d18322221bf15f34f2467b1a079396e07d0'
assert digest(bundle_path) == '1c5ed802184d573ff8860a1bb5396199f0b58b382dc0818b2d78228161f7b9d7'
with zipfile.ZipFile(bundle_path) as archive:
    name = next(n for n in archive.namelist() if n.endswith('artifacts/models/1/feature_builder.pkl'))
    builder_hash = hashlib.sha256(archive.read(name)).hexdigest()
assert builder_hash == '5e8dc3544916ac52c46c1d395a745b8276545d2ba5d3731106f59ed7fd433fec'
ref = pd.read_csv(reference_path, dtype={'TransactionID': 'string'})
labels = pd.read_parquet('/handoff/team-gold-matched/validation.parquet')
labels.TransactionID = labels.TransactionID.astype('string')
assert len(ref) == len(labels) == 58731
assert not ref.TransactionID.duplicated().any()
assert set(ref.TransactionID) == set(labels.TransactionID)
aligned = ref.set_index('TransactionID').loc[labels.TransactionID]
assert (aligned.isFraud.to_numpy() == labels.isFraud.to_numpy()).all()
assert (aligned.day.to_numpy() == labels.day.to_numpy()).all()
assert ref.day.between(162, 182).all() and ref.isFraud.sum() == 2209
assert set(ref.model_version.astype(str)) == {'1'}
assert set(ref.model_name) == {'fraud-model'}
assert set(ref.mlflow_run_id) == {'298ae926020949f791d59daf51068a9e'}
reference = ref.rename(columns={'v1_score': 'risk_score'})[['TransactionID', 'risk_score']]
results = {}
for name, location in [('team_versions', 'matched-run'), ('airflow_image', 'runs/8cc5dace69e9ef2f1370a242')]:
    candidate_path = Path('/handoff') / location / 'candidate_scores.csv'
    candidate = pd.read_csv(candidate_path, dtype={'TransactionID': 'string'})
    result = compare_policy(labels, reference, candidate)
    accepted, reason = approve(result['candidate']['metrics'], result['reference']['metrics'])
    result.update(approved=accepted, reason=reason, status='serving_review_required' if accepted else 'rejected_metrics', candidate_scores_sha256=digest(candidate_path))
    results[name] = result
report = dict(reference_sha256=digest(reference_path), bundle_sha256=digest(bundle_path), feature_builder_sha256=builder_hash,
              checked_rows=len(labels), checked_fraud=int(labels.isFraud.sum()), labels_days_ids_match=True,
              reference_version='1', reference_run_id=ref.mlflow_run_id.iloc[0], results=results,
              scope='Offline comparison of saved candidate scores with delivered v1 export; bundle scoring and production deployment pending')
(out / 'delivered-v1-comparison.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))
