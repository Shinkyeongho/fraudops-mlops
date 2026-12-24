# 신경호 · LightGBM 후보 인계와 고정 백테스트 감시

- **무엇을 확인했는지** — 승인된 LightGBM 후보의 파일을 스냅샷과 대조하고, 저장한 평가 자료에서 거래 금액 분포와 주간 사기 재현율을 계산했습니다.
- **결과가 어땠는지** — 후보 5개와 스냅샷 10개 파일의 SHA-256을 ZIP 내부까지 대조했습니다. 로컬 Registry의 샘플 5건 검증은 이전 실행에서 통과했습니다.
- **그래서 어떤 결정을 했는지** — 검증한 기존 후보를 팀 테스트 Registry에 등록합니다. 고정 백테스트와 운영 감시 결과는 실행 환경과 라벨 범위를 붙여 기록합니다.

## 후보 등록 순서

후보는 기존 v1과 동일한 평가 거래 58,731건을 비교해 승인 조건 5개를 충족한 LightGBM입니다. 재학습 DAG Run ID는 `manual__2026-12-16T00:14:26.806833+00:00`입니다. [기존 비교 결과](../kyeongho-final-evidence/two-candidate/verification.md) · [로컬 등록과 샘플 점수 검증](../kyeongho-final-evidence/mlflow/sample-roundtrip.json)

1. 약 106 MB의 `challenger-lightgbm.zip`을 팀 내부 채널로 받아 `.venv/fraudops-airflow-state/handoff/challenger-lightgbm/`에 풉니다. 이 경로 아래에 `candidate/`, `snapshot/`, `SHA256SUMS.txt`가 위치합니다. 압축 파일은 배포 환경의 별도 인계 파일입니다. [ZIP 체크섬](challenger-lightgbm.zip.sha256)
2. Airflow 컨테이너의 `/opt/airflow/fraudops/handoff/challenger-lightgbm/`에서 파일 해시를 아래 명령으로 대조합니다. [15개 파일 체크섬](SHA256SUMS.txt)
3. 팀 Airflow의 테스트 MLflow 접속 설정, 공용 `ml/` 경로, 쓰기 가능한 `FRAUDOPS_MODEL_ARTIFACTS` 경로로 등록합니다. 명령이 반환한 숫자 버전이 Registry의 `@challenger`로 조회되는지 확인합니다. 기존 실행의 결과와 후보 가중치를 그대로 사용합니다.

```bash
cd /opt/airflow/fraudops/handoff/challenger-lightgbm
sha256sum -c SHA256SUMS.txt
PYTHONPATH=/opt/airflow/dags python -m fraudops_pipeline.cli register-challenger ./snapshot ./candidate \
  --ml-source "${FRAUDOPS_ML_SOURCE:?set shared ML source}" \
  --artifacts-root "${FRAUDOPS_MODEL_ARTIFACTS:?set serving artifact path}"
```

등록 명령은 서버에서 실행해야 합니다. 반환값의 `self_check.n_samples`가 5이고 `max_abs_diff`가 허용 오차 이내인지 확인한 뒤 기욱님에게 성공 여부를 전달합니다. 팀 Registry의 숫자 버전과 Run ID는 실행 후 확인할 수 있습니다. 3번 승격·복구 검증은 후보 인수 후 백엔드에서 진행합니다. [등록 코드](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_registry.py)

팀 Airflow에서 실행한 등록 결과와 테스트 DB 조회 상태는 백엔드 검증 문서에 기록했습니다. [서버 등록 결과와 `self_check`](../../../infrastructure/kubernetes/evidence/backend-challenger-registration.md)

## 5번 고정 백테스트 집계

기준은 102~130일차 88,957건입니다. 거래 금액의 기준 구간 분위수 경계를 고정해 주별 PSI를 계산했습니다. 159~161일차는 3일 구간이므로 주간 PSI 표기에서 제외했습니다. 162~182일차에는 저장된 v1 점수와 IEEE-CIS의 역사 라벨을 연결해 재현율도 집계했습니다.

| 평가 기간 | 거래 수 | 실제 사기 | 금액 PSI | v1 점수 PSI | 71점 재현율 | 81점 재현율 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 162~168일차 | 21,038 | 729 | 0.00738 | 0.00275 | 36.8% | 34.4% |
| 169~175일차 | 19,941 | 733 | 0.00646 | 0.01179 | 41.2% | 39.2% |
| 176~182일차 | 17,752 | 747 | 0.00215 | 0.00392 | 40.8% | 37.1% |

[기간별 집계와 입력 해시](drift-backtest.json) · [재현 코드](drift_backtest.py)

```bash
python docs/evaluation/kyeongho-challenger-monitoring/drift_backtest.py \
  /path/to/snapshot /path/to/drift-backtest.json
```

실행에는 NumPy·pandas·PyArrow와 인계 스냅샷의 Parquet 파일 및 `reference_scores.csv`가 필요합니다. 예측 점수 PSI는 원래 v1 가중치와 전처리를 사용해 102~182일차 234,324건을 다시 채점한 뒤 계산했습니다. 번들 샘플 5건의 점수 차이는 0이었고, 162~182일차 58,731건의 기존 점수와 최대 절대 차이는 약 5e-11입니다. 실행 이미지와 번들 간 scikit-learn 버전 경고가 있었으며, 이 실행에서 샘플과 전체 평가 거래를 대조했습니다. [채점 검증 결과](v1-replay-verification.json)

7일 구간 7개의 예측 점수 PSI는 [기간별 JSON](drift-backtest.json)에 기록했습니다. 경보 임계값은 미설정입니다. 점수 CSV 원본은 팀 재현 환경에서 생성합니다. 기존 Airflow 이미지에 skops 0.16.0을 추가한 오프라인 실행 명령은 다음과 같습니다.

```bash
python docs/evaluation/kyeongho-challenger-monitoring/replay_v1_scores.py \
  --bundle /path/to/fraudops-model-v1.zip --raw-dir /path/to/ieee-cis \
  --reference-scores /path/to/snapshot/reference_scores.csv --output /path/to/v1-replay.csv
python docs/evaluation/kyeongho-challenger-monitoring/drift_backtest.py \
  /path/to/snapshot /path/to/drift-backtest.json --v1-replay-scores /path/to/v1-replay.csv
```

기욱님 공유 기준 테스트 DB는 거래 18건, v1 점수 16건과 v2 점수 2건, 확정 라벨 0건입니다. 이 데이터는 조회 연동 확인에 사용하되 운영 재현율은 **라벨 대기**로 표시합니다. 운영 감시 입력을 읽기 전에 Airflow 계정의 점수 조회 권한을 확인합니다.
