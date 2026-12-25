"""지표 시각화 + 대시보드용 metrics.json.

결과: artifacts/figures/*.png, artifacts/metrics.json → 이번에 학습한 버전의 MLflow run 에도 기록.
관리자 화면(React)은 metrics.json 을 그대로 읽으면 된다.
"""
from contextlib import contextmanager
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
from matplotlib import font_manager
from sklearn.metrics import confusion_matrix, precision_recall_curve

from config import ARTIFACT_DIR, MIN_RECALL, MLFLOW_TRACKING_URI, REGISTERED_MODEL_NAME, SPLITS
from serving.predictor import read_json
from training.evaluate import metrics, policy_metrics
from training.results import load_split, load_trained_model, read_meta

FONTS = ["Malgun Gothic", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "WenQuanYi Zen Hei"]  # 한글 폰트 (있는 것 사용)
COLORS = {"logistic_regression": "#8a94a6", "decision_tree": "#c9a227", "random_forest": "#3d8b5a", "lightgbm": "#2f6fdf", "pytorch_mlp": "#d9534f"}
LABEL = {"logistic_regression": "Logistic Regression", "decision_tree": "Decision Tree", "random_forest": "Random Forest", "lightgbm": "LightGBM", "pytorch_mlp": "PyTorch MLP"}
METRICS = {"pr_auc": "PR-AUC", "roc_auc": "ROC-AUC", "precision": "Precision", "recall": "Recall", "f1": "F1"}
FIGURES = ARTIFACT_DIR / "figures"


def use_korean_font() -> None:
    installed = [font.name for font in font_manager.fontManager.ttflist]
    for font in FONTS:
        if any(font in name for name in installed):
            plt.rcParams["font.family"] = font
            break
    plt.rcParams["axes.unicode_minus"] = False


@contextmanager
def figure(file_name: str, size: tuple[float, float]):
    """그림 하나를 그릴 축을 주고, 다 그리면 저장하고 닫는다."""
    fig, ax = plt.subplots(figsize=size)
    try:
        yield ax
        fig.tight_layout()
        fig.savefig(FIGURES / file_name, dpi=150)
    finally:
        plt.close(fig)


def draw_model_comparison(comparison: pd.DataFrame) -> None:
    first, last = SPLITS["valid"]
    with figure("01_model_comparison.png", (9, 4.5)) as ax:
        comparison[list(METRICS)].T.rename(columns=LABEL).plot.bar(
            ax=ax, color=[COLORS[name] for name in comparison.index], width=0.8)
        ax.set_title(f"후보 모델 비교 (검증 {first}~{last}일, Recall {MIN_RECALL:.2f} 기준 임계값)")
        ax.set_ylim(0, 1)
        ax.set_xticklabels(METRICS.values(), rotation=0)
        ax.grid(axis="y", alpha=.3)
        ax.legend(fontsize=8)


def draw_pr_curve(comparison: pd.DataFrame, scores: pd.DataFrame, best: str) -> None:
    y = scores["y"].values
    with figure("02_pr_curve.png", (6, 5)) as ax:
        for name in comparison.index:
            precision, recall, _ = precision_recall_curve(y, scores[name])
            ax.plot(recall, precision, color=COLORS[name], lw=2 if name == best else 1.2,
                    label=f"{LABEL[name]} (AP {comparison.loc[name, 'pr_auc']:.3f})")
        ax.axhline(y.mean(), ls="--", c="gray", lw=1, label=f"무작위 ({y.mean():.3f})")
        ax.axvline(MIN_RECALL, ls=":", c="red", lw=1)
        ax.set_xlabel("Recall (사기 잡은 비율)")
        ax.set_ylabel("Precision (차단 중 진짜 사기)")
        ax.set_title("PR 곡선 (검증셋)")
        ax.legend(fontsize=8)
        ax.grid(alpha=.3)


def draw_confusion_matrix(matrix: np.ndarray, best: str, threshold: float) -> None:
    names = [["TN 정상→통과", "FP 오차단"], ["FN 미탐", "TP 사기→차단"]]
    with figure("03_confusion_matrix.png", (5, 4.3)) as ax:
        ax.imshow(matrix, cmap="Blues")
        for (row, column), count in np.ndenumerate(matrix):
            ax.text(column, row, f"{names[row][column]}\n{count:,}", ha="center", va="center",
                    color="white" if count > matrix.max() / 2 else "black")
        ax.set_xticks([0, 1], ["예측 정상", "예측 사기"])
        ax.set_yticks([0, 1], ["실제 정상", "실제 사기"])
        ax.set_title(f"혼동행렬 · {LABEL[best]} (임계값 {threshold:.3f})")


def draw_score_distribution(scores: pd.DataFrame, best: str, threshold: float) -> None:
    bins = np.linspace(0, 1, 51)
    with figure("04_score_distribution.png", (7, 4)) as ax:
        for label, name, color in ((0, "정상", "#8a94a6"), (1, "사기", "#d9534f")):
            ax.hist(scores.loc[scores.y == label, best], bins=bins, alpha=.6, density=True, label=name, color=color)
        ax.axvline(threshold, c="black", ls="--", lw=1, label=f"임계값 {threshold:.3f}")
        ax.set_yscale("log")
        ax.set_xlabel("risk_score")
        ax.set_ylabel("밀도 (로그)")
        ax.set_title(f"위험 점수 분포 · {LABEL[best]}")
        ax.legend()


