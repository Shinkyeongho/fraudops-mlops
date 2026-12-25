import { useState } from 'react';
import type { Evidence } from '../../../data/backtestResults';
import { count } from '../../../shared/format';
import { DataTable } from '../../../shared/tables';
import { BASE, LIGHTGBM, XGBOOST, money } from './evidenceData';

/** 모델별 부분 비용. 단가는 이 표에만 적용된다 / Partial cost by model; units apply to this table only */
export function PartialCosts({ selected }: { selected: Evidence }) {
  const [fee, setFee] = useState(50);
  const [auth, setAuth] = useState(1);
  const [loss, setLoss] = useState(100);
  const costs = (model: Evidence) => {
    const parts = { missed: (model.amount * loss) / 100, blocked: model.blocked * fee, auth: model.challenges * auth };
    return { ...parts, total: parts.missed + parts.blocked + parts.auth };
  };
  return (
    <section className="o-card">
      <div className="ev-heading">
        <h2>모델별 부분 비용 · 인증 후 사기 손실 제외</h2>
        <span>가정값 · USD</span>
      </div>
      <div className="ev-controls">
        <UnitSelect
          label="미탐 손실률"
          value={loss}
          onChange={setLoss}
          options={[50, 75, 100]}
          text={value => value + '%'}
        />
        <UnitSelect label="정상 차단 1건" value={fee} onChange={setFee} options={[10, 50, 100]} text={money} />
        <UnitSelect label="추가 인증 1건" value={auth} onChange={setAuth} options={[0.5, 1, 3]} text={money} />
      </div>
      <DataTable columns={['모델', '미탐 손실', '정상 차단 비용', '추가 인증 비용', '부분 합계', 'v1 대비 절감']}>
        {[...new Set([BASE, LIGHTGBM, XGBOOST, selected])].map(model => {
          const cost = costs(model);
          return (
            <tr key={model.name}>
              <td>{model.name}</td>
              <td>{money(cost.missed)}</td>
              <td>{money(cost.blocked)}</td>
              <td>{money(cost.auth)}</td>
              <td>
                <b>{money(cost.total)}</b>
              </td>
              <td>{model === BASE ? '—' : count(costs(BASE).total - cost.total)}</td>
            </tr>
          );
        })}
      </DataTable>
      <p>
        71점 미만 사기 금액에 손실률을 곱하고, 정상 차단과 추가 인증 건당 비용을 더합니다. 정상 차단 단가는 이탈·상담
        비용 가정입니다. 인증 후 사기 손실은 자료가 없어 제외했습니다. 단가 변경은 이 표에만 적용됩니다.
      </p>
    </section>
  );
}

function UnitSelect({
  label,
  value,
  onChange,
  options,
  text,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  options: number[];
  text: (value: number) => string;
}) {
  return (
    <label>
      {label}
      <select value={value} onChange={e => onChange(+e.target.value)}>
        {options.map(option => (
          <option key={option} value={option}>
            {text(option)}
          </option>
        ))}
      </select>
    </label>
  );
}
