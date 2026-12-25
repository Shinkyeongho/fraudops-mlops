/**
 * 성능·비용 분석 / Error and cost analysis
 * - 오탐·미탐 혼동행렬, 임계값별 예상 비용, 단가 민감도, 대표 오류 사례, 라벨 지연
 * - 숫자 출처: backtestResults.ts의 evaluation (지금은 3b23127 고정 백테스트, v1 vs LightGBM 후보 한 시드)
 *   ml/config.py SPLITS·POLICY_BANDS·LABEL_MATURITY_DAYS
 * - 서버 API를 호출하지 않는다. 화면 숫자는 백테스트 결과와 사용자가 고른 비용 가정으로만 계산한다.
 */
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Tag } from './OpsViews';
import { evaluation, days, type ThresholdRow } from './backtestResults';
import './modelErrors.css';

const SRC = 'https://github.com/GitJANG961013/fraudops-mlops/blob/3b2312728f50532b6b4fa7edcee18acc3436fa12/';
const { fraud: FRAUD, total: TOTAL } = evaluation.test,
  NORMAL = TOTAL - FRAUD;
const TEST = days(evaluation.test.days),
  SEED = evaluation.matrixSeed;

type Row = ThresholdRow;
const V1 = evaluation.thresholds.baseline,
  CAND = evaluation.thresholds.candidate;

const n = (v: number) => Math.round(v).toLocaleString('en-US');
const usd = (v: number) => '$' + n(v);
const pct = (v: number, d = 1) => (100 * v).toFixed(d) + '%';
const pts = (t: number) => Math.round(t * 1000) / 10 + '점';

function matrix(r: Row) {
  const fn = r[3],
    tp = FRAUD - fn,
    fp = r[5],
    tn = NORMAL - fp;
  return {
    tp,
    fp,
    fn,
    tn,
    acc: (tp + tn) / TOTAL,
    fpr: fp / NORMAL,
    fnr: fn / FRAUD,
    rec: tp / FRAUD,
    prec: tp / (tp + fp),
  };
}

function Matrix({ title, r, base }: { title: string; r: Row; base?: Row }) {
  const m = matrix(r),
    b = base && matrix(base);
  const d = (v: number, w?: number, good: 'up' | 'down' = 'up') =>
    w === undefined || v === w ? null : (
      <em className={v > w === (good === 'up') ? 'me-good' : 'me-bad'}>
        {v > w ? '+' : '−'}
        {n(Math.abs(v - w))}
      </em>
    );
  return (
    <div className="me-mx">
      <h3>{title}</h3>
      <table aria-label={title + ' 혼동행렬'}>
        <thead>
          <tr>
            <th></th>
            <th>걸림 (≥{pts(r[0])})</th>
            <th>기준 미만 (&lt;{pts(r[0])})</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>실제 사기 {n(FRAUD)}</th>
            <td className="tp">
              <b>{n(m.tp)}</b>
              <small>잡은 사기 TP</small>
              {d(m.tp, b?.tp)}
            </td>
            <td className="fn">
              <b>{n(m.fn)}</b>
              <small>놓친 사기 · 미탐 FN</small>
              {d(m.fn, b?.fn, 'down')}
            </td>
          </tr>
          <tr>
            <th>실제 정상 {n(NORMAL)}</th>
            <td className="fp">
              <b>{n(m.fp)}</b>
              <small>기준 이상 정상 · 오탐 FP</small>
              {d(m.fp, b?.fp, 'down')}
            </td>
            <td className="tn">
              <b>{n(m.tn)}</b>
              <small>기준 미만 정상 TN</small>
              {d(m.tn, b?.tn)}
            </td>
          </tr>
        </tbody>
      </table>
      <dl className="me-kpi">
        <div>
          <dt>재현율</dt>
          <dd>{pct(m.rec)}</dd>
        </div>
        <div>
          <dt>정밀도</dt>
          <dd>{pct(m.prec)}</dd>
        </div>
        <div>
          <dt>오탐률</dt>
          <dd>{pct(m.fpr, 2)}</dd>
        </div>
        <div>
          <dt>미탐률</dt>
          <dd>{pct(m.fnr)}</dd>
        </div>
        <div>
          <dt>정확도</dt>
          <dd>{pct(m.acc, 2)}</dd>
        </div>
      </dl>
    </div>
  );
}

