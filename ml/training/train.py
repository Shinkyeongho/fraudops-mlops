"""최초 학습: 기획안 후보 LR · DT · RF + LightGBM(추가 제안) + PyTorch MLP(교보재 비교) → 검증셋 비교 → MLflow 등록.

- 후보 하나가 실패하면 기록하고 나머지로 계속한다. 모두 실패하면 중단한다.
- champion 별칭은 여기서 바꾸지 않는다. 서빙 묶음 검증이 끝난 뒤 training/package.py 가 정한다.
"""
import time

import lightgbm as lgb
import mlflow
import pandas as pd
from mlflow.models import infer_signature
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from config import (ARTIFACT_DIR, EXPERIMENT_NAME, MLFLOW_ARTIFACT_LOCATION, MLFLOW_TRACKING_URI, POLICY_BANDS,
                    POLICY_VERSION, REGISTERED_MODEL_NAME, SEED, SPLITS)
from training.evaluate import metrics, pick_threshold, policy_metrics
from training.results import load_split, policy_columns, save_meta

try:  # PyTorch 는 선택 의존성. 없으면 MLP 후보만 건너뛴다 (학습 이미지 기본값: 미포함)
    from training.torch_model import TorchMLPClassifier
except ImportError:
    TorchMLPClassifier = None


def candidates(pos_weight: float) -> dict:
    c = {
        "logistic_regression": make_pipeline(
            SimpleImputer(strategy="median"), StandardScaler(),
            LogisticRegression(class_weight="balanced", max_iter=300, random_state=SEED)),
        "decision_tree": make_pipeline(
            SimpleImputer(strategy="median"),
            DecisionTreeClassifier(max_depth=10, min_samples_leaf=100, class_weight="balanced", random_state=SEED)),
        "random_forest": RandomForestClassifier(
            n_estimators=200, max_depth=16, min_samples_leaf=20, max_samples=0.5,
            class_weight="balanced_subsample", n_jobs=-1, random_state=SEED),
        "lightgbm": lgb.LGBMClassifier(
            n_estimators=800, learning_rate=0.05, num_leaves=127, max_depth=-1,
            subsample=0.8, subsample_freq=1, colsample_bytree=0.5, min_child_samples=50,
            scale_pos_weight=pos_weight, random_state=SEED, n_jobs=-1, verbose=-1),
    }
    if TorchMLPClassifier is not None:
        c["pytorch_mlp"] = TorchMLPClassifier(hidden=(256, 128), dropout=0.2, lr=1e-3, epochs=8,
                                              batch_size=2048, pos_weight=pos_weight, seed=SEED)
    else:
        print("[train] torch 미설치 → pytorch_mlp 후보 생략")
    return c


def open_experiment() -> None:
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(EXPERIMENT_NAME, artifact_location=MLFLOW_ARTIFACT_LOCATION)
    mlflow.set_experiment(EXPERIMENT_NAME)


def fit_candidate(name: str, model, train, valid, pos_weight: float) -> dict:
    """후보 하나를 학습하고 검증 지표를 MLflow run 하나에 남긴다."""
    (Xtr, ytr), (Xva, yva) = train, valid
    with mlflow.start_run(run_name=name) as run:
        t0 = time.time()
        model.fit(Xtr, ytr)
        p = model.predict_proba(Xva)[:, 1]
        m = metrics(yva, p, pick_threshold(yva, p))
        m["fit_seconds"] = round(time.time() - t0, 1)
        policy = policy_metrics(yva, p)  # 서버 정책 구간(51/71/81) 기준 운영 성능
        mlflow.log_params({"model": name, "n_features": Xtr.shape[1], "scale_pos_weight": round(pos_weight, 2),
                           **{f"split_{k}": f"{a}-{b}" for k, (a, b) in SPLITS.items()}})
        mlflow.log_metrics({f"valid_{k}": v for k, v in m.items()})
        mlflow.log_metrics({f"valid_policy_{k}": v for k, v in policy_columns(policy).items()})
        mlflow.log_artifact(str(ARTIFACT_DIR / "feature_list.json"))
    print(f"[{name}] " + " ".join(f"{k}={v:.4f}" for k, v in m.items()))
    return {"metrics": m, "policy": policy, "run_id": run.info.run_id, "model": model, "scores": p}


