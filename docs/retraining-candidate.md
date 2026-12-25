# FraudOps 재학습 인수인계

2026-12-15 기준 DAG는 조회·데이터 확인·분기·학습 또는 생략·최종 결과의 6개 태스크로 구성된다. 백엔드 공통 결과 조회는 finalize_result의 return_value XCom을 사용한다. 서비스 DB 경로는 [최신 인수인계](../airflow/README-service-retraining.md), 실행 증빙은 [4일차 태스크 검증](evaluation/kyeongho-day04-dag.md)에 정리했다. 아래 앞부분은 기존 6피처 PyTorch 데모 재현이며 팀 LightGBM 경로는 뒤의 팀 Gold 준비·백테스트 절에 있다.

담당은 신경호입니다. ③번 구성인 scikit-learn 전처리와 CPU PyTorch 모델을 학습합니다. 학습 컨테이너의 결과물은 모델 검토에 사용합니다. 현재 FastAPI의 운영 모델은 MLflow LightGBM 로더로 서빙합니다.

## 빌드와 IEEE-CIS 재현

저장소 루트에서 실행합니다. PowerShell 예시입니다.

```powershell
docker build -f airflow/Dockerfile.retraining -t fraudops-retraining:handoff-20261211 airflow
$handoff = New-Item -ItemType Directory -Force ../fraudops-handoff
$archive = (Resolve-Path "$env:USERPROFILE/Downloads/ieee-fraud-detection.zip").Path
$files = "type=bind,source=$($handoff.FullName),target=/handoff"
$ieee = "type=bind,source=$archive,target=/ieee.zip,readonly"
$image = 'fraudops-retraining:handoff-20261211'

docker run --rm --mount $files --mount $ieee $image python /opt/airflow/dags/fraudops_retraining_demo.py /ieee.zip /handoff/snapshot
docker run --rm --mount $files $image python /opt/airflow/dags/fraudops_retraining_inputs.py score-reference /handoff/snapshot --as-of-day 183
'{"as_of_day":183}' | Set-Content -Encoding ascii (Join-Path $handoff.FullName 'ready.json')

docker run --rm --mount $files -e AIRFLOW__CORE__LOAD_EXAMPLES=False `
  -e FRAUDOPS_RETRAIN_SNAPSHOT=/handoff/snapshot -e FRAUDOPS_RETRAIN_OUTPUT=/handoff/runs `
  $image bash -ec 'airflow db migrate && airflow dags test fraudops_retraining 2026-12-11 --conf "$(cat /handoff/ready.json)"'
```

`dags test`는 테스트용 SQLite 메타데이터에서 실행합니다. 팀 Airflow에서는 DAG `fraudops_retraining`을 `{"as_of_day":183}`으로 수동 트리거합니다. DAG는 재시도 1회, 1분 간격이며 실행 ID 해시를 결과 폴더 이름으로 사용합니다. 콘솔에서 DAG run ID, 입력·결과 경로, 기준일, 건수와 비교 상태를 확인할 수 있습니다.

- 입력이나 설정을 잘못 지정해 실패했으면 올바른 새 스냅샷으로 새 run을 실행합니다. 일시적인 환경 오류라면 같은 DAG run에서 실패 태스크를 Clear해 실행합니다. 동일한 스냅샷과 실행 ID의 완료 결과는 다시 읽습니다.
- `result.json`의 `candidate_ready`는 저장 및 로드 확인을 뜻합니다. 비교 상태는 `not_evaluated`, `offline_comparison_only`, `rejected_metrics`, `serving_review_required` 중 하나입니다. 마지막 상태라면 성능 제안 기준을 통과한 뒤 백엔드 호환성을 추가 검토합니다.
- 결과 번들은 `preprocessor.joblib`, `weights.pt`, `feature_list.json`, `result.json`입니다. 백엔드가 읽는 팀의 `feature_builder.pkl`과 역할이 다릅니다. 두 전처리 단계를 하나의 서버 계약으로 묶고, 같은 Silver 샘플의 점수까지 확인한 뒤에만 별도 승인 버전을 등록합니다. 이 DAG는 MLflow 별칭과 배포 상태에 쓰지 않습니다.

## MySQL 스냅샷과 운영 모델 비교

`origin/main`의 백엔드 스키마를 사용합니다. 읽기 권한만 있는 DB 계정의 설정을 팀 환경에서 주입합니다. `FRAUDOPS_DB_HOST`, `FRAUDOPS_DB_PORT`, `FRAUDOPS_DB_USER`, `FRAUDOPS_DB_PASSWORD`, `FRAUDOPS_DB_NAME`을 사용합니다. PyMySQL 연결은 UTC 세션에서 읽습니다. `label_source` 허용값은 실제 검토 결과를 확정 라벨로 쓰는 담당자와 합의합니다.

