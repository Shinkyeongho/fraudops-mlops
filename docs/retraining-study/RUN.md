# 다시 실행하는 방법

모든 명령은 이 폴더(`docs/retraining-study`)에서 실행합니다. 데이터와 중간 파일은 `work/`에 만들어지고 git에는 올라가지 않습니다.

## 준비

1. **코드**: 실험은 팀 저장소의 `cb70ab8` 시점 코드를 읽어 씁니다. 이 저장소의 이력에도 같은 커밋이 있습니다.

   ```bash
   git worktree add --detach work/repo cb70ab8
   ```

2. **데이터**: Kaggle의 [IEEE-CIS Fraud Detection](https://www.kaggle.com/c/ieee-fraud-detection/data)에서 `train_transaction.csv`와 `train_identity.csv`를 받아 `work/raw`에 둡니다. Kaggle 규칙에 따라 원본 데이터는 올리지 않았습니다. 실험에 쓴 `train_transaction.csv`의 SHA-256은 `3a5c83ab6b3cc13dcabe5ffa9f522307fd5f7f7b6e6f6a60c32284ca6283d642`입니다.

3. **파이썬 환경 두 개**

   | 환경 | 쓰는 곳 | 버전 |
   | --- | --- | --- |
   | 분석 환경 | 1번, 2번 주제 | Python 3.13, pandas 3.1.2, NumPy 2.5.5, scikit-learn 1.10.0, SciPy 1.18.1, LightGBM 4.7.0, XGBoost 3.4.1 |
   | Airflow 환경 | 2번 주제의 pandas 2.3.3 확인, 3번 주제 | Python 3.12, Airflow 3.1.8, pandas 2.3.3, NumPy 2.5.5, LightGBM 4.6.0, XGBoost 3.4.1, MLflow 3.6.0 |

   Airflow 환경은 `03-safe-repeat/src/constraints.txt`로 설치했습니다. Airflow 3.1.8의 공식 제한 목록에서 재학습 이미지의 버전과 겹치는 항목을 뺀 파일입니다.

폴더 위치는 환경 변수 `FRAUDOPS_REPO`(코드), `IEEE_RAW`(데이터), `EXP_OUT`(결과), `REPEAT_DIR`(3번 주제)로 바꿀 수 있습니다.

## 1. 언제 재학습할까

```bash
cd 01-retraining-timing/src
python prepare.py              # 학습 시점마다 전처리
python train.py                # 학습. 끝난 모델은 건너뜀
python check_reproduction.py   # 팀이 공개한 성능과 비교
python analyze.py 14 28 56     # 정책 비교
python explore.py 14 28 56     # 추가 분석
python verify.py               # 원본 CSV부터 다른 코드로 다시 계산
python verify_features.py
```

모델 하나를 학습하는 데 스레드 하나로 6\~15분 걸렸고, 비교에 쓴 모델은 57개입니다. 학습에 걸린 시간과 설정은 `results/candidate-*.json`에 있습니다.

## 2. 새 모델을 믿어도 될까

1번 주제의 모델 점수를 씁니다.

```bash
cd 02-model-trust/src
python uid_versions.py         # pandas 버전에 따른 결측 수 비교
python versions.py gold && python versions.py train
python faults.py inputs && python faults.py train
python gates.py b c e && python faults.py judge && python gates.py f
python verify_gates.py && python verify_bounds.py
```

실제 pandas 2.3.3과 반복 학습은 Airflow 환경에서 실행합니다.

```bash
python pandas2_gold.py
python airflow_versions.py pandas2 xgboost
python histogram_way.py text col
python repeat_full.py pandas2 xgboost 1 airflow-pandas2-xgboost-42
```

반복 학습 21번을 모두 만든 뒤에는 `repeat_same_count.py`, `verify_repeats.py`, `verify_reproduction.py`로 비교합니다.

기록된 Airflow 실행처럼 AVX-512를 쓰지 않으려면 `pandas2_gold.py`와 `airflow_versions.py` 앞에 `NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"`를 붙입니다. 앞에서 만든 결과를 덮어쓰지 않도록 `EXP_OUT`을 새 폴더로 바꾸고, `silver.parquet`, `labels.npz`, `versions/text.npy`만 복사해 둡니다.

## 3. 반복해도 안전할까

Airflow 환경과 MariaDB 10.11이 필요합니다. `setup.sh`는 코드 사본 두 개와 시험용 DB를 새로 만듭니다. DB는 이 컴퓨터에서만 접속할 수 있고, 파일에 적힌 비밀번호도 이 시험용 DB에만 씁니다.

```bash
cd 03-safe-repeat/src
sudo sh setup.sh
python load_db.py              # 거래의 3분의 1을 DB에 넣음
python make_reference.py       # 시험용 기준 모델
HISTORY_TEST_DB=1 python -m unittest discover -s ../../work/03/repo/tests -p test_fraudops_retraining_history.py
python inject.py               # 장애 시험. retraining_history 표가 비어 있어야 함
python repeat.py history       # 고친 코드로 8번 요청
python repeat.py original      # 기존 코드로 8번 요청
python count_rules.py          # 세는 방법 세 가지 비교
python verify_repeat.py        # DB 원본에서 다시 계산
```

`inject.py`를 실행한 뒤에는 `retraining_history` 표를 비우고 `repeat.py`를 시작합니다.

## 올린 뒤 확인한 것

코드를 이 저장소로 옮기면서 폴더 경로를 바꾸고 `setup.sh`를 새로 만들었습니다. 계산하는 부분은 그대로입니다. 옮긴 코드로 2026년 12월 26일에 다시 확인했습니다.

- **1번 주제**: `analyze.py`와 `explore.py`가 만든 결과 파일 6개가 올린 파일과 완전히 같습니다. `verify.py`는 정답 지연 세 가지 모두 차이 0입니다.
- **2번 주제**: `gates.py`, `faults.py judge`, `repeat_same_count.py`, `verify_reproduction.py`가 만든 결과 파일 7개가 올린 파일과 완전히 같습니다. `verify_gates.py`, `verify_bounds.py`, `verify_repeats.py`의 결론도 같습니다.
- **3번 주제**: `setup.sh`부터 새로 시작해 시험 8개를 통과했고, 고친 코드로 요청 1번을 끝까지 실행했습니다(새 라벨 30,589건, 학습 완료). `count_rules.py`의 결과도 같습니다.
- **다시 하지 않은 것**: 모델 학습은 저장해 둔 점수를 썼습니다. 3번 주제의 8번 반복과 장애 시험은 12월 23일의 결과입니다.

## 올리지 않은 것

- Kaggle 원본 데이터와, 원본에서 만든 전처리 결과
- 학습한 모델과 거래별 점수 파일. 크기가 크고 거래 단위 자료라서, 계산한 결과만 `results`에 올렸습니다.
