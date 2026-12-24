# 백엔드 검증 · LightGBM 후보 등록과 테스트 DB 조회

2026년 12월 18일, 팀 테스트 Kubernetes의 Airflow에서 인계받은 LightGBM 후보를 팀 테스트 MLflow Registry에 등록했다. [재학습 담당자 인계 문서](../../../docs/evaluation/kyeongho-challenger-monitoring/README.md)

## 3번 · 후보 등록

| 확인 항목 | 결과 |
| --- | --- |
| 인계 파일 무결성 | ZIP의 SHA-256이 Git의 체크섬과 일치했다. 후보 5개와 스냅샷 10개 파일을 Airflow 컨테이너에서 `sha256sum -c`로 다시 대조해 15개 모두 통과했다. |
| MLflow Registry | `fraud-model@challenger` → 숫자 버전 `2`, 상태 `READY` |
| MLflow Run ID | `94f7a6f28d1e4a2cb0f60647da94afb3` |
| 등록 후 샘플 검증 | 5건, 최대 절대 차이 `1.1102230246251565e-16`, 기본 허용 오차 `1e-6` |
| 운영 별칭 | 등록 전후 `fraud-model@champion`은 버전 `1`이었다. |

Airflow의 MLflow 3.6.0 클라이언트로 보낸 첫 등록 요청은 `models:/m-…` 소스에 `model_id`가 필요하다는 오류로 중단됐다. 이미 기록된 Run과 모델을 재사용해 `model_id`를 명시하고 숫자 버전을 생성했다. 이어 등록 코드에서 서빙 산출물 재로드, 샘플 점수 대조, `@challenger` 조회를 완료했다. [등록 코드](https://github.com/Shinkyeongho/fraudops-mlops/blob/fce59f1/airflow/dags/fraudops_retraining_registry.py) · [인계 파일 체크섬](../../../docs/evaluation/kyeongho-challenger-monitoring/SHA256SUMS.txt)

Airflow 등록 단계의 `self_check` 출력은 다음과 같다.

```json
{
  "model_version": "2",
  "n_samples": 5,
  "max_abs_diff": 1.1102230246251565e-16
}
```

재학습 담당자의 샘플 검토 회신과 백엔드의 버전 `1 → 2` 승격 및 `2 → 1` 복구 시험은 대기 상태다. [승격·복구 절차](../README.md#관리자-승격복구-활성화)

## 5번 · 모니터링 검증

고정 백테스트의 거래 금액 PSI, v1 점수 PSI, 71점·81점 주간 재현율은 재학습 담당자의 `487d1e4` 결과에 있다. 기존 v1 점수 58,731건과 재채점 점수의 최대 절대 차이는 약 `5e-11`이다. [고정 백테스트 결과](../../../docs/evaluation/kyeongho-challenger-monitoring/README.md#5번-고정-백테스트-집계)

초기 점검에서는 팀 Airflow 계정으로 테스트 DB의 거래 18건과 확정 라벨 0건을 확인했고, `predictions` 점수 조회에서 MySQL 오류 `1142`가 발생했다. 2026-12-21 팀 Airflow 파드에서 다시 점검한 결과 `predictions` 조회에 성공했고, 점수가 있는 거래 126건을 확인했다. [DB 조회 권한 재점검](../../../docs/drift-monitoring-handoff.md#db-조회-권한-재점검)
