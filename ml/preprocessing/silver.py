"""Silver: 병합·이름 통일·타입·결측 정리·시간 칸·라벨 상태."""
import numpy as np
import pandas as pd

from config import BRONZE_DIR, DAY, DROP_COLS, INGEST_COLS, SILVER_DIR


def unify_identity_columns(df: pd.DataFrame) -> pd.DataFrame:
    """test_identity 의 id-01 (하이픈) → id_01 (밑줄)."""
    return df.rename(columns={c: c.replace("id-", "id_") for c in df.columns})


def downcast(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.select_dtypes("float64").columns:
        df[c] = df[c].astype("float32")
    for c in df.select_dtypes("int64").columns:
        df[c] = pd.to_numeric(df[c], downcast="integer")
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """행 단위 정제. 학습(대량)과 서빙(거래 1건)이 같은 함수를 쓴다. 이미 정제된 값이 와도 결과가 같다."""
    df = unify_identity_columns(df)
    df = df.drop(columns=[c for c in DROP_COLS if c in df.columns])
    df["day"] = (df["TransactionDT"] // DAY).astype("int16")
    df["hour"] = ((df["TransactionDT"] // 3600) % 24).astype("int8")
    df["dow"] = (df["day"] % 7).astype("int8")

    # 이메일 도메인 소문자 정리
    for c in ["P_emaildomain", "R_emaildomain"]:
        if c in df and df[c].notna().any():
            df[c] = df[c].str.lower()
    # M1~M9: T/F → 1/0 (결측 유지)
    for c in [f"M{i}" for i in range(1, 10)]:
        if c in df and not pd.api.types.is_numeric_dtype(df[c]):
            df[c] = df[c].map({"T": 1, "F": 0, "M0": 0, "M1": 1, "M2": 2}).astype("float32")
    return df


def build(tx: pd.DataFrame, ident: pd.DataFrame) -> pd.DataFrame:
    tx = tx.drop(columns=INGEST_COLS, errors="ignore")
    ident = unify_identity_columns(ident.drop(columns=INGEST_COLS, errors="ignore"))
    df = tx.merge(ident, on="TransactionID", how="left", indicator=True)
    df["has_identity"] = (df.pop("_merge") == "both").astype("int8")
    duplicated = int(df["TransactionID"].duplicated().sum())
    if duplicated:  # assert 는 python -O 에서 사라지므로 쓰지 않는다
        raise ValueError(f"TransactionID 중복 {duplicated}건")
    df = clean(df)

    # 학습 데이터는 라벨이 이미 확정. 운영 데이터는 pending 으로 들어온다.
    if "isFraud" in df:
        df["label_status"] = np.where(df["isFraud"].notna(), "confirmed", "pending")
    return downcast(df)


def run() -> pd.DataFrame:
    SILVER_DIR.mkdir(parents=True, exist_ok=True)
    tx = pd.read_parquet(BRONZE_DIR / "train_transaction.parquet")
    ident = pd.read_parquet(BRONZE_DIR / "train_identity.parquet")
    df = build(tx, ident)
    df.to_parquet(SILVER_DIR / "train.parquet", index=False)
    print(f"[silver] {df.shape}, fraud={df['isFraud'].mean():.4f}, has_identity={df['has_identity'].mean():.3f}")
    return df


if __name__ == "__main__":
    run()