다음 명령은 **컨테이너 또는 Python 환경 내부** 기준 예시입니다. 팀 `ml/`은 신뢰한 checkout을, 피처 파일은 비교할 숫자 버전의 팀 산출물을 사용합니다.

```text
python /opt/airflow/dags/fraudops_retraining_inputs.py export-mysql /handoff/team-snapshot --origin 2026-06-01 --days 1 100 110 120 150 --new-after 120 --source admin_confirmed --feature-builder /artifacts/3/feature_builder.pkl --ml-source /team/ml
python /opt/airflow/dags/fraudops_retraining_inputs.py score-reference /handoff/team-snapshot --as-of-day 150 --mlflow-version 3 --threshold 0.185
```

위 날짜, 모델 버전 3, 라벨 출처와 임계값은 형식 예시입니다. 실제 값은 팀이 확인한 운영 환경을 사용합니다. `score-reference`는 환경의 `MLFLOW_TRACKING_URI`에서 해당 숫자 버전을 읽습니다. 두 명령을 완료한 뒤 스냅샷을 고정하고 DAG를 실행합니다.

- `transactions.transaction_id`와 `fraud_labels.transaction_id`를 연결합니다. 확정 시각이 기준일 안에 있고 출처가 허용된 0·1만 사용합니다. PASS 실패·결제 보류·모델 점수는 이 정답 조회에 사용하지 않습니다.
- 기준은 **UTC 거래일**입니다. `--days`는 학습 시작·학습 종료·임계값 선택 종료·후속 평가 종료·라벨 마감일이며 종료일을 포함합니다. `--new-after`는 이전 라벨 처리 마감일이며 그보다 뒤에 확정된 학습 라벨만 신규로 셉니다. 이 예시는 기간 경계를 명시하는 방식입니다.
- 실제 요청은 `created_at`을 거래 시각으로 해석합니다. 과거 데이터 리플레이는 이 시각의 팀 합의가 필요합니다. IEEE-CIS 오프라인 예제는 `TransactionDT // 86400`과 거래일 +120을 사용합니다.
- `model_features`에는 FastAPI와 같은 Silver 입력을 저장해야 합니다. 금액은 `transactions.amount`로 덮어씁니다. 버전별 팀 FeatureBuilder로 숫자 피처를 만든 뒤 이름과 순서를 운영 LightGBM과 맞춥니다. 필수 Silver 컬럼이 빠진 거래는 변환 오류로 드러납니다. 허용되지 않은 정답 출처, 미확정·마감 후 라벨, 결측 입력, 중복 서비스·원본 거래와 조인 건수를 감사합니다. 중복이 있으면 학습 전에 중단합니다.
- 후보 임계값은 별도 `calibration.csv`에서 고릅니다. 검증 파일 해시와 거래 ID 집합이 같을 때만 비교합니다. 비교 승인 제안 기준은 AP +0.005 이상, Recall 0.70 이상, Precision 하락 0.02 이내입니다. 운영 모델은 실제 적용하는 이진 비교 임계값을 사용하고 백엔드 정책 구간은 두 모델 모두 원점수 0.71·0.81로 따로 계산합니다. 검증 데이터가 두 모델의 학습·튜닝에 쓰인 이력이 없는지 팀 데이터 이력으로 확인합니다.
- 재학습 최소 신규 라벨은 확정 10,000건, 그중 사기 300건입니다. 두 조건 중 하나라도 부족하면 `skipped_insufficient_labels`를 남깁니다.

## 이미지 전달

레지스트리가 합의되면 태그와 레지스트리 digest를 전달합니다. 로컬 검증 이미지를 파일로 넘기는 방법입니다.

```powershell
docker save -o fraudops-retraining.tar fraudops-retraining:handoff-20261211
Get-FileHash -Algorithm SHA256 fraudops-retraining.tar
docker load -i fraudops-retraining.tar
```

이미지 파일, 데이터, 자격 증명과 생성된 모델 번들은 Git 외부에 둡니다. 팀 DB와 운영 MLflow에 연결하기 전 필요한 항목은 승인 모델 숫자 버전, 동일 버전 FeatureBuilder, DB 읽기 환경과 확정 라벨 출처입니다. FastAPI 샘플 원점수, 후보 MLflow 버전과 롤백 정보는 실제 모델 연결 및 검증 시 전달합니다.

