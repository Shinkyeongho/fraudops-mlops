import { evaluation, type Evidence } from '../../../data/backtestResults';
import { count } from '../../../shared/format';
import { DataTable } from '../../../shared/tables';
import { BASE, TEST, TEST_DAYS } from './evidenceData';

const RANKED = [...evaluation.evidence].sort((a, b) => b.ap - a.ap);
/** 승인 조건. 순서는 backtestResults.ts의 checks와 같다 / Same order as `checks` in backtestResults.ts */
const CONDITIONS = [
  'AP 0.005 이상 개선',
  '81점 재현율 유지',
  '71점 재현율 유지',
  '81점 정밀도 하락 2%p 이내',
  '차단 비율 변화 30% 이내',
];
const runName = (index: number, runs: number) => (runs === 1 ? '단일 실행' : '시드 ' + evaluation.seeds[index]);

/** 모델 비교표와 고른 모델의 승인 조건 / Ranking and approval checks of the selected model */
export function ModelRanking({ selected, onSelect }: { selected: Evidence; onSelect: (model: Evidence) => void }) {
  return (
    <section className="o-card">
      <div className="ev-heading">
        <h2>모델 비교</h2>
        <span>
          테스트 {TEST_DAYS}일차(거래일) · {count(TEST.total)}건 중 사기 {count(TEST.fraud)}건
        </span>
      </div>
      <p>테스트 AP 순으로 정렬했습니다. 모델명을 선택하면 아래에서 승인 조건별 결과를 볼 수 있습니다.</p>
      <DataTable
        wrapClass="ev-rank"
        label="모델별 테스트 결과"
        columns={[
          '순위',
          '모델 구성',
          'AP',
          '미탐 <71',
          '오탐 ≥81',
          '추가 인증',
          '재현율 ≥81',
          '정밀도 ≥81',
          '승인 통과',
        ]}
      >
        {RANKED.map((r, i) => {
          const pass = r.checks.filter(seed => seed.every(Boolean)).length;
          return (
            <tr key={r.name} className={selected === r ? 'ev-current' : ''}>
              <td>{i + 1}</td>
              <td>
                <button type="button" onClick={() => onSelect(r)} aria-pressed={selected === r}>
                  {r.name}
                </button>
              </td>
              <td>
                <div className="ev-ap">
                  <i style={{ width: 100 * r.ap + '%' }} />
                  {r.ap.toFixed(3)}
                </div>
              </td>
              <td>{count(r.missed)}</td>
              <td>{count(r.blocked)}</td>
              <td>{count(r.challenges)}</td>
              <td>{r.recall.toFixed(1)}%</td>
              <td>{r.precision.toFixed(1)}%</td>
              <td>
                {r === BASE ? (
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
      </DataTable>
      <p>
        미탐은 71점 미만 사기, 오탐은 81점 이상 정상 거래입니다. 71~80점은 추가 인증으로 구분합니다. 3회 실행한 구성은
        시드별 평균을 반올림했습니다.
      </p>
      <div className="ev-checks" aria-live="polite">
        <h3>{selected.name} · 승인 조건</h3>
        {selected === BASE ? (
          <p>v1은 각 후보와 비교하는 기준 모델입니다.</p>
        ) : (
          <DataTable columns={['검증 항목', ...selected.checks.map((_, i) => runName(i, selected.checks.length))]}>
            {CONDITIONS.map((condition, i) => (
              <tr key={condition}>
                <td>{condition}</td>
                {selected.checks.map((seed, j) => (
                  <td key={j} className={seed[i] ? 'ev-pass' : 'ev-fail'}>
                    {seed[i] ? '통과' : '미달'}
                  </td>
                ))}
              </tr>
            ))}
          </DataTable>
        )}
      </div>
    </section>
  );
}
