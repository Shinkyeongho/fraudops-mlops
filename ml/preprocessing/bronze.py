"""Bronze: Kaggle CSV 를 바꾸지 않고 parquet 로 보관 (+ 적재 메타 2칸)."""
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from config import BRONZE_DIR, INGEST_COLS, RAW_DIR

FILES = ["train_transaction", "train_identity"]


def source_file(name: str) -> Path:
    plain = RAW_DIR / f"{name}.csv"
    return plain if plain.exists() else RAW_DIR / f"{name}.csv.gz"


def run(chunksize: int = 100_000) -> None:
    BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    for name in FILES:
        src = source_file(name)
        ingest = dict(zip(INGEST_COLS, (now, src.name)))
        df = pd.concat([chunk.assign(**ingest) for chunk in pd.read_csv(src, chunksize=chunksize, low_memory=False)],
                       ignore_index=True)
        df.to_parquet(BRONZE_DIR / f"{name}.parquet", index=False)
        print(f"[bronze] {name}: {df.shape}")


if __name__ == "__main__":
    run()
