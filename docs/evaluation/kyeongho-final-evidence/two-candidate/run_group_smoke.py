import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import pandas as pd
from fraudops_pipeline.core.files import sha256
from fraudops_pipeline.modeling.team_candidate import fit_candidate_group
from config import CANDIDATE_PARAMS

source = Path('/snapshot')
with TemporaryDirectory() as temporary:
    snapshot = Path(temporary)
    frames = {}
    for split in ('train', 'calibration', 'validation'):
        frame = pd.read_parquet(source / f'{split}.parquet')
        rows = frame.groupby('isFraud').head(60).copy()
        rows['TransactionID'] = rows.TransactionID.astype('string')
        frames[split] = rows
        rows.to_parquet(snapshot / f'{split}.parquet', index=False)
    for name in ('feature_list.json', 'feature_builder.pkl'):
        shutil.copyfile(source / name, snapshot / name)
    scores = pd.read_csv(source / 'reference_scores.csv', dtype={'TransactionID':'string'})
    scores[scores.TransactionID.isin(frames['validation'].TransactionID)].to_csv(
        snapshot / 'reference_scores.csv', index=False)
    reference = json.loads((source / 'reference.json').read_text())
    reference['validation_sha256'] = sha256(snapshot / 'validation.parquet')
    (snapshot / 'reference.json').write_text(json.dumps(reference))
    for params in CANDIDATE_PARAMS.values():
        params.update(n_estimators=5, n_jobs=1)
    stage = snapshot / 'bundle'
    stage.mkdir()
    names = json.loads((snapshot / 'feature_list.json').read_text())
    result = fit_candidate_group(snapshot, (frames['train'], frames['validation'], names, frames['calibration']),
                                 stage, 302, {'as_of_day': 302})
    for kind in ('lightgbm', 'xgboost'):
        text = (stage / kind / 'result.json').read_text()
        def reject_constant(value):
            raise ValueError(value)
        artifact = json.loads(text, parse_constant=reject_constant)
        assert artifact['selection']['selected'] == result['comparison']['selected']
        assert artifact['selection']['candidates'][kind]['selection_ap'] == artifact['selection_ap']
    result['scope'] = 'Local smoke: 120 rows per split, 5 trees per model; not a quality benchmark'
    Path('/results/smoke.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
