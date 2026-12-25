# 재학습 예외처리 보완 · 신경호 (2026-12-21)

서정길님의 12-21 예외처리 점검(main `153e47d` 기준) 중 `airflow/` 담당 5건과 비교 기준 모델 설정 1건을 반영했다. 수정 범위는 재학습 DAG와 재학습 테스트다.

## 반영 내용

| 번호 | 점검 내용 | 처리 | 코드 |
| --- | --- | --- | --- |
| 7 | 재시도 후 최종 실패해도 알림 없음 | 태스크 실패 콜백을 추가했다. Airflow가 마지막 재시도까지 실패했을 때만 호출하며, 실행 1건당 메일 1통만 보낸다. 메일 발송이 실패하면 로그만 남기고 DAG의 실패 상태는 유지한다. 본문에는 DAG ID, Run ID, 실패 작업, 원인 코드, 오류 종류, 실패 시각, 로그 링크만 넣고 오류 메시지 전문·거래 정보·접속 정보는 넣지 않는다. | [실패 처리](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_failures.py) |
| 8 | 시간 제한 없음 | 작업별 제한(조회 10분, 검사·생략 15분, 학습 60분, 결과 5분)과 전체 실행 제한(180분, 아래 2차 검토로 120분에서 변경)을 두었다. 학습 60분은 12-16 전체 스냅샷 두 후보 실행 시간(약 8분)에 여유를 둔 값이다. `FRAUDOPS_*_TIMEOUT_MINUTES`로 조정한다. | [재학습 DAG](../../airflow/dags/fraudops_retraining.py) |
| 9 | 데이터 오류까지 재시도 | 입력·계약 오류와 파일 누락은 재시도하지 않고 바로 실패시킨다. DB·연결·시간 초과·분류되지 않은 오류는 기존대로 1회 재시도한다. 12-17 장애 주입 시험의 오류는 재시도 대상으로 유지된다. | [실패 처리](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_failures.py) |
| 10 | 평가 구간 최소 건수 없음 | 평가 구간 확정 사기가 200건 미만이면 학습 전에 `skipped_insufficient_evaluation_labels`로 생략하고 부족 건수를 `missing.evaluation_fraud`에 남긴다. 재현율이 약 40%일 때 사기 200건이면 표준오차는 약 3.5%p다. 고정 백테스트 평가 구간은 2,209건이다. `FRAUDOPS_MIN_EVALUATION_FRAUD`로 조정한다. | [후보 입력 검사](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_candidate.py) |
| 11 | 실패 원인이 기록되지 않음 | 실패한 요청의 `status.json`에 `error_code`, `error_type`, `failed_phase`, `failed_at`을 기록한다. 원인 코드는 `input_validation`, `data_missing`, `request_locked`, `db_unavailable`, `registry_unavailable`, `timeout`, `connection`, `unexpected`다. 오류 메시지 원문은 저장하지 않는다. | [서비스 요청](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_service.py) · [관리자 요청](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_admin.py) |
| 참고 | 승격 후에도 비교 기준이 v1 | `FRAUDOPS_REFERENCE_VERSION=champion`이면 요청 시점에 Registry `@champion`을 한 번 조회해 `request.json`에 고정한다. 같은 요청을 재실행해도 같은 기준과 비교한다. 숫자를 지정하면 기존처럼 해당 버전을 사용한다. | [서비스 요청](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_service.py) |

## 실행 설정

| 환경 변수 | 용도 | 기본값 |
| --- | --- | --- |
| `FRAUDOPS_ALERT_EMAIL_TO` | 최종 실패 알림 수신 주소 | 없음 (없으면 발송하지 않고 경고 로그) |
| `FRAUDOPS_MAILER_MODULE` | 공통 메일 함수 `send_mail(*, to, subject, body)`가 있는 모듈 (시험용 교체) | `backend.smtp_mail` (cf6dce6, Airflow 런타임 이미지에 포함) |
| `FRAUDOPS_REFERENCE_VERSION` | 비교 기준 모델 | 숫자 또는 `champion` |
| `FRAUDOPS_MIN_EVALUATION_FRAUD` | 평가 구간 최소 확정 사기 | `200` |

