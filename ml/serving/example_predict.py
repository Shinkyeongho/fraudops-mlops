"""샘플 요청으로 기대 점수가 나오는지 확인하는 예제 (백엔드 연동 전 점검용).

저장소 루트에서:
    set MLFLOW_TRACKING_URI=<학습과 같은 MLflow 주소>
    set FRAUDOPS_MODEL_ARTIFACTS=<버전 폴더들이 있는 경로>   (기본: ml/artifacts/models)
    python ml/serving/example_predict.py --version 1

API 의 amount → TransactionAmt 로 넣고, isFraud 는 요청에서 뺀다. 없는 칸은 보내지 않거나 null 로 보낸다.
"""
import argparse
from pathlib import Path

from predictor import FraudPredictor, read_json  # 같은 폴더

EXAMPLES = Path(__file__).resolve().parent / "examples"
TOL = 1e-5  # 허용 오차 (같은 모델·전처리 파일이면 보통 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="1")
    ap.add_argument("--model-uri", default=None, help="기본: models:/fraud-model/<version>")
    a = ap.parse_args()
    pred = FraudPredictor.load(a.version, model_uri=a.model_uri)
    print("self_check:", pred.self_check())
    ok = True
    for example in read_json(EXAMPLES / "expected_scores.json"):
        name, expected = example["name"], example["expected_score"]
        score = pred.score_one(read_json(EXAMPLES / f"{name}.json"))
        diff = abs(score - expected)
        ok &= diff <= TOL
        print(f"{name:<24} 점수 {score:.6f} ({int(score * 100)}점)  기대 {expected:.6f}  차이 {diff:.1e}  "
              f"{'OK' if diff <= TOL else 'NG'}")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
