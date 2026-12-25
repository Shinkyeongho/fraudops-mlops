# ml · 01 최초 학습 (담당: 서정길)

IEEE-CIS 데이터를 메달리온(Bronze → Silver → Gold)으로 정리하고, 후보 모델 5개(LR·DT·RF·LightGBM·PyTorch MLP)를 같은 검증셋에서 비교해 MLflow에 `fraud-model` v1(@champion)으로 등록한다.

## 구조
```
ml/
├── config.py               경로·분할·임계값·재학습 승인 기준 (팀 합의 값은 여기만 수정)
├── run_all.py              bronze → silver → gold → train → package → visualize 한 번에 실행
├── requirements.txt
├── preprocessing/
│   ├── bronze.py           Kaggle CSV → parquet (원본 그대로 + 적재 메타)
│   ├── silver.py           병합, id- → id_ 통일, 99% 결측 9칸 제거, has_identity, day/hour/dow, label_status
│   ├── features.py         공용 피처 변환 FeatureBuilder (학습·재학습·서빙 공통)
│   └── gold.py             시간순 4구간 분할 + 피처 변환 저장, feature_list.json
├── training/
│   ├── evaluate.py         지표, 임계값 선택, 재학습 실행 조건·승인 기준 (03 재학습이 import)
│   ├── train.py            LR · DT · RF (기획안) + LightGBM + PyTorch MLP 비교 → MLflow 등록
│   ├── results.py          학습 단계끼리 주고받는 결과(Gold 구간, meta.json, 등록한 모델) 읽기·쓰기
│   ├── torch_model.py      PyTorch MLP 를 sklearn 형태(fit·predict_proba)로 감싼 클래스
│   ├── visualize.py        지표 그림 6종 + 대시보드용 metrics.json (MLflow에도 기록)
│   ├── package.py          서빙 묶음 artifacts/models/<버전>/ 생성 + MLflow serving/ 기록
│   └── final_report.py     최종 테스트 구간 성능 1회 기록
├── serving/
│   ├── predictor.py        FraudPredictor: 거래 1건 → 원 확률 0~1 (백엔드가 import)
│   ├── example_predict.py  샘플 요청 → 기대 점수 확인
│   └── examples/           샘플 요청 3건 + expected_scores.json
├── docs/input-contract.md  모델 입력 계약 (필수·선택 칸, 타입, 결측·범주 처리)
├── requirements.txt        고정 버전 (Python 3.13), requirements-torch.txt 는 선택
├── data/{raw,bronze,silver,gold}/   데이터 (git 제외)
├── mlflow/                 로컬 추적 DB·모델 파일 (git 제외)
└── artifacts/              feature_list.json, meta.json, model_comparison.csv (git 제외)
```

팀 통합용 안내(데이터 위치, v1 라벨 기준, 저장소 밖 파일)는 [docs/ml-initial-training.md](../docs/ml-initial-training.md)에 정리했다.