최종 실패 콜백은 공통 SMTP 함수 `backend.smtp_mail.send_mail()`(장기욱, cf6dce6)을 호출한다. 수신 주소 `FRAUDOPS_ALERT_EMAIL_TO`가 없으면 보내지 않고 `alert_not_sent` 경고만 남긴다. SMTP 설정 누락·연결 실패(`OSError`)는 `alert_failed`로 기록하고 DAG 실패 상태는 유지한다. 실제 송수신은 수신 주소를 설정한 뒤 테스트 Run 1건으로 확인한다.

## 시험 결과

2026-12-21 12:33 KST, 로컬 Linux · Python 3.13 · Airflow task-sdk 1.1, 기준 main `cf6dce6`.

| 시험 | 입력 | 기대 결과 | 실제 결과 |
| --- | --- | --- | --- |
| 전체 테스트 (수정 전) | `pytest tests/` | — | 73 통과, 1 실패 |
| 전체 테스트 (수정 후) | `pytest tests/` | 기존 통과 유지, 신규 통과 | 87 통과, 1 실패 (신규 14개 통과) |
| 남은 실패 1건 | `test_candidate_scores_reload_and_repeat_uses_same_artifact` | — | 수정 전후 동일. 실행 환경에 PyTorch 미설치 |
| 평가 사기 최소 건수 경계 | 평가 사기 7건·8건, 기준 8건 | 7건 생략, 8건 진행 | 일치 |
| 재시도 구분 | `ValueError` / `ConnectionRefusedError` / `RuntimeError` | 즉시 실패 / 재시도 / 재시도 | 일치 |
| 알림 중복 방지 | 같은 실행에서 실패 콜백 2회 | 메일 1통, 오류 메시지 전문 미포함 | 일치 |
| 알림 발송 실패 | 메일 함수가 `OSError` 발생 | 예외 없이 오류 로그 | 일치 |
| 실패 원인 기록 | 조회 중 `ConnectionRefusedError` | `failed`·`connection`·`fetch`, 접속 주소 미포함 | 일치 |
| 비교 기준 | `champion` → Registry v3(모의), 저장된 요청 v2 | 3 / 2 | 일치 |
| 공통 SMTP 연결 | 기본 설정에서 메일 함수 조회 / SMTP 설정 누락 | `backend.smtp_mail.send_mail` / 예외 없이 `alert_failed` | 일치 |

[시험 코드](../../tests/test_fraudops_retraining_failures.py) · [평가 최소 건수 시험](../../tests/test_fraudops_retraining_candidate.py)

## 추가 반영 · 초기 학습 예외처리(04c5a5f, 1586f00) 대응

서정길님이 초기 학습 묶음에 파일 해시(`manifest.json`)를 넣고 예측 오류를 `ScoreError`로 통일한 뒤, 재학습 쪽에서 맞춘 내용이다. `ml/` 코드는 바꾸지 않고 `serving.predictor`의 `MANIFEST`, `file_sha256`을 그대로 쓴다.

| 항목 | 처리 | 코드 |
| --- | --- | --- |
| 서빙 묶음 해시 | 재학습이 등록하는 묶음에도 `manifest.json`(파일 5개의 SHA-256)을 기록한다. 초기 학습 묶음과 같은 형식이라 `FraudPredictor.load`가 pickle을 열기 전에 손상·교체를 확인한다. 이미 만들어진 묶음은 바꾸지 않으며 기존처럼 경고만 남는다. | [Registry 등록](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_registry.py) |
| `ScoreError` 재시도 | 입력 계약·샘플 점수·묶음 해시 불일치인 `ScoreError`는 클래스 이름으로 `input_validation`에 분류해 재시도하지 않는다. `ValueError` 상속 여부와 관계없이 같은 결과가 나온다. `MemoryError`(`unexpected`)와 `OSError`(`connection`)는 기존대로 1회 재시도한다. | [실패 처리](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_failures.py) |
| 합성 Registry 재현 스크립트 | 위 표 10번(평가 사기 최소 200건)을 넣으면서 합성 데이터(평가 사기 20건)가 학습 전에 생략돼 스크립트가 중단되던 문제를 고쳤다. 스크립트 안에서만 기준을 10건으로 낮추고 운영 기본값 200은 그대로다. 이 스크립트는 pytest 자동 수집 대상이 아니어서 앞선 시험에서 놓쳤다. | [합성 Registry 재현](../../tests/retraining_registry_smoke.py) |