[Airflow Docker 이미지 빌드 안내](https://airflow.apache.org/docs/docker-stack/build.html)

[2026-12-11 검증 기록](retraining-verification.md)

## 팀 Gold 준비 경로

`fraudops_retraining_demo.py`에 `--team-ml-source`를 넘기면 팀의 `silver.build()`와 `FeatureBuilder`를 사용합니다. 이 옵션을 생략하면 위의 기존 6개 피처 데모를 재현합니다. 아래는 학습 생략 검증에 사용한 인자입니다. 컨테이너에 저장소의 `ml/`을 `/team/ml`로, IEEE-CIS ZIP을 `/ieee.zip`으로 각각 읽기 전용 마운트합니다.

```text
python /opt/airflow/dags/fraudops_retraining_demo.py /ieee.zip /handoff/gold-skip --team-ml-source /team/ml --days 1 2 3 4 --as-of-day 122 --previous-label-cutoff 122
```

`--days`는 학습 시작일·학습 종료일·선택 종료일·평가 종료일입니다. DAG에서는 같은 `as_of_day`로 실행합니다. 이전 라벨 마감일을 현재와 같게 두면 새로 확보한 라벨이 0건이므로 모델 학습이 생략됩니다. 팀 Gold에서는 학습 시점 정보로만 새 전처리기를 적합하고, 집계 범위·라벨 제외 건수·피처 목록을 남깁니다. 데이터와 전처리 산출물은 로컬 스냅샷에 둡니다.

정책 비교 명령은 확정 라벨 스냅샷과 두 점수 파일을 거래 ID로 대조하고, 공용 `policy_metrics()`로 집계합니다. 점수 CSV에는 `TransactionID,risk_score`가 필요하며 원점수 범위는 0~1입니다.

```text
python /opt/airflow/dags/fraudops_retraining_team.py validation.csv reference_scores.csv candidate_scores.csv --as-of-day 124 --ml-source /team/ml
```

이 경로의 12월 14일 기록은 [팀 Gold와 라벨 부족 시 학습 생략 검증](evaluation/kyeongho-retraining.md)에 정리했습니다.

## 합의된 LightGBM 백테스트와 승격 검토

학습 1~145일, 설정 선택 146~161일, 최종 평가 162~182일을 사용합니다. 팀 실험에서 선택된 LightGBM 설정으로 학습합니다. 거래일 +120일 규칙으로 모든 테스트 라벨을 열 수 있는 302일차를 재현 마감으로 쓰고, 데모 신규 라벨 집계의 이전 마감은 v1의 마지막 학습 거래일 101일에 120일을 더한 221일차로 둡니다. 후보의 `FeatureBuilder`는 학습 구간에서 새로 적합합니다.

컨테이너 내부 명령 예입니다. `ml/`은 `/team/ml`에 마운트하고 `FRAUDOPS_ML_SOURCE=/team/ml`을 설정합니다. Parquet 스냅샷은 팀 Gold 행과 평가용 Silver 행을 보존합니다.

```text
python /opt/airflow/dags/fraudops_retraining_demo.py /ieee.zip /handoff/team-gold --team-ml-source /team/ml --days 1 145 161 182 --as-of-day 302 --previous-label-cutoff 221 --format parquet
python /opt/airflow/dags/fraudops_retraining_inputs.py score-team-v1 /handoff/team-gold --as-of-day 302 --mlflow-version 1 --artifacts-root /handoff/v1-artifacts --ml-source /team/ml
python /opt/airflow/dags/fraudops_retraining_candidate.py /handoff/team-gold /handoff/candidate-run --as-of-day 302 --ml-source /team/ml
```

v1 점수 명령은 `MLFLOW_TRACKING_URI`의 숫자 버전과 그 버전의 서빙 패키지를 사용합니다. 정길님이 제공한 로컬 v1 번들을 쓰면 `--artifacts-root`는 `artifacts/models`를, `--model-uri`는 번들 안 MLflow 모델 디렉터리를 가리킵니다. 버전과 표본 점수를 확인한 후 동일 거래의 점수를 산출합니다. 참고 점수 CSV를 직접 받으면 `reference_scores.csv`에는 `TransactionID,risk_score`, `reference.json`에는 `kind: verified_v1_export`, 숫자 `model_version`, `as_of_day`, `validation_sha256`를 기록합니다. 팀 비교 전에 기준 점수와 후보의 거래 ID 집합 및 파일 해시가 일치해야 합니다.

Airflow는 Gold 입력에서 LightGBM을 기본으로 사용합니다. `candidate_model`은 `xgboost` 또는 `pytorch_mlp`로 바꿔 실험할 수 있습니다. 공용 `should_retrain()`과 `approve()`를 사용하며, 실험용 이진 임계값의 지표는 따로 남깁니다. 기준 점수가 없으면 후보를 학습하고 `not_evaluated`를 기록합니다. 승인 미달은 `rejected_metrics`, 통과는 `serving_review_required`입니다.

운영 적용은 백엔드 검증과 연결합니다. 팀 MLflow 서버와 서빙 산출물 경로가 정해진 환경에서만 DAG 설정에 `"register_challenger": true`를 주고 `FRAUDOPS_MODEL_ARTIFACTS`를 설정합니다. 승인된 후보 패키지가 `self_check()`를 통과하면 `challenger`로 등록되고, 기본 동작에서는 후보 학습·비교 결과만 남깁니다. 이미 등록한 동일 모델·스냅샷 조합은 동일 숫자 버전을 다시 사용합니다. 운영 `champion` 변경은 백엔드 검증 절차에서 진행합니다.
