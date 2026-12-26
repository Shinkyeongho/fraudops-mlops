# 신경호 DAY 04 — 조회·확인·학습·생략 태스크 연결

> 무엇을 확인했는지 — 기존 단일 태스크를 조회·데이터 확인·분기·학습·생략·결과 정리로 분리하고 실제 로컬 Airflow에서 경로별 상태를 확인했다.
> 결과가 어땠는지 — 테스트 33개와 로컬 DAG 실행 3건이 통과했다. 최신 main의 백엔드 실제 MySQL 거래 4번 실행 자료에서도 미확정 제외와 신규 정답 부족 생략을 확인했다.
> 어떤 결정을 했는지 — 오늘 체크리스트의 조회 작업·DAG 의존성·생략 검증 증빙으로 제출한다. 팀 환경의 새 6개 태스크 적용과 결과 API 연결을 후속으로 진행한다.

## 오늘 체크리스트와 진행 상태

| 항목 | 진행 상태 | 근거 |
| --- | --- | --- |
| 정답 저장소에서 미처리 거래 조회 작업 만들기 | 구현·모의 검증, 백엔드 실제 MySQL 증빙 확인 완료 | 기존 코드의 실제 DB 조회 자료와 이번 단계별 캐시 처리 |
| 조회 → 데이터 확인 → 학습의 DAG 의존성 연결 | 로컬 실행 검증 완료 | 명시적 6개 태스크와 분기·합류 상태 |
| 정답 부족 시 학습 미실행 로그 확인 | 로컬 실행 검증 완료 | 학습 태스크 skipped와 모델 미생성, 부족 건수 확인 |
| 기능별 실행 증빙 공유 | 본 문서와 연결 파일 준비 | 테스트·DAG 로그·상태표·재현 스크립트 |
| 5일차 공동 시연 샘플 선정 | 팀 확정 대기 | 실제 거래 ID와 각 담당 환경의 결과를 맞춰야 함 |

## DAG 구성

```mermaid
flowchart LR
    A[fetch_transactions<br/>조회·입력 확인] --> B[check_data<br/>라벨·범위·건수 확인]
    B --> C{choose_training_path<br/>조건 판정}
    C -->|충족| D[train_candidate<br/>후보 학습·비교]
    C -->|부족·재사용| E[skip_training<br/>생략·기존 결과 반환]
    D --> F[finalize_result<br/>최종 결과 반환]
    E --> F
```

서비스 요청은 처음 읽은 DB 행을 영속 캐시에 저장하고 이후 단계가 같은 입력을 사용한다. 파일 입력도 기존 요청·결과 형식을 사용하며 부족 시 모델 학습을 수행하지 않는다. 검사 이후 입력 파일이 바뀌면 해시 대조로 중단한다. 학습 조건은 기존 실행 경로와 동일하게 읽는다. 직접 함수 호출과 CLI의 complete 처리도 지원한다.

## 실행 결과

2026-12-15 10:52 KST, 로컬 격리 Airflow 3.1.8의 dags test로 실행했다. 컨테이너는 fraudops-retraining:team-20261214에 현재 코드·팀 ml/을 마운트했다. 실행 DB는 컨테이너의 시험용 SQLite이며 외부 네트워크는 차단했다.

| 시험 | train_candidate | skip_training | finalize_result | DAG |
| --- | --- | --- | --- | --- |
| 서비스 미확정 ID 4 모의 요청 | skipped | success | success | success |
| 기존 Gold 파일의 신규 라벨 부족 | skipped | success | success | success |
| 충분한 합성 파일로 실제 학습 | success | skipped | success | success |

서비스 모의 시험은 전체 학습 가능 거래 2건, 신규 확정 1건·신규 사기 1건이었다. 거래 4번은 label_pending으로 제외했고 부족 건수 9,999건·299건을 반환했다. 실제 팀 DB 거래 4번 증빙은 아니다. 테스트 전용 DAG 사본에서 DB 로더를 합성 데이터로 주입했고 운영 코드에는 해당 주입을 추가하지 않았다.

충분한 합성 입력은 학습 10,000건·사기 300건, 선택·평가 각 100건으로 구성한 기존 PyTorch 파일 경로다. 실제 학습·저장 경로가 실행됐는지 확인하는 회귀 시험이며 운영 v1과의 성능 비교·후보 승인 증빙은 아니다. 이번 작업에서 새 LightGBM 대규모 재학습이나 공유 모델 등록은 실행하지 않았다.

