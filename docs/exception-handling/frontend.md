# 프론트엔드 예외처리 근거

담당은 백선영입니다. 운영 콘솔과 모의 결제에서 실패 상태를 어떻게 표시하고 사용자가 어떻게 이어서 처리하는지 설명합니다.

| 상황 | 현재 처리 | 근거 |
| --- | --- | --- |
| 관리자 세션 만료 또는 로그인 정보 오류 | 관리자 API 요청이 `401`이면 사용자 세션 상태를 초기화하고 로그인 화면으로 이동합니다. 로그인 자체가 실패하면 로그인 폼에 오류를 표시합니다. | [세션 및 로그인 처리](../../frontend/src/features/auth/useSession.ts) · [세션 만료 화면](../../frontend/docs/evaluation/17-session-expired-alerts-401.png) |
| 거래 조회 실패 또는 API 연결 문제 | 존재하지 않는 거래를 조회하면 `404` 안내를 표시합니다. 공통 API 호출은 연결 실패·기본 15초 응답 제한 초과, 성공 응답의 JSON 콘텐츠 유형 불일치를 각각 화면에 전달할 수 있는 오류로 변환합니다. | [관리자 공통 API](../../frontend/src/api/client.ts) · [없는 거래 조회 화면](../../frontend/docs/evaluation/15-logged-in-transaction-999999-404.png) |
| 재학습 요청 또는 이력 조회 실패 | 요청이 `422`이면 거래의 확정 상태를 확인해 다시 선택하도록 안내하고, `503`이면 Airflow 연결과 DAG 활성화 상태 확인을 안내합니다. 실행 이력과 상세 조회 오류는 각각 표시합니다. 실패 후 같은 내용으로 다시 제출할 때는 기존 요청 키를 사용합니다. | [재학습 요청 및 이력 화면](../../frontend/src/features/retraining/RetrainingReview.tsx) · [기능별 연동 기록](../../frontend/docs/evaluation/frontend-requirements-status.md) |
| 평가용 사기 라벨 부족으로 재학습 생략 | 결과 코드 `skipped_insufficient_evaluation_labels`를 상세 화면에서 "평가 구간의 확정 사기가 기준보다 적어 학습을 생략했습니다."로 바꿔 표시합니다. | [실행 이력의 사유 표시](../../frontend/src/features/retraining/RunHistory.tsx) · [평가 라벨 검사](retraining.md) |
| 모델 승격·복구를 요청할 수 없는 상태 | Registry `champion`과 실제 서빙 버전이 다르거나 전환 요청이 진행 중이면 제출을 비활성화하고 이유를 표시합니다. 복구할 이전 버전이 없는 경우에도 제출을 막습니다. | [승격·복구 확인 화면](../../frontend/src/features/models/SwitchControls.tsx) |
| 이메일 인증번호 불일치·만료 또는 발송 실패 | 인증번호 불일치는 남은 횟수를 보여주고, 발송 실패 응답은 재발송을 안내합니다. 진행 중인 거래에서 `409`를 받거나 타이머가 끝나면 해당 거래의 상태를 다시 조회합니다. 관리자 알림은 이메일 인증 실패와 고위험 즉시 차단을 구분해 표시합니다. | [모의 결제와 오류 표시](../../frontend/src/features/payment/usePaymentFlow.ts) · [번호 불일치로 차단된 화면](../../frontend/docs/evaluation/19-email-75-wrong-5-blocked.png) · [만료·재발송 화면](../../frontend/docs/evaluation/18-email-75-expired-resend.png) · [관리자 알림 화면](../../frontend/docs/evaluation/20-alerts-unread-3-otp-yellow.png) |

## 확인 자료

[프론트 검증 증빙](../../frontend/docs/evaluation/README.md)에 각 화면의 재현 조건과 테스트 서버 범위가 기록돼 있습니다. 연결·응답 형식 오류와 재학습 오류 안내의 처리 규칙은 위 코드에서 확인할 수 있습니다.
