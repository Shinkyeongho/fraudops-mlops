# 저장소 전체 리팩토링 기록

팀 프로젝트(`fce59f1`)의 백엔드, 전처리·최초 학습, 화면 코드를 신경호가 다시 정리한 기록입니다. 원래 코드는 백엔드 장기욱, 전처리·최초 학습 서정길, 화면 백선영이 만들었습니다. 신경호가 만든 재학습·드리프트 코드는 [별도 기록](refactoring.md)에 있습니다.

화면, API 응답, 저장되는 값, 학습 결과는 그대로 두고 구조만 바꿨습니다. 코드 작성과 시험 실행에는 Claude를 사용했습니다.

| 영역 | 항목 | 이전 (`fce59f1`) | 이후 (`30952e5`) |
| --- | --- | --- | --- |
| 백엔드 | 파이썬 파일 | 14개가 한 폴더에 있음 | 47개, 역할별 폴더 5개 |
| | 가장 긴 함수 | 304줄 (`create_app`) | 47줄 |
| | 줄 수 | 2,289줄 | 2,848줄 |
| 전처리·최초 학습 | 가장 긴 함수 | 105줄 | 36줄 |
| | 줄 수 | 2,174줄 | 2,307줄 |
| 화면 | 타입스크립트 파일 | 19개가 한 폴더에 있음 | 95개, 역할별 폴더 5개 |
| | 가장 긴 함수 | 397줄 | 176줄 |
| | 100줄이 넘는 함수 | 24개 | 9개 |
| | 서로를 불러오는 파일 쌍 | 1쌍 | 없음 (시험으로 검사) |
| | 줄 수 | 7,804줄 | 7,613줄 |

화면은 이전 코드도 같은 모양 맞추기 도구(Prettier)를 거친 뒤에 쟀습니다. 화면 줄 수가 준 것은 쓰지 않는 파일 3개(1,010줄)를 뺐기 때문이고, 남은 코드는 백엔드처럼 늘었습니다.

## 백엔드

```text
backend/
├── main.py       # 부품을 만들어 주소 파일에 넘겨줌
├── api/          # HTTP 주소와 응답
├── checkout/     # 결제 판정, 점수 기준, 추가 인증
├── serving/      # 점수 계산, 모델 버전 조회와 전환
├── admin/        # 관리자 세션, Airflow 요청, 드리프트 조회
└── db/           # 테이블, 조회, 상태 이름, 시각
```

`api`가 나머지를 부르고, `checkout`과 `serving`은 `db`를 부릅니다. `admin`은 아래 폴더를 부르지 않습니다. [`tests/test_backend_layers.py`](../tests/test_backend_layers.py)가 방향과 순환을 검사합니다.

- **주소 나누기**: 함수 하나(304줄)에 모든 주소가 들어 있었습니다. 주소를 9개 파일로 나누고 `create_app`은 부품을 만들어 넘겨주기만 합니다. DB, 점수 계산기, 세션, Airflow 연결은 밖에서 바꿔 넣을 수 있습니다.
- **인증 방식 표**: 모의 PASS, 이메일 인증번호, 패스키를 같은 모양의 클래스로 맞추고 [`checkout/methods.py`](../backend/checkout/methods.py)의 표에서 고릅니다. 전에는 주소마다 어떤 방식인지 조건문으로 물었습니다.
- **공통 값**: 상태 이름, 인증 시간 3분, 모델 이름, UTC 시각 변환을 한 곳에 뒀습니다.

## 전처리·최초 학습

폴더 구조는 이미 역할별이라 그대로 두고, 겹치는 코드와 긴 함수만 정리했습니다. 전처리 규칙, 학습 설정, 지표 계산은 바꾸지 않았습니다.

- **주고받는 결과**: `meta.json`, Gold 구간, 등록한 모델, 정책 지표를 읽고 쓰는 코드가 파일 네 개에 나뉘어 있었습니다. [`training/results.py`](../ml/training/results.py)로 모았습니다.
- **모델 불러오기**: LightGBM과 sklearn 형식을 고르는 코드 세 벌을 [`serving/predictor.py`](../ml/serving/predictor.py)의 `load_model` 하나로 합쳤습니다.
- **긴 함수**: 학습은 실험 열기, 후보 학습, 메타 정보, 등록으로 나누고, 그림은 한 장에 함수 하나로 나눴습니다.
- **추가한 시험**: `ml` 폴더의 방향과, 백엔드 이미지에 필요한 `ml` 파일이 모두 복사되는지를 [`tests/test_training_layers.py`](../tests/test_training_layers.py)가 검사합니다.

