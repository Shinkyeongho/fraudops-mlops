import type { CSSProperties } from 'react';
import { DataTable } from '../../shared/tables';
import { Tag } from '../../shared/tags';

const LAST_DAY = 302;
/** 거래일 구간을 막대의 위치와 너비로 / Day range to bar position */
const span = (from: number, to: number): CSSProperties => ({
  left: (from / LAST_DAY) * 100 + '%',
  width: ((to - from + 1) / LAST_DAY) * 100 + '%',
});
/** [구간, 첫날, 끝날, 색 이름] ml/config.py SPLITS / Data split */
const PERIODS: [string, number, number, string][] = [
  ['학습', 1, 101, 'tr'],
  ['검증·임계값', 102, 130, 'va'],
  ['운영 재생', 131, 161, 'si'],
  ['최종 테스트', 162, 182, 'te'],
];
/** [지표, 라벨 확정 전에도 볼 수 있는가] / Whether a metric is available before labels mature */
const METRICS: [string, boolean][] = [
  ['거래 건수·금액 분포', true],
  ['위험 점수 분포', true],
  ['추가 인증·차단 비율', true],
  ['막힌 정상(오탐) 건수', false],
  ['놓친 사기(미탐) 금액', false],
  ['재현율·정밀도', false],
  ['학습용 구간만 재학습 가능', false],
];

/** 라벨 지연: 언제 오탐·미탐을 알 수 있는가 / When errors become knowable */
export function LabelDelayTab() {
  return (
    <section className="o-card">
      <div className="me-hd">
        <h2>라벨 지연 · 언제 오탐·미탐을 알 수 있나</h2>
        <span className="me-meta">
          팀 설정 ml/config.py <Tag kind="sim" />
        </span>
      </div>
      <div className="me-time" aria-label="데이터 구간과 라벨 확정 시점">
        {PERIODS.map(([name, from, to, cls]) => (
          <div key={name} className={'seg ' + cls} style={span(from, to)}>
            <b>{name}</b>
            <small>
              {from}~{to}일
            </small>
          </div>
        ))}
        <div className="seg lab" style={span(251, LAST_DAY)}>
          <b>재생·테스트 거래 정답 확정</b>
          <small>251~302일차(거래일)</small>
        </div>
      </div>
      <p className="me-note">
        팀 시뮬레이션은 거래일 + 120일에 정답(isFraud)을 공개합니다(LABEL_MATURITY_DAYS). 131~161일차(거래일) 재생
        거래의 정답은 251일차 이후에야 확정되므로 재생하는 동안에는 오탐·미탐을 셀 수 없습니다. 120일은 팀 설정이며 실제
        카드사 기준으로 확인한 값이 아닙니다.
      </p>
      <DataTable className="me-lag" columns={['볼 수 있는 지표', '라벨 확정 전', '라벨 확정 후']}>
        {METRICS.map(([name, beforeLabel]) => (
          <tr key={name}>
            <td>{name}</td>
            <td className={beforeLabel ? 'me-good' : 'me-no'}>{beforeLabel ? '가능' : '불가'}</td>
            <td className="me-good">가능</td>
          </tr>
        ))}
      </DataTable>
      <p className="me-note">
        그래서 드리프트는 확정 전 분포 변화로 먼저 감지하고, 성능 하락은 확정 후 같은 거래군으로 확인합니다. 미확정
        거래는 재학습 대상에서 빠집니다.
      </p>
    </section>
  );
}
