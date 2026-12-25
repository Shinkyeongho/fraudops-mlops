export const stages = {
  dataset: '데이터',
  model: '모델',
  registry: '기록',
  serving: '서빙',
  monitor: '감시',
  retraining: '재학습',
  deployment: '배포',
} as const;
export type Stage = keyof typeof stages;
export type Metric = {
  tool: string;
  value: string;
  note: string;
  source: string;
  kind: 'example' | 'backtest' | 'live' | 'pending' | 'unknown';
  state: 'ok' | 'warn' | 'idle' | 'down';
};

// Isolate invalid or missing fields to their own card. Never substitute a demo value.
export function metricFor(id: Exclude<Stage, 'serving'>, data: unknown, allowLive: boolean): Metric {
  const row = (data as Record<string, Record<string, unknown>> | null)?.[id];
  function str(key: string) {
    const v = row?.[key];
    if (typeof v !== 'string' || !v.trim()) throw Error(key);
    return v.trim();
  }
  function num(key: string, max = Number.MAX_SAFE_INTEGER, integer = true) {
    const v = row?.[key];
    if (typeof v !== 'number' || !Number.isFinite(v) || v < 0 || v > max || (integer && !Number.isInteger(v)))
      throw Error(key);
    return v;
  }
  try {
    const kind = str('kind');
    if (kind !== 'example' && kind !== 'backtest' && kind !== 'pending' && kind !== 'live') throw Error('kind');
    const source = str('source'),
      tool = str('tool');
    if (kind === 'pending') return { kind, source, tool, value: '미연동', note: source, state: 'idle' };
    if (kind === 'live' && !allowLive) throw Error('live');
    function card(value: string, note: string, state: Metric['state'] = 'idle'): Metric {
      return { tool, source, kind: kind as Metric['kind'], value, note, state };
    }
    switch (id) {
      case 'dataset':
        return card(
          num('transactions').toLocaleString('en-US') + '건',
          '사기율 ' + num('fraudPercent', 100, false).toFixed(2) + '% · 시간순 ' + num('splits') + '구간',
        );
      case 'model':
        return card(
          str('version'),
          '피처 ' + num('features') + '개 · 검증 AP ' + num('validationAP', 1, false).toFixed(3),
        );
      case 'registry':
        return card(str('name') + ' ' + str('version'), '@' + str('alias'));
      case 'monitor': {
        const from = num('recallBefore', 100, false),
          to = num('recallAfter', 100, false);
        const change = to - from;
        return card(
          '재현율 ' + from + ' → ' + to + '%',
          num('threshold', 100) + '점 기준 · ' + (change > 0 ? '+' : '') + change.toFixed(1) + '%p',
          change < 0 ? 'warn' : 'ok',
        );
      }
      case 'retraining': {
        const total = num('runs'),
          passed = num('passed', total);
        return card(
          total ? '통과 ' + passed + '/' + total : '평가 전',
          '승인 조건 충족 횟수',
          !total ? 'idle' : passed === total ? 'ok' : 'warn',
        );
      }
      case 'deployment':
        return card(str('version'), str('status'));
    }
  } catch {
    return {
      kind: 'unknown',
      tool: '—',
      value: '미확인',
      note: '항목 또는 근거 누락',
      source: '데이터 형식 확인 필요',
      state: 'idle',
    };
  }
}
