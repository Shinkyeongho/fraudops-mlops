# FraudOps 검증 근거

[프로젝트 README](../../README.md)

시험 환경과 대표 결과를 정리했습니다. 실행 로그, API 응답, 화면 캡처는 각 항목의 기록에서 볼 수 있습니다.

## 모델 선정과 후보 등록

| 검증 | 환경과 결과 | 근거 |
| --- | --- | --- |
| 최초 모델 선정 | IEEE-CIS 102–130일차의 동일 검증 구간에서 후보 5개를 비교했습니다. LightGBM의 검증 PR-AUC는 0.666으로 비교군 중 가장 높았습니다. | [최초 학습 결과서](01-initial-training-report.md) |
| 재학습 후보 비교 | 동일 평가 거래 58,731건에서 LightGBM은 승인 조건 5개를 충족했고, XGBoost는 71·81점 기준의 재현율 조건에 미달했습니다. | [Airflow 실행 ID·후보 비교표](kyeongho-final-evidence/two-candidate/verification.md#전체-스냅샷-실행-결과) |
| 후보 등록과 샘플 점수 | 팀 테스트 MLflow Registry에 LightGBM을 `@challenger` 버전 `2`로 등록했습니다. 등록 모델을 다시 불러와 서빙 샘플 5건의 점수를 대조했습니다. | [Registry 등록 및 서빙 검증 기록](../../infrastructure/kubernetes/evidence/backend-challenger-registration.md) |
| 결제 정책과 오류 사례 | 임계값별 재현율·정밀도, 정상 차단과 미탐 비용을 같은 평가 거래에서 비교했습니다. 비용 단가는 가정값이며 오탐·미탐 사례의 점수와 특성도 기록돼 있습니다. | [임계값·비용 비교와 거래 사례](seo-data-model.md) |

## 결제 API와 관리자 콘솔

| 검증 | 환경과 결과 | 근거 |
| --- | --- | --- |
| 결제·이메일 인증 | 로컬 테스트에서 75점 거래는 이메일 인증에 성공하면 같은 거래 ID로 진행됐습니다. 81점 거래는 즉시 차단됐고, 별도 인증 시험의 다섯 번째 오입력은 결제 차단으로 이어졌습니다. | [프론트 검증 15·17단계](../../frontend/docs/evaluation/README.md#단계별-결과) |
| 알림·대시보드 | 테스트 서버에서 즉시 차단 1건과 이메일 인증 실패 차단 2건이 발생했습니다. 고위험 차단 집계는 1건이며, 알림 하나를 읽은 뒤 미확인 알림이 3건에서 2건으로 줄었습니다. | [프론트 검증 18단계](../../frontend/docs/evaluation/README.md#단계별-결과) |
| 잘못된 입력과 모델 응답 지연 | 로컬 Kubernetes 결제 API는 금액 누락과 잘못된 형식에 HTTP `422`로 응답했습니다. 별도 로컬 FastAPI 지연 주입 시험에서는 거래가 `HELD`(`PREDICTION_TIMEOUT`)로 저장되고 일별 보류 집계가 1건 늘었습니다. | [잘못된 입력의 응답 기록](../../infrastructure/kubernetes/evidence/backend-replay-2026-12-21.json) · [점수 산출과 시간 제한 코드](../../backend/serving/scoring.py) · [결제 판정 코드](../../backend/checkout/submit.py) |
| 운영 모델과 파드 응답 | 결제 응답의 `model_version`과 각 파드의 `/health/model`을 대조했습니다. 두 파드가 v1의 서빙 샘플 점수를 반환했습니다. | [파드별 모델·거래 응답 기록](../../infrastructure/kubernetes/evidence/backend-failover.md#검증-결과) |

## 거래 재생과 응답 시간

12월 21일 로컬 단일 노드 Kubernetes에서 정상 거래 80건과 사기 거래 20건을 한 건씩 전송했습니다. 100건 모두 HTTP `200`을 반환했고 결제 판정 응답 시간 p95는 **177.74ms**였습니다. 측정 경로는 로컬 프론트 포트 포워딩에서 결제 API 응답을 받을 때까지입니다. 대표 거래 28번은 `HIGH_RISK`로 차단됐으며 관리자 알림 30번과 대응합니다. [측정 조건과 결과](../../infrastructure/kubernetes/evidence/backend-replay-2026-12-21.md) · [요청별 실행 로그](../../infrastructure/kubernetes/evidence/backend-replay-2026-12-21.json)

## 배포와 파드 장애 전환

| 검증 | 환경과 결과 | 근거 |
| --- | --- | --- |
| 파드 한 개 중단 | 파드 A가 중단된 동안 파드 B가 기존 관리자 세션 조회와 신규 거래 점수 산출을 처리했습니다. 동일 결제 입력과 요청 키로 재요청하면 기존 거래 ID와 판정을 반환했습니다. 별도 시험에서는 A가 보낸 이메일 인증번호를 B가 검증해 같은 거래를 진행 상태로 전환했습니다. | [이중화 검증 결과](../../infrastructure/kubernetes/evidence/backend-failover.md#검증-결과) |
| 파드 자동 복구·노드 전체 중단 | 중단된 파드가 교체된 뒤 다시 `2/2 Ready`가 됐습니다. 단일 노드 전체가 멈춘 시험에서는 서비스가 일시 중단됐으며 노드를 재개한 뒤 복구됐습니다. | [장애 전환과 자동 복구 기록](../../infrastructure/kubernetes/evidence/backend-failover.md#검증-결과) |
| 모델 교체·복구 | 격리 Registry와 Deployment에서 `v1 → 검증용 v2 → v1` 순서로 교체·복구하고, 각 단계에서 파드별 버전과 실제 결제 점수를 대조했습니다. | [격리 모델 교체·복구 시험](../../infrastructure/kubernetes/evidence/backend-failover.md#모델-교체롤백-검증-범위) |
| 팀 Registry 실제 후보 승격·복구 | 관리자 API로 LightGBM v2를 승격하고 v1으로 복구했습니다. Registry `champion`, 두 FastAPI 파드, 대표 결제 응답이 단계별 목표 버전과 일치했고, 관리자 화면에서 두 요청의 완료 상태를 확인했습니다. | [후보 평가 Run·승격과 복구 이력·응답 JSON](../../infrastructure/kubernetes/evidence/backend-team-model-rollout-2026-12-21.md) · [관리자 화면 캡처](../../frontend/docs/evaluation/feedback-round-1/captures/model-v2-promotion-v1-rollback.png) |

## 재학습과 운영 감시

- **Airflow 재시도와 복구** — 격리 환경에서 DB 조회 실패를 주입했습니다. 자동 재시도 뒤에도 실패했고, 원인을 조치한 뒤 같은 요청을 별도 Run으로 재실행하자 최종 결과가 생성됐습니다. [Airflow 통합 테스트와 Run ID](kyeongho-airflow-final-validation.md#실행-결과)
- **최종 실패 알림** — 로컬 Kubernetes 재학습에서 첫 실패 뒤 수신함은 0통, 마지막 재시도 뒤 격리 Mailpit에는 1통이었으며 DAG는 `failed` 상태로 남았습니다. [실행 및 수신 기록](retraining-failure-mail-2026-12-21.md) · [콜백 자동 테스트](kyeongho-exception-handling-1221.md#시험-결과)
- **드리프트** — 고정 백테스트에서 라벨 확정 전 금액·점수의 분포 변화와 확정 후 주간 재현율을 따로 집계했습니다. 화면의 주간 수치는 거래를 주 단위로 집계한 결과입니다. 운영 감시 DAG의 배포와 자동 실행 일정은 대기 중입니다. [고정 백테스트 기록](kyeongho-challenger-monitoring/README.md) · [운영 드리프트 감시 인수인계](../drift-monitoring-handoff.md)

## 장애·복구·알림 검증 범위

| 시험 | 확보한 증빙 | 남은 검증 |
| --- | --- | --- |
| 파드 장애 주입과 서비스 복구 | 파드 한 개를 중단해 다른 파드에서 결제가 이어졌고 Deployment가 `2/2 Ready`로 복구됐습니다. [파드 장애 전환](../../infrastructure/kubernetes/evidence/backend-failover.md#검증-결과) | 현재 시험 범위의 증빙 확보 |
| 모델 전환과 복구 | 실제 팀 후보를 관리자 요청으로 `v1 → v2 → v1` 전환했습니다. 전환 실패 시 자동 복원 경로는 단위 테스트로 확인했습니다. [팀 Registry 실측](../../infrastructure/kubernetes/evidence/backend-team-model-rollout-2026-12-21.md) · [작업자 복원 테스트](../../tests/test_model_rollout.py) | 테스트 환경에서 v2 승격 이후 장애를 주입하고 v1 복귀 시 파드 상태와 예측을 대조 |
| 거래 위험 알림 | 거래 28번이 고위험으로 차단되고 관리자 알림 30번과 연결됐습니다. [거래와 알림 캡처](../../frontend/docs/evaluation/feedback-round-1/captures/transaction-28-alert-30.png) | 현재 시험 범위의 증빙 확보 |
| 예측 API 시간 초과 | 지연 주입 시 `PREDICTION_TIMEOUT`으로 거래가 보류됐고 관리자 보류 집계가 증가했습니다. [결제 API 검증](#결제-api와-관리자-콘솔) | 예측 실패가 원인인 운영 알림의 발송 및 수신 대조 |
| 입력 피드 누락 감시 | 팀 테스트 환경의 유형별 발송 증빙 확인 대기 | 피드 누락을 감지한 Run과 알림 발송·수신 기록 대조 |
| 재학습 최종 실패 알림과 재개 | 요청 잠금 시험에서 재시도 후 Mailpit에 최종 실패 메일이 한 통 도착했습니다. 별도 격리 시험에서는 DB 조회 장애 원인을 조치한 후 재실행이 정상 종료됐습니다. [실패 메일과 Run ID](retraining-failure-mail-2026-12-21.md) · [재개 시험](kyeongho-airflow-final-validation.md#실행-결과) | 유형별 시험은 해당 Run의 원인 코드로 구분 |

## 추가 검증 항목

- 재학습 비교 화면을 완료된 검토 Run의 API 결과와 대조합니다.
- 실운영 승인 경로의 오류율과 지연 분포는 실운영 환경에서 측정합니다. 시연 거래 28번과 알림 30번은 프론트에서 확인했습니다. [거래와 알림 화면](../../frontend/docs/evaluation/feedback-round-1/README.md)
- 실제 드리프트 감시 Run의 PSI·주간 재현율을 화면과 대조합니다. 외부 메일함 배달은 외부 발송을 지원하는 SMTP 환경에서 검증합니다.
