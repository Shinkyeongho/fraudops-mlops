import { CASES, type ErrorCase } from '../../data/errorCases';
import { cents } from '../../shared/format';
import { DataTable, Pairs } from '../../shared/tables';
import { Tag } from '../../shared/tags';
import { LABEL_DELAY_DAYS, blockUnit, caseCost, decide, isFraud, type Assumptions } from './costs';
import { SEED } from './labels';

const KINDS = ['전체', '미탐', '오탐', '개선'] as const;
export type CaseKind = (typeof KINDS)[number];

/** 오류 거래: 대표 사례 표와 고른 거래의 상세 / Representative errors with detail */
export function ErrorCasesTab({
  a,
  kind,
  selected,
  onSelect,
}: {
  a: Assumptions;
  kind: CaseKind;
  selected: number;
  onSelect: (kind: CaseKind, id: number) => void;
}) {
  const shown = CASES.filter(x => kind === '전체' || x.kind === kind);
  const item = shown.find(x => x.id === selected) ?? shown[0];
  return (
    <section className="o-card">
      <div className="me-hd">
        <h2>대표 오류 사례</h2>
        <span className="me-meta">
          보고서 §3-4 · 대표 7건 · IEEE-CIS 원본 거래 ID <Tag kind="backtest" />
        </span>
      </div>
      <div className="me-seg" role="group" aria-label="사례 종류">
        {KINDS.map(k => (
          <button
            key={k}
            type="button"
            aria-pressed={kind === k}
            onClick={() => {
              onSelect(k, CASES.find(x => k === '전체' || x.kind === k)!.id);
            }}
          >
            {k}
          </button>
        ))}
      </div>
      <div className="me-cases">
        <DataTable columns={['유형', '원본 거래 ID', '금액', 'v1', '후보']}>
          {shown.map(x => (
            <tr key={x.id} className={x.id === item.id ? 'on' : ''} onClick={() => onSelect(kind, x.id)}>
              <td>
                <span className={'me-kind k' + x.kind}>{x.kind}</span>
              </td>
              <td>
                <button type="button" onClick={() => onSelect(kind, x.id)}>
                  {x.id}
                </button>
              </td>
              <td>{cents(x.amt)}</td>
              <td>{x.v1}</td>
              <td>{x.c}</td>
            </tr>
          ))}
        </DataTable>
        <CaseDetail item={item} a={a} />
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
  );
}

function CaseDetail({ item, a }: { item: ErrorCase; a: Assumptions }) {
  return (
    <article className="me-detail" aria-live="polite">
      <h3>
        {item.id} <span className={'me-kind k' + item.kind}>{item.kind}</span>
      </h3>
      <Pairs
        items={[
          ['거래일', `${item.day}일차`],
          ['금액', cents(item.amt)],
          ['상품·카드', item.prod],
          ['신원 정보', item.idn],
          ['실제 정답', isFraud(item) ? '사기' : '정상'],
        ]}
      />
      <Score label="LightGBM v1" s={item.v1} />
      <Score label={`LightGBM 튜닝 (시드 ${SEED})`} s={item.c} />
      <p>{item.why}</p>
      <p className="me-impact">
        {isFraud(item)
          ? `예상 미탐 손실 · 기존 ${cents(caseCost(item, item.v1, a))} → 후보 ${cents(caseCost(item, item.c, a))}`
          : '정상 차단 비용 · 두 모델 각 ' + cents(blockUnit(a, item.amt))}
      </p>
      <p>원본 정답 공개 {item.day + LABEL_DELAY_DAYS}일차 가정 · 평가 전용</p>
    </article>
  );
}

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
