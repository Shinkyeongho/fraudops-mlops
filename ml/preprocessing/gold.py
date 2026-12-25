"""Gold: 시간순 4구간 분할 + 공용 피처 변환 결과 저장."""
import pickle

import pandas as pd

from config import ARTIFACT_DIR, GOLD_DIR, SILVER_DIR, SPLITS
from preprocessing.features import FeatureBuilder


def in_split(day: pd.Series, name: str) -> pd.Series:
    first, last = SPLITS[name]
    return day.between(first, last)


def assign_split(day: pd.Series) -> pd.Series:
    out = pd.Series("none", index=day.index)
    for name in SPLITS:
        out[in_split(day, name)] = name
    return out


def run() -> None:
    GOLD_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(SILVER_DIR / "train.parquet")
    df["split"] = assign_split(df["day"])
    fb = FeatureBuilder().fit(df[df["split"] == "train"])
    print(f"[gold] 피처 수 {len(fb.feature_names)}")
    for name in SPLITS:
        part = df[df["split"] == name]
        X = fb.transform(part)
        X.insert(0, "TransactionID", part["TransactionID"].values)
        X["isFraud"] = part["isFraud"].values
        X.to_parquet(GOLD_DIR / f"{name}.parquet", index=False)
        print(f"[gold] {name}: {len(part):,}건 day {part['day'].min()}~{part['day'].max()} fraud {part['isFraud'].mean():.4f}")
    fb.save(ARTIFACT_DIR)
    with open(ARTIFACT_DIR / "feature_builder.pkl", "wb") as f:
        pickle.dump(fb, f)


if __name__ == "__main__":
    run()
