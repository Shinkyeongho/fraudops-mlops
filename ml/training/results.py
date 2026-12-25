"""학습 단계끼리 주고받는 결과를 읽고 쓴다: Gold 구간, meta.json, 등록한 모델, 표로 펼친 정책 지표."""
import json

import pandas as pd

from config import ARTIFACT_DIR, GOLD_DIR
from serving.predictor import load_model, read_json


def load_split(name: str):
    """한 구간의 입력(X)과 정답(y)."""
    df = pd.read_parquet(GOLD_DIR / f"{name}.parquet")
    y = df.pop("isFraud").astype(int).values
    df.pop("TransactionID")
    return df, y


def read_meta() -> dict:
    return read_json(ARTIFACT_DIR / "meta.json")


def save_meta(meta: dict) -> None:
    with open(ARTIFACT_DIR / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def load_trained_model(meta: dict):
    """이번에 학습해 등록한 버전. champion 은 다른 버전일 수 있다."""
    return load_model(f"models:/{meta['model_name']}/{meta['model_version']}", meta["algorithm"])


def policy_columns(policy: dict) -> dict:
    """policy_metrics() 결과 중 차단·추가 인증 지표만 한 줄로 편다 (예: at_block_recall)."""
    return {f"{at}_{name}": policy[at][name]
            for at in ("at_block", "at_step_up") for name in ("rate", "precision", "recall")}
