import { useState } from 'react';
import { Link } from 'react-router-dom';
import { evaluation, days, seedText, type Evidence } from './backtestResults';
import './modelEvidence.css';

const { evidence, test, baseline, candidate } = evaluation;
const [base, light, xgb, lightBefore, , xgbBefore] = evidence;
const ranked = [...evidence].sort((a, b) => b.ap - a.ap);
const conditions = [
  'AP 0.005 이상 개선',
  '81점 재현율 유지',
  '71점 재현율 유지',
  '81점 정밀도 하락 2%p 이내',
  '차단 비율 변화 30% 이내',
];
const source = evaluation.source.url;
const n = (v: number) => v.toLocaleString('en-US');
const money = (v: number) => '$' + n(v);
const delta = (v: number) => (v > 0 ? '+' : '') + n(v);
const TEST = days(test.days),
  SELECT = days(evaluation.selectionDays);
const pp = (v: number) => Math.abs(v).toFixed(1) + '%p';
/** 두 실험 차이를 문장으로: 숫자가 바뀌면 문장도 같이 바뀐다 */
const recallText = (a: Evidence, b: Evidence) =>
  `사기 재현율은 ${pp(b.recall - a.recall)} ${b.recall >= a.recall ? '올랐' : '낮아졌'}습니다.`;
const precisionText = (a: Evidence, b: Evidence) =>
  `정밀도는 ${pp(b.precision - a.precision)} ${b.precision >= a.precision ? '올랐' : '낮아졌'}습니다.`;
const blockedText = (a: Evidence, b: Evidence) =>
  `정상 차단은 ${n(Math.abs(b.blocked - a.blocked))}건 ${b.blocked >= a.blocked ? '늘었' : '줄었'}습니다.`;

function Tuning({ before, after }: { before: Evidence; after: Evidence }) {
  return (
    <section className="o-card">
      <h3>
        {after.name} 전후 <small>테스트 AP</small>
      </h3>
      <div className="ev-change">
        {before.ap.toFixed(3)} → <strong>{after.ap.toFixed(3)}</strong>
        <span>+{(after.ap - before.ap).toFixed(3)}</span>
      </div>
      <p>
        정상 차단 {delta(after.blocked - before.blocked)}건 · 통과한 사기 {delta(after.missed - before.missed)}건
      </p>
    </section>
  );
}

