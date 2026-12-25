# 관리자 선택 거래 재학습 — 백엔드 인수인계

담당 신경호(kyeongho) · 2026-12-14

## 변경 내용

기존 DAG fraudops_retraining에 service_request 경로를 추가했다. transactions.transaction_id를 서비스 ID로 받고 transactions와 fraud_labels를 조인한다. 선택 거래의 제외 사유와 별개로 학습 범위 전체의 신규 확정 건수·부족 건수를 계산한다. 기준 부족 시 학습을 생략하고, 충분할 때 공용 전처리로 LightGBM 또는 XGBoost를 학습한다. 두 후보를 같은 스냅샷에서 비교할 때는 candidate_model=both를 지정한다. 이 경로는 approve() 판정과 비교 결과를 반환한다. 운영 모델 교체는 백엔드 검증 후 진행한다.

기존 파일 기반 실행과 임시 admin_request 경로도 유지한다. 실제 서비스 연결에는 아래 service_request를 사용한다.

## 관리자 화면 연결

FastAPI 프로세스에 `FRAUDOPS_AIRFLOW_URL`(예: `http://127.0.0.1:8081`), `FRAUDOPS_AIRFLOW_USERNAME`, `FRAUDOPS_AIRFLOW_PASSWORD`를 지정한다. 백엔드 컨테이너에서 실행할 경우 컨테이너가 접속할 수 있는 Airflow 주소를 사용한다. 계정에는 `fraudops_retraining` DAG 실행 생성·조회 및 XCom 조회 권한이 필요하다. Airflow에서 DAG를 활성화하고 아래 데이터 환경 변수도 설정한다.

`/admin/review`에서 확정 거래와 사유를 제출하면 `POST /admin/retraining/requests`가 Airflow에 비교 실행을 생성한다. `GET /admin/retraining/requests`로 최근 요청을 읽고, `GET /admin/retraining/requests/{key}`로 최종 실행 결과를 조회한다. 같은 `Idempotency-Key`로 같은 내용을 재전송하면 기존 실행을 반환하고, 내용이 다르면 409를 반환한다.

## 백엔드가 전달할 JSON

브라우저 요청은 아래 형태로 정리됐으며, request_id와 as_of_time은 백엔드가 생성한다. 요청자 인증은 백엔드 로그인 세션에서 처리한다.

```json
{"selected_transaction_ids": [4], "reason": "관리자 검토 거래 재학습 요청"}
```

Airflow DAG Run을 만들 때 conf에 다음을 넣는다. 예시 시각은 실제 요청 기준 UTC로 바꿔야 한다.

```json
{
  "service_request": {
    "request_id": "backend-review-4-001",
    "selected_transaction_ids": [4],
    "reason": "관리자 검토 거래 재학습 요청",
    "as_of_time": "2026-12-14T09:00:00Z"
  },
  "candidate_model": "lightgbm"
}
```

service_request에는 위 4개 필드가 필요하며, 거래 ID는 양의 정수 목록이다. 중복 ID는 한 번만 계산한다. 백엔드에서 동일 키·동일 내용은 같은 request_id, 다른 내용은 409를 반환하는 정책과 연결한다. Airflow도 같은 request_id의 내용 변경을 거절하고 완료 요청을 재사용한다. 다시 평가할 때는 새 요청 ID를 사용한다.

candidate_model은 lightgbm(기본값), xgboost 또는 both다. both를 지정하면 같은 Gold 스냅샷에서 두 후보를 학습하고, 선택 구간 AP 순위와 평가 구간 승인 결과를 합쳐 finalize_result에 반환한다. comparison.decision은 propose 또는 keep_champion이고 selected는 추천 알고리즘 또는 null이다. 각 후보의 결과 경로는 그룹 result.json이 있는 디렉터리 기준이다. comparison.approved는 적용 검토 후보가 있다는 뜻이다.

각 후보의 segments에는 금액대(amount), 상품(product), 카드 주소 유무(address), 신원 정보 유무(identity)별로 기준 모델과 후보의 놓친 사기(fraud_below_auth)와 차단한 정상 거래(normal_blocked)가 들어 있다. enough_fraud가 false인 묶음은 사기가 평가 최소 건수보다 적어 차이가 우연일 수 있다. 이 값은 검토 자료이며 승인 조건에는 쓰지 않는다. 원본 형식의 평가 거래(validation_silver.parquet)가 있는 스냅샷에서만 계산한다.

파일 기반 Gold 실행에서도 {"as_of_day":302,"candidate_model":"both"}를 사용할 수 있다. 기준 모델 점수와 메타데이터가 필요하다. 두 후보 모드는 비교만 수행하며 register_challenger 옵션이나 기존 admin_request 경로와 함께 사용할 수 없다. 관리자·서비스 요청의 pytorch_mlp는 학습 전에 거절하며, 교육용 PyTorch 코드는 별도 파일 실행 경로에서 사용한다.