/** 임계값별 예상 비용 선 그래프 */
function CostChart({ cost, pick }: { cost: (r: Row) => number; pick: number }) {
  const W = 640,
    H = 220,
    L = 64,
    R = 16,
    T = 14,
    B = 34;
  const all = [...V1, ...CAND].map(cost),
    lo = Math.min(...all),
    hi = Math.max(...all);
  const y0 = Math.floor((lo - 15000) / 50000) * 50000,
    y1 = Math.ceil(hi / 50000) * 50000;
  const x = (t: number) => L + ((t - 0.1) / 0.8) * (W - L - R),
    y = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const ticks = Array.from({ length: 5 }, (_, i) => y0 + (i * (y1 - y0)) / 4);
  const line = (rows: Row[]) => rows.map(r => x(r[0]) + ',' + y(cost(r))).join(' ');
  const best = (rows: Row[]) => rows.reduce((a, r) => (cost(r) < cost(a) ? r : a));
  const selected = V1.findIndex(row => row[0] === pick);
  return (
    <svg
      className="me-chart"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={`임계값별 예상 비용, ${pts(pick)} 선택. 기존 ${usd(cost(V1[selected]))}, 후보 ${usd(cost(CAND[selected]))}`}
    >
      {ticks.map(v => (
        <g key={v}>
          <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" />
          <text x={L - 8} y={y(v) + 4} textAnchor="end">
            ${v / 1000}k
          </text>
        </g>
      ))}
      {V1.map(([t]) => (
        <text key={t} x={x(t)} y={H - B + 15} textAnchor="middle" className={pick === t ? 'bt' : ''}>
          {pts(t)}
        </text>
      ))}
      <line x1={x(pick)} x2={x(pick)} y1={T} y2={H - B} className="band on" />
      <text x={W - R} y={H - 4} textAnchor="end">
        임계값
      </text>
      <polyline points={line(V1)} className="v1" />
      <polyline points={line(CAND)} className="cand" />
      {[
        [V1, 'v1'],
        [CAND, 'cand'],
      ].map(([rows, c]) => {
        const b = best(rows as Row[]);
        return <circle key={c as string} cx={x(b[0])} cy={y(cost(b))} r={5} className={'min ' + c} />;
      })}
      {[V1, CAND].map((rows, i) => (
        <circle
          key={i}
          cx={x(pick)}
          cy={y(cost(rows[selected]))}
          r={3.8}
          fill={i ? 'var(--o-brand)' : 'var(--o-ink2)'}
          stroke="var(--o-panel)"
          strokeWidth={1}
        />
      ))}
    </svg>
  );
}

const CASES = [
  {
    kind: '미탐',
    id: 3550264,
    day: 172,
    amt: 3133.06,
    prod: 'W · discover credit',
    idn: '없음',
    v1: 1,
    c: 1,
    why: '고액이지만 정상처럼 보임. 두 모델 모두 놓침',
  },
  {
    kind: '미탐',
    id: 3567759,
    day: 179,
    amt: 2680,
    prod: 'W · visa debit',
    idn: '없음',
    v1: 50,
    c: 60,
    why: '위험 신호 구간(51~70)까지만 올라감',
  },
  {
    kind: '미탐',
    id: 3571743,
    day: 180,
    amt: 2480.06,
    prod: 'W · discover credit',
    idn: '없음',
    v1: 1,
    c: 0,
    why: '3550264와 비슷한 패턴',
  },
  {
    kind: '오탐',
    id: 3551698,
    day: 173,
    amt: 76.543,
    prod: 'C · visa credit',
    idn: '있음 (mobile)',
    v1: 99,
    c: 99,
    why: '사기가 많은 C 상품 + 모바일 패턴과 비슷',
  },
  {
    kind: '오탐',
    id: 3568818,
    day: 179,
    amt: 22.625,
    prod: 'C · mastercard debit',
    idn: '있음 (mobile)',
    v1: 99,
    c: 99,
    why: '같은 패턴',
  },
  {
    kind: '오탐',
    id: 3569136,
    day: 179,
    amt: 31.847,
    prod: 'C · visa credit',
    idn: '있음 (mobile)',
    v1: 99,
    c: 99,
    why: '같은 패턴',
  },
  {
    kind: '개선',
    id: 3566631,
    day: 178,
    amt: 1651,
    prod: 'W · visa debit',
    idn: '없음',
    v1: 21,
    c: 99,
    why: 'v1은 놓치고 후보는 차단',
  },
] as const;
const decide = (s: number) =>
  s >= 81
    ? ['차단', 'blk']
    : s >= 71
      ? ['추가 인증', 'auth']
      : s >= 51
        ? ['위험 신호 후 진행', 'sig']
        : ['정상 진행', 'ok'];

function Score({ label, s }: { label: string; s: number }) {
  const [text, cls] = decide(s);
  return (
    <div className="me-score">
      <span>{label}</span>
      <div className="me-bar" aria-hidden>
        <i style={{ left: s + '%' }} />
      </div>
      <b>{s}점</b>
      <span className={'me-dec ' + cls}>{text}</span>
    </div>
  );
}

const defaults = { fee: 50, rate: 0, avg: 0, loss: 100, auth: 1, prevent: 80 };
type Assumptions = typeof defaults;
export const defaultCosts = defaults;
type CostProps = { a: Assumptions; apply: (v: Assumptions) => void };
const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
const saving = (v: number) => usd(Math.abs(v)) + (v > 0 ? ' 절감' : v < 0 ? ' 증가' : ' 차이 없음');

function bill(rows: Row[], a: Assumptions) {
  const low = rows[6],
    high = rows[7];
  const requests = low[5] - high[5] + high[3] - low[3];
  const exposed = high[4] - low[4];
  const missed = (low[4] * a.loss) / 100;
  const blocked = high[5] * (a.fee + (a.avg * a.rate) / 100);
  const challenge = requests * a.auth;
  const residual = (((exposed * (100 - a.prevent)) / 100) * a.loss) / 100;
  return { requests, exposed, missed, blocked, challenge, residual, total: missed + blocked + challenge + residual };
}

