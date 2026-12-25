"""최종 테스트 구간(162~182일)은 마지막 보고에만 사용. 이번에 학습한 버전의 성능을 한 번 기록한다."""
import mlflow
import pandas as pd

from config import ARTIFACT_DIR, MLFLOW_TRACKING_URI
from training.evaluate import metrics, policy_metrics, policy_points
from training.results import load_split, load_trained_model, policy_columns, read_meta


def main():
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    meta = read_meta()
    model = load_trained_model(meta)
    by_split, policy_by_split = {}, {}
    for split in ["valid", "sim", "final"]:
        X, y = load_split(split)
        p = model.predict_proba(X)[:, 1]
        by_split[split] = metrics(y, p, meta["compare_threshold"])
        policy_by_split[split] = policy_columns(policy_metrics(y, p))
    metrics_table, policy_table = pd.DataFrame(by_split).T, pd.DataFrame(policy_by_split).T
    metrics_table.to_csv(ARTIFACT_DIR / "champion_by_split.csv")
    policy_table.to_csv(ARTIFACT_DIR / "champion_policy_by_split.csv")
    print(metrics_table.round(4).to_string())
    points = policy_points()
    print(f"\n[서버 정책 구간 기준: at_block = {points['block']}점 이상, at_step_up = {points['step_up_auth']}점 이상]")
    print(policy_table.round(4).to_string())


if __name__ == "__main__":
    main()
