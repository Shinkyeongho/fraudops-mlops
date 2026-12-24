# 운영 드리프트 감시 인수인계

이 문서는 5번 운영 드리프트 감시의 입력과 결과 조회 계약을 정리합니다. 최초 모델 학습 자료, 고정 백테스트 비교, 기존 거래 위험 알림은 앞서 검증한 자료를 사용합니다. [과거 분포 분석](evaluation/03-data-characteristics-model-fit.md#3-5-시간에-따른-분포-이동) · [기존 감시 자료 요청](evaluation/kyeongho-monitoring-data-request.md)

## 첫 실행에 사용할 데이터

2026-12-18 테스트 MySQL에서 거래 18건과 결제 당시 피처 18건을 확인했습니다. 거래 시각은 UTC 기준 2026-12-11 08:00:17부터 2026-12-18 02:34:19까지입니다. 저장된 점수는 모델 v1 16건, v2 2건이고 확정 라벨은 0건입니다. 이 데이터로 입력·점수 조회와 응답 형태를 점검할 수 있습니다. 운영 조치 판정과 확정 라벨 기반 재현율 집계는 각각 충분한 표본과 라벨이 확보된 뒤에 시작합니다.

- 2026-12-18에는 Airflow의 기존 읽기 계정으로 `transactions`와 `fraud_labels`를 조회했고, `predictions` 조회에서는 MySQL 권한 오류 `1142`가 발생했습니다. 2026-12-21 팀 환경에서는 같은 계정으로 예측 점수 조회에 성공했습니다. [DB 조회 권한 재점검](#db-조회-권한-재점검)
- 입력은 `transactions.transaction_id`로 연결합니다. 거래 생성 시각 `created_at`, 당시 `model_features`, `predictions`의 원점수·모델 버전, `fraud_labels`의 `is_fraud`·`label_source`·`labeled_at`을 사용합니다. 비교 단위는 거래 한 건과 모델 숫자 버전입니다. 같은 거래에 예측이 여러 건이면 해당 모델에서 `risk_score`가 있는 첫 예측 한 건을 사용합니다.
- 기준·비교 기간은 UTC의 `[start, end)`로 전달합니다. 서로 다른 모델 버전의 점수를 한 분포로 합치지 않습니다. 기간과 최소 표본, 비교 피처, 조치 임계값은 ML 기준이 확정되면 적용합니다. 허용 `label_source`는 실제 라벨 데이터가 확인될 때까지 운영 값으로 지정할 수 없습니다.

첫 고정 백테스트는 v1의 102~130일차를 기준으로 두고, 131~161일차에서 감시 기준을 점검한 뒤 162~182일차를 7일씩 나눠 평가합니다. 항상 v1 원점수와 거래 금액을 비교합니다. 이 거래일차 결과는 백테스트 증빙으로 보관합니다. 운영 API에는 실제 UTC 거래 기간을 사용한 감시 결과를 게시합니다.

```sql
GRANT SELECT (prediction_id, transaction_id, risk_score, model_version, predicted_at)
ON fraudops.predictions TO 'fraudops_airflow'@'localhost';
```

위 구문은 예측 조회 권한이 없는 환경에 적용합니다. 배포 환경에서는 Airflow 연결에서 `CURRENT_USER()`를 확인해 해당 계정에 부여합니다.

## DB 조회 권한 재점검

2026-12-21 17:30~17:31 KST에 팀 테스트 클러스터 `docker-desktop/fraudops-local`의 `deploy/fraudops-airflow` 컨테이너에서 배포된 DB 연결을 사용했습니다. `CURRENT_USER()`는 `fraudops_airflow@localhost`, 접속 스키마는 `fraudops`였습니다. 이번 점검에서는 읽기 전용 쿼리만 실행했습니다.

| 조회 항목 | 결과 |
| --- | --- |
| `score_policies` 최신 정책 행 | 조회 성공 |
| `transactions`의 `transaction_id`, `created_at`, `amount`, `model_features` | 조회 성공 |
| `predictions`의 `prediction_id`, `transaction_id`, `risk_score`, `model_version`, `predicted_at` | 조회 성공 |
| `fraud_labels`의 `transaction_id`, `is_fraud`, `label_source`, `labeled_at` | 조회 성공, 확정 라벨 0건 |
| 거래 ID로 연결한 `risk_score IS NOT NULL` 행 | 예측 점수 126건, 서로 다른 거래 126건 |

같은 날 18:02 KST에 테스트 Airflow를 재배포하고 `fraudops_drift_monitor` 등록과 수동 실행 성공을 확인했습니다. Run ID와 금액·점수 PSI를 관리자 API와 Airflow 결과에서 대조했습니다. [팀 환경의 감시 실행 증빙](../infrastructure/kubernetes/evidence/backend-team-airflow-feedback-2026-12-21.md#5번--드리프트-감시)

## Airflow 결과와 관리자 API

- DAG ID는 `fraudops_drift_monitor`, 최종 태스크는 `finalize_result`입니다. 태스크가 요약 JSON을 `return_value` XCom으로 반환합니다. 원본 거래·피처 값을 포함하지 않습니다.
- 백엔드의 `GET /admin/monitoring/drift`는 관리자 권한을 확인하고, 기존 Airflow API 연결을 통해 최근 실행 10개 중 결과가 있는 가장 최신 성공 건을 읽습니다. `latest_run`은 최근 시도의 상태이고, `report_run_id`는 화면에 표시할 결과를 만든 실행입니다. 최신 실행이 실패해도 직전 성공 결과가 있으면 함께 전달합니다. 결과가 없으면 `status: "awaiting_result"`와 `report: null`을 반환합니다.
- Kubernetes에서는 전용 연결 정보를 담은 비공개 파일로 `deploy-local.py --airflow-api-env <파일>`을 실행하면 백엔드에 환경 설정을 연결합니다. 파일에는 `FRAUDOPS_AIRFLOW_URL`, `FRAUDOPS_AIRFLOW_USERNAME`, `FRAUDOPS_AIRFLOW_PASSWORD`가 필요합니다. 클러스터 안의 Airflow 주소는 `http://fraudops-airflow:8080`입니다. 계정에는 감시 DAG 실행 목록과 XCom 읽기 권한을 부여합니다. 기존 재학습 API도 사용한다면 재학습 DAG의 기존 권한을 함께 유지합니다.

- 분포 항목 중 하나라도 조치 기준(`level: "action"`, 기본 PSI 0.25)에 닿으면 `FRAUDOPS_ALERT_EMAIL_TO`로 메일을 한 번 보냅니다. 같은 실행을 다시 돌려도 한 통이고, `run_purpose`가 `integration_test`인 실행은 보내지 않습니다. 메일이 실패하면 로그만 남기고 결과는 그대로 반환합니다. 재학습은 자동으로 시작하지 않습니다.

태스크 반환 형식 예시입니다. 시간과 수치는 계약 설명용입니다.

```json
{
  "schema_version": 1,
  "model_version": "1",
  "baseline": {"start": "2026-12-11T00:00:00Z", "end": "2026-12-15T00:00:00Z", "rows": 8},
  "current": {"start": "2026-12-15T00:00:00Z", "end": "2026-12-19T00:00:00Z", "rows": 8},
  "distribution": [
    {"field": "risk_score", "method": "psi", "value": null, "threshold": null, "state": "insufficient_data"}
  ],
  "recall_trend": [
    {
      "window": {"start": "2026-12-15T00:00:00Z", "end": "2026-12-19T00:00:00Z", "rows": 8},
      "confirmed_rows": 0,
      "confirmed_fraud": 0,
      "recall_at_71": null,
      "recall_at_81": null,
      "state": "label_pending"
    }
  ]
}
```

확정 사기 중 71점·81점 이상인 비율을 각각 `recall_at_71`·`recall_at_81`에 0~1로 반환합니다. 정답을 기다리는 기간은 `label_pending`, 라벨을 확보했지만 평가 표본이 부족하면 `insufficient_labels`로 표시합니다. 두 경우 재현율은 `null`입니다. 피처·점수 분포는 충분한 입력이 있으면 확정 라벨이 없어도 집계할 수 있습니다.

## 담당자와 검증 증빙

| 담당 | 전달할 내용 | 받을 내용 |
| --- | --- | --- |
| 서정길 | 기존 PSI 분석과 위 테스트 거래 범위를 재사용합니다. 6번 v1 학습 자료는 `main`의 인계 자료를 사용합니다. | 운영 비교 기간, 기준 스냅샷, 감시 피처, 모델별 최소 표본, 지표와 조치 임계값 |
| 신경호 | 입력 테이블과 `finalize_result`의 XCom 계약을 사용합니다. 기존 자동 재시도와 장애 복구 증빙은 유지하고, 최종 실패만 합의한 채널로 전송합니다. | 첫 감시 DAG Run ID와 요약 JSON, 알림 채널 확정 후 최종 실패 알림의 발송·수신 기록 |
| 장기욱 | 읽기 권한과 Airflow API 계정을 확인해 배포하고, 테스트 응답을 확인합니다. 파이프라인 실패 알림의 채널과 수신자를 정합니다. | DB 관리자 권한 변경 확인, 채널과 수신자 확정, 실데이터 조회 증빙 |
| 백선영 | 테스트 결과가 나온 뒤 화면 값과 해당 API 응답을 대조해 기존 프론트 검증 증빙에 추가하는 요청을 유지합니다. | 화면 캡처와 비교한 API 응답 |

팀 테스트 환경에서 DB 조회, 감시 DAG 수동 실행, 관리자 API 응답까지 확인했습니다. 확정 라벨 기반 재현율 계산은 라벨이 확보되면 검증합니다.