## 화면

```text
frontend/src/
├── main.tsx, App.tsx   # 시작점
├── console/            # 화면 등록표, 상단 막대, 새 알림
├── features/           # 화면별 폴더 11개
├── shared/             # 여러 화면이 쓰는 표, 제목, 딱지, 날짜와 금액 표시
├── data/               # 백테스트 결과와 샘플 값
├── api/                # 요청, 반복 조회, 중복 요청 방지 키
└── styles/             # CSS
```

위쪽 폴더만 아래쪽을 씁니다. [`frontend/tests/layers.test.mjs`](../frontend/tests/layers.test.mjs)가 방향, 순환, 쓰이지 않는 파일과 export를 검사합니다.

- **화면 등록표**: 주소와 메뉴가 `main.tsx` 안에 따로 있었습니다. [`console/screens.tsx`](../frontend/src/console/screens.tsx) 표 하나로 합쳐서 화면을 더할 때 한 항목만 적습니다. 시스템 상태 점검도 [`features/status/checks.ts`](../frontend/src/features/status/checks.ts) 표에 한 줄을 더하면 됩니다.
- **공통 코드**: 주기적으로 다시 조회하는 코드를 `api/polling.ts`로, 중복 요청 방지 키 두 벌을 `api/idempotency.ts`로, 상태별 색 세 벌을 `shared/decision.ts`로 모았습니다.
- **계산과 그리기 나누기**: 비용 계산, 결제 단계, 모델 전환 상태를 화면을 그리는 코드에서 떼어 냈습니다.
- **문장 속 숫자**: 비용 비교와 모델 선정 설명에 직접 적혀 있던 숫자를 백테스트 데이터에서 계산합니다. 나오는 문장은 전과 같습니다.

## 같은 동작인지 확인한 방법

코드를 고치기 전에 원본(`fce59f1`)의 동작을 먼저 기록했습니다.

| 영역 | 비교한 것 | 결과 |
| --- | --- | --- |
| 백엔드 | 결제, 인증 3종, 관리자 요청, 모델 전환 15가지, 설정 오류 10가지의 응답, 저장된 행, 메일, Airflow 요청, OpenAPI 문서 | SQLite, MySQL 8.4, Redis, 새로 만든 Docker 이미지에서 모두 같음 |
| 전처리·최초 학습 | 실제 IEEE-CIS 거래의 16분의 1(36,909건)로 전처리부터 서빙 묶음까지 실행 | 학습 시간과 실행 시각을 빼고 결과 파일 29개, MLflow 기록 108개가 같음 |
| 전처리·최초 학습 | 실제 IEEE-CIS 거래 전체(590,540건)로 다섯 모델 학습부터 서빙 묶음까지 실행 | 학습 시간과 실행 시각을 빼고 결과 파일 29개, MLflow 기록 130개가 같음. PR-AUC는 README 표와 같음(LightGBM 0.666) |
| 운영 모델을 쓰는 백엔드 | v1 모델, MySQL 8.4, MLflow에 연결한 원본과 새 코드에 실제 거래 400건과 조회 57건을 보내 응답 비교 | 모두 같음 |
| 화면 | 브라우저로 34가지 순서(199단계)를 눌러 본 글자, HTML, 입력값, 보낸 요청 | 모두 같음 |
| 화면 | 단계별 화면 캡처 199장과 CSS | 캡처 크기가 같고 차이는 글자 가장자리의 1픽셀 안쪽 번짐뿐. CSS는 쓰지 않는 규칙 9개만 빠짐 |
| 화면과 백엔드 연결 | 원본끼리, 새 코드끼리 실제로 연결해 로그인, 결제 5건, 모의 인증 성공·실패, 관리자 화면을 같은 순서(24단계)로 실행 | 시각과 소요 시간을 빼고 화면 글자가 같고, 보낸 요청도 매번 새로 만드는 인증 번호를 빼고 같음 |

- **비교 시험이 실수를 찾는지**: 화면 코드에 일부러 실수 4가지(화면을 떠나도 계속 조회, 다시 보낼 때 새 키 사용, 점수 반올림, 조회 간격 변경)를 넣었고 모두 찾았습니다.
- **다시 실행하기**: `python -m pytest tests/test_backend_same_as_original.py`, `cd frontend && npm run build && npm test`. 코드를 올릴 때마다 GitHub Actions도 실행합니다.