def fit_all(train, valid, pos_weight: float) -> tuple[dict, dict]:
    """(성공한 후보의 결과, 실패한 후보의 오류 종류)"""
    results, failed = {}, {}
    for name, model in candidates(pos_weight).items():
        try:
            results[name] = fit_candidate(name, model, train, valid, pos_weight)
        except Exception as e:  # MLflow run 은 FAILED 로 남는다
            failed[name] = type(e).__name__
            print(f"[{name}] 학습 실패, 나머지 후보로 계속: {type(e).__name__}: {e}")
    if not results:
        raise RuntimeError(f"모든 후보 학습 실패: {failed}")
    return results, failed


def build_meta(best: str, result: dict, failed: dict) -> dict:
    first, last = SPLITS["valid"]
    return {
        "model_name": REGISTERED_MODEL_NAME, "algorithm": best,
        "score_output": "원 확률 0~1. 판정 구간은 서버(백엔드) 정책이 결정",
        "policy_version": POLICY_VERSION, "policy_bands": POLICY_BANDS,
        "valid_policy_metrics": result["policy"],
        "compare_threshold": result["metrics"]["threshold"],  # 후보 비교용 (Recall 0.70). 서빙 판정에 쓰지 않음
        "valid_metrics": result["metrics"], "splits": SPLITS,
        "feature_list": "feature_list.json", "fixed_validation_set": f"valid (day {first}-{last})",
        "failed_candidates": failed,
    }


def register(best: str, result: dict, sample: pd.DataFrame) -> str:
    """선정한 모델을 학습 때의 run 에 저장하고 레지스트리에 새 버전으로 등록한다."""
    model = result["model"]
    with mlflow.start_run(run_id=result["run_id"]):
        for name in ("meta.json", "model_comparison.csv"):
            mlflow.log_artifact(str(ARTIFACT_DIR / name))
        options = {"name": "model", "signature": infer_signature(sample, model.predict_proba(sample)[:, 1]),
                   "registered_model_name": REGISTERED_MODEL_NAME}
        if best == "lightgbm":
            info = mlflow.lightgbm.log_model(model, **options)
        else:  # MLflow 3 기본 skops 는 Pipeline·Torch 래퍼 저장 실패
            info = mlflow.sklearn.log_model(model, serialization_format="cloudpickle", **options)
    return str(info.registered_model_version)


def main():
    open_experiment()
    train, valid = load_split("train"), load_split("valid")
    (Xtr, ytr), (Xva, yva) = train, valid
    pos_weight = float((ytr == 0).sum() / (ytr == 1).sum())
    print(f"train {Xtr.shape} fraud {ytr.mean():.4f} / valid {Xva.shape} fraud {yva.mean():.4f} / "
          f"scale_pos_weight {pos_weight:.1f}")

    results, failed = fit_all(train, valid, pos_weight)
    best = max(results, key=lambda name: results[name]["metrics"]["pr_auc"])  # 1차 기준: PR-AUC
    print(f"\n선정: {best} (valid PR-AUC {results[best]['metrics']['pr_auc']:.4f})")

    comparison = pd.DataFrame({name: result["metrics"] for name, result in results.items()}).T
    comparison.to_csv(ARTIFACT_DIR / "model_comparison.csv")
    scores = pd.DataFrame({"y": yva, **{name: result["scores"] for name, result in results.items()}})
    scores.to_parquet(ARTIFACT_DIR / "valid_predictions.parquet", index=False)

    meta = build_meta(best, results[best], failed)
    save_meta(meta)
    meta["model_version"] = register(best, results[best], Xva.head(200))
    print(f"MLflow 등록: {REGISTERED_MODEL_NAME} v{meta['model_version']}")
    save_meta(meta)
    print(comparison.round(4).to_string())


if __name__ == "__main__":
    main()