## 환경 변수

서비스 요청의 학습·비교 결과는 FRAUDOPS_RETRAIN_OUTPUT 아래 candidate-comparisons에 저장된다. 준비한 스냅샷과 기준 점수, 비교하는 모델 버전, 기준일, 후보 종류, 평가 최소 사기 건수(FRAUDOPS_MIN_EVALUATION_FRAUD), 관련 코드와 라이브러리 버전으로 비교 키를 계산한다. 다른 request_id에서도 비교 키가 같고 완료 결과가 있으면 그 결과를 재사용한다. status.json의 comparison_key, reused_comparison 및 result_path를 참고한다. result.json의 versions에는 결과를 만든 코드(커밋과 내용 해시), Python과 라이브러리 버전, CPU 기능이 남는다. 후보로 등록하면 같은 값이 서빙 묶음의 meta.json과 MLflow 실행 태그(fraudops.*)에도 기록된다. 동일 후보 학습이 진행 중이면 같은 키의 잠금이 중복 실행을 막고, 기존 태스크 재시도 정책이 적용된다. 서비스 실행 인스턴스끼리 이 동작을 공유하려면 같은 결과 디렉터리가 필요하다.

라벨 부족이나 부적격 선택은 기존대로 생략 처리한다. 실패한 비교는 다음 실행에서 재시도할 수 있다. 현재 저장하는 비교 결과는 운영 모델의 라벨 기준 시각을 갱신하지 않는다.

DB 연결과 배포 설정은 백엔드 담당자가 주입한다. 계정은 SELECT 권한으로 제공하며 비밀번호를 Git에 넣지 않는다.

| 이름 | 용도 |
| --- | --- |
| FRAUDOPS_DB_HOST | Airflow에서 접근할 MySQL 호스트 |
| FRAUDOPS_DB_PORT | 포트. 생략 시 3306 |
| FRAUDOPS_DB_NAME | DB명. 생략 시 fraudops |
| FRAUDOPS_DB_USER / FRAUDOPS_DB_PASSWORD | 읽기 전용 계정 |
| FRAUDOPS_RETRAIN_OUTPUT | 요청·상태·스냅샷·결과 영속 저장 경로 |
| FRAUDOPS_ML_SOURCE | 컨테이너에서 공용 ml/을 읽을 경로 |
| FRAUDOPS_TRAIN_START | 학습 시작 UTC 시각. 포함 |
| FRAUDOPS_TRAIN_END | 학습 종료 UTC 시각. 제외, 선택 구간 시작 |
| FRAUDOPS_CALIBRATION_END | 선택 종료 UTC 시각. 제외, 평가 구간 시작 |
| FRAUDOPS_EVALUATION_END | 평가 종료 UTC 시각. 제외 |
| FRAUDOPS_NEW_LABELS_AFTER | 마지막 운영 모델의 학습에 반영한 라벨 기준 UTC 시각. 이 시각 이후 확보된 라벨을 신규로 계산 |
| FRAUDOPS_LABEL_SOURCES | 허용할 label_source 값의 JSON 배열. 예시는 ["실제합의한출처"]이며 운영 값을 확인해서 지정 |
| FRAUDOPS_INPUT_SCHEMA | 공용 입력 타입을 맞추는 신뢰된 input_schema.json 경로. 실제 학습 조건 충족 시 필요 |
| FRAUDOPS_REFERENCE_VERSION | 비교할 운영 모델의 숫자 버전. 실제 학습·비교 시 필요 |
| FRAUDOPS_MODEL_ARTIFACTS | 해당 버전의 전처리·샘플 패키지가 있는 상위 디렉터리 |
| MLFLOW_TRACKING_URI | 공유 Registry 주소. 실제 모델 비교에 사용 |
| MLFLOW_TRACKING_USERNAME / MLFLOW_TRACKING_PASSWORD | 팀 테스트 MLflow에서 인증을 사용하는 경우 컨테이너에 주입 |
| MLFLOW_TRACKING_SERVER_CERT_PATH | 팀 테스트 HTTPS의 CA 파일을 읽기 전용으로 마운트한 컨테이너 내부 경로 |
| FRAUDOPS_REFERENCE_MODEL_URI | 선택 사항. 신뢰된 로컬 기준 모델 경로를 직접 사용할 때 지정 |
| FRAUDOPS_CODE_VERSION | 선택 사항. 이미지를 만든 git 커밋. airflow-runtime.Dockerfile을 빌드할 때 --build-arg FRAUDOPS_CODE_VERSION=$(git rev-parse HEAD)로 넣음 |

