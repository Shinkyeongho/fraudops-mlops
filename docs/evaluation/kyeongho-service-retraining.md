# 신경호 — 서비스 거래 ID 기반 관리자 재학습 인수인계

> 무엇을 확인했는지 — 백엔드 확정 규격인 서비스 거래 ID·확정 정답 시각·전체 학습 범위 건수를 사용하는 관리자 요청 경로를 구현하고 모의 검증했다.
> 결과가 어땠는지 — 관련 테스트 27개가 통과했다. 모의 거래 4번은 label_pending으로 제외됐고, 전체 학습 범위의 신규 확정 1건·신규 사기 1건과 부족 9,999건·299건을 반환했다.
> 어떤 결정을 했는지 — 코드·환경 변수·요청/결과 JSON과 실행 방법을 main에 제출한다. 실제 백엔드 MySQL 거래 4번 증빙은 접속 설정이 있는 기욱님 환경에서 재현 후 추가한다.

## 담당 폴더와 실행 규격

- DAG 이름은 fraudops_retraining, 태스크는 train_candidate다.
- [백엔드 인수인계 문서](../../airflow/README-service-retraining.md)
- [DAG 입력 JSON 예시](../../airflow/service-request.example.json)
- [서비스 조회·조건 판정·학습 연결 코드](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_service.py)
- [기존 DAG 진입 경로](../../airflow/dags/fraudops_retraining.py)
- [테스트 코드](../../tests/test_fraudops_retraining_service.py)

기존 잠정 admin_request 규격은 파일 모의 경로로 유지했다. 백엔드가 확정한 실제 ID와 UTC 기준 시각은 service_request로 받는다. request_id·as_of_time은 백엔드가 결정하고, DAG는 DB에서 정답·출처·입력을 다시 검증한다.

## 구현·검증한 내용

| 항목 | 결과 |
| --- | --- |
| 서비스 ID 조회 | transactions와 fraud_labels를 transaction_id로 연결하는 파라미터 SQL 작성. 실제 DB 실행 대기 |
| 신규 건수 | 선택 거래 목록으로 제한하지 않고 학습 범위 전체의 유효한 신규 확정 거래에서 계산 |
| 미확정 정답 | 정답 또는 확보 시각이 없으면 label_pending. 정상으로 대체하지 않음 |
| 정확한 시각 | labeled_at ≤ 요청 기준 시각, labeled_at > 이전 반영 시각을 적용 |
| 학습 가능성 | 허용 라벨 출처·필수 입력·범위·원본 중복 검사 |
| 선택·평가 거래 | 선택·평가 구간의 거래는 학습 포함 목록에서 제외 |
| 부족 조건 | 기존 10,000건·300건으로 missing과 생략 사유 반환 |
| 중복 요청·재시도 | 요청 내용 변경 거절, 완료 결과 재사용, 실패 재시도와 같은 입력 스냅샷 사용 |
| 공용 코드 연결 | 실제 정답 확보일과 서비스 거래 시각으로 구간을 나누되 모델 입력 시간 피처를 보존. 전처리는 학습 구간만 fit |
| 후보 비교 | 조건 충족 시 숫자 버전·동일 버전 전처리로 기준 모델 점수를 계산하고 기존 run_candidate·approve 연결. 서비스 데이터 대규모 학습·실제 Registry 연결은 미실행 |

부족 건수의 모집단은 실제로 학습에 사용할 수 있는 확정 거래다. 신뢰하지 않는 출처·피처 누락·중복 원본은 건수를 부풀리지 않도록 제외한다.

## 실행된 시험과 근거

2026-12-14 KST, fraudops-retraining:team-20261214 컨테이너에 현재 저장소를 마운트하고 네트워크를 차단해 실행했다. 신규 코드에 맞춘 이미지 재빌드는 아직 수행하지 않았다.

```text
python -m unittest discover -s tests -p "test_fraudops_retraining*.py" -v
```

총 27개는 기존 재학습 11개, 앞서 준비한 관리자 요청 9개, 이번 서비스 DB 어댑터 7개다. [원본 테스트 결과](kyeongho-service-evidence/unit-tests.txt)

거래 4번 모의 결과는 아래로 재현한다. 저장소를 /repo, 출력 폴더를 /out으로 마운트한다.

```text
python /repo/docs/evaluation/kyeongho-service-fixture.py
```

[거래 4번 모의 JSON](kyeongho-service-evidence/transaction-4-fixture.json)은 evidence_source=injected_fixture다. 서비스 ID 4를 가진 미확정 행을 테스트용으로 만든 결과이며 실제 팀 DB의 행·건수·DAG Run ID 증빙으로 사용하지 않는다. fixture-run은 직접 함수 시험의 식별자다.

앞서 실제 로컬 Airflow에서 스냅샷 관리자 경로의 생략·중복 요청은 검증했다. [해당 DAG 실행 증빙](kyeongho-admin-retraining.md). 이번 서비스 DB 경로는 위 모의 테스트와 구분한다.

## 실제 거래 4번 검증 대기

기욱님이 자신의 MySQL과 Airflow에서 거래 4번의 입력·라벨 상태를 조회했다고 전달했다. 경호 실행 환경에는 FRAUDOPS_DB_* 접속 설정이 없어 동일 DB를 직접 조회하지 못했다. 위 인수인계 문서의 환경 변수를 설정한 뒤 예시의 기준 시각과 범위를 실제 환경에 맞춰 실행해야 한다.

확인할 항목은 선택 거래 4의 label_pending 제외, 전체 학습 범위 counts·missing, state=skipped와 해당 DAG Run ID다. 실제 결과 status.json과 로그를 이 폴더에 추가하고 evidence_source=mysql인지 확인하면 백엔드가 요청한 실제 DB 증빙이 완성된다. DB·배포 설정은 백엔드 담당자가 주입한다.

## 상태·결과 조회

Airflow DAG Run ID로 train_candidate 태스크 상태와 return_value XCom을 조회한다. 최종 반환은 status_path를 포함한다. 실행 중에는 요청 ID의 SHA-256 앞 24자를 사용해 FRAUDOPS_RETRAIN_OUTPUT/service-requests/<해시>/status.json을 조회한다. 실제 학습 후 result_path가 있으면 해당 비교 JSON도 읽는다. HTTP API와 관리자 화면 연결은 백엔드·프론트 연동 단계다.

## 후속 실행 조건

학습 범위·라벨 출처·이전 반영 시각은 환경 변수로 명시해야 한다. 기존 120일 데모 규칙을 DB에 강제로 적용하지 않고 실제 labeled_at을 사용한다. 후보 등록·교체는 이번 service_request의 자동 동작에 포함하지 않으며, 비교 결과를 확인한 뒤 기존 백엔드 검증 절차와 연결한다.
