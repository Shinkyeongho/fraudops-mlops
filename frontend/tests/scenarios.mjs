/** 화면을 여는 주소와 누르는 순서. 화면 코드의 이름은 쓰지 않고, 사용자가 보는 글자로만 찾는다. */
import {
  comparison,
  drift,
  model,
  oldComparison,
  run,
  server,
  transaction,
  transactions,
  transition,
} from './mock-server.mjs';

const click =
  (name, options = {}) =>
  page =>
    page
      .getByRole(options.role ?? 'button', { name, exact: options.exact ?? false })
      .nth(options.nth ?? 0)
      .click();
const link = (name, nth = 0) => click(name, { role: 'link', nth });
const wait = seconds => page => page.advance(seconds);
const fill = (label, value) => page => page.getByLabel(label).first().fill(value);
const choose = (label, value) => page => page.getByLabel(label).first().selectOption(value);
const then =
  (...steps) =>
  async (page, api) => {
    for (const step of steps) await step(page, api);
  };
const answer = (key, value) => (_, api) => api.set(key, value);
const failure = (status, detail) => ({ status, body: { detail } });

const login = then(fill('아이디', 'fraudops'), fill('비밀번호', 'right'), click('로그인'));
const demo = (path, steps, name = path) => ({
  name: `샘플 ${name}`,
  path: '/admin/login',
  server: () => server({ user: null }),
  steps: { '샘플로 들어가기': click('샘플 데이터로 둘러보기'), ...steps },
});