분할 경계는 UTC 자정이고 학습 시작 < 학습 종료 < 선택 종료 < 평가 종료 ≤ as_of_time 순서다. 신규 라벨 마감은 자정이 아니어도 되며 labeled_at의 정확한 시각으로 비교한다. 서비스 거래의 학습·평가 구간은 created_at으로 나누고, 모델 입력의 상대 TransactionDT와 파생 피처는 공용 서빙 전처리 규칙을 유지한다. 범위 설정은 정길님과 합의한 운영 구간을 사용한다.

학습 시작 조건은 신규 확정 정상·사기 합계 10,000건 이상과 이번 학습셋의 전체 확정 사기 300건 이상이다. 전체 확정 사기는 기존·신규를 합산한다. 미확정, 기준 시각 뒤에 확정된 라벨, 허용되지 않은 출처, 중복 원본, 선택·평가 구간은 학습 건수에서 제외한다. 기존 데이터가 운영 DB 밖에 있으면 이번 학습 스냅샷에 포함하고 원본 키로 중복 제거한 뒤 집계해야 한다.

## 결과 JSON과 조회

아래는 형식을 설명하기 위한 예시다. 건수는 실제 DB 측정값이 아니다.

```json
{
  "request_id": "backend-review-4-001",
  "dag_run_ids": ["호출한 DAG Run ID"],
  "state": "skipped",
  "reason": "skipped_insufficient_labels",
  "evidence_source": "mysql",
  "counts": {"new_confirmed": 0, "new_fraud": 0, "train_rows": 0, "train_fraud": 0},
  "required": {"new_confirmed": 10000, "train_fraud": 300},
  "missing": {"new_confirmed": 10000, "train_fraud": 300},
  "selection": {
    "selected_count": 1,
    "included_transaction_ids": [],
    "excluded_transactions": [{"transaction_id": 4, "reason": "label_pending"}]
  },
  "status_path": "/output/service-requests/<request-id-hash>/status.json"
}
```

실제 status_path는 FRAUDOPS_RETRAIN_OUTPUT/service-requests/<request_id SHA-256 앞 24자>/status.json이다. 위 예시의 경로 문자열은 자리표시자다. 결과 파일의 source_sha256은 이번 실행이 읽은 DB 스냅샷 해시다. 재시도는 처음 저장한 DB 스냅샷을 재사용해 요청 중간의 데이터 변경이 결과에 섞이지 않게 한다.

신규 사기 수는 counts.new_fraud로 남긴다. 학습 조건을 표시하는 화면은 counts.train_fraud와 required.train_fraud, missing.train_fraud를 사용한다. 이전에 완료·생략된 요청은 당시 결과를 반환하므로 새 정책으로 다시 판정할 때는 새 request_id로 요청한다.

state는 running/completed/skipped/failed다. completed는 학습 처리가 끝났다는 뜻이며, 운영 배포를 의미하지 않는다. 조건 미달이면 skipped_insufficient_labels, 건수는 충족했지만 선택 거래가 전부 제외되면 no_eligible_selected_transactions다. 성공한 학습에는 result_path와 comparison이 추가되며 comparison의 approved·reason·reference·candidate에서 승인·지표를 확인한다.

제외 사유는 label_pending, invalid_label, label_after_cutoff, invalid_timestamp, untrusted_label_source, outside_data_range, invalid_or_missing_input, duplicate_source_transaction, held_out_transaction, transaction_not_found다. 필수 입력 TransactionDT·card1과 금액의 유효성, 입력에 라벨이 섞였는지도 확인한다. 선택·평가 구간 거래는 학습 포함 목록에서 제외한다.

백엔드는 Airflow DAG Run 상태와 finalize_result 태스크의 return_value XCom을 조회한다. 학습 조건 미달이면 train_candidate는 skipped가 되므로 두 경로의 공통 결과는 finalize_result에서 읽는다. 요청·최종 결과 JSON의 필드는 기존 규격을 따른다. 실행 중에는 요청 ID로 status.json을 조회하며 phase=queried는 조회 완료, phase=validated는 데이터 확인 완료를 뜻한다. 요청 접수·대기 상태는 Airflow Run에서 확인한다. HTTP 결과 API는 백엔드에서 이 결과와 연결한다. 여러 워커와 백엔드가 읽을 공유 영속 볼륨이 필요하다.

2026-12-15에 DAG를 다음 6개 태스크로 분리했다. 서비스 조회는 한 번 수행하고 이후 단계는 동일한 캐시를 사용한다.

```mermaid
flowchart LR
    A[fetch_transactions] --> B[check_data]
    B --> C{choose_training_path}
    C --> D[train_candidate]
    C --> E[skip_training]
    D --> F[finalize_result]
    E --> F
```

