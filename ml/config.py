"""경로·분할·기준값을 한 곳에서 관리한다. 팀 합의로 바뀌면 여기만 고친다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent  # ml/
RAW_DIR = Path(os.getenv("RAW_DIR", ROOT / "data" / "raw"))      # Kaggle CSV 위치
BRONZE_DIR = ROOT / "data" / "bronze"
SILVER_DIR = ROOT / "data" / "silver"
GOLD_DIR = ROOT / "data" / "gold"
ARTIFACT_DIR = ROOT / "artifacts"

MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{ROOT / 'mlflow' / 'mlflow.db'}")
# 로컬(sqlite) 추적일 때 모델 파일 위치. MLflow 서버를 쓰면 서버 설정을 따른다 (None).
MLFLOW_ARTIFACT_LOCATION = os.getenv("MLFLOW_ARTIFACT_LOCATION") or (
    (ROOT / "mlflow" / "artifacts").as_uri() if MLFLOW_TRACKING_URI.startswith("sqlite") else None)
EXPERIMENT_NAME = "fraudops-initial-training"
REGISTERED_MODEL_NAME = "fraud-model"

SEED = 42
DAY = 24 * 60 * 60  # TransactionDT 는 초 단위

# 기획안 60/15/15/10 을 거래 수 기준으로 일차에 환산 (실측: 60.3/15.1/14.7/9.9 %)
SPLITS = {             # 이름: (시작일, 끝일) 포함 구간, day = TransactionDT // 86400
    "train": (1, 101),
    "valid": (102, 130),   # 모델 비교·임계값. 재학습 비교에도 고정 사용
    "sim": (131, 161),     # 02 운영 시뮬레이션. isFraud 숨긴 채 리플레이
    "final": (162, 182),   # 최종 테스트. 학습·튜닝 금지
}

# 모델 입력이 아닌 칸
INGEST_COLS = ["_ingested_at", "_source_file"]  # Bronze 가 붙이는 적재 기록
LABEL_COLS = ["isFraud", "label_status"]        # 정답과 확정 상태

# 실측 결측률 99% 초과 칸 → Silver 에서 제거
DROP_COLS = ["id_07", "id_08", "id_21", "id_22", "id_23", "id_24", "id_25", "id_26", "id_27"]

# 후보 모델 비교용 임계값: valid 에서 Recall >= 이 값을 지키며 Precision 최대 (모델 간 공정 비교에만 사용)
MIN_RECALL = 0.70

# 서버(백엔드) 점수 정책. 결정권은 백엔드에 있고, ML 은 원 확률 0~1 만 넘긴다.
# 여기 값은 평가·재학습 승인 때 같은 기준으로 재기 위한 사본이다. 백엔드 정책이 바뀌면 같이 고친다.
# 비교: 원점수 x 100 >= 경계 (예: 0.81 -> 81점 이상 즉시 차단)
POLICY_VERSION = "default-51-71-81"  # DB 를 읽지 않은 초기값. 재학습 DAG 의 초기값 이름과 같다
POLICY_BANDS = {                # 구간 이름: 시작 점수(포함)
    "normal": 0.00,             # 0~51 미만: 정상 진행
    "risk_signal": 0.51,        # 51~71 미만: 정상 진행 + 위험 신호 기록
    "step_up_auth": 0.71,       # 71~81 미만: PASS 추가 인증
    "block": 0.81,              # 81 이상: 즉시 차단
}

# 03 재학습 실행 조건 (제안값, 신경호님과 합의 후 확정)
RETRAIN_MIN_NEW_LABELS = 10_000
RETRAIN_MIN_NEW_FRAUD = 300

# 03 재학습 승인 기준: 고정 valid 에서 서버 정책 구간으로 champion 과 비교 (제안값)
APPROVE_MIN_PR_AUC_GAIN = 0.005       # 전체 순위 성능은 확실히 좋아질 것
APPROVE_MAX_RECALL_DROP = 0.00        # 81점 이상(차단)·71점 이상(인증 이상)의 Recall 이 떨어지면 안 됨
APPROVE_MAX_PRECISION_DROP = 0.02     # 81점 이상 차단의 Precision 하락 허용 폭
APPROVE_MAX_BLOCK_RATE_CHANGE = 0.30  # 81점 이상 비율이 champion 대비 ±30% 넘게 변하면 보류 (점수 분포 이동 감지)

LABEL_MATURITY_DAYS = 120  # isFraud 확정까지 최대 기간

# 재학습 운영 후보 (2026-12-15 진행안: LightGBM·XGBoost 2종, PyTorch 는 교보재)
# 값은 ml/experiments/retrain_evidence/run_tune.py 같은 예산 튜닝에서 146~161일(선택 구간) AP 1위 설정.
# random_state·scale_pos_weight 는 실행마다 training/candidates.py make_candidate() 가 채운다.
CANDIDATE_MODELS = ("lightgbm", "xgboost")   # 같은 AP 일 때 이 순서가 우선
CANDIDATE_PARAMS = {
    "lightgbm": dict(n_estimators=800, learning_rate=0.05, num_leaves=255, min_child_samples=200,
                     colsample_bytree=0.5, subsample=0.8, subsample_freq=1, max_depth=-1,
                     n_jobs=-1, verbosity=-1),
    "xgboost": dict(n_estimators=800, learning_rate=0.05, max_depth=12, min_child_weight=10,
                    colsample_bytree=0.5, subsample=0.8, tree_method="hist", n_jobs=-1),
}