const pages = [
  {
    name: '로그인',
    path: '/admin/transactions',
    server: () => server({ user: null }),
    steps: {
      '틀린 비밀번호': then(fill('아이디', 'fraudops'), fill('비밀번호', 'wrong'), click('로그인')),
      로그인: login,
      로그아웃: click('로그아웃'),
    },
  },
  { name: '세션 확인 실패', path: '/admin', server: () => server({}, { 'GET /api/admin/me': failure(503) }) },
  {
    name: '세션 만료',
    path: '/admin',
    server: () => server(),
    steps: {
      '만료된 뒤 조회': then(answer('GET /api/admin/transactions', failure(401)), link('거래 내역')),
    },
  },
  {
    name: '로그아웃 실패',
    path: '/admin/drift',
    server: () => server({}, { 'POST /api/admin/logout': failure(500) }),
    steps: { 로그아웃: click('로그아웃'), '오류 닫기': click('오류 닫기') },
  },
  {
    name: '비밀번호 변경',
    path: '/admin',
    server: () =>
      server(
        { user: { username: 'new', password_change_required: true } },
        { 'POST /api/admin/auth/password': failure(422) },
      ),
    steps: {
      '확인 불일치': then(
        fill('현재 비밀번호', 'a'),
        page => page.getByLabel('새 비밀번호', { exact: true }).fill('b'),
        fill('새 비밀번호 확인', 'c'),
        click('변경 후 계속'),
      ),
      '서버 거절': then(fill('새 비밀번호 확인', 'b'), click('변경 후 계속')),
      변경: then(answer('POST /api/admin/auth/password', { status: 204 }), click('변경 후 계속')),
    },
  },
  { name: '없는 주소', path: '/nowhere', server: () => server() },
  {
    name: '대시보드',
    path: '/admin',
    server: () => server(),
    steps: {
      '20초 뒤 새 거래': then((_, api) => {
        api.state.transactions = [
          transaction(131, { risk_score: 88, status: 'BLOCKED', reason: 'HIGH_RISK' }),
          ...transactions,
        ];
      }, wait(20)),
      '5초 뒤 조용해짐': wait(5),
      '날짜 바꾸기': fill('조회 날짜', '2026-12-20'),
      '조회 실패': then(answer('GET /api/admin/dashboard', failure(503)), click('새로고침')),
      '탭으로 돌아옴': then(answer('GET /api/admin/dashboard', failure(500)), page =>
        page.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))),
      ),
      '비용 가정 열기': click('비용 가정 설정'),
      '비용 다시 계산': then(
        fill('정상 차단 · 이탈과 상담 ($/건)', '80'),
        fill('차단 금액 비례 비용 (%)', '10'),
        fill('두 모델 공통 정상 차단 평균액 가정 ($)', '120'),
        click('비용 다시 계산'),
      ),
      '성능·비용 화면에도 적용': link('성능·비용 상세 분석'),
      '가정값 초기화': then(click('비용 분석'), click('가정값 초기화')),
    },
  },
  {
    name: '대시보드 빈 목록',
    path: '/admin',
    server: () =>
      server(
        {
          transactions: [],
          reviewed: [],
          alerts: [],
          drift: { status: 'awaiting_result', latest_run: null, report_run_id: null, report: null },
        },
        { 'GET /pipeline.json': failure(500) },
      ),
    steps: {
      '자료 갱신': then(
        answer('GET /pipeline.json', {
          body: {
            dataset: { kind: 'live', source: 's', tool: 't' },
            model: { kind: 'example', source: 's', tool: 't', version: 'v2', features: 10, validationAP: 0.5 },
            retraining: { kind: 'backtest', source: 's', tool: 't', runs: 0, passed: 0 },
            deployment: { kind: 'backtest', source: 's', tool: 't', version: 'v3', status: '배포됨' },
            monitor: { kind: 'backtest', source: 's', tool: 't', threshold: 81, recallBefore: 30, recallAfter: 40.5 },
            registry: 3,
          },
        }),
        click('자료 갱신'),
      ),
      '배열 응답': then(answer('GET /pipeline.json', { body: [] }), wait(30)),
    },
  },
  {
    name: '거래 내역',
    path: '/admin/transactions',
    server: () =>
      server({ transactions: [...transactions, ...Array.from({ length: 30 }, (_, i) => transaction(90 - i))] }),
    steps: {
      '20초 뒤 자동 갱신': wait(20),
      '다음 거래': click('다음 거래 불러오기'),
      '펼친 뒤 갱신 멈춤': wait(20),
      '새 패턴 검토 대상': click('새 패턴 검토 대상'),
      '전체 거래': click('전체 거래'),
      '줄 눌러 상세 보기': page =>
        page.getByText('이메일 인증번호 5회').or(page.getByText('인증번호 5회 틀림')).first().click(),
      목록으로: link('← 거래 목록'),
    },
  },
  {
    name: '거래 내역 오류',
    path: '/admin/transactions',
    server: () => server({}, { 'GET /api/admin/transactions': failure(503) }),
    steps: {
      '연결 끊김': then(answer('GET /api/admin/transactions', 'offline'), click('재시도')),
      '재시도 성공': then(
        answer('GET /api/admin/transactions', { body: { items: [], next_before_id: null } }),
        click('재시도'),
      ),
    },
  },
  {
    name: '거래 상세',
    path: '/admin/transactions/118',
    server: () => server(),
    steps: { '인증이 있는 거래': then(link('← 거래 목록'), link('거래 127 상세')), '알림 읽음': click('읽음 처리') },
  },
  { name: '거래 상세 없음', path: '/admin/transactions/999', server: () => server() },
  {
    name: '고위험 알림',
    path: '/admin/alerts',
    server: () =>
      server({
        alerts: Array.from({ length: 30 }, (_, i) => ({
          alert_id: 60 - i,
          transaction_id: 200 - i,
          risk_score: 81 + (i % 9),
          status: 'BLOCKED',
          reason: i % 3 ? 'HIGH_RISK' : 'EMAIL_OTP_FAILED',
          created_at: '2026-12-24T00:00:00Z',
          read_at: i % 4 ? null : '2026-12-24T00:30:00Z',
        })),
      }),
    steps: {
      '읽음 처리': click('읽음 처리'),
      '전체 알림': click('전체 알림'),
      미확인으로: click('미확인', { exact: true }),
      '다시 전체': click('전체 알림'),
      '다음 알림': click('다음 알림 불러오기'),
      '20초 뒤': wait(20),
      새로고침: click('새로고침'),
      '읽음 실패': then(answer('POST /api/admin/alerts/*', failure(403)), click('읽음 처리', { nth: 1 })),
      '알림 눌러 상세 보기': link('거래 #199'),
    },
  },
  {
    name: '알림 없음',
    path: '/admin/alerts',
    server: () => server({ alerts: [] }, { 'GET /api/admin/alerts': failure(500) }),
    steps: { 복구: then(answer('GET /api/admin/alerts', { body: { items: [], next_before_id: null } }), wait(20)) },
  },
  {
    name: '재학습 요청',
    path: '/admin/review',
    server: () =>
      server({
        runs: [
          run('a', { result: comparison }),
          run('b', {
            result: { state: 'skipped', reason: 'skipped_insufficient_labels', missing: { new_confirmed: 12 } },
          }),
          run('c', { state: 'failed' }),
          run('d', { state: 'running' }),
          run('e', { result: oldComparison }),
          run('f', { result: { state: 'completed', reason: '기타' } }),
        ],
      }),
    steps: {
      '거래 고르기': then(
        page => page.getByLabel('거래 118 선택').check(),
        page => page.getByLabel('거래 117 선택').check(),
        fill('요청 사유', '새 브라우저 값 확인'),
      ),
      '하나 빼기': page => page.getByLabel('거래 117 선택').uncheck(),
      'Airflow 꺼짐': then(answer('POST /api/admin/retraining/requests', failure(503)), click('재학습 요청')),
      '확정 상태 바뀜': then(answer('POST /api/admin/retraining/requests', failure(422)), click('재학습 요청')),
      '기타 오류': then(answer('POST /api/admin/retraining/requests', failure(500)), click('재학습 요청')),
      접수: then(
        answer('POST /api/admin/retraining/requests', { status: 202, body: run('new', { state: 'queued' }) }),
        click('재학습 요청'),
      ),
      '비교 결과 보기': click('결과 보기', { nth: 0 }),
      '생략된 결과 보기': click('결과 보기', { nth: 1 }),
      '실패한 결과 보기': click('결과 보기', { nth: 2 }),
      '예전 형식 결과 보기': click('결과 보기', { nth: 3 }),
      '다른 사유': click('결과 보기', { nth: 4 }),
      '결과 조회 실패': then(answer('GET /api/admin/retraining/requests/*', failure(502)), click('결과 보기')),
      '이력 조회 실패': then(answer('GET /api/admin/retraining/requests', failure(502)), wait(10)),
      '검토에서 상세로': page => page.getByText('처음 보는 브라우저 값').first().click(),
      '검토로 돌아가기': link('← 재학습 검토'),
    },
  },
  {
    name: '모델 관리',
    path: '/admin/models',
    server: () =>
      server(
        {
          runs: [run('x'), run('a', { result: comparison })],
          model: model('2', '2', '3'),
          transitions: [
            transition('1'),
            transition('2', {
              action: 'rollback',
              requested_version: null,
              target_version: '1',
              previous_version: '2',
              state: 'failed',
              error: 'rollout_timeout',
            }),
            transition('3', { state: 'rejected', error: 'other', finished_at: null }),
            transition('4', { action: 'rollback', requested_version: null, target_version: null, state: '?' }),
          ],
        },
        { 'GET /api/admin/retraining/requests/x': failure(502) },
      ),
    steps: {
      '71점 기준': choose('판정 기준', 'auth'),
      '혼동행렬 71점': click('71점 추가 인증 이상'),
      'XGBoost 고르기': page => page.getByLabel('XGBoost 튜닝').check(),
      '승격 창': click('승격 승인 요청'),
      '사유 입력': fill('승인 사유 (필수)', '교체 조건 통과'),
      '확인 체크': page => page.getByLabel('되돌리기(복구) 방법을 확인했습니다').check(),
      '서버 거절': then(answer('POST /api/admin/models/transitions', failure(409)), click('승인', { exact: true })),
      접수: then(
        answer('POST /api/admin/models/transitions', {
          status: 202,
          body: transition('5', {
            state: 'queued',
            requested_version: '3',
            target_version: null,
            previous_version: null,
            expected_version: '2',
          }),
        }),
        click('승인', { exact: true }),
      ),
      '처리 중에 복구 창': click('이전 버전으로 복구'),
      취소: click('취소'),
      '이력 조회 실패': then(answer('GET /api/admin/models/transitions', failure(502)), wait(5)),
      '선정 근거': link('선정 근거'),
      '모델 고르기': click('PyTorch MLP'),
      'v1 고르기': click('LightGBM v1'),
      '비용 가정': then(choose('미탐 손실률', '75'), choose('정상 차단 1건', '100'), choose('추가 인증 1건', '0.5')),
      '12단계 펼치기': page => page.getByText('모델 선정 12단계').click(),
    },
  },
  {
    name: '모델 복구',
    path: '/admin/models',
    server: () => server({ runs: [], transitions: [transition('1')] }),
    steps: {
      '복구 창': click('이전 버전으로 복구'),
      '복구 요청': then(fill('복구 사유 (필수)', '오탐 증가'), click('복구 요청')),
      '승격 창 버전 확인': then(
        click('승격 승인 요청'),
        fill('승인 사유 (필수)', '확인'),
        fill('후보 Registry 버전 (@challenger)', 'x'),
      ),
      '같은 버전': fill('후보 Registry 버전 (@challenger)', '2'),
    },
  },
  {
    name: '모델 복구 대상 없음',
    path: '/admin/models',
    server: () => server({ runs: [] }),
    steps: {
      '복구 창': click('이전 버전으로 복구'),
      '운영 버전 모름': then((_, api) => {
        api.state.model = model(null, '2');
      }, wait(30)),
    },
  },
  {
    name: '모델 버전 불일치',
    path: '/admin/models',
    server: () => server({ runs: [run('c', { state: 'failed' })], model: model('2', '1'), transitions: [] }),
    steps: { '승격 창': click('승격 승인 요청') },
  },
  {
    name: '모델 전환 꺼짐',
    path: '/admin/models',
    server: () =>
      server({ rollout: false, model: model(null, null) }, { 'GET /api/admin/retraining/requests': failure(502) }),
    steps: {
      '승격 창': click('승격 승인 요청'),
      '모델 조회 실패': then(answer('GET /api/admin/models/current', failure(502)), wait(30)),
    },
  },
  {
    name: '성능·비용 분석',
    path: '/admin/errors',
    server: () => server(),
    steps: {
      '결제 당시': click('일차 · 결제 당시'),
      '정답 확인': click('일차 · 정답 확인'),
      '정상 차단 사례': click('#3551698'),
      '놓친 사례': click('#3550264'),
      '오류 거래 7건': click('오류 거래 7건 보기'),
      오탐만: click('오탐', { exact: true }),
      개선만: click('개선', { exact: true }),
      '줄 고르기': then(click('전체', { exact: true }), page => page.getByText('$2,680.00').click()),
      혼동행렬: click('혼동행렬'),
      '30점': click('30점'),
      '임계값 비교': click('임계값 비교'),
      '10점': click('10점', { exact: true }),
      '표에서 고르기': page => page.getByText('$268,604').first().click(),
      '라벨 지연': click('라벨 지연'),
      '비용 분석': click('비용 분석'),
      '비용 0원': then(
        fill('정상 차단 · 이탈과 상담 ($/건)', '0'),
        fill('추가 인증 ($/회)', '0'),
        fill('미회수 손실률 (%)', '0'),
        click('비용 다시 계산'),
      ),
      '사례 분석': click('사례 분석'),
    },
  },
  {
    name: '성능·비용 분석 비교 없음',
    path: '/admin/errors',
    server: () => server({ runs: [run('x')] }, { 'GET /api/admin/retraining/requests/x': failure(502) }),
  },
  {
    name: '드리프트',
    path: '/admin/drift',
    server: () => server(),
    steps: Object.fromEntries(
      [
        [404, 'API 없음'],
        [503, 'Airflow 꺼짐'],
        [502, '형식 오류'],
        [500, '기타 오류'],
      ].map(([status, name]) => [name, then(answer('GET /api/admin/monitoring/drift', failure(status)), wait(60))]),
    ),
  },
  {
    name: '드리프트 결과 전',
    path: '/admin/drift',
    server: () =>
      server({
        drift: {
          status: 'awaiting_result',
          latest_run: { dag_run_id: 'manual__1', state: 'failed' },
          report_run_id: null,
          report: null,
        },
      }),
    steps: {
      '실행 기록 없음': then((_, api) => {
        api.state.drift = { status: 'awaiting_result', latest_run: null, report_run_id: null, report: null };
      }, wait(60)),
      '모두 기준 이내': then((_, api) => {
        api.state.drift = drift(['stable', 'stable', 'stable']);
      }, wait(60)),
      '대시보드 감시 칸': link('대시보드'),
      '모두 판정 보류': then((_, api) => {
        api.state.drift = drift(Array(3).fill('insufficient_data'));
      }, wait(60)),
    },
  },
  {
    name: '시스템 상태',
    path: '/admin/connections',
    server: () => server({ transactions: [] }),
    steps: {
      'API 보기': page => page.getByText('API 보기').click(),
      중단: then(
        answer('GET /api/health', { body: { status: 'bad' } }),
        answer('GET /api/health/ready', failure(503)),
        answer('GET /api/admin/dashboard', 'offline'),
        wait(30),
      ),
      '중단이 이어짐': wait(90),
      '느린 응답': then(
        answer('GET /api/health/ready', 'hold'),
        answer('GET /api/health', undefined),
        answer('GET /api/admin/dashboard', undefined),
        click('다시 확인'),
      ),
      '응답 도착': async (page, api) => {
        await page.clock.runFor(2500);
        api.set('GET /api/health/ready', { body: {} });
        api.set('GET /api/health', { body: { status: 'ok' } });
        api.release();
      },
      복구: wait(30),
    },
  },
  {
    name: '시스템 복구 알림',
    path: '/admin/drift',
    server: () => server({}, { 'GET /api/health': failure(503) }),
    steps: { 복구됨: then(answer('GET /api/health', { body: { status: 'ok' } }), wait(30)), '다음 확인': wait(30) },
  },
  {
    name: '모의 결제 (이메일)',
    path: '/payment',
    server: () => payments({ method: 'EMAIL_OTP' }),
    steps: {
      '75점 결제': click('결제 요청'),
      '번호 보내기 실패': then(answer('POST /pay/transactions/7/email/send', failure(503)), click('인증번호 보내기')),
      '번호 보내기': then(answer('POST /pay/transactions/7/email/send', undefined), click('인증번호 보내기')),
      '숫자만 입력': fill('인증번호', '12a345'),
      '틀린 번호': then(
        answer(
          'POST /pay/transactions/7/email/verify',
          failure(422, { code: 'INVALID_EMAIL_OTP', attempts_remaining: 4 }),
        ),
        fill('인증번호', '123456'),
        click('확인', { exact: true }),
      ),
      '시간 종료': wait(300),
      '다시 보내기': click('인증번호 다시 보내기'),
      '맞는 번호': then(
        answer('POST /pay/transactions/7/email/verify', undefined),
        fill('인증번호', '012345'),
        click('확인', { exact: true }),
      ),
      새로고침: page => page.reload(),
      '81점 결제': then(click('81', { exact: true }), click('결제 요청')),
    },
  },
  {
    name: '모의 결제 (모의 인증)',
    path: '/payment',
    server: () => payments({ method: 'PASS_MOCK' }),
    steps: {
      '71점 결제': then(fill('금액 (USD)', '71'), click('결제 요청')),
      '인증 성공': click('인증 성공 (모의)'),
      '인증 실패': then(click('75', { exact: true }), click('결제 요청'), click('인증 실패 (모의)')),
      '이미 바뀐 거래': then(
        click('결제 요청'),
        answer('POST /pay/demo/pass/*', failure(409)),
        click('인증 불가 (모의)'),
      ),
    },
  },
  {
    name: '모의 결제 오류',
    path: '/payment',
    server: () => payments({ method: 'EMAIL_OTP', first: 'offline' }),
    steps: {
      '응답 끊김': click('결제 요청'),
      '같은 금액 다시': click('결제 요청'),
      거절: then(answer('POST /pay/transactions', failure(422, '금액을 확인하세요')), click('결제 요청')),
      '거절 뒤 정상 진행': then(
        answer('POST /pay/transactions', undefined),
        click('30', { exact: true }),
        click('결제 요청'),
      ),
      '낮은 위험 신호': then(click('60', { exact: true }), click('결제 요청')),
    },
  },
  {
    name: '거래 재생',
    path: '/replay',
    server: () => replay(),
    steps: {
      '3초 재생': wait(3),
      일시정지: click('일시정지', { exact: true }),
      '전체 보기': click('전체 보기'),
      '라벨 공개 전': click('라벨 공개 전'),
      '끝에서 다시 재생': then(
        page => page.getByLabel('반복').uncheck(),
        choose('재생 속도', '24'),
        click('재생', { exact: true }),
      ),
      '막대 누르기': page => page.locator('.rp-bars button').first().click(),
      '정답 대조': click('정답 대조'),
      '보내기 시작': then(choose('시연용 사기 섞기', '5'), click('보내기 시작')),
      '7초 보내기': wait(7),
      '간격 바꾸기': choose('보내는 간격', '200'),
      멈춤: click('멈춤'),
      '서버 오류': then(
        answer('POST /pay/transactions', failure(503, '모델 이용 불가')),
        click('이어서 보내기'),
        wait(1),
      ),
    },
  },
  {
    name: '거래 재생 원본 없음',
    path: '/replay',
    server: () => server({}, { 'GET /replay-rows': failure(404, '원본 CSV가 없습니다') }),
  },
  {
    name: '테마',
    path: '/admin',
    server: () => server(),
    steps: {
      다크: click('다크'),
      '드리프트 (다크)': link('드리프트'),
      '성능·비용 (다크)': link('성능·비용 분석'),
      라이트: click('라이트'),
    },
  },
  demo('화면', {
    '거래 내역': link('거래 내역'),
    '거래 상세': link('거래 3343244 상세'),
    '알림 읽음': click('읽음 처리'),
    '고위험 알림': link('고위험 알림'),
    '전체 알림': click('전체 알림'),
    드리프트: link('드리프트'),
    '재학습 검토': link('재학습 검토'),
    '시스템 상태': link('시스템 상태'),
    '모의 결제': link('모의 결제'),
    로그아웃: click('로그아웃'),
  }),
  demo('모델', {
    '모델 관리': link('모델 관리'),
    '승격 창': click('승격 승인 요청'),
    '선정 근거': link('선정 근거'),
    '성능·비용 분석': link('성능·비용 분석'),
  }),
];