def feature_shares(model) -> pd.Series | None:
    """피처별 중요도 비율. 중요도가 없는 모델(LR, MLP)은 None."""
    if hasattr(model, "booster_"):
        importance = model.booster_.feature_importance("gain")
    elif hasattr(model, "feature_importances_"):
        importance = model.feature_importances_
    else:
        return None
    shares = pd.Series(importance, index=read_json(ARTIFACT_DIR / "feature_list.json"))
    return shares / shares.sum()


def draw_feature_importance(shares: pd.Series, best: str) -> None:
    with figure("05_feature_importance.png", (7, 6)) as ax:
        shares.sort_values().tail(20).plot.barh(ax=ax, color="#2f6fdf")
        ax.set_title(f"피처 중요도 상위 20 · {LABEL[best]} (gain 비율)")
        ax.grid(axis="x", alpha=.3)


def measure_splits(model, threshold: float) -> tuple[dict, dict]:
    """(같은 임계값으로 잰 구간별 지표, 서버 정책 구간으로 잰 구간별 지표)"""
    by_split, policy_by_split = {}, {}
    for split in SPLITS:
        X, y = load_split(split)
        p = model.predict_proba(X)[:, 1]
        by_split[split] = metrics(y, p, threshold)
        policy_by_split[split] = policy_metrics(y, p)
    return by_split, policy_by_split


def draw_metrics_by_split(by_split: pd.DataFrame, best: str) -> None:
    with figure("06_metrics_by_split.png", (7, 4)) as ax:
        by_split[["pr_auc", "precision", "recall", "f1"]].plot(ax=ax, marker="o")
        ax.set_xticks(range(len(by_split)))
        ax.set_xticklabels([f"{split}\n{SPLITS[split][0]}~{SPLITS[split][1]}일" for split in by_split.index])
        ax.set_ylim(0, 1.05)
        ax.grid(alpha=.3)
        ax.set_title(f"구간별 성능 · {LABEL[best]} (같은 임계값)")


def dashboard(meta: dict, trained, comparison: pd.DataFrame, matrix: np.ndarray, shares: pd.Series | None,
              by_split: pd.DataFrame, policy_by_split: dict) -> dict:
    top = {} if shares is None else shares.sort_values(ascending=False).head(20).round(4).to_dict()
    (tn, fp), (fn, tp) = matrix.tolist()
    return {
        "model_name": REGISTERED_MODEL_NAME, "model_version": meta.get("model_version"),
        "alias": "champion" if "champion" in trained.aliases else None,
        "algorithm": meta["algorithm"], "compare_threshold": meta["compare_threshold"],
        "policy_version": meta["policy_version"], "policy_bands": meta["policy_bands"],
        "policy_by_split": policy_by_split,  # 서버 정책 구간(51/71/81) 기준 운영 성능 → 대시보드 기본 표시
        "candidates": comparison[[*METRICS, "threshold", "fit_seconds"]].round(4).to_dict(orient="index"),
        "champion_by_split": by_split.round(4).to_dict(orient="index"),
        "confusion_matrix_valid": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "top_features": top,
        "splits": SPLITS,
    }


def main():
    use_korean_font()
    FIGURES.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    meta = read_meta()
    comparison = pd.read_csv(ARTIFACT_DIR / "model_comparison.csv", index_col=0)
    scores = pd.read_parquet(ARTIFACT_DIR / "valid_predictions.parquet")
    best, threshold = meta["algorithm"], meta["compare_threshold"]  # 후보 비교용 임계값 (Recall 0.70)
    matrix = confusion_matrix(scores["y"], (scores[best] >= threshold).astype(int))

    draw_model_comparison(comparison)
    draw_pr_curve(comparison, scores, best)
    draw_confusion_matrix(matrix, best, threshold)
    draw_score_distribution(scores, best, threshold)

    # 여기부터는 이번에 학습한 버전으로 다시 잰다. champion 과 다를 수 있다.
    trained = mlflow.MlflowClient().get_model_version(REGISTERED_MODEL_NAME, str(meta["model_version"]))
    model = load_trained_model(meta)
    shares = feature_shares(model)
    if shares is not None:
        draw_feature_importance(shares, best)
    split_metrics, policy_by_split = measure_splits(model, threshold)
    by_split = pd.DataFrame(split_metrics).T
    draw_metrics_by_split(by_split, best)
    by_split.to_csv(ARTIFACT_DIR / "champion_by_split.csv")

    with open(ARTIFACT_DIR / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(dashboard(meta, trained, comparison, matrix, shares, by_split, policy_by_split), f,
                  ensure_ascii=False, indent=2)
    with mlflow.start_run(run_id=trained.run_id):
        mlflow.log_artifacts(str(FIGURES), artifact_path="figures")
        mlflow.log_artifact(str(ARTIFACT_DIR / "metrics.json"))
        mlflow.log_metrics({f"{split}_{name}": value for split, values in split_metrics.items()
                            for name, value in values.items() if name != "threshold"})
    print(by_split.round(4).to_string())
    print("figures:", sorted(p.name for p in FIGURES.glob("*.png")))


if __name__ == "__main__":
    main()
