"""서빙용 예측기. 백엔드(FastAPI)가 import 해서 거래 1건~여러 건의 원 확률(0~1)을 받는다.

판정(정상/위험 신호/추가 인증/차단)은 백엔드 정책이 정한다. 여기서는 점수와 모델 버전만 돌려준다.

사용 예 (저장소 루트에서):
    from ml.serving.predictor import FraudPredictor
    pred = FraudPredictor.load(model_version="1")        # FRAUDOPS_MODEL_ARTIFACTS/<버전>/ 과 MLflow 모델을 읽음
    pred.self_check()                                     # 기동 시 샘플 점수 검증 (0~1, 기대값 일치)
    score = pred.score_one({"TransactionDT": 9003825, "TransactionAmt": 5.07, "card1": 3154, ...})

입력 형식: 학습팀 Silver 형식 (input_schema.json 의 칸 이름). Kaggle 원본 이름(id-01, M1="T")도 받아 같은 규칙으로 정제한다.
필수: TransactionDT, TransactionAmt, card1. TransactionID 는 선택(피처 아님). 없는 칸은 결측으로 처리한다.
"""
import hashlib
import json
import logging
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ML_ROOT = Path(__file__).resolve().parents[1]
if str(ML_ROOT) not in sys.path:  # feature_builder.pkl 이 preprocessing 모듈을 찾도록
    sys.path.insert(0, str(ML_ROOT))

from config import INGEST_COLS, LABEL_COLS  # noqa: E402
from preprocessing.silver import clean  # noqa: E402

LOGGER = logging.getLogger(__name__)
MANIFEST = "manifest.json"  # 묶음 파일별 SHA-256 (training/package.py 가 만든다)
REQUIRED = ["TransactionDT", "TransactionAmt", "card1"]
DROP_IF_PRESENT = [*LABEL_COLS, *INGEST_COLS]


class ScoreError(ValueError):
    """입력 계약 불일치 또는 비정상 점수 (백엔드: 결제 보류 + 실패 단계 기록)."""


def bundle_dir(model_version: str, root: str | None = None) -> Path:
    base = Path(root or os.getenv("FRAUDOPS_MODEL_ARTIFACTS", ML_ROOT / "artifacts" / "models"))
    return base / str(model_version)


def file_sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify_bundle(d: Path) -> None:
    """pickle 을 열기 전에 묶음 파일이 만들 때와 같은지 확인한다. 해시 목록이 없는 이전 묶음은 경고만 남긴다."""
    if not (d / MANIFEST).is_file():
        LOGGER.warning("서빙 묶음 %s 에 %s 이 없어 파일 해시를 확인하지 못함", d.name, MANIFEST)
        return
    expected = read_json(d / MANIFEST)
    if "feature_builder.pkl" not in expected:
        raise ScoreError(f"{MANIFEST} 에 feature_builder.pkl 해시가 없음")
    bad = [n for n, digest in expected.items() if not (d / n).is_file() or file_sha256(d / n) != digest]
    if bad:
        raise ScoreError(f"서빙 묶음 파일이 없거나 손상됨: {bad}")


def read_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_model(uri: str, algorithm: str):
    """등록할 때 쓴 형식으로 모델을 읽는다. LightGBM 만 전용 형식이고 나머지는 sklearn 형식이다."""
    import mlflow

    if algorithm == "lightgbm":
        return mlflow.lightgbm.load_model(uri)
    if algorithm == "xgboost":  # XGBClassifier. 패키지가 없으면 원인을 바로 알리도록
        try:
            import xgboost  # noqa: F401
        except ImportError as e:
            raise ScoreError("xgboost 모델인데 xgboost 패키지가 없음 (ml/requirements.txt 의 xgboost-cpu 설치)") from e
    return mlflow.sklearn.load_model(uri)