/** 결제 서버: 금액이 곧 점수다. 인증 단계는 거래 하나의 상태로 흉내 낸다. */
function payments({ method, first }) {
  let id = 6,
    attempt = 1,
    current = null,
    dropped = false;
  const expires = ['2026-12-24T01:05:00Z', '2026-12-24T01:12:00Z'];
  const result = (
    status,
    reason,
    auth = current.authentication && {
      ...current.authentication,
      status: status === 'PROCEED' ? 'VERIFIED' : status === 'BLOCKED' ? 'FAILED' : 'PENDING',
    },
  ) => {
    current = { ...current, status, reason, authentication: auth };
    return { body: current };
  };
  const auth = () => ({
    method,
    status: 'PENDING',
    attempt,
    expires_at: expires[attempt - 1],
    challenge_id: `challenge-${attempt}`,
    email_hint: 's***@example.com',
  });
  return server(
    { user: null },
    {
      'POST /pay/transactions': ({ body }) => {
        if (first === 'offline' && !dropped) {
          dropped = true;
          return 'offline';
        }
        attempt = 1;
        current = { transaction_id: ++id, risk_score: body.amount, model_version: 'demo', policy_version: 'v1' };
        if (body.amount >= 81) return result('BLOCKED', 'HIGH_RISK', null);
        if (body.amount >= 71)
          return result('AUTH_REQUIRED', method === 'EMAIL_OTP' ? 'EMAIL_OTP_REQUIRED' : 'PASS_REQUIRED', auth());
        return result('PROCEED', body.amount >= 51 ? 'RISK_SIGNAL' : 'LOW_RISK', null);
      },
      'GET /pay/transactions/7': () =>
        method === 'EMAIL_OTP' && current.status === 'AUTH_REQUIRED'
          ? result('AUTH_RETRY_AVAILABLE', 'EMAIL_OTP_RETRY')
          : { body: current },
      'GET /pay/transactions/*': () => ({ body: current }),
      'POST /pay/transactions/7/email/send': () => ({ body: current }),
      'POST /pay/transactions/7/email/retry': () => {
        attempt = 2;
        return result('AUTH_REQUIRED', 'EMAIL_OTP_REQUIRED', auth());
      },
      'POST /pay/transactions/7/email/verify': () => result('PROCEED', 'EMAIL_OTP_VERIFIED'),
      'POST /pay/demo/pass/*': ({ body }) => {
        result(
          ...{
            verified: ['PROCEED', 'PASS_VERIFIED'],
            failed: ['BLOCKED', 'PASS_FAILED'],
            unavailable: ['HELD', 'PASS_UNAVAILABLE'],
          }[body.result],
        );
        return { status: 200, body: {} };
      },
    },
  );
}

/** 원본 거래 130건을 주는 재생 서버 */
function replay() {
  const row = (id, label) => ({
    source_id: 3400000 + id,
    day: 131,
    amount: 10 + (id % 90),
    label,
    features: { TransactionDT: 131 * 86400 + id },
  });
  const rows = Array.from({ length: 130 }, (_, i) => row(i, i % 13 === 2 ? 1 : 0)),
    fraud = Array.from({ length: 12 }, (_, i) => row(500 + i, 1));
  let id = 300;
  return server(
    {},
    {
      'GET /replay-rows': ({ query }) => {
        const all = query.get('only') ? fraud : rows,
          from = Number(query.get('offset'));
        return { body: { total: all.length, fraud: 10, items: all.slice(from, from + Number(query.get('limit'))) } };
      },
      'POST /pay/transactions': ({ body }) => ({
        body: {
          transaction_id: ++id,
          status: body.amount > 14 ? 'BLOCKED' : body.amount > 12 ? 'AUTH_REQUIRED' : 'PROCEED',
          risk_score: body.amount,
          model_version: body.amount === 13 ? 'demo' : '2',
        },
      }),
    },
  );
}

export default pages;
