# 백엔드 예외처리 근거

담당은 장기욱입니다. FastAPI 결제, 관리자 세션, 모델 점수 산출, DB 장애와 Kubernetes 복구를 다룹니다.

| 상황 | 현재 처리 | 근거 |
| --- | --- | --- |
| 관리자 세션 누락·만료 또는 거래·알림 누락 | 인증되지 않은 관리자 요청은 `401`로 응답합니다. 존재하지 않는 거래와 알림은 `404`로 응답합니다. | [관리자 세션](../../backend/admin/sessions.py) · [FastAPI 예외 응답](../../backend/api/errors.py) · [세션 테스트](../../tests/test_admin_sessions.py) |
| 동일 결제를 다시 요청하거나 요청 키 충돌 | 같은 `Idempotency-Key`와 같은 결제 내용이면 기존 거래를 반환합니다. 같은 키에 금액·통화·모델 입력 중 하나라도 다르면 `409`로 응답합니다. | [거래 조회 및 저장](../../backend/db/payments.py) · [파드 간 결제 재요청 검증](../../infrastructure/kubernetes/evidence/backend-failover.md) |
| 모델 로드 후 샘플 점수 불일치 | 새 예측기를 사용하기 전에 피처 이름·순서와 샘플 점수를 검증합니다. 검증에 실패한 예측기는 사용하지 않습니다. 일반 모델 로드와 Kubernetes 기동에서 같은 검증을 적용합니다. | [모델 로드](../../backend/serving/scoring.py) · [Kubernetes 기동](../../infrastructure/kubernetes/backend-launch.py) · [모델 로드 테스트](../../tests/test_admin_sessions.py) |
| 모델 로드·예측 실패, 시간 초과, 점수 이상 또는 DB 오류 | 점수를 낼 수 없으면 사유를 남기고 거래를 `HELD`로 보류합니다. DB 처리 실패는 HTTP `503`과 요청 ID를 반환하며 서버 로그에도 해당 ID를 남깁니다. | [모델 점수 산출](../../backend/serving/scoring.py) · [결제 판정](../../backend/checkout/submit.py) · [DB 예외 응답](../../backend/api/errors.py) |
| 이메일 인증 실패·만료 또는 발송 장애 | 잘못된 인증번호는 남은 시도 횟수를 포함한 `422`를 반환하고, 시도 횟수를 모두 쓰면 차단합니다. 만료 후에는 한 번 재발송할 수 있고, 재발송 코드도 만료되면 차단합니다. 공통 SMTP 함수에서 전송이 실패하면 OTP API는 `503`으로 응답하며 인증번호 입력 기회를 소모하지 않습니다. | [이메일 인증 서비스](../../backend/checkout/email_otp.py) · [공통 SMTP 함수](../../backend/smtp_mail.py) · [결제 인증 테스트](../../tests/test_email_otp_checkout.py) |
| FastAPI 파드 장애 또는 모델 교체 실패 | 파드 한 개가 중단되면 준비된 파드가 요청을 처리하고 Deployment가 중단된 파드를 대체합니다. 모델 교체 도중 장애가 발생하면 워커가 복원 상태를 기록하고 이전 버전 복원을 진행합니다. | [파드 장애 전환 실험](../../infrastructure/kubernetes/evidence/backend-failover.md) · [교체 작업 워커](../../backend/model_rollout_worker.py) · [교체·복원 순서](../../backend/serving/rollout.py) · [교체·복원 테스트](../../tests/test_model_rollout.py) |

## 확인 자료

- 파드 장애 시험에서는 기존 관리자 세션, 동일 결제 재요청, 장애 중 신규 결제, 파드 간 이메일 인증 검증과 다시 `2/2 Ready`가 되는 과정을 확인했습니다. 단일 노드 전체를 중단한 시험에서는 일시적으로 서비스가 중단됐습니다. [파드 장애 전환 실험](../../infrastructure/kubernetes/evidence/backend-failover.md)
- 이메일 인증 테스트는 입력 기회 소진, 만료 후 한 번 재발송, 발송 실패 후 재시도를 다룹니다. [결제 인증 테스트](../../tests/test_email_otp_checkout.py)