function Compare({ rows }: { rows: string[][] }) {
  return (
    <div className="o-table">
      <table className="impact-table">
        <thead>
          <tr>
            <th>항목</th>
            <th>기존 v1</th>
            <th>후보 · 시드 {SEED}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, v, c]) => (
            <tr key={label}>
              <th>{label}</th>
              <td>{v}</td>
              <td>{c}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CostForm({ a, apply }: CostProps) {
  const [draft, edit] = useState(a);
  const fields: [keyof Assumptions, string, number][] = [
    ['fee', '정상 차단 · 이탈과 상담 ($/건)', 100000],
    ['rate', '차단 금액 비례 비용 (%)', 100],
    ['loss', '미회수 손실률 (%)', 100],
    ['auth', '추가 인증 ($/회)', 10000],
    ['prevent', '인증으로 방지한 사기 금액 (%)', 100],
  ];
  if (draft.rate) fields.splice(2, 0, ['avg', '두 모델 공통 정상 차단 평균액 가정 ($)', 1000000]);
  return (
    <form
      className="o-card"
      onSubmit={e => {
        e.preventDefault();
        apply(draft);
      }}
    >
      <div className="me-hd">
        <h2>비즈니스 비용 시뮬레이션</h2>
        <button
          type="button"
          className="secondary"
          onClick={() => {
            edit(defaults);
            apply(defaults);
          }}
        >
          가정값 초기화
        </button>
      </div>
      <div className="impact-fields">
        {fields.map(([k, label, max]) => (
          <label key={k}>
            {label}
            <input
              type="number"
              required
              min={k === 'avg' ? 0.01 : 0}
              max={max}
              step="0.01"
              value={Number.isNaN(draft[k]) ? '' : draft[k]}
              onChange={e => edit({ ...draft, [k]: e.target.valueAsNumber })}
            />
          </label>
        ))}
      </div>
      {!!draft.rate && (
        <p>CSV에는 정상 차단 거래 총액이 없어 평균액을 직접 가정합니다. 개별 사례에는 원본 거래 금액을 적용합니다.</p>
      )}
      <div className="me-hd">
        <p>
          {draft !== a
            ? '다시 계산하면 변경한 값이 적용됩니다.'
            : '대시보드와 성능·비용 분석에 함께 적용됩니다. 페이지를 새로 고치면 초기화됩니다.'}
        </p>
        <button className="impact-action">비용 다시 계산</button>
      </div>
    </form>
  );
}

function CostLab({ a, apply }: CostProps) {
  const v = bill(V1, a),
    c = bill(CAND, a);
  const fees = [10, 50, 100];
  const unit = a.fee + (a.avg * a.rate) / 100;
  return (
    <>
      <CostForm a={a} apply={apply} />
      <section className="o-card">
        <h2>어떤 거래에서 비용이 발생했나요?</h2>
        <p>
          확정 정답과 정책을 대조한 예상액입니다. 81점 기준 미탐 중 71~80점 거래는 추가 인증을 거치므로 손실을 따로
          계산합니다.
        </p>
        <Compare
          rows={[
            ['① 71점 미만 사기 · 인증 없이 진행', '1,334건 · ' + usd(V1[6][4]), '1,209건 · ' + usd(CAND[6][4])],
            ['미탐 손실 × ' + a.loss + '%', usd(v.missed), usd(c.missed)],
            ['② 81점 이상 정상 · 차단 × ' + money(unit), '170건 · ' + usd(v.blocked), '136건 · ' + usd(c.blocked)],
            [
              '③ 71~80점 전체 · 인증 × ' + money(a.auth),
              v.requests + '건 · ' + usd(v.challenge),
              c.requests + '건 · ' + usd(c.challenge),
            ],
            ['인증 구간 중 실제 사기', '60건 · ' + usd(v.exposed), '74건 · ' + usd(c.exposed)],
            [
              '④ 인증 후 손실 · 사기 금액 × ' + Number((100 - a.prevent).toFixed(2)) + '% × ' + a.loss + '%',
              usd(v.residual),
              usd(c.residual),
            ],
            ['총 예상 비용 · 손실과 처리 비용 합계', usd(v.total), usd(c.total)],
          ]}
        />
        <p>
          인증 건수는 71점 이상 건수에서 81점 이상 건수를 뺐습니다. 인증 구간 사기 금액도 두 임계값의 미탐 금액
          차이입니다. 달러 단위로 반올림해 표시합니다.
        </p>
      </section>
      <section className="o-card">
        <h2>정상 차단 단가를 바꿔도 결과가 같을까요?</h2>
        <div className="o-table">
          <table>
            <thead>
              <tr>
                <th>건당 고정비</th>
                <th>기존 v1</th>
                <th>후보</th>
                <th>후보 적용 시</th>
              </tr>
            </thead>
            <tbody>
              {fees.map(fee => {
                const b = { ...a, fee },
                  old = bill(V1, b).total,
                  next = bill(CAND, b).total;
                return (
                  <tr key={fee}>
                    <th>{usd(fee)}</th>
                    <td>{usd(old)}</td>
                    <td>{usd(next)}</td>
                    <td>{saving(old - next)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p>
          다른 가정을 유지했을 때 세 조건 중{' '}
          {fees.filter(fee => bill(V1, { ...a, fee }).total > bill(CAND, { ...a, fee }).total).length}개에서 후보의 예상
          비용이 낮습니다.
        </p>
      </section>
    </>
  );
}

function CaseComparison({
  a,
  onCost,
  onDetail,
}: {
  a: Assumptions;
  onCost: () => void;
  onDetail: (id: number) => void;
}) {
  const [id, choose] = useState(3566631);
  const [revealed, reveal] = useState(true);
  const transaction = CASES.find(x => x.id === id)!;
  const fraud = transaction.kind !== '오탐';
  const { amt, day, prod, idn, v1, c } = transaction;
  const loss = (s: number) =>
    fraud ? (s < 71 ? (amt * a.loss) / 100 : 0) : s >= 81 ? a.fee + (amt * a.rate) / 100 : 0;
  const delta = loss(v1) - loss(c);
  const verdict = (s: number) =>
    fraud ? (s >= 81 ? '사기 차단 · TP' : '사기 미탐 · FN') : s >= 81 ? '정상 차단 · FP' : '정상 통과 · TN';
  return (
    <section className="o-card case-lab">
      <div className="me-hd">
        <h2>LightGBM 재학습 전후 판정 비교</h2>
        <div className="me-seg" role="group" aria-label="대표 거래 선택">
          {[3566631, 3551698, 3550264].map(key => (
            <button key={key} aria-pressed={key === id} onClick={() => choose(key)}>
              #{key} · {money(CASES.find(x => x.id === key)!.amt)}
            </button>
          ))}
        </div>
      </div>
      <p>
        두 모델이 학습에 쓰지 않은 같은 거래에 매긴 점수를 비교합니다. 71점 이상은 추가 인증, 81점 이상은 즉시 차단으로
        판정하고 원본 정답과 대조합니다.
      </p>
      <div className="me-hd case-origin">
        <div>
          <b>
            #{id}　{money(amt)}
          </b>
          <p>
            상품·카드 {prod}　신원 정보 {idn}
          </p>
        </div>
        <div className="me-seg" role="group" aria-label="정답 공개 시점">
          <button aria-pressed={!revealed} onClick={() => reveal(false)}>
            {day}일차 · 결제 당시
          </button>
          <button aria-pressed={revealed} onClick={() => reveal(true)}>
            {day + 120}일차 · 정답 확인
          </button>
        </div>
      </div>
      <div aria-live="polite">
        <div className="case-scale">
          <span>0</span>
          <span>71 인증</span>
          <span>81 차단</span>
        </div>
        {[v1, c].map((s, i) => (
          <div className="case-row" key={i}>
            <div className="case-model">
              <small>{i ? '재학습 후보 · 시드 ' + SEED : '기존 모델'}</small>
              <b>{i ? 'LightGBM 튜닝' : 'LightGBM v1'}</b>
              <small>{days((i ? evaluation.candidate : evaluation.baseline).trainDays) + '일 학습'}</small>
            </div>
            <div className="case-track">
              <div style={{ width: s + '%' }} />
            </div>
            <strong>{s}점</strong>
            <div>
              <b>{decide(s)[0]}</b>
              <small>{revealed ? verdict(s) : '정답 대기'}</small>
            </div>
            <div>
              <small>예상 비용</small>
              <b>{revealed ? money(loss(s)) : '산정 전'}</b>
            </div>
          </div>
        ))}
        <div className="case-result">
          <div>
            <b>
              {!revealed
                ? '원본 정답 공개 전'
                : delta > 0
                  ? '사기 거래를 후보가 차단했습니다'
                  : fraud
                    ? '두 모델 모두 사기를 놓쳤습니다'
                    : '두 모델 모두 정상 거래를 차단했습니다'}
            </b>
            <p>
              {!revealed
                ? '점수와 결제 판정만 알 수 있습니다. 정답 확인을 누르면 오탐·미탐과 비용이 표시됩니다.'
                : fraud
                  ? '차단하지 못한 사기 금액 ' + money(amt) + ' × 미회수율 ' + a.loss + '% = ' + money(loss(v1))
                  : '정상 차단 건당 ' +
                    money(a.fee) +
                    ' + 결제액 ' +
                    money(amt) +
                    ' × ' +
                    a.rate +
                    '% = ' +
                    money(loss(v1))}
            </p>
          </div>
          {revealed && <strong>{delta > 0 ? '예상 절감 ' + money(delta) : '예상 비용 동일'}</strong>}
        </div>
      </div>
      <p>
        후보는 {days(evaluation.selectionDays)}일차(거래일)의 평균 정밀도(AP)로 설정을 골랐습니다. 학습 기간도
        늘었으므로 성능 차이에는 데이터 증가와 튜닝의 영향이 함께 반영됩니다.{' '}
        <Link to="/admin/models?view=evidence">LightGBM 세 가지 실험 비교 →</Link>
      </p>
      <div className="me-hd">
        <p>팀 보고서 §3-4의 평가 사례 · 정답 공개는 거래 120일 후로 가정합니다.</p>
        <div className="me-seg">
          <button onClick={() => onDetail(id)}>오류 거래 7건 보기</button>
          <button onClick={onCost}>비용 가정 변경</button>
        </div>
      </div>
    </section>
  );
}

export function ErrorCostView({ a, apply }: CostProps) {
  const [ti, setTi] = useState(7);
  const [tab, open] = useState(0);
  const [filter, setFilter] = useState('전체');
  const [sel, setSel] = useState(3551698);
  const shown = CASES.filter(x => filter === '전체' || x.kind === filter);
  const c = shown.find(x => x.id === sel) ?? shown[0];
  const v = matrix(V1[7]),
    k = matrix(CAND[7]);
  const first = bill(V1, a),
    second = bill(CAND, a),
    diff = first.total - second.total;
  const unit = a.fee + (a.rate * a.avg) / 100;
  const cost = (r: Row) => (r[4] * a.loss) / 100 + r[5] * unit;
  const best = (rows: Row[]) => rows.reduce((x, y) => (cost(x) < cost(y) ? x : y));
  return (
    <div className="me">
      <div className="me-hd">
        <div>
          <h1>성능·비용 분석</h1>
          <p>
            기존 LightGBM v1과 재학습 후보 LightGBM 튜닝(시드 {SEED}) 비교 · IEEE-CIS {TEST}일차(거래일) 평가 거래{' '}
            {n(TOTAL)}건 <Tag kind="backtest" />
          </p>
        </div>
        <Link to="/admin/models?view=evidence">모델 선정 근거 →</Link>
      </div>
      <div className="me-mxs impact-summary">
        <section className="o-card">
          <h2>모델 성능 · 81점 이상 차단</h2>
          <strong>정상 차단 34건 감소</strong>
          <Compare
            rows={[
              ['정밀도 · 차단 중 사기', pct(v.prec), pct(k.prec)],
              ['재현율 · 사기 중 차단', pct(v.rec), pct(k.rec)],
              ['오탐 FP · 정상 차단', n(v.fp) + '건', n(k.fp) + '건'],
              ['미탐 FN · 미차단 사기', n(v.fn) + '건', n(k.fn) + '건'],
            ]}
          />
          <p>미차단 사기에는 추가 인증 대상도 포함됩니다.</p>
        </section>
        <section className="o-card">
          <h2>예상 업무 비용 · 71점 인증 + 81점 차단</h2>
          <strong>
            {saving(diff)} {first.total > 0 && '(' + pct(Math.abs(diff) / first.total, 2) + ')'}
          </strong>
          <Compare
            rows={[
              ['정상 차단 비용', usd(first.blocked), usd(second.blocked)],
              ['미탐 손실 · 71점 미만', usd(first.missed), usd(second.missed)],
              ['추가 인증 비용', usd(first.challenge), usd(second.challenge)],
              ['인증 후 남는 손실', usd(first.residual), usd(second.residual)],
              ['총 예상 비용', usd(first.total), usd(second.total)],
            ]}
          />
          <p>가정값 기준 · 실제 손실액과 고객 이탈은 측정하지 않았습니다.</p>
        </section>
      </div>
      <div className="me-seg impact-nav">
        {['사례 분석', '비용 분석', '오류 거래', '혼동행렬', '임계값 비교', '라벨 지연'].map((name, i) => (
          <button key={name} aria-pressed={tab === i} onClick={() => open(i)}>
            {name}
          </button>
        ))}
      </div>
      {tab === 0 && (
        <CaseComparison
          a={a}
          onCost={() => open(1)}
          onDetail={id => {
            setFilter('전체');
            setSel(id);
            open(2);
          }}
        />
      )}
      {tab === 1 && <CostLab a={a} apply={apply} />}
      {tab === 2 && (
        <section className="o-card">
          <div className="me-hd">
            <h2>대표 오류 사례</h2>
            <span className="me-meta">
              보고서 §3-4 · 대표 7건 · IEEE-CIS 원본 거래 ID <Tag kind="backtest" />
            </span>
          </div>
          <div className="me-seg" role="group" aria-label="사례 종류">
            {(['전체', '미탐', '오탐', '개선'] as const).map(k => (
              <button
                key={k}
                type="button"
                aria-pressed={filter === k}
                onClick={() => {
                  setFilter(k);
                  setSel(CASES.find(x => k === '전체' || x.kind === k)!.id);
                }}
              >
                {k}
              </button>
            ))}
          </div>
          <div className="me-cases">
            <div className="o-table">
              <table>
                <thead>
                  <tr>
                    <th>유형</th>
                    <th>원본 거래 ID</th>
                    <th>금액</th>
                    <th>v1</th>
                    <th>후보</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map(x => (
                    <tr key={x.id} className={x.id === c.id ? 'on' : ''} onClick={() => setSel(x.id)}>
                      <td>
                        <span className={'me-kind k' + x.kind}>{x.kind}</span>
                      </td>
                      <td>
                        <button type="button" onClick={() => setSel(x.id)}>
                          {x.id}
                        </button>
                      </td>
                      <td>{money(x.amt)}</td>
                      <td>{x.v1}</td>
                      <td>{x.c}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <article className="me-detail" aria-live="polite">
              <h3>
                {c.id} <span className={'me-kind k' + c.kind}>{c.kind}</span>
              </h3>
              <dl>
                <div>
                  <dt>거래일</dt>
                  <dd>{c.day}일차</dd>
                </div>
                <div>
                  <dt>금액</dt>
                  <dd>{money(c.amt)}</dd>
                </div>
                <div>
                  <dt>상품·카드</dt>
                  <dd>{c.prod}</dd>
                </div>
                <div>
                  <dt>신원 정보</dt>
                  <dd>{c.idn}</dd>
                </div>
                <div>
                  <dt>실제 정답</dt>
                  <dd>{c.kind === '오탐' ? '정상' : '사기'}</dd>
                </div>
              </dl>
              <Score label="LightGBM v1" s={c.v1} />
              <Score label={`LightGBM 튜닝 (시드 ${SEED})`} s={c.c} />
              <p>{c.why}</p>
              <p className="me-impact">
                {c.kind === '오탐'
                  ? '정상 차단 비용 · 두 모델 각 ' + money(a.fee + (c.amt * a.rate) / 100)
                  : '예상 미탐 손실 · 기존 ' +
                    money((c.amt * a.loss) / 100) +
                    ' → 후보 ' +
                    money(c.c >= 81 ? 0 : (c.amt * a.loss) / 100)}
              </p>
              <p>원본 정답 공개 {c.day + 120}일차 가정 · 평가 전용</p>
            </article>
          </div>
          <ul className="me-facts">
            <li>
              후보가 놓친 사기 1,209건 중 61%가 10점 미만, 57%가 W 상품입니다. 신원 정보가 있는 비율은 42%로 전체
              사기(59%)보다 낮습니다. <b>신원 정보 없는 W 상품 사기</b>가 공통 약점입니다.
            </li>
            <li>81점 기준 전체 미탐은 1,394건에서 1,283건으로 111건 줄었습니다. 위 7건은 대표 사례입니다.</li>
            <li>두 모델이 모두 틀린 사례는 재학습만으로 해결되지 않을 수 있어 피처 점검 대상입니다.</li>
          </ul>
        </section>
      )}
      {tab === 3 && (
        <>
          <section className="o-card me-lead">
            <div className="me-hd">
              <h2>
                정확도 {pct(v.acc, 1)}, 그런데 사기는 {pct(v.rec, 0)}만 잡습니다
              </h2>
              <Tag kind="backtest" />
            </div>
            <p>
              테스트 기간 거래 {n(TOTAL)}건 중 사기는 {n(FRAUD)}건({pct(FRAUD / TOTAL, 2)})입니다. 모든 거래를 정상으로
              처리해도 정확도는 {pct(NORMAL / TOTAL, 1)}입니다. 그래서 이 프로젝트는 정확도 대신 재현율·정밀도·AP와
              비용으로 모델을 비교합니다.
            </p>
          </section>

          <section className="o-card">
            <div className="me-hd">
              <h2>오탐·미탐 혼동행렬</h2>
              <span className="me-meta">
                테스트 {TEST}일차(거래일) · 운영 v1 vs LightGBM 후보(시드 {SEED}) <Tag kind="backtest" />
              </span>
            </div>
            <div className="me-seg" role="group" aria-label="임계값 선택">
              {V1.map((r, i) => (
                <button
                  key={r[0]}
                  type="button"
                  aria-pressed={ti === i}
                  onClick={() => setTi(i)}
                  className={r[0] === 0.71 || r[0] === 0.81 ? 'policy' : ''}
                >
                  {r[0] === 0.71 ? '71점 추가 인증' : r[0] === 0.81 ? '81점 차단' : pts(r[0])}
                </button>
              ))}
            </div>
            <div className="me-mxs">
              <Matrix title="기존 LightGBM v1" r={V1[ti]} />
              <Matrix title={`재학습 후보 LightGBM 튜닝 (시드 ${SEED})`} r={CAND[ti]} base={V1[ti]} />
            </div>
            <p className="me-note">
              선택한 점수 이상을 탐지로 셉니다. 이 선택은 위의 고정 정책 요약에 영향을 주지 않습니다. 81점은 정책상
              차단, 71점은 추가 인증 이상입니다. 후보 칸의 ± 는 v1 대비 변화이며 초록은 좋아진 쪽입니다.
            </p>
          </section>
        </>
      )}
      {tab === 4 && (
        <>
          <div className="me-seg">
            {V1.map(([t], i) => (
              <button key={t} aria-pressed={ti === i} onClick={() => setTi(i)}>
                {pts(t)}
              </button>
            ))}
          </div>
          <section className="o-card">
            <div className="me-hd">
              <h2>단일 기준 실험 · 추가 인증 없이 바로 차단</h2>
              <span className="me-meta">
                <Tag kind="backtest" /> 건수·금액 × <Tag kind="assume" /> 단가
              </span>
            </div>
            <div className="me-controls">
              <span className="me-key">
                <i className="v1" />
                운영 v1 <i className="cand" />
                재학습 후보 <i className="dot" />
                비용 최저
              </span>
            </div>
            <p className="impact-pick" aria-live="polite">
              <b>{pts(V1[ti][0])} 이상 차단</b>기존 v1 {usd(cost(V1[ti]))} → 후보 {usd(cost(CAND[ti]))}
              <b>{saving(cost(V1[ti]) - cost(CAND[ti]))}</b>
            </p>
            <CostChart cost={r => cost(r)} pick={V1[ti][0]} />
            <div className="o-table" tabIndex={0} role="region" aria-label="임계값별 비용 표">
              <table>
                <thead>
                  <tr>
                    <th>임계값</th>
                    <th>놓친 사기 금액 v1 → 후보</th>
                    <th>막힌 정상 v1 → 후보</th>
                    <th>예상 비용 v1</th>
                    <th>예상 비용 후보</th>
                    <th>절감</th>
                  </tr>
                </thead>
                <tbody>
                  {V1.map((r, i) => {
                    const k = CAND[i];
                    return (
                      <tr
                        key={r[0]}
                        className={(i === ti ? 'on ' : '') + (r[0] === 0.71 || r[0] === 0.81 ? 'policy' : '')}
                        onClick={() => setTi(i)}
                      >
                        <td>{pts(r[0])}</td>
                        <td>
                          {usd(r[4])} → {usd(k[4])}
                        </td>
                        <td>
                          {n(r[5])} → {n(k[5])}
                        </td>
                        <td className={best(V1) === r ? 'me-min' : ''}>{usd(cost(r))}</td>
                        <td className={best(CAND) === k ? 'me-min' : ''}>{usd(cost(k))}</td>
                        <td>{usd(cost(r) - cost(k))}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="me-note">
              예상 비용 = 임계값 미만 사기 금액 × 손실률 + 임계값 이상 정상 건수 × 단가. 현재 정상 차단 건당{' '}
              {money(unit)} · 손실률 {a.loss}%. 71~80점은 실제로는 차단이 아니라 추가 인증이라 인증 비용과 인증을 통과한
              사기는 이 식에 없습니다. 단가는 팀 합의 전 가정값입니다.
            </p>
            <p className="me-insight">
              지금 가정에서 비용이 가장 낮은 임계값은 v1 <b>{pts(best(V1)[0])}</b>, 후보 <b>{pts(best(CAND)[0])}</b>
              입니다(표의 9개 값 중). 상단 정책 비용과 분리한 참고 실험입니다.
            </p>
          </section>
        </>
      )}
      {tab === 5 && (
        <section className="o-card">
          <div className="me-hd">
            <h2>라벨 지연 · 언제 오탐·미탐을 알 수 있나</h2>
            <span className="me-meta">
              팀 설정 ml/config.py <Tag kind="sim" />
            </span>
          </div>
          <div className="me-time" aria-label="데이터 구간과 라벨 확정 시점">
            {(
              [
                ['학습', 1, 101, 'tr'],
                ['검증·임계값', 102, 130, 'va'],
                ['운영 재생', 131, 161, 'si'],
                ['최종 테스트', 162, 182, 'te'],
              ] as const
            ).map(([k, a, b, cls]) => (
              <div
                key={k}
                className={'seg ' + cls}
                style={{ left: (a / 302) * 100 + '%', width: ((b - a + 1) / 302) * 100 + '%' }}
              >
                <b>{k}</b>
                <small>
                  {a}~{b}일
                </small>
              </div>
            ))}
            <div className="seg lab" style={{ left: (251 / 302) * 100 + '%', width: (52 / 302) * 100 + '%' }}>
              <b>재생·테스트 거래 정답 확정</b>
              <small>251~302일차(거래일)</small>
            </div>
          </div>
          <p className="me-note">
            팀 시뮬레이션은 거래일 + 120일에 정답(isFraud)을 공개합니다(LABEL_MATURITY_DAYS). 131~161일차(거래일) 재생
            거래의 정답은 251일차 이후에야 확정되므로 재생하는 동안에는 오탐·미탐을 셀 수 없습니다. 120일은 팀 설정이며
            실제 카드사 기준으로 확인한 값이 아닙니다.
          </p>
          <div className="o-table">
            <table className="me-lag">
              <thead>
                <tr>
                  <th>볼 수 있는 지표</th>
                  <th>라벨 확정 전</th>
                  <th>라벨 확정 후</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['거래 건수·금액 분포', 1, 1],
                  ['위험 점수 분포', 1, 1],
                  ['추가 인증·차단 비율', 1, 1],
                  ['막힌 정상(오탐) 건수', 0, 1],
                  ['놓친 사기(미탐) 금액', 0, 1],
                  ['재현율·정밀도', 0, 1],
                  ['학습용 구간만 재학습 가능', 0, 1],
                ].map(([k, a, b]) => (
                  <tr key={k as string}>
                    <td>{k}</td>
                    <td className={a ? 'me-good' : 'me-no'}>{a ? '가능' : '불가'}</td>
                    <td className="me-good">{b ? '가능' : '불가'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="me-note">
            그래서 드리프트는 확정 전 분포 변화로 먼저 감지하고, 성능 하락은 확정 후 같은 거래군으로 확인합니다. 미확정
            거래는 재학습 대상에서 빠집니다.
          </p>
        </section>
      )}

      <p className="o-source">
        출처 ·{' '}
        <a href={SRC + 'docs/evaluation/seo-data-model.md'} target="_blank" rel="noreferrer">
          데이터와 모델 검증 §3-3-1·§3-4
        </a>{' '}
        ·{' '}
        <a href={SRC + 'ml/experiments/retrain_evidence/results/threshold_table.csv'} target="_blank" rel="noreferrer">
          임계값별 원본 CSV
        </a>{' '}
        ·{' '}
        <a href={SRC + 'ml/config.py'} target="_blank" rel="noreferrer">
          ml/config.py
        </a>{' '}
        · 서버 API 호출 없음
      </p>
    </div>
  );
}

/** 대시보드 요약 줄 / Dashboard summary of backtest errors and cost */
export function ModelHealthStrip({ a, apply }: CostProps) {
  const [expanded, toggle] = useState(false);
  const v = matrix(V1[7]),
    c = matrix(CAND[7]),
    cv = bill(V1, a).total,
    cc = bill(CAND, a).total;
  return (
    <section className="o-card me-strip" aria-label="운영 모델 오탐·미탐 요약">
      <div className="me-strip-hd">
        <b>운영 모델 성능 · 81점 차단 기준 · 백테스트</b>
        <button
          type="button"
          className="secondary"
          aria-expanded={expanded}
          aria-controls="dashboard-costs"
          onClick={() => toggle(!expanded)}
        >
          {expanded ? '비용 가정 닫기 ▴' : '비용 가정 설정 ▾'}
        </button>
        <Link to="/admin/errors" className="me-strip-link">
          성능·비용 상세 분석 →
        </Link>
      </div>
      <dl>
        <div>
          <dt>재현율</dt>
          <dd>
            {pct(v.rec)} <small>후보 {pct(c.rec)}</small>
          </dd>
        </div>
        <div>
          <dt>정밀도</dt>
          <dd>
            {pct(v.prec)} <small>후보 {pct(c.prec)}</small>
          </dd>
        </div>
        <div>
          <dt>오탐 · 막힌 정상</dt>
          <dd>
            {n(v.fp)}건 <small>후보 {n(c.fp)}건</small>
          </dd>
        </div>
        <div>
          <dt>미탐 · 놓친 사기</dt>
          <dd>
            {n(v.fn)}건 <small>후보 {n(c.fn)}건</small>
          </dd>
        </div>
        <div aria-live="polite">
          <dt>예상 비용 · 71점 인증 포함</dt>
          <dd>
            {usd(cv)} <small>후보 {usd(cc)}</small>
          </dd>
        </div>
      </dl>
      <p className="me-note">
        {TEST}일차(거래일) 평가 거래 {n(TOTAL)}건 · LightGBM v1과 튜닝 후보(시드 {SEED}) · 정상 차단{' '}
        {money(a.fee + (a.rate * a.avg) / 100)}/건 · 인증 {money(a.auth)}/회 · 미회수율 {a.loss}% · 인증 방지율{' '}
        {a.prevent}%
      </p>
      <div id="dashboard-costs" hidden={!expanded}>
        {expanded && (
          <div className="me">
            <CostForm a={a} apply={apply} />
          </div>
        )}
      </div>
    </section>
  );
}

/** 모델 관리용 혼동행렬 카드: 정책 기준(71점·81점)만 고름 / Compact confusion matrix card for the model view */
export function ConfusionCard() {
  const idx = (s: number) => V1.findIndex(r => r[0] === s);
  const [ti, setTi] = useState(idx(0.81));
  return (
    <section className="o-card">
      <div className="me-hd">
        <h2>혼동행렬 · v1 vs 재학습 후보</h2>
        <span className="me-meta">
          {evaluation.label} · 테스트 {TEST}일차(거래일) {n(TOTAL)}건 · LightGBM 후보(시드 {SEED}){' '}
          <Tag kind="backtest" />
        </span>
      </div>
      <div className="me-seg" role="group" aria-label="기준 점수 선택">
        {[0.81, 0.71].map(s => (
          <button key={s} type="button" aria-pressed={ti === idx(s)} onClick={() => setTi(idx(s))} className="policy">
            {s === 0.81 ? '81점 차단 기준' : '71점 추가 인증 이상'}
          </button>
        ))}
      </div>
      <div className="me-mxs">
        <Matrix title="기존 LightGBM v1" r={V1[ti]} />
        <Matrix title={`재학습 후보 LightGBM 튜닝 (시드 ${SEED})`} r={CAND[ti]} base={V1[ti]} />
      </div>
      <p className="me-note">
        후보 칸의 ± 는 v1 대비 변화, 초록은 좋아진 쪽입니다. 아래 비교 표는 시드 {evaluation.seeds.length}개 평균이라
        숫자가 조금 다를 수 있습니다. 다른 기준 점수는 <Link to="/admin/errors">성능·비용 분석</Link>에서 볼 수
        있습니다.
      </p>
    </section>
  );
}
