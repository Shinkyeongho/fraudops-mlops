# 재학습 예외처리 근거

담당은 신경호입니다. 관리자 요청으로 시작하는 Airflow 재학습에서 데이터 부족, 태스크 실패, 요청 재실행을 다룹니다.

| 상황 | 현재 처리 | 코드·운영 근거 |
| --- | --- | --- |
| 확정 라벨이나 적격 거래 부족 | 미확정 거래는 `label_pending` 등 사유와 함께 제외합니다. 신규 확정 10,000건 또는 학습 구간의 사기 300건 기준에 못 미치면 `skipped_insufficient_labels`로 학습을 생략합니다. 건수 기준을 충족해도 선택 거래가 모두 부적격이면 `no_eligible_selected_transactions`로 생략합니다. | [서비스 데이터 확인](../../airflow/dags/fraudops_pipeline/data/service_rows.py) · [결과 저장](../../airflow/dags/fraudops_pipeline/requests/service.py) · [학습 데이터 기준](../../airflow/README-service-retraining.md) |
| 평가 구간의 확정 사기 부족 | 평가 구간에 확정 사기가 200건 미만이면 `skipped_insufficient_evaluation_labels`로 학습을 생략하며 `missing.evaluation_fraud`에 부족 건수를 저장합니다. 기본값은 `FRAUDOPS_MIN_EVALUATION_FRAUD`로 조정합니다. | [평가 입력 검사](../../airflow/dags/fraudops_pipeline/modeling/candidate.py) |
| 조회·검증·학습 태스크 오류 | DB·연결·시간 초과와 원인이 분류되지 않은 오류는 조회·검증·학습 단계에서 1분 뒤 한 번 재시도합니다. 입력·계약 오류는 즉시 실패로 처리합니다. 조회 10분, 검사·생략 15분, 학습 60분, 결과 정리 5분, 전체 Run 120분이 기본 제한입니다. | [DAG 분기·시간 제한](../../airflow/dags/fraudops_retraining.py) · [오류 분류](../../airflow/dags/fraudops_pipeline/rules/error_codes.py) |
| 최종 실패 알림과 원인 기록 | 서비스·관리자 요청의 실패를 원인 코드, 오류 종류, 단계, 시각과 함께 기록합니다. 태스크의 마지막 시도가 실패하면 `FRAUDOPS_ALERT_EMAIL_TO`에 Run당 최대 한 번 발송을 시도합니다. 주소가 없으면 `alert_not_sent`를 기록합니다. SMTP 오류는 `alert_failed`를 기록하고 DAG 실패 상태를 유지합니다. 같은 Run에서 발송을 다시 시도하지 않습니다. | [실패 처리·중복 방지](../../airflow/dags/fraudops_pipeline/monitoring/alerts.py) · [알림 테스트](../../tests/test_fraudops_retraining_failures.py) |
| 장애 조치 후 같은 요청 재실행 | 새 DAG Run ID로 같은 요청을 실행합니다. 이전에 조회 스냅샷을 저장했다면 재사용하고, 조회 전에 실패했다면 복구 후 처음 조회한 내용을 저장합니다. 동일한 요청이 이미 완료되거나 생략됐다면 기존 결과를 반환합니다. | [스냅샷과 요청 처리](../../airflow/dags/fraudops_pipeline/requests/service.py) · [요청 재사용 테스트](../../tests/test_fraudops_retraining_service.py) |
| 운영 모델 승격 후 비교 기준 | `FRAUDOPS_REFERENCE_VERSION=champion`은 새 서비스 재학습 요청의 시작 시 Registry 별칭을 숫자 버전으로 해석합니다. 같은 요청의 재시도·재실행은 처음 기록한 숫자 버전을 재사용합니다. | [비교 기준 선택](../../airflow/dags/fraudops_pipeline/requests/service.py) · [Airflow 배포 설정](../../infrastructure/kubernetes/README.md#airflow-메일-전송-인계) |

메일 본문에는 DAG·Run ID, 실패 작업, 원인 코드, 오류 종류, 실패 시각, Airflow 로그 링크를 담습니다. 거래·라벨·SMTP 정보와 오류 메시지 원문은 제외합니다.

## 확인 자료

- 격리 Airflow에서 DB 조회 오류를 주입했을 때 최초 시도와 자동 재시도까지 실패했습니다. 오류를 제거하고 같은 요청으로 재실행했을 때 모의 거래 4번은 미확정으로 제외됐고, `train_candidate`는 생략됐으며 `finalize_result`는 성공했습니다. 동일 요청을 다시 실행했을 때 추가 DB 조회가 없었습니다. 시험에서 재시도 대기 시간은 0초로 줄였습니다. [최종 검증 기록](../evaluation/kyeongho-airflow-final-validation.md) · [장애 주입과 재실행 기록](../evaluation/kyeongho-final-evidence/recovery/recovery-proof.json)
- 서비스 요청 테스트에서 라벨 부족, 요청 범위 오류, 같은 요청의 재사용, 실패한 조회의 재시도를 확인할 수 있습니다. [서비스 요청 테스트](../../tests/test_fraudops_retraining_service.py) · [DAG 분기 테스트](../../tests/test_fraudops_retraining_dag.py)
- 최종 실패 콜백의 중복 방지와 공통 메일 함수 연결은 자동 테스트 기록에 있습니다. 로컬 Kubernetes에서 재시도 대기 중 0통, 최종 실패 뒤 격리 Mailpit 수신 1통을 기록했습니다. [자동 테스트](../evaluation/kyeongho-exception-handling-1221.md) · [실행 및 수신 기록](../evaluation/retraining-failure-mail-2026-12-21.md)
