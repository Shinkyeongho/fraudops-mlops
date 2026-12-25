"""Command line for the steps that also run outside Airflow.

    cd airflow/dags && python -m fraudops_pipeline.cli <command> --help

This file only reads arguments and prints results; the work is in the modules it calls.
"""

import argparse
from datetime import date
import json
from pathlib import Path

import pandas as pd

from fraudops_pipeline.core.files import read_json, sha256
from fraudops_pipeline.data.gold_snapshot import build_demo, build_team_demo
from fraudops_pipeline.data.mysql_export import export_mysql
from fraudops_pipeline.data.snapshot import load_labels
from fraudops_pipeline.modeling.candidate import run_candidate
from fraudops_pipeline.modeling.reference import score_reference, score_registered_reference
from fraudops_pipeline.modeling.registry import register_challenger
from fraudops_pipeline.modeling.team_candidate import compare_policy
from fraudops_pipeline.requests.service import run_service_request
from fraudops_pipeline.rules.score_policy import POINT_NAMES, resolve_policy
from fraudops_pipeline.rules.team_ml import use_ml_source


def policy_arguments(parser):
    parser.add_argument('--policy', nargs=3, type=int, metavar=('SIGNAL', 'AUTH', 'BLOCK'),
                        help='Score points when no database is configured (default 51 71 81)')
    parser.add_argument('--policy-version', help='Version label for --policy')


def policy_from_arguments(args):
    if args.policy is None:
        if args.policy_version is not None:
            raise ValueError('--policy-version needs --policy')
        return resolve_policy()
    requested = dict(zip(POINT_NAMES, args.policy))
    if args.policy_version is not None:
        requested['policy_version'] = args.policy_version
    return resolve_policy(requested)


def build_demo_command(args):
    team_options = (args.days, args.as_of_day, args.previous_label_cutoff)
    if args.team_ml_source is None:
        if args.format != 'csv' or any(value is not None for value in team_options):
            args.usage_error('Team cutoff and split flags require --team-ml-source')
        return build_demo(args.zip, args.output)
    if any(value is None for value in team_options):
        args.usage_error('Team Gold requires explicit --days, --as-of-day and --previous-label-cutoff')
    use_ml_source(args.team_ml_source)
    return build_team_demo(args.zip, args.output, days=args.days, as_of_day=args.as_of_day,
                           previous_cutoff=args.previous_label_cutoff, file_format=args.format)


def export_mysql_command(args):
    return export_mysql(args.snapshot, origin_date=args.origin, days=args.days, new_after=args.new_after,
                        sources=set(args.source), feature_builder=args.feature_builder, ml_source=args.ml_source)


def score_reference_command(args):
    return score_reference(args.snapshot, args.as_of_day, mlflow_version=args.mlflow_version,
                           threshold=args.threshold)


def score_team_v1_command(args):
    use_ml_source(args.ml_source)
    return score_registered_reference(args.snapshot, args.as_of_day, str(args.mlflow_version), args.artifacts_root,
                                      model_uri=args.model_uri)


def train_candidate_command(args):
    return run_candidate(args.snapshot, args.output, args.as_of_day, ml_source=args.ml_source,
                         candidate_model=args.candidate_model, score_policy=policy_from_arguments(args))


def compare_scores_command(args):
    use_ml_source(args.ml_source)
    policy = policy_from_arguments(args)
    labels = load_labels(args.validation, args.as_of_day)
    if labels.isFraud.nunique() != 2:
        raise ValueError('Evaluation requires confirmed labels from both classes')
    reference, candidate = (pd.read_csv(path, dtype={'TransactionID': 'string'})
                            for path in (args.reference_scores, args.candidate_scores))
    return {**compare_policy(labels, reference, candidate, policy), 'as_of_day': args.as_of_day,
            'validation_sha256': sha256(args.validation)}


def register_challenger_command(args):
    use_ml_source(args.ml_source)
    return register_challenger(args.snapshot, args.candidate, args.artifacts_root)


