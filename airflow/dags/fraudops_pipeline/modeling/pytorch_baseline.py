"""A small PyTorch network for plain CSV snapshots.

Kept for teaching and for the project's first experiments. It is never an operating candidate
(see rules/model_contract.py).
"""

import json
from pathlib import Path

from fraudops_pipeline.data.snapshot import load_features
from fraudops_pipeline.modeling.evaluation import evaluate, pick_threshold


def make_network(width):
    from torch import nn

    return nn.Sequential(nn.Linear(width, 32), nn.ReLU(), nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, 1))


def score(network, transformed):
    import torch

    network.eval()
    with torch.inference_mode():
        return network(torch.from_numpy(transformed)).squeeze(1).sigmoid().numpy()


def predict_candidate(bundle, features):
    """Load a trusted local bundle and return one risk score per row."""
    import joblib
    import numpy as np
    import torch

    bundle = Path(bundle)
    names = load_features(bundle / 'feature_list.json')
    preprocessor = joblib.load(bundle / 'preprocessor.joblib')
    values = features.loc[:, names].replace([np.inf, -np.inf], np.nan)
    values = preprocessor.transform(values).astype(np.float32)
    network = make_network(values.shape[1])
    network.load_state_dict(torch.load(bundle / 'weights.pt', map_location='cpu', weights_only=True))
    return score(network, values)


def fit_candidate(data, bundle, score_policy=None):
    import joblib
    import numpy as np
    import torch
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from torch import nn

    train, val, names, calibration = data
    prep = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler())
    x_train = prep.fit_transform(train[names]).astype(np.float32)
    x_val = prep.transform(val[names]).astype(np.float32)
    y_train = train.isFraud.to_numpy(dtype=np.float32)
    y_val = val.isFraud.to_numpy(dtype=np.int8)
    torch.manual_seed(42)
    network = make_network(x_train.shape[1])
    optimizer = torch.optim.Adam(network.parameters(), lr=0.002)
    loss_fn = nn.BCEWithLogitsLoss()
    x, y = torch.from_numpy(x_train), torch.from_numpy(y_train)
    network.train()
    for _ in range(10):
        for batch in torch.randperm(len(y)).split(4096):
            optimizer.zero_grad(set_to_none=True)
            loss_fn(network(x[batch]).squeeze(1), y[batch]).backward()
            optimizer.step()

    scores = score(network, x_val)
    if calibration is None:
        threshold = pick_threshold(y_val, scores)
    else:
        x_calibration = prep.transform(calibration[names]).astype(np.float32)
        threshold = pick_threshold(calibration.isFraud, score(network, x_calibration))
    joblib.dump(prep, bundle / 'preprocessor.joblib')
    torch.save(network.state_dict(), bundle / 'weights.pt')
    (bundle / 'feature_list.json').write_text(json.dumps(names), encoding='utf-8')
    np.testing.assert_allclose(predict_candidate(bundle, val[names]), scores, rtol=0, atol=1e-7)
    metrics = evaluate(y_val, scores, threshold, score_policy)
    return {**metrics, 'ap': metrics['pr_auc'], 'round_trip_verified': True,
            'threshold_source': 'calibration' if calibration is not None else 'evaluation_diagnostic'}