function LightTrainingComparison() {
  const runs = [base, lightBefore, light];
  const measures = [
    { label: '테스트 AP', values: runs.map(r => r.ap), format: (v: number) => v.toFixed(3) },
    { label: '재현율', values: runs.map(r => r.recall), format: (v: number) => v.toFixed(1) + '%' },
    { label: '정밀도', values: runs.map(r => r.precision), format: (v: number) => v.toFixed(1) + '%' },
    { label: '정상 차단', values: runs.map(r => r.blocked), format: (v: number) => n(v) + '건', lower: true },
  ];
  return (
    <section className="o-card ev-training">
      <div className="ev-heading">
        <h2>LightGBM · 학습 데이터 확대와 튜닝 전후 비교</h2>
        <span>
          동일 평가 거래 {n(test.total)}건 · {TEST}일차(거래일)
        </span>
      </div>
      <p>
        기존 설정으로 {baseline.trainDays[1] + 1}~{candidate.trainDays[1]}일차(거래일) 거래{' '}
        {n(candidate.trainRows - baseline.trainRows)}건을 더 학습한 뒤, 같은 학습 데이터에서 설정을 조정한 결과를
        비교했습니다.
      </p>
      <div className="o-table" tabIndex={0} role="region" aria-label="LightGBM 세 가지 실험 비교">
        <table>
          <thead>
            <tr>
              <th>비교 항목</th>
              <th>① 기존 v1</th>
              <th>② 기존 설정 재학습</th>
              <th>③ 재학습 + 튜닝</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">학습 구간</th>
              {[baseline, candidate, candidate].map((r, i) => (
                <td key={i}>{days(r.trainDays)}일</td>
              ))}
            </tr>
            <tr>
              <th scope="row">학습 거래</th>
              {[baseline, candidate, candidate].map((r, i) => (
                <td key={i}>{n(r.trainRows)}건</td>
              ))}
            </tr>
            {measures.map(({ label, values, format, lower }) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                {values.map((v, i) => (
                  <td key={i} className={v === (lower ? Math.min(...values) : Math.max(...values)) ? 'ev-best' : ''}>
                    <span className="ev-measure">
                      <i aria-hidden style={{ width: (100 * v) / Math.max(...values) + '%' }} />
                      {format(v)}
                    </span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="o-grid2 ev-steps">
        <div>
          <b>① → ②　학습 거래 {(100 * (candidate.trainRows / baseline.trainRows - 1)).toFixed(1)}% 증가</b>
          <p>
            {recallText(base, lightBefore)} {blockedText(base, lightBefore)}
          </p>
        </div>
        <div>
          <b>② → ③　같은 데이터로 튜닝</b>
          <p>
            {blockedText(lightBefore, light)} {precisionText(lightBefore, light)} {recallText(lightBefore, light)}
          </p>
        </div>
      </div>
      <p>
        재현율·정밀도·정상 차단은 81점 기준입니다. AP(Average Precision, 평균 정밀도)는 기준 점수를 하나로 정하지 않고,
        기준을 높은 점수부터 낮은 점수까지 바꿔 가며 잡은 사기 비율과 그때의 정밀도를 함께 반영한 값입니다. 즉 여러
        임계값을 종합합니다. 진한 테두리 칸은 각 줄의 ①②③ 중 가장 좋은 값입니다.
      </p>
      <p>
        이 비교({evaluation.label}) 기준: ①은 기존 모델 한 개, ②와 ③은 시드 {seedText()}의 평균입니다. ①과 ②는 학습
        시기와 표본 구성도 달라 건수 증가만의 효과로 해석하기 어렵습니다.
      </p>
    </section>
  );
}

export function ModelEvidence() {
  const [selected, select] = useState(light);
  const [fee, setFee] = useState(50);
  const [auth, setAuth] = useState(1);
  const [loss, setLoss] = useState(100);
  const cost = (r: Evidence) => (r.amount * loss) / 100 + r.blocked * fee + r.challenges * auth;
  return (
    <div className="ev">
      <LightTrainingComparison />
      <section className="o-card ev-lead">
        <div className="ev-heading">
          <h2>선정 사유 · 1순위 LightGBM, 차순위 XGBoost</h2>
          <span>IEEE-CIS · 고정 백테스트</span>
        </div>
        <p>
          선택 구간({SELECT}일차(거래일)) AP는 LightGBM {light.selectionAp?.toFixed(3)}, XGBoost{' '}
          {xgb.selectionAp?.toFixed(3)}입니다. 두 후보 모두 시드 {evaluation.seeds.length}개에서 승인 조건을 모두
          충족했습니다.
        </p>
        <p>두 후보가 통과해 선택 구간 AP가 더 높은 LightGBM을 우선 검토합니다. 실제 운영 승격은 확인되지 않았습니다.</p>
        <div className="o-grid2 impact-summary">
          <section className="o-card">
            <h3>정상 고객 불편 최소화 · LightGBM</h3>
            <strong>정상 차단 16건 ↓</strong>
            <p>정상 차단 136 대 152건 · 추가 인증 117 대 144건. 차단 $50, 인증 $1이면 두 항목에서 $827 적게 듭니다.</p>
          </section>
          <section className="o-card">
            <h3>사기 탐지 건수 우선 · XGBoost</h3>
            <strong>미탐 7건 ↓</strong>
            <p>71점 미만 사기 1,203 대 1,210건 · 81점 재현율 42.6% 대 42.4%. 미탐 금액은 $289 더 큽니다.</p>
          </section>
        </div>
        <p>
          위 두 비교는 튜닝 후보의 테스트 시드 {evaluation.seeds.length}개 평균입니다.{' '}
          <Link to="/admin/errors">성능·비용 분석</Link>은 시드 {evaluation.matrixSeed} 한 번의 결과입니다.
        </p>
        <div className="o-diff">
          <b>확인 중 · 결과가 서로 다름</b>
          <p>
            12/16 Airflow 재학습 검증(같은 평가 거래 {n(test.total)}건, 로컬 실행·깃 반영 전)에서는 XGBoost가 71점·81점
            재현율 조건에 미달했습니다. 이 화면은 커밋된 백테스트 문서 기준이라 둘 다 통과로 나옵니다. ML 쪽 확인이
            끝나면 맞춥니다.
          </p>
        </div>
      </section>
      <details className="o-card impact-process">
        <summary>모델 선정 12단계 · 확인된 결과와 남은 검증</summary>
        <ol>
          {[
            [
              '문제 정의',
              `사기 ${n(test.fraud)}건 / ${n(test.total)}건. 정상만 예측해도 정확도 ${(100 * (1 - test.fraud / test.total)).toFixed(1)}%라 사기 탐지 성과를 함께 봅니다.`,
            ],
            ['지표와 비용', '선택 구간 AP로 튜닝합니다. 비용 단가는 미합의이며 사전 확정 기록이 없습니다.'],
            ['자원과 시간', '동일 탐색 횟수만 확인했습니다. 장비 예산과 학습 시간 비교 자료는 없습니다.'],
            ['후보 구성', '트리, 신경망, 선형 모델 등 기준 모델 포함 11개 구성을 비교했습니다.'],
            [
              '비교 조건',
              `후보는 ${days(candidate.trainDays)}일차(거래일) 학습, ${SELECT}일차(거래일) 선택입니다. 기존 v1은 ${days(baseline.trainDays)}일에 학습했고 테스트만 동일합니다.`,
            ],
            ['후보 압축', '튜닝 대상은 LightGBM과 XGBoost입니다. 전체 순위에서 자동 선발했다는 기록은 없습니다.'],
            ['튜닝', '각 8개 설정을 선택 구간 AP로 비교했습니다.'],
            ['안정성', `두 튜닝 후보의 시드 ${seedText()} 결과입니다. 여러 독립 테스트 기간 검증은 미확인입니다.`],
            ['운영 비용과 속도', '임계값과 예상 비용을 비교했습니다. 동일 부하 추론 p95·CPU·메모리는 미확인입니다.'],
            [
              '최종 테스트',
              `${TEST}일차(거래일)을 후보 학습에서 제외했습니다. 이미 살펴본 기간이라 새 기간 독립 검증이 남았습니다.`,
            ],
            ['후보 선정', '선택 구간 AP 기준 LightGBM 우선, XGBoost 차순위입니다.'],
            [
              '등록과 운영',
              '보고서에 MLflow fraud-model v1 등록 기록이 있습니다. 후보 배포와 실제 API 버전 일치는 미확인입니다.',
            ],
          ].map(([title, detail]) => (
            <li key={title}>
              <b>{title}</b>　{detail}
            </li>
          ))}
        </ol>
      </details>
      <div className="o-grid2">
        <Tuning before={lightBefore} after={light} />
        <Tuning before={xgbBefore} after={xgb} />
      </div>
      <section className="o-card">
        <div className="ev-heading">
          <h2>모델 비교</h2>
          <span>
            테스트 {TEST}일차(거래일) · {n(test.total)}건 중 사기 {n(test.fraud)}건
          </span>
        </div>
        <p>테스트 AP 순으로 정렬했습니다. 모델명을 선택하면 아래에서 승인 조건별 결과를 볼 수 있습니다.</p>
        <div className="o-table ev-rank" tabIndex={0} role="region" aria-label="모델별 테스트 결과">
          <table>
            <thead>
              <tr>
                {[
                  '순위',
                  '모델 구성',
                  'AP',
                  '미탐 <71',
                  '오탐 ≥81',
                  '추가 인증',
                  '재현율 ≥81',
                  '정밀도 ≥81',
                  '승인 통과',
                ].map(t => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {ranked.map((r, i) => {
                const pass = r.checks.filter(seed => seed.every(Boolean)).length;
                return (
                  <tr key={r.name} className={selected === r ? 'ev-current' : ''}>
                    <td>{i + 1}</td>
                    <td>
                      <button type="button" onClick={() => select(r)} aria-pressed={selected === r}>
                        {r.name}
                      </button>
                    </td>
                    <td>
                      <div className="ev-ap">
                        <i style={{ width: 100 * r.ap + '%' }} />
                        {r.ap.toFixed(3)}
                      </div>
                    </td>
                    <td>{n(r.missed)}</td>
                    <td>{n(r.blocked)}</td>
                    <td>{n(r.challenges)}</td>
                    <td>{r.recall.toFixed(1)}%</td>
                    <td>{r.precision.toFixed(1)}%</td>
                    <td>
                      {r === base ? (
                        '기준'
                      ) : (
                        <b className={pass ? 'ev-pass' : 'ev-fail'}>
                          {pass}/{r.checks.length}
                        </b>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p>
          미탐은 71점 미만 사기, 오탐은 81점 이상 정상 거래입니다. 71~80점은 추가 인증으로 구분합니다. 3회 실행한 구성은
          시드별 평균을 반올림했습니다.
        </p>
        <div className="ev-checks" aria-live="polite">
          <h3>{selected.name} · 승인 조건</h3>
          {selected === base ? (
            <p>v1은 각 후보와 비교하는 기준 모델입니다.</p>
          ) : (
            <div className="o-table">
              <table>
                <thead>
                  <tr>
                    <th>검증 항목</th>
                    {selected.checks.map((_, i) => (
                      <th key={i}>{selected.checks.length === 1 ? '단일 실행' : '시드 ' + evaluation.seeds[i]}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {conditions.map((c, i) => (
                    <tr key={c}>
                      <td>{c}</td>
                      {selected.checks.map((seed, j) => (
                        <td key={j} className={seed[i] ? 'ev-pass' : 'ev-fail'}>
                          {seed[i] ? '통과' : '미달'}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
      <section className="o-card">
        <div className="ev-heading">
          <h2>모델별 부분 비용 · 인증 후 사기 손실 제외</h2>
          <span>가정값 · USD</span>
        </div>
        <div className="ev-controls">
          <label>
            미탐 손실률
            <select value={loss} onChange={e => setLoss(+e.target.value)}>
              {[50, 75, 100].map(v => (
                <option key={v} value={v}>
                  {v}%
                </option>
              ))}
            </select>
          </label>
          <label>
            정상 차단 1건
            <select value={fee} onChange={e => setFee(+e.target.value)}>
              {[10, 50, 100].map(v => (
                <option key={v} value={v}>
                  {money(v)}
                </option>
              ))}
            </select>
          </label>
          <label>
            추가 인증 1건
            <select value={auth} onChange={e => setAuth(+e.target.value)}>
              {[0.5, 1, 3].map(v => (
                <option key={v} value={v}>
                  {money(v)}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="o-table">
          <table>
            <thead>
              <tr>
                <th>모델</th>
                <th>미탐 손실</th>
                <th>정상 차단 비용</th>
                <th>추가 인증 비용</th>
                <th>부분 합계</th>
                <th>v1 대비 절감</th>
              </tr>
            </thead>
            <tbody>
              {[...new Set([base, light, xgb, selected])].map(r => (
                <tr key={r.name}>
                  <td>{r.name}</td>
                  <td>{money((r.amount * loss) / 100)}</td>
                  <td>{money(r.blocked * fee)}</td>
                  <td>{money(r.challenges * auth)}</td>
                  <td>
                    <b>{money(cost(r))}</b>
                  </td>
                  <td>{r === base ? '—' : n(cost(base) - cost(r))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          71점 미만 사기 금액에 손실률을 곱하고, 정상 차단과 추가 인증 건당 비용을 더합니다. 정상 차단 단가는 이탈·상담
          비용 가정입니다. 인증 후 사기 손실은 자료가 없어 제외했습니다. 단가 변경은 이 표에만 적용됩니다.
        </p>
      </section>
      <section className="o-card">
        <h2>운영 전 확인 사항</h2>
        <p>
          모델별 추론 p95 · CPU 사용률 · 최대 메모리 사용량은 비교 자료에 실측값이 없습니다. 동일 장비와 입력 부하에서
          측정이 필요합니다.
        </p>
        <p>
          두 모델은 각각 8개 설정을 비교했습니다. 실험 중 이미 확인한 테스트 기간을 다시 사용했으므로 운영 승격 전 새
          확정 거래로 재검증이 필요합니다.
        </p>
        <a href={source + '02-retrain-model-evidence.md'} target="_blank" rel="noreferrer">
          모델 선정 보고서 ↗
        </a>
        <a href={source + '02-retrain-seed-results.md'} target="_blank" rel="noreferrer">
          시드별 승인 기록 ↗
        </a>
      </section>
    </div>
  );
}
