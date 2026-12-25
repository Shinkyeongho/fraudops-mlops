/** 시나리오에 쓰는 가짜 서버. 값은 화면 확인용으로 지어낸 것이며 실제 거래나 모델 결과가 아니다. */
const minutes = count => new Date(Date.parse('2026-12-24T01:00:00Z') + count * 60000).toISOString();

export function transaction(id, changes = {}) {
  return {
    transaction_id: id,
    risk_score: 12.4,
    status: 'PROCEED',
    reason: 'LOW_RISK',
    model_version: '2',
    policy_version: 'v1-51-71-81',
    authentication: null,
    review_reasons: [],
    review_model_version: null,
    review_detected_at: null,
    label_status: 'pending',
    is_fraud: null,
    labeled_at: null,
    ...changes,
  };
}
const otp = (status, attempt = 1) => ({ method: 'EMAIL_OTP', status, attempt, expires_at: minutes(6) });
export const transactions = [
  transaction(130, { risk_score: 93.2, status: 'BLOCKED', reason: 'HIGH_RISK' }),
  transaction(129, {
    risk_score: 75,
    status: 'AUTH_REQUIRED',
    reason: 'EMAIL_OTP_REQUIRED',
    authentication: otp('PENDING'),
  }),
  transaction(128, { risk_score: 60.9, reason: 'RISK_SIGNAL' }),
  transaction(127, {
    risk_score: 80.99,
    status: 'BLOCKED',
    reason: 'EMAIL_OTP_FAILED',
    authentication: otp('FAILED', 2),
  }),
  transaction(126, {
    risk_score: null,
    status: 'HELD',
    reason: 'MODEL_BUSY',
    model_version: null,
    policy_version: null,
  }),
  transaction(125, { risk_score: 72, reason: 'EMAIL_OTP_VERIFIED', authentication: otp('VERIFIED') }),
  transaction(124, {
    risk_score: 71,
    status: 'AUTH_RETRY_AVAILABLE',
    reason: 'PASS_RETRY',
    authentication: { ...otp('EXPIRED'), method: 'PASS_MOCK' },
  }),
  ...Array.from({ length: 18 }, (_, i) => transaction(123 - i, { risk_score: i * 2.5 })),
];
export const reviewed = [
  transaction(118, {
    review_reasons: ['NEW_CATEGORY:id_31=chrome 99', 'NEW_CATEGORY:card1=77'],
    review_model_version: '2',
    review_detected_at: minutes(-90),
    label_status: 'confirmed',
    is_fraud: true,
    labeled_at: minutes(-30),
  }),
  transaction(117, { review_reasons: ['NEW_CATEGORY:M4=M9'], label_status: 'confirmed', is_fraud: false }),
  transaction(116, { review_reasons: ['OTHER'], label_status: 'pending' }),
  transaction(115, { review_reasons: [], label_status: undefined }),
];
const alert = (id, transaction_id, reason, read_at = null) => ({
  alert_id: id,
  transaction_id,
  risk_score: 93.2,
  status: 'BLOCKED',
  reason,
  created_at: minutes(-id),
  read_at,
});
const alerts = () => [
  alert(9, 130, 'HIGH_RISK'),
  alert(8, 127, 'EMAIL_OTP_FAILED'),
  alert(7, 101, 'HIGH_RISK'),
  alert(6, 100, 'EMAIL_OTP_EXPIRED'),
  alert(5, 99, 'HIGH_RISK', minutes(-2)),
];

