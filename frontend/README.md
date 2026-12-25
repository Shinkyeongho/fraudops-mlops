# FraudOps 운영 콘솔

결제 위험 점수를 판정하고, 담당자가 거래·알림·모델을 관리하는 화면입니다. 모의 결제 화면과 관리자 콘솔로 구성했습니다.

## 기술 스택

| 기술 | 이 프로젝트에서 쓴 곳 |
| --- | --- |
| **React 19** | 모의 결제와 관리자 콘솔 화면. 서버 상태와 알림을 주기적으로 다시 조회해 화면에 반영 |
| **TypeScript** | 거래·모델·재학습 API 응답의 형식을 타입으로 정의하고, 빌드할 때 검사 |
| **Vite 7** | 개발 서버와 빌드. 브라우저 요청을 관리자 API와 결제 API로 나눠 전달하고, 결제 키는 서버 쪽에서만 붙임 |
| **React Router 7** | 화면별 주소와 이동 |
| **SVG · CSS** | 비용 비교, 교체 조건 그래프를 차트 라이브러리 없이 직접 그림. 라이트·다크 테마 지원 |

## 주요 기능

| 기능 | 내용 | 화면 |
| --- | --- | --- |
| **모의 결제** | 71~80점은 이메일 추가 인증, 81점 이상은 즉시 차단. 판정 결과와 응답 시간을 함께 표시하고, 응답이 끊겨 다시 눌러도 한 건으로 처리 | `/payment` |
| **거래·알림 관리** | 거래 조회, 고위험 알림 확인, 재학습 대상 검토 | `/admin` · `/admin/transactions` · `/admin/alerts` · `/admin/review` |
| **모델 교체와 복구** | 교체 조건 5개를 자동으로 평가하고, 통과한 후보를 담당자가 승인하면 자동으로 교체. 문제가 생기면 이전 버전으로 복구하고 이력을 남김 | `/admin/models` |
| **비용 비교** | 놓친 사기·정상 차단·추가 인증을 비용으로 바꿔 임계값별로 비교 | `/admin/errors` |
| **드리프트** | 라벨 확정 전의 분포 변화와 확정 후의 재현율을 나눠 표시. 감시 결과를 대시보드에도 요약 | `/admin/drift` |
| **시스템 상태** | 결제부터 관리자 화면까지 단계별 상태를 30초마다 확인하고, 모든 화면 하단에 표시 | `/admin/connections` |
| **거래 재생** | 학습에 쓰지 않은 거래 86,636건을 시간순으로 결제 API에 보내 운영 상황을 재현 | `/replay` |

## 데이터 엔지니어 관점에서의 프론트 설계

