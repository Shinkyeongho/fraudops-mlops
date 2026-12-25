import type { ThresholdRow } from '../../data/backtestResults';
import { cents, count, dollars } from '../../shared/format';
import { DataTable } from '../../shared/tables';
import { CompareTable } from './CompareTable';
import { CostForm, type CostProps } from './CostForm';
import { AUTH, BLOCK, CANDIDATE, V1, bill, blockUnit, rowAt, saving } from './costs';

const FEES = [10, 50, 100];
/** 71점 미만으로 그냥 통과한 사기 / Fraud below the auth threshold */
const missedText = (rows: ThresholdRow[]) => {
  const { missed, missedAmount } = rowAt(rows, AUTH);
  return `${count(missed)}건 · ${dollars(missedAmount)}`;
};

/** 비용 분석: 항목별 계산과 단가 민감도 / Cost breakdown and fee sensitivity */
export function CostTab({ a, apply }: CostProps) {
  const v = bill(V1, a),
    c = bill(CANDIDATE, a);
  return (
    <>
      <CostForm a={a} apply={apply} />
      <section className="o-card">
        <h2>어떤 거래에서 비용이 발생했나요?</h2>
        <p>
          확정 정답과 정책을 대조한 예상액입니다. 81점 기준 미탐 중 71~80점 거래는 추가 인증을 거치므로 손실을 따로
          계산합니다.
        </p>
        <CompareTable
          rows={[
            ['① 71점 미만 사기 · 인증 없이 진행', missedText(V1), missedText(CANDIDATE)],
            ['미탐 손실 × ' + a.loss + '%', dollars(v.missed), dollars(c.missed)],
            [
              '② 81점 이상 정상 · 차단 × ' + cents(blockUnit(a)),
              count(rowAt(V1, BLOCK).blocked) + '건 · ' + dollars(v.blocked),
              count(rowAt(CANDIDATE, BLOCK).blocked) + '건 · ' + dollars(c.blocked),
            ],
            [
              '③ 71~80점 전체 · 인증 × ' + cents(a.auth),
              v.requests + '건 · ' + dollars(v.challenge),
              c.requests + '건 · ' + dollars(c.challenge),
            ],
            [
              '인증 구간 중 실제 사기',
              v.exposedCount + '건 · ' + dollars(v.exposed),
              c.exposedCount + '건 · ' + dollars(c.exposed),
            ],
            [
              '④ 인증 후 손실 · 사기 금액 × ' + Number((100 - a.prevent).toFixed(2)) + '% × ' + a.loss + '%',
              dollars(v.residual),
              dollars(c.residual),
            ],
            ['총 예상 비용 · 손실과 처리 비용 합계', dollars(v.total), dollars(c.total)],
          ]}
        />
        <p>
          인증 건수는 71점 이상 건수에서 81점 이상 건수를 뺐습니다. 인증 구간 사기 금액도 두 임계값의 미탐 금액
          차이입니다. 달러 단위로 반올림해 표시합니다.
        </p>
      </section>
      <section className="o-card">
        <h2>정상 차단 단가를 바꿔도 결과가 같을까요?</h2>
        <DataTable columns={['건당 고정비', '기존 v1', '후보', '후보 적용 시']}>
          {FEES.map(fee => {
            const b = { ...a, fee },
              old = bill(V1, b).total,
              next = bill(CANDIDATE, b).total;
            return (
              <tr key={fee}>
                <th>{dollars(fee)}</th>
                <td>{dollars(old)}</td>
                <td>{dollars(next)}</td>
                <td>{saving(old - next)}</td>
              </tr>
            );
          })}
        </DataTable>
        <p>
          다른 가정을 유지했을 때 세 조건 중{' '}
          {FEES.filter(fee => bill(V1, { ...a, fee }).total > bill(CANDIDATE, { ...a, fee }).total).length}개에서 후보의
          예상 비용이 낮습니다.
        </p>
      </section>
    </>
  );
}