const counts = (fraud, amount, blocked, passes, recall, matrix = { tn: 940, fp: blocked, fn: fraud, tp: 40 }) => ({
  fraud_below_auth: fraud,
  fraud_below_auth_amount: amount,
  normal_blocked: blocked,
  pass_requests: passes,
  confusion_matrices: { at_auth: { ...matrix, tp: 45 }, at_block: matrix },
  metrics: { pr_auc: 0.52, at_block: { recall, precision: 0.8 } },
});
const checks = passed => [
  { name: 'PR-AUC +0.005 이상', actual: '+0.0700', passed: true },
  { name: '81점+ Recall 유지', actual: '-0.0100', passed },
];
export const run = (key, changes = {}) => ({
  key,
  request_id: `request-${key}`,
  dag_run_id: `manual__${key}`,
  state: 'success',
  reason: '새 패턴 거래 확인',
  as_of_time: minutes(-300),
  ...changes,
});
export const comparison = {
  state: 'completed',
  reason: 'candidate_recommended',
  recommended_candidate: 'lightgbm',
  score_policy: { policy_version: 'v1-51-71-81', signal: 51, auth: 71, block: 81 },
  comparison_context: {
    evaluation_start: '2026-11-01T00:00:00+09:00',
    evaluation_end: '2026-12-01T00:00:00+09:00',
    data_source: 'mysql',
  },
  comparison: {
    evaluation_rows: 1000,
    evaluation_fraud: 50,
    reference_version: '1',
    reference: counts(1334, '261764.31', 170, 147, 0.369),
    selected: 'lightgbm',
    decision: 'approve',
    candidates: {
      lightgbm: {
        pr_auc: 0.607,
        selection_ap: 0.686,
        checks: checks(true),
        policy_counts: counts(1210, '249033', 136, 117, 0.424),
      },
      xgboost: {
        pr_auc: 0.595,
        selection_ap: 0.675,
        checks: checks(false),
        policy_counts: counts(1203, null, 152, undefined, 0.426, null),
      },
    },
  },
};
export const oldComparison = {
  state: 'completed',
  reason: 'candidate_recommended',
  comparison: {
    reference: {
      fraud_below_71: 3,
      fraud_below_71_amount: '1200.5',
      normal_blocked: 2,
      confusion_matrices: { at_71: { tn: 9, fp: 1, fn: 3, tp: 7 }, at_81: { tn: 10, fp: 0, fn: 10, tp: 0 } },
    },
    candidate: { metrics: { pr_auc: 0.4 } },
    decision: 'keep_champion',
  },
};
export const model = (registry = '2', serving = registry, challenger = null) => ({
  model_name: 'fraud-model',
  registry_version: registry,
  challenger_version: challenger,
  serving: serving && {
    instance: 'backend-7d9',
    version: serving,
    algorithm: 'LightGBM',
    feature_count: 470,
    trained_at: '2026-12-20T03:00:00Z',
    validation_ap: 0.6663,
    validation_period: '102~130',
  },
});
export const transition = (id, changes = {}) => ({
  id,
  action: 'promote',
  state: 'applied',
  requested_by: 'fraudops',
  reason: '교체 조건 통과',
  expected_version: '1',
  requested_version: '2',
  previous_version: '1',
  target_version: '2',
  requested_at: minutes(-60),
  finished_at: minutes(-55),
  error: null,
  ...changes,
});
const span = (start, end, rows) => ({ start: `2026-${start}T00:00:00+09:00`, end: `2026-${end}T00:00:00+09:00`, rows });
export const drift = (states = ['drifted', 'stable', 'insufficient_data']) => ({
  status: 'available',
  latest_run: { dag_run_id: 'scheduled__7', state: 'running' },
  report_run_id: 'scheduled__6',
  report: {
    model_version: '2',
    baseline: span('11-01', '12-01', 88957),
    current: span('12-10', '12-17', 18589),
    distribution: [
      { field: 'card1', method: 'psi', value: 0.31, threshold: 0.25, state: states[0] },
      { field: 'risk_score', method: 'psi', value: 0.0113, threshold: 0.25, state: states[1] },
      { field: 'transaction_amount', method: 'psi', value: null, threshold: null, state: states[2] },
    ],
    recall_trend: [
      {
        window: span('11-01', '11-08', 4200),
        confirmed_rows: 4100,
        confirmed_fraud: 130,
        recall_at_71: 0.41,
        recall_at_81: 0.369,
        state: 'available',
      },
      {
        window: span('12-10', '12-17', 18589),
        confirmed_rows: 0,
        confirmed_fraud: 0,
        recall_at_71: null,
        recall_at_81: null,
        state: 'label_pending',
      },
    ],
  },
});

