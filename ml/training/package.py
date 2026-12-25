"""서빙 산출물 묶음 만들기: artifacts/models/<모델 버전>/ + MLflow 의 같은 run 에 serving/ 으로 기록.

백엔드는 FRAUDOPS_MODEL_ARTIFACTS/<모델 버전>/ 을 읽는다.
  feature_builder.pkl   공용 피처 변환 (train 구간에서만 fit)
  feature_list.json     모델 입력 피처 순서
  input_schema.json     Silver 입력 칸 이름·타입 (서빙 입력 계약)
  meta.json             모델 이름·버전·알고리즘·정책 구간 기준 검증 지표
  samples.json          기동 시 검증용 샘플 입력(isFraud 제외)과 기대 점수
  manifest.json         위 파일들의 SHA-256 (로드할 때 손상 확인)

임시 폴더에서 만들고 검증까지 통과한 묶음만 버전 폴더로 옮긴다.
champion 별칭: 아직 없으면 지정하고, 이미 있으면 --set-champion 을 줄 때만 바꾼다.
"""
import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import mlflow
import pandas as pd
from mlflow.exceptions import MlflowException

from config import ARTIFACT_DIR, LABEL_COLS, MLFLOW_TRACKING_URI, SEED, SILVER_DIR
from preprocessing.gold import in_split
from serving.predictor import MANIFEST, FraudPredictor, file_sha256
from training.results import read_meta

N_SAMPLES = 5


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in r.items()}
            for r in df.to_dict(orient="records")]


def _write_json(path: Path, value, indent: int) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=indent)


def replace_dir(new: Path, dest: Path) -> None:
    """검증한 폴더로 교체한다. 옮기다 실패하면 이전 폴더를 되돌린다."""
    old = dest.with_name(f".old-{dest.name}")
    if old.exists():  # 지난 교체가 중간에 멈춘 흔적
        if dest.exists():
            shutil.rmtree(old)
        else:
            old.rename(dest)
    if dest.exists():
        dest.rename(old)
    try:
        new.rename(dest)
    except OSError:
        if old.exists():
            old.rename(dest)
        raise
    shutil.rmtree(old, ignore_errors=True)


def update_champion(client, name: str, version: str, failed: dict, set_champion: bool) -> bool:
    """champion 이 없을 때만 자동 지정한다. 운영 중인 별칭은 명시 옵션 없이는 바꾸지 않는다."""
    try:
        current = str(client.get_model_version_by_alias(name, "champion").version)
    except MlflowException as e:
        if e.error_code not in ("INVALID_PARAMETER_VALUE", "RESOURCE_DOES_NOT_EXIST"):
            raise  # 연결 오류 등을 "champion 없음"으로 보지 않는다
        current = None
    if current == version:
        return False
    if not set_champion and (current is not None or failed):
        reason = f"현재 champion v{current} 유지" if current else f"실패한 후보 {sorted(failed)} 가 있어 champion 을 지정하지 않음"
        print(f"[package] {reason}. v{version} 을 지정하려면 --set-champion")
        return False
    client.set_registered_model_alias(name, "champion", version)
    print(f"[package] {name} v{version} @champion")
    return True


def pick_samples(silver: pd.DataFrame) -> pd.DataFrame:
    """valid 구간에서 사기 2건 + 정상 3건 (신원 있음/없음 섞음)."""
    valid = silver[in_split(silver["day"], "valid")]
    return pd.concat([valid[valid.isFraud == label].sample(n, random_state=SEED) for label, n in ((1, 2), (0, 3))])


def build_bundle(out: Path, silver: pd.DataFrame) -> None:
    """서빙 묶음을 만들고, 저장된 파일을 다시 읽어 백엔드와 같은 방식으로 검증한다."""
    out.mkdir()
    for name in ["feature_builder.pkl", "feature_list.json", "meta.json"]:
        shutil.copy(ARTIFACT_DIR / name, out / name)
    schema = {c: str(t) for c, t in silver.drop(columns=LABEL_COLS).dtypes.items()}
    _write_json(out / "input_schema.json", schema, indent=1)
    hashes = {p.name: file_sha256(p) for p in out.iterdir()}
    _write_json(out / MANIFEST, hashes, indent=1)

    samples = pick_samples(silver)
    inputs = _records(samples.drop(columns=LABEL_COLS))  # 입력에서 isFraud 는 뺀다
    scores = FraudPredictor.load(out.name, artifacts_root=out.parent).score(inputs)
    _write_json(out / "samples.json",
                [{"input": i, "expected_score": float(s), "isFraud_for_reference": int(y)}
                 for i, s, y in zip(inputs, scores, samples["isFraud"])], indent=1)
    _write_json(out / MANIFEST, {**hashes, "samples.json": file_sha256(out / "samples.json")}, indent=1)
    print("[package] self_check", FraudPredictor.load(out.name, artifacts_root=out.parent).self_check())


def main(set_champion: bool = False):
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    meta = read_meta()
    if not meta.get("model_version"):
        raise ValueError("meta.json 에 model_version 이 없음. training.train 이 등록까지 끝났는지 확인")
    name, version = meta["model_name"], str(meta["model_version"])
    bundle = ARTIFACT_DIR / "models" / version
    bundle.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix=".staging-", dir=bundle.parent) as staging:
        build_bundle(Path(staging) / version, pd.read_parquet(SILVER_DIR / "train.parquet"))
        replace_dir(Path(staging) / version, bundle)  # 검증을 통과한 뒤에만 버전 폴더로 옮긴다

    client = mlflow.MlflowClient()
    run_id = client.get_model_version(name, version).run_id
    with mlflow.start_run(run_id=run_id):
        mlflow.log_artifacts(str(bundle), artifact_path="serving")
    print(f"[package] {bundle} (MLflow run {run_id[:8]} serving/)")
    update_champion(client, name, version, meta.get("failed_candidates") or {}, set_champion)


def champion_option(description: str) -> bool:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--set-champion", action="store_true",
                        help="이미 champion 이 있어도 이번 버전으로 바꾼다 (운영 별칭이 바뀌므로 주의)")
    return parser.parse_args().set_champion


if __name__ == "__main__":
    main(champion_option("서빙 묶음 만들기"))