def to_frame(records: list[dict], schema: dict) -> pd.DataFrame:
    """레코드 → Silver 형식 DataFrame (학습 때와 같은 칸·타입)."""
    df = pd.DataFrame.from_records(records)
    missing = [c for c in REQUIRED if c not in df or df[c].isna().any()]
    if missing:
        raise ScoreError(f"필수 입력 누락: {missing}")
    df = df.drop(columns=[c for c in DROP_IF_PRESENT if c in df.columns])
    if "TransactionID" not in df:  # 피처가 아님. 백엔드 거래 ID(문자열 등)와 무관하게 0 으로 채움
        df["TransactionID"] = 0
    if "has_identity" not in df:
        ids = [c for c in df.columns if c.startswith(("id_", "id-")) or c in ("DeviceType", "DeviceInfo")]
        df["has_identity"] = df[ids].notna().any(axis=1).astype("int8") if ids else 0
    df = clean(df)
    cols = {}
    for col, dtype in schema.items():
        s = df[col] if col in df else pd.Series(np.nan, index=df.index)
        if dtype.startswith(("int", "float")):
            s = pd.to_numeric(s, errors="coerce")
            if dtype.startswith("int") and s.isna().any():
                raise ScoreError(f"정수 칸 {col} 에 결측/잘못된 값")
        else:
            s = s.astype("object").where(s.notna(), None)
        cols[col] = s.astype(dtype)
    return pd.DataFrame(cols, index=df.index)


class FraudPredictor:
    def __init__(self, model, feature_builder, schema: dict, meta: dict, samples: list[dict] | None = None):
        self.model, self.fb, self.schema, self.meta, self.samples = model, feature_builder, schema, meta, samples or []
        self.model_version = str(meta.get("model_version"))

    @classmethod
    def load(cls, model_version: str, artifacts_root: str | None = None, model_uri: str | None = None):
        d = bundle_dir(model_version, artifacts_root)
        verify_bundle(d)
        meta = read_json(d / "meta.json")
        if str(meta.get("model_version")) != str(model_version):
            raise ScoreError(f"산출물 버전 불일치: 폴더 {model_version} / meta {meta.get('model_version')}")
        with (d / "feature_builder.pkl").open("rb") as f:
            fb = pickle.load(f)
        schema = read_json(d / "input_schema.json")
        samples = read_json(d / "samples.json") if (d / "samples.json").exists() else []
        uri = model_uri or f"models:/{meta['model_name']}/{model_version}"
        return cls(load_model(uri, meta["algorithm"]), fb, schema, meta, samples)

    def score(self, records: list[dict]) -> np.ndarray:
        try:
            X = self.fb.transform(to_frame(records, self.schema))
            p = self.model.predict_proba(X)[:, 1]
        except (ScoreError, MemoryError, OSError):  # 일시적일 수 있는 오류는 재시도할 수 있게 그대로 전달
            raise
        except Exception as e:  # 호출하는 쪽이 ScoreError 하나만 처리하면 되도록 통일
            raise ScoreError(f"입력 변환 또는 예측 실패 ({type(e).__name__})") from e
        if not np.all(np.isfinite(p)) or p.min() < 0 or p.max() > 1:
            raise ScoreError("점수가 0~1 범위를 벗어났거나 NaN")
        return p

    def score_one(self, record: dict) -> float:
        return float(self.score([record])[0])

    def self_check(self, tol: float = 1e-6) -> dict:
        """기동 시 검증: samples.json 의 기대 점수와 같은지 확인."""
        if not self.samples:
            raise ScoreError("samples.json 없음")
        got = self.score([s["input"] for s in self.samples])
        exp = np.array([s["expected_score"] for s in self.samples])
        diff = float(np.abs(got - exp).max())
        if diff > tol:
            raise ScoreError(f"샘플 점수 불일치 (최대 차이 {diff:.2e})")
        return {"model_version": self.model_version, "n_samples": len(self.samples), "max_abs_diff": diff}
