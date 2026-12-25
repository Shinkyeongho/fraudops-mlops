"""공용 피처 변환 (Silver → Gold). 학습·재학습·서빙이 모두 이 클래스를 쓴다.

fit() 은 train 구간에서만 통계를 배우고, transform() 은 어떤 구간이든 같은 규칙으로 바꾼다.
→ valid·sim·final 의 정보가 학습 피처로 새지 않는다.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

NON_FEATURES = {"TransactionID", "isFraud", "TransactionDT", "label_status", "split", "uid"}
UID_AGG_COLS = ["TransactionAmt", "C1", "C13", "C14", "D15", "M4", "M5", "M6", "dist1"]


def add_uid(df: pd.DataFrame) -> pd.Series:
    """1위 팀 방식: card1 + addr1 + (거래일 - D1) 로 고객 추정. 집계 키로만 쓰고 피처에선 뺀다."""
    start = (df["day"] - df["D1"]).round()
    return df["card1"].astype(str) + "_" + df["addr1"].astype(str) + "_" + start.astype(str)


class FeatureBuilder:
    def __init__(self):
        self.cat_maps: dict[str, dict] = {}
        self.freq_maps: dict[str, dict] = {}
        self.uid_stats: pd.DataFrame | None = None
        self.feature_names: list[str] = []

    # ---------- 학습 구간에서만 호출 ----------
    def fit(self, train: pd.DataFrame) -> "FeatureBuilder":
        cats = [c for c in train.columns if not pd.api.types.is_numeric_dtype(train[c]) and c not in NON_FEATURES]
        for c in cats:
            vc = train[c].value_counts()
            self.cat_maps[c] = {k: i for i, k in enumerate(vc.index)}
            self.freq_maps[c] = (vc / len(train)).to_dict()
        for c in ["card1", "card2", "addr1"]:
            self.freq_maps[c] = (train[c].value_counts() / len(train)).to_dict()
        t = train.assign(uid=add_uid(train))
        cols = [c for c in UID_AGG_COLS if c in t]
        g = t.groupby("uid")[cols].agg(["mean", "std"])
        g.columns = [f"uid_{a}_{b}" for a, b in g.columns]
        g["uid_count"] = t.groupby("uid").size()
        self.uid_stats = g.astype("float32")
        self.feature_names = list(self._transform(train.head(1000)).columns)
        return self

    # ---------- 모든 구간·서빙에서 호출 ----------
    def _transform(self, df: pd.DataFrame) -> pd.DataFrame:
        X = df.drop(columns=[c for c in NON_FEATURES if c in df.columns]).copy()
        for c, m in self.freq_maps.items():
            if c in df:
                X[f"{c}_freq"] = df[c].map(m).astype("float32")
        for c, m in self.cat_maps.items():
            X[c] = df[c].map(m).fillna(-1).astype("int32")  # 처음 보는 값 = -1
        X["amt_log"] = np.log1p(df["TransactionAmt"]).astype("float32")
        X["amt_cents"] = (df["TransactionAmt"] - np.floor(df["TransactionAmt"])).astype("float32")
        uid = add_uid(df)
        X = pd.concat([X, self.uid_stats.reindex(uid.values).set_index(X.index)], axis=1)  # 학습에 없던 고객은 NaN
        X["amt_to_uid_mean"] = (df["TransactionAmt"] / X["uid_TransactionAmt_mean"]).astype("float32")
        X = X.drop(columns=["day"])  # 절대 시점은 피처에서 제외 (분할 기준으로만 사용)
        return X

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        X = self._transform(df)
        return X.reindex(columns=self.feature_names)

    def save(self, path: Path) -> None:
        """사람이 열어 볼 수 있는 사본. 서빙은 pickle 을 읽는다."""
        path.mkdir(parents=True, exist_ok=True)
        freq_maps = {column: {str(value): share for value, share in shares.items()}
                     for column, shares in self.freq_maps.items()}
        maps = {"cat_maps": self.cat_maps, "freq_maps": freq_maps, "feature_names": self.feature_names}
        with open(path / "feature_builder.json", "w", encoding="utf-8") as f:
            json.dump(maps, f, ensure_ascii=False)
        with open(path / "feature_list.json", "w", encoding="utf-8") as f:
            json.dump(self.feature_names, f, ensure_ascii=False, indent=0)
        self.uid_stats.to_parquet(path / "uid_stats.parquet")
