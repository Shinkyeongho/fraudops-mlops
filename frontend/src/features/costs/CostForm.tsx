import { useState } from 'react';
import { defaultCosts, type Assumptions } from './costs';

export type CostProps = { a: Assumptions; apply: (value: Assumptions) => void };

/** 비용 가정 입력. 다시 계산을 눌러야 적용된다 / Assumptions apply on submit */
export function CostForm({ a, apply }: CostProps) {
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
            edit(defaultCosts);
            apply(defaultCosts);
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