## 데이터 받기
원본 CSV는 저장소에 넣지 않는다. 둘 중 하나로 받는다.
- Kaggle [IEEE-CIS Fraud Detection](https://www.kaggle.com/competitions/ieee-fraud-detection/data) (대회 규칙 동의 후 다운로드): `kaggle competitions download -c ieee-fraud-detection`
- 팀장님 PC 공유 폴더 (팀 통합용 학습 데이터 모음)

필요한 파일은 `train_transaction.csv`, `train_identity.csv` 두 개다 (.csv.gz 도 가능). `train_transaction.csv` SHA-256 = `3a5c83ab6b3cc13dcabe5ffa9f522307fd5f7f7b6e6f6a60c32284ca6283d642`.

## 환경 셋팅
- **Python 3.13** + `requirements.txt` 고정 버전 (pandas 3.1.2, numpy 2.5.5, scikit-learn 1.10.0, lightgbm 4.7.0, mlflow 3.18.1)
- `feature_builder.pkl` 은 pickle 이라 pandas 버전이 다르면 백엔드·재학습에서 못 열 수 있다. 반드시 `requirements.txt` 버전 그대로 설치한다.
- 메모리 8GB 이상 권장. 소요 약 6분 (CPU 4코어, PyTorch MLP 제외).

## 실행 (Windows 기준)
```bat
cd ml
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set RAW_DIR=<원본 CSV 폴더>
python run_all.py
python -m training.final_report
mlflow ui --backend-store-uri sqlite:///mlflow/mlflow.db
```
- `RAW_DIR` 에 `train_transaction.csv`, `train_identity.csv` 가 있어야 한다. 지정하지 않으면 `ml/data/raw/`.
- MLflow 서버를 쓰면 `set MLFLOW_TRACKING_URI=http://127.0.0.1:5000`.

## 결과 확인 (v1 기준값)
| 확인 항목 | 기대값 |
|---|---|
| `[silver]` 출력 | 590,540행 × 430칸 |
| `[gold] train` | 356,216건, day 1~101, 피처 470개 |
| `[gold] valid / sim / final` | 88,957 / 86,636 / 58,731건 |
| LightGBM valid PR-AUC | 0.6663 (ROC-AUC 0.9288) |
| 샘플 점수 | 저장소 루트에서 `python ml/serving/example_predict.py --version 1` 세 건 모두 차이 0 (허용 오차 1e-5) |

위 LightGBM 값과 샘플 점수는 등록된 v1 파일 기준이다. 다른 PC에서 새로 학습하면 데이터가 같아도 점수가 조금 다르다. 2026-12-21 다른 PC에서 다시 학습했을 때 PR-AUC는 0.6659였다. 결과 위치: `data/{bronze,silver,gold}/`, `artifacts/` (그림·지표·`models/1/` 서빙 묶음), `mlflow/` (추적 DB).

## 환경 변수
| 환경 변수 | 기본값 | 설명 |
|---|---|---|
| `RAW_DIR` | `ml/data/raw` | `train_transaction.csv`, `train_identity.csv` (.csv.gz 가능) |
| `MLFLOW_TRACKING_URI` | `sqlite:///ml/mlflow/mlflow.db` | 공유 MLflow 서버를 쓰면 그 주소 |
| `MLFLOW_ARTIFACT_LOCATION` | sqlite 일 때 `ml/mlflow/artifacts` | 서버 사용 시 서버 설정을 따름 |

## 분할 (기획안 60/15/15/10 → 실제 거래 수로 일차 환산)
| 구간 | 일차 | 건수 | 사기 % | 용도 |
|---|---|---|---|---|
| train | 1~101 | 356,216 | 3.38 | 학습 |
| valid | 102~130 | 88,957 | 4.04 | 모델 비교·임계값. 재학습 비교에도 **고정** |
| sim | 131~161 | 86,636 | 3.26 | 02 운영 시뮬레이션 (isFraud 숨기고 리플레이 → 사후 공개) |
| final | 162~182 | 58,731 | 3.76 | 최종 테스트. 학습·튜닝 금지 |

## 점수 정책 (백엔드 결정, 2026-12-11)
- ML 은 **원 확률 0~1 과 모델 버전**만 준다. 판정 구간은 서버 정책이 정한다.
- 평가·재학습 승인은 서버와 같은 구간으로 잰다 (`config.POLICY_BANDS`, 백엔드 정책이 바뀌면 같이 수정).

| 점수 (원점수 x 100, 내림) | 서버 처리 | v1 valid 거래 비중 | 구간 내 사기율 | 전체 사기 중 몫 |
|---|---|---|---|---|
| 0~51 미만 | 정상 진행 | 96.9% | 1.8% | 42.4% |
| 51~71 미만 | 정상 + 위험 신호 | 0.69% | 35.9% | 6.2% |
| 71~81 미만 | PASS 추가 인증 | 0.31% | 59.9% | 4.5% |
| 81 이상 | 즉시 차단 | 2.11% | 89.8% | 46.9% |

- `meta.json` 의 `compare_threshold`(0.185, Recall 0.70)는 후보 모델 비교용이며 서빙 판정에 쓰지 않는다.

## 03 재학습 연동 (신경호님)
```python
from preprocessing.features import FeatureBuilder          # 같은 전처리
from training.evaluate import should_retrain, policy_metrics, approve
```
- `should_retrain(n_confirmed, n_fraud)`: 확정(confirmed) 라벨 1만 건 이상 + 사기 300건 이상 (pending 은 세지 않음)
- `policy_metrics(y, p)`: 서버 구간 기준 성능 (81점+ / 71점+ 의 비율·Precision·Recall, 구간별 분포)
- `approve(candidate, champion)`: 고정 valid 에서 `policy_metrics` 결과 두 개 비교
  - PR-AUC +0.005 이상 / 81점+·71점+ Recall 하락 없음 / 81점+ Precision 하락 ≤ 0.02 / 81점+ 비율 변화 ≤ ±30%
- 숫자는 제안값. 합의 후 `config.py` 수정.

## 02 서빙 연동 (장기욱님)
- 산출물: `FRAUDOPS_MODEL_ARTIFACTS/<모델 버전>/` (= `ml/artifacts/models/<버전>/`, MLflow run 의 `serving/` 에도 동일)
  - `feature_builder.pkl`, `feature_list.json`, `input_schema.json`(Silver 입력 칸·타입), `meta.json`, `samples.json`(기동 검증용 5건 + 기대 점수), `manifest.json`(파일별 SHA-256)
- 모델: `models:/fraud-model/<버전>` (승인 버전은 `@champion` 별칭으로 조회)
```python
from ml.serving.predictor import FraudPredictor, ScoreError   # 저장소 루트에서
pred = FraudPredictor.load(model_version="1")                 # 버전 폴더 + MLflow 모델 로드, 버전 불일치 시 ScoreError
pred.self_check()                                              # 샘플 점수 재현 확인 (기동 시)
score = pred.score_one(features)                               # features: Silver 형식 dict, TransactionAmt 는 amount 로 채움
```
- 입력: `TransactionDT`, `TransactionAmt` 필수. 없는 칸은 결측. Kaggle 원본 이름(`id-01`, `M1="T"`)도 같은 규칙으로 정제.
- 입력 오류·NaN·범위 밖 점수 → `ScoreError` (정책: 결제 보류 + 실패 단계 기록)
- 검증: valid 3,000건(Silver 형식)·500건(원본 형식) 한 건 경로 점수 = 배치 점수 (최대 차이 0.0), 1건 약 80ms (CPU)
