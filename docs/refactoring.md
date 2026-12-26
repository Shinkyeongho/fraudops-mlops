# 재학습·드리프트 코드 리팩토링 기록

담당은 신경호입니다. 대상은 재학습 DAG와 드리프트 감시 DAG, 그리고 두 DAG가 쓰는 코드입니다. 겉으로 보이는 동작(API가 읽는 결과, 상태 파일, DB 조회, 메일, DAG와 설정 이름)은 그대로 두고 구조만 바꿨습니다. 확인하면서 찾은 원본의 문제 두 건은 구조 변경이 끝난 뒤 별도 커밋으로 고쳤습니다([따로 찾은 문제](#따로-찾은-문제)). 그 뒤에 더한 기능은 [리팩토링 뒤에 더한 것](#리팩토링-뒤에-더한-것)에 따로 적었습니다. 코드 작성과 시험 실행에는 Claude를 사용했습니다.

백엔드, 전처리·최초 학습, 화면 코드의 정리는 [저장소 전체 리팩토링 기록](refactoring-repository.md)에 있습니다.

| 항목 | 이전 (`fce59f1`) | 이후 (`868a872`) |
| --- | --- | --- |
| `airflow/dags`의 파이썬 파일 | 14개가 한 폴더에 있음 | DAG 2개 + 역할별 폴더 6개 |
| 서로를 불러오는 파일 쌍 | 3쌍 | 없음 (시험으로 검사) |
| 요청 종류를 묻는 조건문 | DAG 파일 안 10곳 | 등록표 1곳 |
| 가장 긴 처리 함수 (명령 인자 선언 제외) | 110줄 | 64줄 |
| DAG 폴더 읽기 시간 | 1.37~1.62초 | 0.06~0.08초 |
| 전체 코드 줄 수 | 2,742줄 | 3,219줄 |

읽기 시간은 같은 컨테이너에서 Airflow 3.1.8의 `DagBag`으로 5번씩 잰 값입니다. 줄 수는 늘었습니다. 함수를 나누면서 설명과 파일별 import가 늘었기 때문입니다.

## 구조

```text
airflow/dags/
├── fraudops_retraining.py      # 재학습 작업의 순서, 시간 제한, 재시도
├── fraudops_drift_monitor.py   # 드리프트 감시 작업의 순서
└── fraudops_pipeline/
    ├── requests/     # 요청 한 건이 작업마다 하는 일 (서비스, 관리자, 스냅샷)
    ├── monitoring/   # 드리프트 계산, 실패 알림
    ├── modeling/     # 학습, 비교, 등록
    ├── data/         # MySQL 조회, 스냅샷, 요청 폴더
    ├── rules/        # 이 프로젝트의 기준값, 점수 정책, 오류 코드
    ├── core/         # 파일, 시각, DB 연결 (프로젝트 이름을 모름)
    └── cli.py        # Airflow 없이 실행하는 명령
```

위에 있는 층만 아래층을 부릅니다. `requests`와 `monitoring`은 서로 부르지 않습니다. [`tests/test_pipeline_layers.py`](../tests/test_pipeline_layers.py)가 방향, 순환, `core`에 프로젝트 이름이 섞였는지를 검사합니다.

## 바꾼 것과 이유

### 1. 여러 곳에 있던 같은 코드를 한 곳으로

- **문제**: DB 연결이 3곳, 요청 ID를 폴더 이름으로 바꾸는 계산이 5곳, 학습 최소 기준(10,000건·300건)이 2곳에 있었습니다. 한 곳만 고치면 서로 다른 값을 쓰게 됩니다.
- **방법**: 계산은 `core`의 함수로, 값과 환경 변수 이름은 `rules/settings.py`로 모았습니다.
- **쓰지 않은 방법**: 설정 클래스 하나에 환경 변수를 모두 담는 방법입니다. DAG를 읽을 때 필요한 값과 작업 때 필요한 값이 달라서, 쓰지 않는 값이 없다는 이유로 DAG 전체가 멈출 수 있습니다.

### 2. 역할별 폴더

- **문제**: 후보 학습 파일과 비교 파일이 서로를 불러서, 함수 안에서 import하는 방법으로 순환 오류를 피하고 있었습니다.
- **방법**: 부르는 방향을 한쪽으로 정하고 함수 본문은 그대로 옮겼습니다. 옮기는 커밋과 고치는 커밋을 나눠서 차이를 따로 볼 수 있습니다.
- **쓰지 않은 방법**: 옛 파일 이름을 남겨 새 위치로 연결하는 방법입니다. 이 코드를 가져다 쓰는 곳이 저장소 안에만 있어서 모두 고쳤습니다.

### 3. 요청 종류 등록표

- **문제**: "서비스 요청인가?"를 DAG 작업마다 물었습니다. 요청 종류를 하나 늘리려면 여러 작업을 함께 고쳐야 했습니다.
- **방법**: 종류마다 하는 일 다섯 가지(`validate`, `fetch`, `check`, `train`, `skip`)를 함수로 담은 `RequestKind`를 만들고 [`requests/kinds.py`](../airflow/dags/fraudops_pipeline/requests/kinds.py)의 표에 등록했습니다. DAG 파일은 종류를 모릅니다.
- **쓰지 않은 방법**: 부모 클래스를 상속하는 방법입니다. 종류마다 보관할 값이 없고 함수만 다르기 때문에, 어떤 함수가 실행되는지 표에서 바로 보이는 쪽을 골랐습니다.

### 4. 요청 폴더 하나로 합치기

- **문제**: 잠금, 요청 내용 고정, 상태 저장, 실패 기록이 서비스 요청과 관리자 요청에 따로 있었습니다. 작업 시간이 초과됐을 때 상태가 `running`으로 남는 문제를 고칠 때도 같은 수정을 두 번 했습니다.
- **방법**: [`data/request_store.py`](../airflow/dags/fraudops_pipeline/data/request_store.py)의 `RequestFolder`가 두 요청의 폴더를 맡습니다. 실행 중인 요청은 `with` 블록 안에서 처리하고, 블록이 어떻게 끝나든 상태를 저장합니다.

### 5. 긴 함수 나누기와 가벼운 DAG 파일

- **문제**: 모델 등록 함수가 110줄, 서비스 요청 함수가 97줄이라 순서를 한눈에 볼 수 없었습니다. DAG 파일이 학습 코드를 바로 불러와서, Airflow가 폴더를 읽을 때마다 pandas와 scikit-learn도 불러왔습니다.
- **방법**: 큰 함수에는 순서만 남기고 단계를 이름 있는 함수로 나눴습니다. 학습 코드는 작업이 실행될 때 불러옵니다.

## 같은 동작인지 확인한 방법

| 확인 | 결과 |
| --- | --- |
| 동일성 시험: 원본에서 기록한 44가지 실행의 결과, 상태 파일, SQL, DB 연결 설정, 메일을 새 코드와 비교 | 아래에 적은 차이를 빼고 같음 |
| 전체 테스트 | 164개 통과 (기존 151개 + 새 시험 13개). 문제 두 건을 고치며 1개, 기능을 더하며 17개를 추가해 2026-12-24에 182개. 저장소 전체를 정리한 지금은 파이썬 193개와 화면 40개 |
| 합성 데이터로 LightGBM·XGBoost 실제 학습 | 모델 파일, 점수, 비교 결과가 바이트까지 같음 |
| 임시 MLflow 저장소에 후보 등록, 같은 등록 다시 실행 | 결과 파일이 같음 |
| 로컬 Airflow에서 DB 장애, 복구, 같은 요청 재실행 | Run ID를 빼고 결과가 같음 |
| Dockerfile의 복사 규칙대로 만든 폴더를 Airflow로 읽기 | 두 DAG 모두 오류 없음 |
| 새 코드에 일부러 넣은 실수 3가지 | 시험이 모두 찾음 (하나는 처음에 놓쳐 시험을 추가함) |

동일성 시험은 `python -m pytest tests/test_same_as_original.py`로 다시 실행할 수 있습니다.

[![tests](https://github.com/Shinkyeongho/fraudops-mlops/actions/workflows/tests.yml/badge.svg)](https://github.com/Shinkyeongho/fraudops-mlops/actions/workflows/tests.yml)

코드를 올릴 때마다 GitHub Actions가 동일성 시험과 나머지 시험을 모두 실행합니다([`tests.yml`](../.github/workflows/tests.yml)). 학습 라이브러리 버전은 재학습 이미지와 같습니다. 실제 MySQL, MLflow 서버, Kubernetes를 쓰는 확인은 여기에 들어 있지 않고 아래에 따로 적었습니다.

### 실제 환경에서 다시 확인 (2026-12-24)

Kubernetes(k3s), MySQL 8.4, MLflow 3.18.1 서버를 시험용으로 따로 띄우고 IEEE-CIS 원본 데이터로 확인했습니다. 팀이 함께 쓰던 서버는 사용하지 않았습니다.

| 확인 | 결과 |
| --- | --- |
| Dockerfile 두 개를 고치지 않고 이미지 빌드 | 성공. 이미지 안에서 DAG 2개를 오류 없이 읽고 테스트 164개 통과 |
| 전체 데이터(학습 484,847건, 평가 58,731건)로 LightGBM·XGBoost 재학습 | 학습용 파일 10개와 결과 파일 11개가 원본 코드와 바이트까지 같음 |
| Kubernetes의 Airflow에서 드리프트 감시 | 측정 시각을 빼고 원본 코드와 같음 |
| Kubernetes에서 MySQL을 끈 채 재학습 요청 | 한 번 재시도한 뒤 실패하고, 실패 메일 1통 수신 |
| MySQL을 켜고 같은 요청 다시 보내기 | 거래 196,847건을 읽어 학습과 비교 완료. 한 번 더 보내면 학습 없이 같은 결과를 반환 |
| 같은 MySQL 데이터로 원본 코드와 새 코드 비교 | 입력 파일 12개와 결과 파일 5개가 바이트까지 같음 |
| MLflow 3.18.1 서버에 후보 등록 | 원본 코드와 구조만 바꾼 코드는 같은 오류로 실패. 고친 뒤 LightGBM과 XGBoost 모두 등록됨 (아래 "따로 찾은 문제") |

파일 해시, Run ID, 수치는 [확인 기록](evaluation/refactoring-evidence/2026-12-24-environment-check.json)에 있습니다.

시험 조건은 이렇습니다.

- LightGBM은 CPU를 여러 개 쓰면 같은 코드도 실행할 때마다 값이 조금 달라집니다. 그래서 원본과 비교하는 학습은 CPU 1개로 했습니다.
- MySQL에는 전체 거래의 3분의 1을 넣었고, 라벨이 확정된 시각은 거래 120일 뒤로 정했습니다.
- Kubernetes와 재학습 시험에는 PyTorch를 뺀 이미지를 썼습니다. 다른 패키지 버전은 Dockerfile로 만든 이미지와 같습니다.
- 빌드할 때 기본 이미지에 시험 환경의 프록시 인증서와 https 패키지 주소를 넣었습니다.
- 비교 기준인 v1은 팀의 학습 코드로 다시 학습했습니다. 평가 AP 0.528750과 놓친 사기 1,334건이 기존 기록과 같습니다.

## 따로 찾은 문제

모두 원본 코드부터 있던 문제입니다. 구조 변경과 섞이지 않게 나눠서 다뤘습니다.

### 고친 것

- **후보 등록 실패** (커밋 `cc0f36e`): 재학습 이미지의 MLflow 3.6.0으로 3.18.1 서버에 모델 버전을 만들면 `model_id`가 없다는 오류가 났습니다. 모델 버전을 만들 때 `model_id`를 함께 넘기도록 고쳤습니다. LightGBM과 XGBoost 후보가 모두 등록됐고, 다시 실행해도 버전이 늘지 않았습니다. 운영 모델(`champion`)도 바뀌지 않았습니다.
- **평가 최소 사기 건수** (커밋 `a0c5125`): `FRAUDOPS_MIN_EVALUATION_FRAUD`를 올려도 같은 데이터로 끝난 비교가 있으면 예전 결과를 다시 썼습니다. 비교 결과를 구분하는 키에 이 값을 넣었습니다. MySQL 데이터(평가 구간 사기 752건)에서 200건 기준으로 끝난 비교가 있어도 1,000건으로 올리면 248건 부족으로 학습을 생략하고, 200건으로 다시 보내면 앞의 결과를 재사용합니다. 키가 바뀌어서 수정 뒤 첫 비교는 다시 학습합니다.

두 수정의 시험은 고치기 전 코드에서 실패하는 것도 확인했습니다.

### 기록만 한 것

- **v1 파일 형식**: MLflow 3.18.1로 v1을 새로 저장하면 3.6.0에서 읽지 못합니다. 시험에서는 같은 모델을 3.6.0이 읽는 형식(cloudpickle)으로 다시 저장했습니다.
- **CPU에 따라 달라지는 학습 파일**: AVX-512 명령을 지원하는 CPU에서는 NumPy가 등장 횟수가 같은 값을 다른 순서로 정렬합니다. 그래서 드문 기기 이름의 번호가 바뀌고, 금액 로그값도 0.000001보다 작게 달라집니다. 이 작은 차이로 XGBoost의 승인 여부가 바뀌었습니다.

| XGBoost 실행 | 평가 AP | 놓친 사기 (71점 미만) | 차단한 정상 거래 | 승인 조건 |
| --- | ---: | ---: | ---: | --- |
| 12월 16일 기록 | 0.613510 | 1,354건 | 81건 | 미달 |
| AVX-512를 끈 실행 | 0.613510 | 1,354건 | 81건 | 미달 |
| AVX-512를 쓴 실행 | 0.611515 | 1,319건 | 99건 | 통과 |

AVX-512를 끄면 학습 파일의 해시까지 12월 16일 기록과 같습니다. 두 경우 모두 추천 후보는 LightGBM으로 같습니다.

## 리팩토링 뒤에 더한 것

팀원 서정길의 코드 구조 변경 정리(2026-12-23)에 있는 보완점 가운데 재학습과 드리프트 감시 안에서 끝나는 네 가지를 이 구조에 맞춰 새로 작성했습니다. 구조 변경과 섞이지 않게 기능마다 커밋을 나눴습니다. 모델 학습과 승인 조건은 그대로입니다.

| 더한 것 | 하는 일 | 위치 |
| --- | --- | --- |
| 버전 기록 | 비교 결과, 서빙 묶음, MLflow 실행에 코드, 라이브러리, CPU 기능을 같은 값으로 남김. 데이터 해시는 비교 결과와 MLflow 실행에 있음 | [`modeling/versions.py`](../airflow/dags/fraudops_pipeline/modeling/versions.py) |
| 묶음별 비교 | 금액대, 상품, 카드 주소 유무, 신원 정보 유무별로 놓친 사기와 차단한 정상 거래를 비교. 승인 조건에는 쓰지 않음 | [`modeling/segments.py`](../airflow/dags/fraudops_pipeline/modeling/segments.py) |
| 드리프트 메일 | 분포가 조치 기준(PSI 0.25)을 넘으면 실행마다 한 번 알림. 재학습은 사람이 판단 | [`monitoring/drift_notice.py`](../airflow/dags/fraudops_pipeline/monitoring/drift_notice.py) |
| 이어서 하는 시험 | 서비스 DB의 확정 라벨에서 후보 등록까지 작은 실제 모델로 한 번에 실행 | [`tests/test_service_to_registry.py`](../tests/test_service_to_registry.py) |

- **CPU 기능도 기록하는 이유**: 위에 적은 것처럼 CPU만 달라도 승인 여부가 바뀐 적이 있습니다. 라이브러리 버전만 남기면 그 원인을 찾을 수 없습니다.
- **버전 기록과 비교 키**: 끝난 비교를 다시 쓸지 정하는 키와 버전 기록이 같은 함수를 씁니다. 한쪽에만 라이브러리가 추가되는 일을 막습니다.
- **동일성 시험**: 새로 생긴 `versions`와 `segments` 필드만 빼고, 나머지는 여전히 원본과 같아야 통과합니다.
- **실제 학습 비교**: MySQL에 넣은 거래 196,847건으로 더하기 전 코드와 더한 뒤 코드를 각각 학습했습니다(CPU 1개). LightGBM과 XGBoost의 모델과 점수 등 파일 8개가 바이트까지 같고, 결과 파일 3개는 새 필드 두 개만 다릅니다.
- **메일 확인**: 합성 예측 기록과 시험용 메일 서버로 실행했습니다. 분포가 그대로인 주에는 메일이 없었고, 분포가 바뀐 주에는 같은 실행을 두 번 돌려도 한 통이었습니다.

묶음별 비교를 IEEE-CIS 평가 거래 58,731건에 적용하니 전체 수치에 가려진 차이가 보였습니다. LightGBM 후보가 전체로 사기를 덜 놓친 것은 상품 W에서 좋아졌기 때문이고, 상품 C에서는 v1보다 30건을 더 놓쳤습니다. 대신 상품 C에서 차단한 정상 거래는 145건에서 82건으로 줄었습니다.

| 놓친 사기 (71점 미만) | v1 | LightGBM | XGBoost |
| --- | ---: | ---: | ---: |
| 전체 (사기 2,209건) | 1,334 | 1,279 | 1,354 |
| 상품 W (897건) | 793 | 699 | 707 |
| 상품 C (950건) | 369 | 399 | 457 |
| 금액 300 이상 (306건) | 239 | 245 | 246 |

AVX-512를 끈 실행의 값입니다. 다른 실행에서도 상품 W는 늘 좋아졌고, 상품 C는 늘어난 폭만 달랐습니다.

| LightGBM 실행 | 상품 W에서 놓친 사기 | 상품 C에서 놓친 사기 |
| --- | ---: | ---: |
| 전체 데이터, AVX-512를 끔 | 793 → 699 | 369 → 399 |
| 전체 데이터, AVX-512를 씀 | 793 → 705 | 369 → 409 |
| MySQL에 넣은 일부 데이터 (평가 거래 19,577건) | 292 → 272 | 134 → 135 |

그래서 "상품 C에서는 좋아지지 않았다"까지만 말할 수 있습니다. 같은 거래끼리 비교한 부호 검정에서 첫 실행의 상품 C 차이는 p=0.005, 금액 300 이상의 차이는 p=0.26이고, 묶음 13개를 함께 본 결과라 p값 하나로 단정하지 않습니다. 모든 묶음의 값은 [확인 기록](evaluation/refactoring-evidence/2026-12-24-additions-check.json)에 있습니다.

관리자 화면에는 묶음별 비교가 아직 표시되지 않습니다. 결과 API의 `comparison`에는 들어 있습니다.

## 달라진 점

- 보조 명령의 실행 방법이 바뀌었습니다. 아래 표를 봅니다.
- 비교 결과를 다시 쓸지 정하는 값에 코드 내용이 들어 있어서, 새 코드로 바꾼 뒤 첫 비교는 다시 학습합니다.
- 드리프트 구간의 시각에 시간대가 없을 때 나오는 오류 문구가 바뀌었습니다. 오류 종류와 처리 방식은 같습니다.
- 로그에 찍히는 모듈 이름이 바뀌었습니다.
- 비교 기준 모델이나 점수 정책을 조회하다 실패하면 빈 요청 폴더를 만들지 않습니다.
- `export-mysql`에 잘못된 `ml` 폴더를 주면 전처리기를 읽기 전에 멈춥니다.

## 합치지 않은 것

- `modeling/evaluation.py`의 비교와 `modeling/team_candidate.py`의 비교: 앞은 초기 실험용 이진 기준이고 뒤는 팀의 결제 점수 기준입니다. 이름만 비슷하고 바뀌는 이유가 다릅니다.
- `data/snapshot.py`의 `prepare_inputs`: 53줄이지만 검사를 순서대로 하는 함수라 나누면 순서를 찾아다녀야 합니다.
- `data/mysql_export.py`와 `data/service_rows.py`의 조회: 날짜 단위 내보내기와 요청 단위 조회는 라벨을 자르는 시점이 다릅니다.

## 옛 파일과 새 위치

날짜가 적힌 검증 기록은 당시 코드(`fce59f1`)를 가리킵니다. 아래 표로 지금 위치를 찾을 수 있습니다.

| 이전 파일 | 지금 위치 (`fraudops_pipeline/`) |
| --- | --- |
| `fraudops_retraining_service.py` | `requests/service.py`, `data/service_rows.py`, `modeling/comparison_store.py`, `rules/service_request.py` |
| `fraudops_retraining_admin.py` | `requests/admin.py`, `data/request_store.py` |
| `fraudops_retraining_candidate.py` | `modeling/candidate.py`, `modeling/pytorch_baseline.py`, `data/snapshot.py`, `core/files.py` |
| `fraudops_retraining_team.py` | `modeling/team_candidate.py`, `modeling/reference.py`, `rules/team_ml.py` |
| `fraudops_retraining_evaluation.py` | `modeling/evaluation.py` |
| `fraudops_retraining_registry.py` | `modeling/registry.py` |
| `fraudops_retraining_contract.py` | `rules/model_contract.py` |
| `fraudops_retraining_policy.py` | `rules/score_policy.py` |
| `fraudops_retraining_failures.py` | `monitoring/alerts.py`, `rules/error_codes.py` |
| `fraudops_retraining_inputs.py` | `modeling/reference.py`, `data/mysql_export.py` |
| `fraudops_retraining_demo.py` | `data/gold_snapshot.py` |
| `fraudops_drift_report.py` | `monitoring/drift_report.py` |
| `fraudops_drift_monitor.py`의 설정과 계산 | `monitoring/drift_run.py` |

명령은 `airflow/dags`에서 `python -m fraudops_pipeline.cli <명령>`으로 실행합니다. 인자는 그대로입니다.

| 이전 명령 | 지금 명령 |
| --- | --- |
| `fraudops_retraining_demo.py` | `build-demo` |
| `fraudops_retraining_inputs.py export-mysql` | `export-mysql` |
| `fraudops_retraining_inputs.py score-reference` | `score-reference` |
| `fraudops_retraining_inputs.py score-team-v1` | `score-team-v1` |
| `fraudops_retraining_candidate.py` | `train-candidate` |
| `fraudops_retraining_team.py` | `compare-scores` |
| `fraudops_retraining_registry.py` | `register-challenger` |
| `fraudops_retraining_service.py` | `service-request` |