### 전체를 연결한 시험 (2026-12-26)

저장소의 Kubernetes 설정으로 화면, 백엔드 2대, Redis, Airflow, 모델 교체 작업자를 시험용 k3s에 올리고 MySQL 8.4와 MLflow 3.18.1에 연결했습니다. 백엔드와 화면 이미지는 저장소의 Dockerfile로 만들었고, Airflow 이미지에서는 PyTorch를 뺐습니다. 그 위에서 브라우저로 아래 순서를 실행했습니다.

| 순서 | 결과 |
| --- | --- |
| 거래 재생 | 실제 거래 58건을 v1 모델이 채점. 진행 52건, 추가 인증 1건, 차단 5건 |
| 이메일 인증 | 메일로 받은 번호로 인증. 틀린 번호는 남은 횟수를 알려 주고, 맞는 번호는 정상 진행으로 바뀜 |
| 재학습 요청 | 화면에서 고른 거래로 Airflow가 LightGBM과 XGBoost를 학습하고 비교. LightGBM이 승인 조건 5개를 통과 |
| 제외 규칙 | 학습 기간 밖의 거래와 평가에 쓰는 거래만 고르면 학습하지 않고 이유를 화면에 표시. 기간 설정이 잘못되면 실패로 남기고 장애 메일을 보냄 |
| 모델 교체와 복구 | v1에서 v2로 22초, 다시 v1로 23초. 교체 뒤의 결제는 v2가, 복구 뒤의 결제는 v1이 채점 |
| 드리프트 감시 | 실행 결과가 화면에 표시됨 |