fetch_transactions는 입력 검증과 조회, check_data는 거래·라벨·건수 확인, choose_training_path는 실행 경로 선택을 맡는다. 생략 경로에서는 skip_training이 사유를 반환하고 모델 파일을 만들지 않는다. finalize_result는 성공한 학습·생략 경로의 결과를 반환한다. 선택되지 않은 경로가 skipped인 정상 동작을 허용하며 앞 단계 실패는 DAG 실패로 남긴다.

## 실행 방법

현재 코드를 dags에, 공용 ml/을 FRAUDOPS_ML_SOURCE에 배치하고 requirements-retraining.txt를 설치한다. Dockerfile.retraining은 DAG 파일과 fraudops_pipeline 폴더를 함께 복사한다. 2026-12-15 XGBoost 호환성 수정 이미지는 fraudops-retraining:xgb-contract-20261215이며, 이미지 내부 코드로 피처 계약을 포함한 테스트 43개와 합성 Registry 시험을 확인했다. [호환성 검증 보고서](../docs/evaluation/kyeongho-xgboost-compatibility.md)를 참고한다. 실제 팀 DB·공유 MLflow·백엔드 이미지의 연결 검증은 별도다.

PowerShell에서 환경 변수와 입력 JSON을 준비한 후 실행한다.

```powershell
$conf = Get-Content ./airflow/service-request.example.json -Raw
airflow dags test fraudops_retraining 2026-12-14 --conf $conf
```

운영에서는 같은 conf로 fraudops_retraining DAG를 트리거한다. 백엔드가 받은 실제 DAG Run ID를 요청 ID에 연결한다. 로컬 직접 검증이 필요하면 service_request 내부 객체만 request-4.json에 저장한 뒤 다음을 실행할 수도 있다. 직접 실행은 DB 조회·동일 처리 함수를 사용하지만 Airflow DAG 실행 증빙과는 구분한다.

```text
cd airflow/dags
python -m fraudops_pipeline.cli service-request --request-file <저장위치>/request-4.json --output <결과경로> --run-id verify-transaction-4
```

## 재실행과 결과 확인

- 자동 재시도는 fetch_transactions, check_data, train_candidate에 태스크별 1회, 1분 간격으로 설정돼 있다. 첫 오류와 최종 실패는 Airflow 태스크 로그에서 확인한다.
- 자동 재시도까지 실패하면 기존 DAG Run ID와 실패 사유를 이슈나 작업 기록에 남긴다. 원인을 조치한 뒤 같은 conf를 사용해 새로운 DAG Run ID로 트리거한다. service_request의 request_id와 설정이 같으면 저장된 조회 스냅샷을 사용한다. 조회 전에 실패한 경우에는 복구 후 처음 조회한 내용이 스냅샷이 된다.
- 이미 완료·생략된 동일 request_id는 기존 결과를 반환한다. 새 라벨이나 평가 범위를 반영할 때는 새 request_id와 새 as_of_time을 전달한다. 새 요청의 학습·비교 입력이 이전과 같으면 완료된 비교 결과를 재사용할 수 있다.
- 최종 확인은 finalize_result의 return_value XCom과 status.json의 dag_run_ids, state, reason, source_sha256으로 한다. 학습을 실행한 경우 result_path와 reused_comparison도 확인한다.

## 통합 테스트의 데이터 출처

| 실행 | 라벨 근거와 실제 동작 |
| --- | --- |
| IEEE-CIS 고정 백테스트 | 데이터에 포함된 isFraud를 사용하고 120일 라벨 지연을 모의했다. 가상 기준일은 302일차, 이전 라벨 기준일은 221일차다. 학습 1~145일 484,847건, 선택 146~161일 46,962건, 평가 162~182일 58,731건이다. 신규 확정 128,631건 중 사기 5,013건으로 후보 비교를 실행했다. |
| 운영 MySQL 요청 | fraud_labels의 is_fraud, label_source, labeled_at을 사용한다. 요청 기준 시각까지 확보된 확정 라벨이며, 허용 출처와 시간 범위를 충족해야 한다. 실제 허용 출처는 팀 운영 값으로 설정한다. 아래 거래 4번은 백엔드가 검증용 설정으로 실행했다. |

## 거래 4번 증빙 상태

백엔드가 전달한 기존 720314c 실행 자료에서 거래 4번 label_pending 제외, 신규 확정·사기 0건, 부족 10,000건·300건과 생략을 확인했다. 해당 원본의 저장소 추가 커밋은 이후 되돌려져 현재 main에 없으며 전달받은 첨부를 로컬 보관 중이다. 새 6개 태스크로 팀 환경을 갱신한 뒤에는 finalize_result 조회까지 확인한다. 경호 환경에서 실제 DB에 독립 접속한 결과는 없다.

현재는 미확정 서비스 ID 4를 구성한 모의 데이터에서 검증했다. evidence_source=injected_fixture로 명시했으며 실제 DB 측정값과 구분했다. [검증 결과](../docs/evaluation/kyeongho-service-retraining.md)