| 원칙 | 화면에서 한 것 | 근거 |
| --- | --- | --- |
| 숫자는 한 곳에서 | 평가 숫자를 `src/data/backtestResults.ts` 하나로 모으고, 표·혼동행렬·설명 문장을 모두 여기서 계산 | [17fcbe9](https://github.com/GitJANG961013/fraudops-mlops/commit/17fcbe9) · [1bba371](https://github.com/GitJANG961013/fraudops-mlops/commit/1bba371) |
| 실제와 예시를 구분 | 서버 값은 '연결됨', 문서 값은 '예시', 없는 기능은 '미연동', 확인하지 못한 값은 '미확인' | [09c1dab](https://github.com/GitJANG961013/fraudops-mlops/commit/09c1dab) |
| 성능을 비용으로 | 재현율·정밀도를 놓친 금액과 고객 불편 비용으로 바꿔 임계값을 비교 | `/admin/errors` |
| 모델 교체는 운영 흐름으로 | 자동 평가, 담당자 승인, 자동 교체, 복구, 이력을 한 화면에서 처리 | [a55afc6](https://github.com/GitJANG961013/fraudops-mlops/commit/a55afc6) · [03b4f01](https://github.com/GitJANG961013/fraudops-mlops/commit/03b4f01) |
| 같은 결제는 한 번만 | 결과를 받지 못한 결제는 같은 Idempotency-Key로 다시 보내, 새로고침 뒤에도 중복 저장되지 않음 | `src/features/payment/usePaymentFlow.ts` |
| 시간 순서 지키기 | 학습·평가 구간을 거래일 일차로 표시하고, 원본 거래를 시간순으로 재생 | `/replay` |

## 폴더 구조

화면 설계와 구현은 백선영이 맡았고, 폴더와 파일은 신경호가 다시 나눴습니다([리팩토링 기록](../docs/refactoring-repository.md)).

```text
src/
├── main.tsx     # 시작점. CSS를 정해진 순서로 불러옴
├── App.tsx      # 로그인 전, 비밀번호 변경, 콘솔 가운데 보여 줄 화면을 고름
├── console/     # 메뉴와 주소(screens.tsx), 상단 막대, 새 알림
├── features/    # 화면별 폴더: 대시보드, 거래, 알림, 드리프트, 재학습, 모델, 비용, 결제, 재생, 상태, 로그인
├── shared/      # 여러 화면이 쓰는 표, 제목, 딱지, 날짜와 금액 표시
├── data/        # 백테스트 결과와 샘플 값
├── api/         # 요청, 반복 조회, 중복 요청 방지 키
└── styles/      # CSS
```

위쪽 폴더만 아래쪽을 씁니다. [`tests/layers.test.mjs`](tests/layers.test.mjs)가 이 방향과 쓰이지 않는 파일을 검사합니다.

- **화면 추가**: `features/`에 폴더를 만들고 [`console/screens.tsx`](src/console/screens.tsx)의 표에 한 항목을 더하면 주소와 메뉴가 함께 생깁니다.
- **상태 점검 추가**: [`features/status/checks.ts`](src/features/status/checks.ts)의 표에 한 줄을 더합니다.

## 화면 시험

```powershell
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd test
```

가짜 서버를 두고 브라우저로 34가지 사용 순서를 눌러 봅니다. 단계마다 화면 글자, HTML, 서버로 보낸 요청이 리팩토링 전 화면의 기록과 같아야 통과합니다. 화면을 일부러 바꿨으면 `node tests/make-golden.mjs dist`로 기록을 새로 만듭니다.

## 검증 기록

실제 백엔드 API에 연결해 확인한 요청·응답과 화면 캡처입니다.

- **[검증 기록](docs/evaluation/README.md)** · 단계별 요청·응답과 화면 캡처
- **[진행 현황표](docs/evaluation/frontend-requirements-status.md)** · 요구사항별 완료 여부와 근거

## 로컬 실행·빌드

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

http://localhost:5173 으로 엽니다. 빌드는 `npm.cmd run build`입니다.

서버 없이 화면만 보려면 로그인 화면의 '샘플 데이터로 둘러보기'를 누릅니다. 샘플 값은 `ml/serving/examples/`의 예시이며 실제 API 응답이 아닙니다.

## API 연결과 환경변수

| 화면 경로 | 전달되는 곳 | 인증 |
| --- | --- | --- |
| `/api` | 관리자 API | HttpOnly 세션 쿠키(1시간) |
| `/pay` | 결제 API | 개발 서버가 환경변수의 키를 붙임 |

| 환경변수 | 용도 |
| --- | --- |
| `FRAUDOPS_API_ORIGIN` | 백엔드 주소. 기본값 `http://127.0.0.1:8000` |
| `FRAUDOPS_PAY_ORIGIN` | 결제 API 주소. 지정하지 않으면 위 주소를 사용 |
| `FRAUDOPS_PG_KEY` | 결제 API 키 |
| `FRAUDOPS_EMAIL_DEMO_TOKEN` | 이메일 인증 시연 계정 토큰 |

- 키는 개발 서버에서만 읽습니다. 브라우저 코드나 `VITE_` 변수에 넣지 않습니다.
- 이 프록시는 로컬 개발용입니다.

## 미구현 및 제한 사항

- 비밀번호 변경은 화면만 있고 백엔드 API가 없습니다.
- 드리프트의 '운영 감시 결과'는 API에 연결했고, 서버에서 감시 DAG가 한 번 이상 성공해야 값이 표시됩니다.
- 재학습 실행과 모델 교체는 서버에 Airflow, MLflow, 모델 전환 작업자가 설정되어 있어야 동작합니다.
- 관리자 API가 주지 않는 금액·생성 시각은 표시하지 않습니다.