### 시험 결과

2026-12-21 13:37 KST, 로컬 Linux · Python 3.13 · MLflow 3.6.0 · LightGBM 4.6.0 · XGBoost 3.4.1, 기준 main `1586f00`.

| 시험 | 입력 | 기대 결과 | 실제 결과 |
| --- | --- | --- | --- |
| 전체 테스트 (수정 전) | `pytest tests/` | — | 96 통과, 1 실패 (PyTorch 미설치, 앞과 동일) |
| 전체 테스트 (수정 후) | `pytest tests/` | 기존 통과 유지, 신규 통과 | 99 통과, 1 실패 (신규 3개 통과) |
| 묶음 해시 기록 | 묶음 파일 5개 | `manifest.json`에 5개 항목, 로드 경고 없음 | 일치 |
| 묶음 파일 교체 | 해시 기록 뒤 `feature_builder.pkl` 내용 변경 | `ScoreError`, `input_validation`, 재시도 없음 | 일치 |
| 일시 오류 | `MemoryError` / `OSError` | 둘 다 재시도 | 일치 |
| 합성 Registry 왕복 (수정 전) | `tests/retraining_registry_smoke.py` | — | 평가 사기 부족으로 학습 생략, `TypeError`로 중단 |
| 합성 Registry 왕복 (수정 후) | LightGBM, XGBoost 각각 | challenger v2 등록, champion v1 유지, 샘플 5건 대조, v2 묶음에 해시 5개 | 일치. 샘플 최대 차이 0 / 1.1e-16. 해시 경고는 시험용으로 손수 만든 v1 묶음에서만 발생 |

[해시·재시도 시험 코드](../../tests/test_fraudops_retraining_registry.py)

## 2차 검토 반영 (서정길님 12-21 14:05)

`ab94e34` 기준 재검토에서 나온 재학습 담당 2건과 급하지 않은 1건이다. Airflow 3.1.8 소스로 원인을 확인했다.

| 지적 | 원인 (Airflow 3.1.8) | 처리 | 코드 |
| --- | --- | --- | --- |
| 작업 시간 초과 시 `status.json`이 `running`으로 남음 | `AirflowTaskTimeout`은 `BaseException`을 상속해(`airflow/exceptions.py:92`) `except Exception`에 잡히지 않는다. | 서비스·관리자 요청의 상태 기록을 `except BaseException`으로 바꿔 `failed`·`timeout`·실패 단계를 남기고 원래 오류를 다시 던진다. 재시도하면 다음 시도가 `running`으로 다시 기록한다. | [서비스 요청](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_service.py) · [관리자 요청](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_admin.py) |
| 학습이 두 번 다 멈추면 메일이 오지 않음 | 학습 60분×2 + 대기 1분 = 121분으로 전체 제한 120분에 먼저 걸린다. 전체 제한에 걸리면 스케줄러가 실행 중 작업을 실패가 아닌 생략(skipped)으로 바꾸고 DAG 실패 콜백만 부른다(`jobs/scheduler_job_runner.py:2006-2050`, `msg="timed_out"`). 작업 프로세스는 SIGTERM으로 종료되는데, SDK의 SIGTERM 처리기는 예외를 내지 않아(`sdk/execution_time/task_runner.py:1072-1079`) 요청 상태 기록 코드도 거치지 않는다. | ① 전체 제한 기본값을 180분으로 늘렸다. 모든 시도가 제한까지 가는 최장 경로가 178분(조회 10×2+1, 검사 15×2+1, 학습 60×2+1, 결과 5)이라 작업 단위 실패와 알림이 먼저 난다. ② DAG 실패 콜백을 추가했다. 전체 제한으로 멈춘 실행이면 요청 상태를 `failed`·`timeout`·`DagRunTimeout`으로 바꾸고 메일 1통을 보낸다. 일반 작업 실패(`task_failure`)는 오류 정보가 있는 작업 콜백에 맡겨 중복 메일을 막는다. | [재학습 DAG](../../airflow/dags/fraudops_retraining.py) · [실패 처리](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_failures.py) |
| (급하지 않음) 메일 발송이 한 번 실패하면 같은 실행에서 다시 보내지 않음 | 발송 전에 실행별 표시 파일을 만들고 실패해도 남겨 두었다. | 발송이 실패하면 표시 파일을 지워, 같은 실행의 다음 실패 콜백(재실행 등)이 다시 보낼 수 있게 했다. | [실패 처리](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_failures.py) |