### Run ID

- 서비스 모의 요청 `manual__2026-12-15T01:52:15.358520+00:00`
- 기존 Gold 부족 입력 `manual__2026-12-15T01:52:27.184379+00:00`
- 충분한 합성 입력 `manual__2026-12-15T01:52:40.743836+00:00`

[태스크 상태·건수 원본 JSON](kyeongho-day04-evidence/dag-branch-summary.json) · [전체 DAG 로그](kyeongho-day04-evidence/airflow-branch-smoke.txt) · [33개 테스트 결과](kyeongho-day04-evidence/unit-tests.txt)

## 백엔드 연결 시 변경 사항

작업 중 최신 main c97e8bd에서 [실제 MySQL 거래 4번 증빙](https://github.com/Shinkyeongho/fraudops-mlops/blob/c97e8bd/docs/evaluation/transaction-4-mysql/mysql-tx4-20261215T014538Z-5e5252/README.md)을 확인했다. 기욱님 환경에서 기존 720314c 코드로 실행했으며 source=mysql, 거래 4번 label_pending, 신규 확정·사기 각각 0건, 부족 10,000건·300건, skipped_insufficient_labels였다. Run ID는 manual__2026-12-15T01:45:41.181372+00:00이다. 해당 실행은 정답 없는 DB와 시험용 기간·출처를 사용한 조회·생략 검증이다. 새 6개 태스크를 적용한 실DB 실행과 충분한 실제 정답의 학습 검증은 별도 후속 범위다.

최종 결과는 finalize_result 태스크의 return_value XCom에서 조회한다. 학습이 생략되면 train_candidate의 XCom이 없으므로 이 공통 태스크를 조회해야 한다. 요청 JSON과 status_path·result_path 등 기존 반환 필드는 유지한다. 서비스 status.json의 phase는 조회·확인 단계를 설명한다. 대기·실패 상태는 Airflow DAG Run/태스크 상태와 함께 확인한다.

기욱님에게 전달할 요약은 다음과 같다.

> DAG를 단계별 태스크로 나눴습니다. 조회·확인 후 부족하면 train_candidate를 건너뛰고 skip_training으로 이동하며, 공통 결과는 finalize_result의 return_value XCom에서 읽으시면 됩니다. 실제 DB 접속·배포 설정 후에는 동일 서비스 요청 JSON으로 거래 4번과 전체 건수를 검증할 수 있습니다.

## 재현

기존 이미지에 현재 저장소를 /repo, 기존 gold-skip 스냅샷이 있는 폴더를 /fixtures, 쓰기 가능한 빈 결과 폴더를 /results에 마운트한다. 아래 스크립트를 /scripts에 두고 실행하면 시험용 DAG 사본을 만들고 세 경로의 실제 태스크 상태를 확인한다. 테스트 전용 로더 주입 코드는 배포 DAG에 복사하지 않는다.

```text
python /scripts/dag-stage-smoke.py
```

[실행 스크립트](kyeongho-day04-evidence/dag-stage-smoke.py). 실제 실행에서는 이 파일이 /scripts/fraudops-day04-dag-smoke.py라는 이름으로 마운트됐다. 스크립트 이름이 달라도 내용과 마운트 조건은 같다.

단위·회귀 시험은 저장소 루트에서 다음으로 실행한다.

```text
python -m unittest discover -s tests -p "test_fraudops_retraining*.py" -v
```

33개에는 기존 27개와 이번 DAG·단계별 서비스 처리·태스크 사이 입력 변경 검증 6개가 포함된다. 초기 시험에서 Airflow TriggerRule의 문자열 표시와 값 비교 차이로 테스트 하나가 실패했고, 열거형 값 비교로 수정한 뒤 전체 통과했다. 실행 전 Docker 엔진이 꺼져 있어 Docker Desktop을 시작했다. 이번 변경으로 새 이미지 빌드는 수행하지 않았다.

## 남은 작업

- 팀 환경에 새 6개 태스크 적용 후 실제 MySQL 실행 상태와 결과 조회 확인.
- 백엔드의 finalize_result 조회 연결과 관리자 화면 표시 확인.
- 5일차 공동 시연에 사용할 거래 ID·입력·기대 결과 확정.

[최신 백엔드 인수인계](../../airflow/README-service-retraining.md)
