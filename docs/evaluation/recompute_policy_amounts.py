"""Recompute policy amounts from existing evaluation snapshots and score files."""

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
from fraudops_pipeline.core.files import sha256
from fraudops_pipeline.modeling.team_candidate import compare_policy
from fraudops_pipeline.rules.team_ml import use_ml_source

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--snapshot', type=Path, required=True)
parser.add_argument('--candidate-root', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
use_ml_source(ROOT / 'ml')
validation = args.snapshot / 'validation.parquet'
baseline = args.snapshot / 'reference_scores.csv'
sources = [validation, baseline]
reports = {}
labels = pd.read_parquet(validation)
reference = pd.read_csv(baseline, dtype={'TransactionID': 'string'})
labels.TransactionID = labels.TransactionID.astype('string')
for algorithm in ('lightgbm', 'xgboost'):
    scores = args.candidate_root / algorithm / 'candidate_scores.csv'
    sources.append(scores)
    reports[algorithm] = compare_policy(labels, reference, pd.read_csv(scores, dtype={'TransactionID': 'string'}))
report = {'scope': 'Re-evaluation of saved fixed-backtest predictions; no training or deployment',
          'source_sha256': {str(path.relative_to(args.snapshot)) if path.parent == args.snapshot else
                            str(path.relative_to(args.candidate_root)): sha256(path) for path in sources},
          'candidates': reports}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
