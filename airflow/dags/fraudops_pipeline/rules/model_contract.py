"""Supported operating candidates and backwards-compatible reference identities."""

import hashlib
import json

OPERATING_CANDIDATES = ('lightgbm', 'xgboost')
REFERENCE_ALGORITHMS = {'mlflow_lightgbm': 'lightgbm', 'mlflow_xgboost': 'xgboost',
                        'verified_v1_export': 'lightgbm'}


def validate_operating_candidate(algorithm):
    if algorithm not in OPERATING_CANDIDATES:
        raise ValueError('Operating candidates are lightgbm or xgboost; PyTorch is educational only')
    return algorithm


def validate_model_features(model, feature_builder, algorithm):
    validate_operating_candidate(algorithm)
    names = list(feature_builder.feature_names)
    model_names = getattr(model, 'feature_names_in_' if algorithm == 'xgboost' else 'feature_name_', None)
    if not names or len(names) != len(set(names)) or model_names is None or list(model_names) != names:
        raise ValueError('Model and preprocessor feature names/order differ or are missing')
    digest = hashlib.sha256(json.dumps(names, ensure_ascii=False).encode('utf-8')).hexdigest()
    return {'algorithm': algorithm, 'feature_count': len(names), 'ordered_names_sha256': digest}


def reference_algorithm(meta, *, allow_offline=False):
    kind = meta.get('kind')
    version = str(meta.get('model_version', ''))
    if allow_offline and kind == 'offline_baseline' and version:
        return None
    if kind not in REFERENCE_ALGORITHMS:
        raise ValueError('Unsupported reference model kind')
    if not (version.isascii() and version.isdecimal() and int(version) > 0):
        raise ValueError('Reference requires a positive numeric model version')
    expected = REFERENCE_ALGORITHMS[kind]
    if meta.get('algorithm', expected) != expected:
        raise ValueError('Reference model kind and algorithm disagree')
    return expected