def service_request_command(args):
    return run_service_request(read_json(args.request_file), args.output, run_id=args.run_id)


def parser():
    root = argparse.ArgumentParser(prog='python -m fraudops_pipeline.cli', description=__doc__,
                                   formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = root.add_subparsers(dest='command', required=True)

    def command(name, run, help):
        added = commands.add_parser(name, help=help)
        added.set_defaults(run=run, usage_error=added.error)
        return added

    demo = command('build-demo', build_demo_command, 'Build a snapshot from the IEEE-CIS zip file')
    demo.add_argument('zip', type=Path)
    demo.add_argument('output', type=Path)
    demo.add_argument('--team-ml-source', type=Path, help='Use team Gold features from this ml directory')
    demo.add_argument('--days', nargs=4, type=int, metavar=('START', 'TRAIN_END', 'CHOOSE_END', 'EVAL_END'))
    demo.add_argument('--as-of-day', type=int)
    demo.add_argument('--previous-label-cutoff', type=int)
    demo.add_argument('--format', choices=('csv', 'parquet'), default='csv')

    export = command('export-mysql', export_mysql_command, 'Export a snapshot from MySQL')
    export.add_argument('snapshot', type=Path)
    export.add_argument('--origin', type=date.fromisoformat, required=True)
    export.add_argument('--days', nargs=5, type=int, required=True,
                        metavar=('TRAIN_START', 'TRAIN_END', 'CALIBRATION_END', 'EVALUATION_END', 'AS_OF'))
    export.add_argument('--new-after', type=int, required=True)
    export.add_argument('--source', action='append', required=True)
    export.add_argument('--feature-builder', type=Path, required=True)
    export.add_argument('--ml-source', type=Path, required=True)

    reference = command('score-reference', score_reference_command,
                        'Score a CSV snapshot with a baseline or MLflow model')
    reference.add_argument('snapshot', type=Path)
    reference.add_argument('--as-of-day', type=int, required=True)
    reference.add_argument('--mlflow-version', type=int)
    reference.add_argument('--threshold', type=float)

    team = command('score-team-v1', score_team_v1_command, 'Score a team Gold snapshot with a registered model')
    team.add_argument('snapshot', type=Path)
    team.add_argument('--as-of-day', type=int, required=True)
    team.add_argument('--mlflow-version', type=int, default=1)
    team.add_argument('--artifacts-root', type=Path, required=True)
    team.add_argument('--model-uri', help='Optional MLflow model directory from a trusted v1 bundle')
    team.add_argument('--ml-source', type=Path, required=True)

    train = command('train-candidate', train_candidate_command, 'Train and compare a candidate on a snapshot')
    train.add_argument('snapshot', type=Path)
    train.add_argument('output', type=Path)
    train.add_argument('--as-of-day', type=int, required=True)
    train.add_argument('--ml-source', type=Path)
    train.add_argument('--candidate-model', choices=('lightgbm', 'xgboost', 'pytorch_mlp', 'both'))
    policy_arguments(train)

    compare = command('compare-scores', compare_scores_command, 'Compare two score CSV files at the payment points')
    compare.add_argument('validation', type=Path)
    compare.add_argument('reference_scores', type=Path)
    compare.add_argument('candidate_scores', type=Path)
    compare.add_argument('--as-of-day', type=int, required=True)
    compare.add_argument('--ml-source', type=Path, required=True)
    policy_arguments(compare)

    register = command('register-challenger', register_challenger_command, 'Register an approved candidate')
    register.add_argument('snapshot', type=Path)
    register.add_argument('candidate', type=Path)
    register.add_argument('--ml-source', type=Path, required=True)
    register.add_argument('--artifacts-root', type=Path, required=True)

    service = command('service-request', service_request_command, 'Run a service request without Airflow')
    service.add_argument('--request-file', type=Path, required=True)
    service.add_argument('--output', type=Path, required=True)
    service.add_argument('--run-id', required=True)
    return root


def main(arguments=None):
    args = parser().parse_args(arguments)
    result = args.run(args)
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
