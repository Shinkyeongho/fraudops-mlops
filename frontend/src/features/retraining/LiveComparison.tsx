import { useState } from 'react';
import { dateTime, percent } from '../../shared/format';
import { CardHeader } from '../../shared/headings';
import { Tag } from '../../shared/tags';
import {
  algorithmName,
  comparedModels,
  matrixAt,
  precision,
  recall,
  scorePolicy,
  type ComparedModel,
  type Threshold,
} from './comparisonModels';
import type { Comparison, RetrainingRun } from './runs';

const UNKNOWN = '미확인';
const number = (value?: number | null) => (value == null ? UNKNOWN : value.toLocaleString('ko-KR'));
const ap = (value?: number | null) => (value == null ? UNKNOWN : value.toFixed(3));
const ratio = (value?: number) => (value == null ? UNKNOWN : percent(value));
/** 금액은 서버가 준 글자를 그대로 두고 쉼표만 넣는다 / Keep the server's decimal text, add separators only */
function amount(value?: string | null) {
  if (value == null) return UNKNOWN;
  const [integer, fraction] = value.split('.');
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '');
}

/** 재학습 실행 하나의 기준 모델·후보 비교 / Reference vs candidates for one retraining run */
export function LiveComparison({
  run,
  view = 'overview',
}: {
  run: RetrainingRun;
  view?: 'overview' | 'evidence' | 'cost';
}) {
  const comparison = run.result?.comparison;
  if (!comparison?.reference) return null;
  const context = run.result?.comparison_context;
  const policy = scorePolicy(run);
  const models = comparedModels(comparison);
  return (
    <section className="o-card">
      <CardHeader title={view === 'cost' ? '평가 거래 성능·비용 입력' : '재학습 실행 비교'}>
        <Tag kind="live" />
      </CardHeader>
      <p className="o-source">
        Airflow Run <code>{run.dag_run_id}</code> · 평가 {number(comparison.evaluation_rows)}건 · 확정 사기{' '}
        {number(comparison.evaluation_fraud)}건
      </p>
      <p className="o-source">
        실행 기준 · 인증 {policy.auth} · 차단 {policy.block}
        {policy.version ? ` · 정책 ${policy.version}` : ''}
      </p>
      {context && (
        <p className="o-source">
          평가 구간(한국시간) {dateTime(context.evaluation_start)}부터 {dateTime(context.evaluation_end)} 직전까지
        </p>
      )}
      <MetricTable models={models} policy={policy} />
      {view === 'cost' && (
        <p className="o-muted">
          미탐 금액은 평가 데이터 단위를 따릅니다. 환율·건당 비용 기준 확정 후 예상 비용을 산출할 수 있습니다.
        </p>
      )}
      {view === 'overview' && <ApBars models={models} />}
      <ConfusionMatrices models={models} policy={policy} />
      <SelectionReason comparison={comparison} />
    </section>
  );
}

type Policy = ReturnType<typeof scorePolicy>;

function MetricTable({ models, policy }: { models: ComparedModel[]; policy: Policy }) {
  const rows: [string, (model: ComparedModel) => string][] = [
    ['평가 AP', model => ap(model.evaluationAp)],
    ['선택 구간 AP', model => (model.id === 'reference' ? '—' : ap(model.selectionAp))],
    [
      `${policy.authLabel} 미만 미탐 사기 건수`,
      ({ counts }) => number(counts.fraud_below_auth ?? counts.fraud_below_71),
    ],
    [
      `${policy.authLabel} 미만 미탐 사기 금액 (평가 데이터 단위)`,
      ({ counts }) => amount(counts.fraud_below_auth_amount ?? counts.fraud_below_71_amount),
    ],
    [`${policy.blockLabel} 이상 정상 차단`, ({ counts }) => number(counts.normal_blocked)],
    [policy.challengeLabel, ({ counts }) => number(counts.pass_requests)],
  ];
  return (
    <div className="o-table">
      <table>
        <thead>
          <tr>
            <th scope="col">지표</th>
            {models.map(model => (
              <th scope="col" key={model.id}>
                {model.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, read]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              {models.map(model => (
                <td key={model.id}>{read(model)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ApBars({ models }: { models: ComparedModel[] }) {
  return (
    <>
      <h3>평가 AP 비교</h3>
      <div className="o-bars">
        {models.map(model => (
          <div key={model.id} className="o-bar-row">
            <span>{model.label}</span>
            <i className="r" style={{ width: `${Math.max(0, Math.min(1, model.evaluationAp ?? 0)) * 100}%` }} />
            <b>{ap(model.evaluationAp)}</b>
          </div>
        ))}
      </div>
    </>
  );
}

function ConfusionMatrices({ models, policy }: { models: ComparedModel[]; policy: Policy }) {
  const [threshold, setThreshold] = useState<Threshold>('block');
  return (
    <>
      <div className="o-hd">
        <h3>혼동행렬</h3>
        <label>
          판정 기준{' '}
          <select value={threshold} onChange={event => setThreshold(event.target.value === 'auth' ? 'auth' : 'block')}>
            <option value="block">{policy.blockLabel} 이상 · 차단</option>
            <option value="auth">{policy.authLabel} 이상 · 인증 또는 차단</option>
          </select>
        </label>
      </div>
      <div className="o-table">
        <table>
          <thead>
            <tr>
              {['모델', 'TN', 'FP', 'FN', 'TP', '재현율', '정밀도'].map(column => (
                <th scope="col" key={column}>
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {models.map(model => {
              const matrix = matrixAt(model.counts, threshold);
              return (
                <tr key={model.id}>
                  <th scope="row">{model.label}</th>
                  <td>{number(matrix?.tn)}</td>
                  <td>{number(matrix?.fp)}</td>
                  <td>{number(matrix?.fn)}</td>
                  <td>{number(matrix?.tp)}</td>
                  <td>{ratio(recall(matrix))}</td>
                  <td>{ratio(precision(matrix))}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

function SelectionReason({ comparison }: { comparison: Comparison }) {
  return (
    <>
      <h3>선정 근거</h3>
      <p>
        {comparison.selected
          ? `추천 후보 · ${algorithmName(comparison.selected)}`
          : comparison.decision === 'keep_champion'
            ? '기준 모델 유지'
            : comparison.reason || '추천 후보 미확인'}
      </p>
      {Object.entries(comparison.candidates ?? {}).map(([id, candidate]) =>
        candidate.checks?.length ? (
          <div key={id}>
            <b>{algorithmName(id)}</b>
            <ul>
              {candidate.checks.map(check => (
                <li key={check.name}>
                  {check.name} · {check.passed ? '통과' : '미달'} ({check.actual})
                </li>
              ))}
            </ul>
          </div>
        ) : null,
      )}
    </>
  );
}