/** 기본 응답. 시나리오는 필요한 것만 바꾼다. 값이 함수면 요청을 받아 응답을 만든다. */
function defaults(state) {
  const unread = () => state.alerts.filter(item => !item.read_at);
  const page = (items, query, id) => {
    const before = Number(query.get('before_id')) || Infinity,
      limit = Number(query.get('limit')) || 25,
      rest = items.filter(item => item[id] < before);
    return { body: { items: rest.slice(0, limit), next_before_id: rest.length > limit ? rest[limit - 1][id] : null } };
  };
  return {
    'GET /api/admin/me': () => (state.user ? { body: state.user } : { status: 401, body: {} }),
    'POST /api/admin/login': ({ body }) => {
      if (body.password !== 'right') return { status: 401, body: {} };
      state.user = { username: body.username };
      return { body: state.user };
    },
    'POST /api/admin/logout': () => {
      state.user = null;
      return { status: 204 };
    },
    'GET /api/health': { body: { status: 'ok' } },
    'GET /api/health/ready': { body: { status: 'ready' } },
    'GET /api/admin/dashboard': () => ({
      body: {
        risk_detected_count: 1234,
        high_risk_blocked_count: 12,
        confirmed_fraud_count: 3,
        unread_alert_count: unread().length,
      },
    }),
    'GET /api/admin/transactions': ({ query }) =>
      page(query.get('review_only') ? state.reviewed : state.transactions, query, 'transaction_id'),
    'GET /api/admin/transactions/*': ({ path }) => {
      const found = [...state.reviewed, ...state.transactions].find(item => path.endsWith(`/${item.transaction_id}`));
      return found ? { body: found } : { status: 404, body: {} };
    },
    'GET /api/admin/alerts': ({ query }) =>
      page(query.get('unread_only') === 'true' ? unread() : state.alerts, query, 'alert_id'),
    'POST /api/admin/alerts/*': ({ path }) => {
      state.alerts.find(item => path.includes(`/${item.alert_id}/`)).read_at = minutes(1);
      return { status: 204 };
    },
    'GET /api/admin/retraining/requests': () => ({ body: { items: state.runs.map(({ result, ...item }) => item) } }),
    'GET /api/admin/retraining/requests/*': ({ path }) => {
      const found = state.runs.find(item => path.endsWith(`/${item.key}`));
      return found ? { body: found } : { status: 502, body: {} };
    },
    'POST /api/admin/retraining/requests': ({ body }) => {
      const added = run('new', { state: 'queued', reason: body.reason });
      state.runs.unshift(added);
      return { status: 202, body: added };
    },
    'GET /api/admin/models/current': () => ({ body: state.model }),
    'GET /api/admin/models/transitions': () => ({ body: { enabled: state.rollout, items: state.transitions } }),
    'POST /api/admin/models/transitions': ({ body }) => {
      const added = transition('new', {
        state: 'queued',
        action: body.action,
        reason: body.reason,
        expected_version: body.expected_version,
        requested_version: body.target_version ?? null,
        previous_version: null,
        target_version: null,
        finished_at: null,
      });
      state.transitions.unshift(added);
      return { status: 202, body: added };
    },
    'GET /api/admin/monitoring/drift': () => ({ body: state.drift }),
  };
}

export function server(changes = {}, answers = {}) {
  const state = {
    user: { username: 'fraudops' },
    transactions,
    reviewed,
    alerts: alerts(),
    runs: [run('a', { result: comparison })],
    model: model(),
    rollout: true,
    transitions: [],
    drift: drift(),
    ...changes,
  };
  const normal = { ...defaults(state), ...answers },
    table = { ...normal },
    held = [];
  const find = (method, path) =>
    table[`${method} ${path}`] ??
    Object.entries(table).find(([key]) => key.endsWith('*') && `${method} ${path}`.startsWith(key.slice(0, -1)))?.[1];
  return {
    state,
    held,
    /** 응답을 바꾼다. 값이 없으면 처음 응답으로 되돌리고, 'hold'면 release()를 부를 때까지 응답하지 않는다. */
    set(key, value = normal[key]) {
      if (value === undefined) delete table[key];
      else table[key] = value;
    },
    release() {
      held.splice(0).forEach(done => done());
    },
    async answer(request) {
      const found = find(request.method, request.path);
      if (found === 'hold') {
        await new Promise(done => held.push(done));
        return normal[`${request.method} ${request.path}`];
      }
      return typeof found === 'function' ? found(request, state) : found;
    },
  };
}