- 새로 재생한 거래는 학습 기간 뒤에 만들어져서, 재학습에 쓴 3건은 시험용 DB에서 거래 시각을 학습 기간 안으로 옮겼습니다.
- 원본 코드로도 후보를 등록하지 못하는 문제를 찾았습니다([아래](#확인하다-찾은-문제)). 후보 등록부터 복구까지는 이 문제를 고친 시험용 Airflow 이미지로 실행했습니다.
- 버전, 파일 해시, Run ID는 [확인 기록](evaluation/refactoring-evidence/2026-12-26-connected-check.json)에 있습니다.

### 확인하지 못한 것

- 팀이 함께 쓰던 서버에는 올려 보지 않았습니다.
- 34가지 순서를 누르는 화면 시험의 서버 응답은 지어낸 값입니다.
- 전체를 연결한 시험은 시험 환경에서 새 코드로만 한 번 실행했습니다. 원본 코드로 같은 순서를 실행해 비교하지는 않았습니다.

## 확인하다 찾은 문제

둘 다 원본(`fce59f1`)에도 있고, 서비스 DB의 거래로 재학습할 때 생깁니다. 구조 변경과 섞지 않으려고 커밋을 나눠 고쳤습니다. 팀 서버에서도 생기는지는 확인하지 못했습니다.

- **입력 형식이 섞이면 재학습이 실패**: 저장된 입력에 `has_identity`(신원 정보가 있는지)가 있는 거래와 없는 거래가 섞이면 `ScoreError`로 전체 요청이 실패합니다. 거래 재생 화면은 이 값을 보내지 않습니다. 두 종류를 나눠 변환하도록 고쳤습니다(커밋 `04ab510`).
- **후보 등록이 막힘**: v1의 입력 정의에는 글자 칸이 `str`로 적혀 있습니다. 재학습 이미지의 pandas 2.3은 이 정의대로 바꾸면서 빈 값을 글자 `None`으로 만들고, 후보 모델은 이것을 하나의 값으로 배웁니다. 등록할 때 같은 거래의 점수가 달라져서(최대 0.000014, 허용 0.000001) 등록 전 점수 확인에서 멈춥니다. 빈 값을 그대로 두도록 고쳤고, 등록할 때의 점수 차이가 1e-16보다 작아졌습니다(커밋 `4274ff4`).

고친 뒤에는 서비스 DB의 거래로 재학습한 후보의 점수가 전과 조금 다릅니다. 같은 거래 3건을 골라 다시 실행했을 때 평가 AP가 LightGBM은 0.548에서 0.542로, XGBoost는 0.544에서 0.547로 바뀌었고 승인 결과는 같았습니다. 두 수정의 시험은 고치기 전 코드에서 실패하는 것도 확인했습니다.

## 뺀 것

어느 화면에서도 부르지 않던 파일입니다. `fce59f1`에서 볼 수 있습니다.

| 파일 | 대신하는 것 |
| --- | --- |
| `ModelTransitions.tsx` | 모델 관리 화면의 승격·복구 |
| `ModelComparison.tsx` | 모델 선정 근거와 모델 관리 화면 |
| `Simulation.tsx`, `card-samples.json`, `export_card_samples.py` | 거래 재생 화면 (`/replay`) |

## 그대로 둔 것

- **`ml/training/evaluate.py`**: 승인 조건은 재학습 코드도 함께 쓰는 기준이라 손대지 않았습니다.
- **CSS 내용**: 색과 간격은 백선영의 설계입니다. 파일만 `styles/`로 옮기고 순서를 고정했습니다.
- **대시보드의 조회 간격**: 새 거래가 있으면 5초, 없으면 20초마다 조회하고 탭으로 돌아오면 바로 조회합니다. 간격이 고정된 다른 화면과 달라서 공통 함수로 합치지 않았습니다.
- **`Replay`와 `usePaymentFlow`**: 170줄이 넘지만 한 화면의 상태가 서로 이어져 있어 더 나누면 순서를 따라가기 어렵습니다.
- **날짜가 적힌 검증 기록**: 당시 파일 이름을 그대로 뒀습니다. 아래 표로 지금 위치를 찾을 수 있습니다.

## 옛 파일과 새 위치

### 백엔드 (`backend/`)

| 이전 파일 | 지금 위치 |
| --- | --- |
| `main.py` | `main.py`, `api/`, `checkout/submit.py`, `checkout/decision.py` |
| `storage.py` | `db/tables.py`, `db/payments.py`, `db/operations.py`, `db/engine.py` |
| `admin_sessions.py` | `admin/sessions.py`, `api/sessions.py` |
| `redis_admin_state.py` | `admin/redis_state.py` |
| `drift.py` | `admin/drift_report.py` |
| `retraining.py` | `admin/retraining.py`, `admin/airflow.py`, `api/retraining.py` |
| `email_otp.py` | `checkout/email_otp.py`, `checkout/demo_account.py`, `api/email_otp.py` |
| `passkeys.py` | `checkout/passkeys.py`, `api/passkeys.py` |
| `score_policy.py` | `checkout/score_policy.py`, `api/score_policy.py` |
| `scoring.py` | `serving/scoring.py`, `serving/registry.py`, `serving/review_signals.py` |
| `model_rollout.py` | `serving/transitions.py` |
| `model_rollout_worker.py` | `model_rollout_worker.py`, `serving/deployment.py`, `serving/rollout.py` |

실행 방법(`uvicorn backend.main:app`, `python -m backend.model_rollout_worker`)과 환경 변수는 그대로입니다.

### 화면 (`frontend/src/`)

| 이전 파일 | 지금 위치 |
| --- | --- |
| `main.tsx` | `main.tsx`, `App.tsx`, `console/`, `features/`의 `auth`, `dashboard`, `transactions`, `alerts` |
| `api.ts` | `api/client.ts`, `api/types.ts`, `shared/decision.ts`, `shared/format.ts` |
| `OpsViews.tsx` | `features/`의 `models`, `drift`, `status` |
| `ModelErrors.tsx` | `features/costs/` |
| `ModelEvidence.tsx` | `features/models/evidence/` |
| `ModelSwitch.tsx` | `features/models/`의 `useModelSwitch.ts`, `SwitchControls.tsx`, `SwitchHistory.tsx` |
| `ModelCharts.tsx` | `features/models/ModelCharts.tsx` |
| `LiveModelMetrics.tsx`, `RunHistory.tsx` | `features/retraining/` |
| `DriftMonitor.tsx` | `features/drift/` |
| `PaymentCheck.tsx` | `features/payment/` |
| `Replay.tsx`, `ReplayFeed.tsx` | `features/replay/` |
| `pipeline.ts` | `features/dashboard/pipeline.ts` |
| `backtestResults.ts`, `replayHours.json` | `data/` |
| `style.css`, `simulation.css` | `styles/base.css`, `styles/payment.css` |
| `theme.tsx` | `shared/theme.tsx` |
| 다른 CSS 파일 | `styles/`에 같은 이름 |