DAG 실패 콜백은 DAG 처리기(dag-processor)에서 실행된다. 팀 Kubernetes 구성은 Airflow를 `standalone` 한 컨테이너로 띄워 같은 환경 변수와 저장소(`FRAUDOPS_RETRAIN_OUTPUT`)를 쓴다. Airflow가 넘기는 콜백 정보는 두 가지 형태(마지막 작업 정보가 있는 경우, `dag`·`run_id`·`reason`만 있는 경우)이며 둘 다 시험했다.

### 시험 결과

2026-12-21 14:10 KST, 로컬 Linux · Python 3.13 · Airflow 3.1.8 (task-sdk 1.1.8), 기준 main `ab94e34`.

| 시험 | 입력 | 기대 결과 | 수정 전 | 수정 후 |
| --- | --- | --- | --- | --- |
| 전체 테스트 | `pytest tests/` | 기존 통과 유지, 신규 통과 | 99 통과, 1 실패 | 107 통과, 1 실패 (신규 8개 통과, 실패 1건은 PyTorch 미설치로 동일) |
| 서비스 요청 시간 초과 | 조회 중 `AirflowTaskTimeout` | `failed`·`timeout`·`fetch` | `running`으로 남음 | 일치 |
| 관리자 요청 시간 초과 | 대상 선별 중 `AirflowTaskTimeout` | `failed`·`timeout`·`admin_request` | `running`으로 남음 | 일치 |
| 전체 제한과 작업 제한 | DAG 설정 | 최장 경로 178분 < 전체 제한 | 121분 > 120분 | 178분 < 180분 |
| 전체 제한으로 중단 | `reason=timed_out`, 학습 중이던 요청 | 요청 `failed`·`timeout`·`train_candidate`, 메일 1통(콜백 2회) | 콜백 없음 | 일치 |
| 이미 끝난 요청·다른 실행 | `completed` 요청 / 다른 Run ID | 상태 그대로 | — | 일치 |
| 최소 콜백 정보 | `dag`·`run_id`·`reason`만 | 메일 1통, 실패 작업 `dag_run` | — | 일치 |
| 일반 작업 실패 | `reason=task_failure` | DAG 콜백은 메일 안 보냄(작업 콜백이 보냄) | — | 일치 |
| 발송 실패 후 재시도 | 1회 `OSError`, 2회 정상 | 2회째 메일 1통 | 2회째 안 보냄 | 일치 |

최신 main `8991445`(서정길님 초기 학습 테스트 정리, 2개 감소) 위에서도 다시 돌렸다: 수정 전 97 통과·1 실패, 수정 후 105 통과·1 실패.

실제 Airflow 스케줄러에서 180분을 기다리는 시험은 하지 않았다. 스케줄러가 넘기는 콜백 정보 형태는 `dag_processing/processor.py:295-336`과 같게 만들어 시험했다.
