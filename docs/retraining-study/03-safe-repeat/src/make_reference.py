"""A small stand-in for the serving model, so the DAG can score its reference. Not a quality claim."""
import json
import pickle
import sys
import pandas as pd
import pymysql
from paths import HERE

sys.path[:0] = [str(HERE / 'repo/ml'), str(HERE / 'repo/airflow/dags')]
from preprocessing.features import FeatureBuilder
from preprocessing.silver import clean
from serving.predictor import FraudPredictor, to_frame
from training.candidates import make_candidate
import mlflow

connection = pymysql.connect(unix_socket='/tmp/deep-mysql.sock', user='root', database='fraudops')
rows = pd.read_sql('SELECT t.transaction_id, t.model_features, l.is_fraud FROM transactions t JOIN fraud_labels l '
                   "USING (transaction_id) WHERE t.created_at < '2026-03-17' ORDER BY t.created_at", connection)
records = [json.loads(v) for v in rows.model_features]
probe = pd.DataFrame.from_records(records)
probe['TransactionID'], probe['has_identity'] = 0, 0
probe = clean(probe)
schema = {c: ('object' if not pd.api.types.is_numeric_dtype(probe[c]) else
              'float64' if probe[c].isna().any() or probe[c].dtype.kind == 'f' else 'int64') for c in probe}
# Counts that are whole numbers here may be missing for a later transaction, so only time columns stay integer.
schema = {c: 'float64' if t == 'int64' and c not in ('TransactionID', 'TransactionDT', 'day', 'hour', 'dow', 'has_identity')
          else t for c, t in schema.items()}
silver = to_frame(records, schema)
y = rows.is_fraud.to_numpy()
builder = FeatureBuilder().fit(silver)
model = make_candidate('lightgbm', float((y == 0).sum() / (y == 1).sum()))
model.set_params(n_estimators=150, n_jobs=2)
model.fit(builder.transform(silver), y)
target = HERE / 'run/reference/1'
target.mkdir(parents=True, exist_ok=True)
(HERE / 'run/input_schema.json').write_text(json.dumps(schema))
(target / 'input_schema.json').write_text(json.dumps(schema))
with (target / 'feature_builder.pkl').open('wb') as f:
    pickle.dump(builder, f)
meta = {'model_name': 'fraud-model', 'model_version': '1', 'algorithm': 'lightgbm'}
(target / 'meta.json').write_text(json.dumps(meta))
picks = [json.loads(json.dumps(r)) for r in records[:5]]
scores = FraudPredictor(model, builder, schema, meta).score(picks)
(target / 'samples.json').write_text(json.dumps([{'input': r, 'expected_score': float(s)} for r, s in zip(picks, scores)]))
uri = HERE / 'run/reference-model'
if not uri.exists():
    mlflow.lightgbm.save_model(model, str(uri))
print('reference trained on', len(rows), 'rows,', len(builder.feature_names), 'features,',
      FraudPredictor.load('1', artifacts_root=str(HERE / 'run/reference'), model_uri=str(uri)).self_check())
