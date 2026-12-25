import type { Api } from '../../api/client';
import { days, driftBacktest, type DriftWindow } from '../../data/backtestResults';
import { count } from '../../shared/format';
import { CardHeader, PageTitle } from '../../shared/headings';
import { DataTable } from '../../shared/tables';
import { Source, Tag } from '../../shared/tags';
import { DriftMonitorCard } from './DriftMonitorCard';
import { useDriftReport } from './driftReport';

/** 드리프트 (재현율 하락) / Drift view */
export function DriftView({ demo, api }: { demo: boolean; api: Api }) {
  const drift = useDriftReport(api, !demo);
  return (
    <>
      <PageTitle
        title="드리프트"
        subtitle="시간이 지나며 모델이 잡는 사기가 줄어드는지 봅니다. 줄어들면 재학습 근거가 됩니다."
      />
      <DriftMonitorCard demo={demo} state={drift} />
      <RecallByPeriod />
      <DataSplit />
      <WeeklyDistribution />
      <WeeklyRecall />
    </>
  );
}

/** v1 고정 백테스트의 구간별 성능. 출처는 카드 아래에 적음 / Fixed v1 backtest by period */
const PERIODS = [
  { name: 'valid', days: '102~130일차(거래일)', recall: 46.9, precision: 89.8 },
  { name: 'sim', days: '131~161일차(거래일)', recall: 35.1, precision: 81.8 },
  { name: 'final', days: '162~182일차(거래일)', recall: 36.9, precision: 82.7 },
];
function RecallByPeriod() {
  return (
    <section className="o-card">
      <CardHeader title="81점 기준 재현율 · 정밀도 (v1)">
        <Tag kind="example" />
      </CardHeader>
      <div className="o-bars">
        {PERIODS.map(p => (
          <div key={p.name} className="o-bar">
            <small>
              {p.name} · {p.days}
            </small>
            <Bar label="재현율" value={p.recall} className="r" />
            <Bar label="정밀도" value={p.precision} className="p" />
          </div>
        ))}
      </div>
      <p className="o-note">
        재현율 46.9% → 36.9%: 시간이 지나며 놓치는 사기가 늘었습니다. v1 학습 때 정한 임계값 0.185도 이 기간엔 재현율
        58%밖에 안 됩니다.
      </p>
      <Source>docs/evaluation/seo-data-model.md §2, §3-3-1</Source>
    </section>
  );
}
function Bar({ label, value, className }: { label: string; value: number; className: string }) {
  return (
    <div className="o-bar-row">
      <span>{label}</span>
      <i style={{ width: value + '%' }} className={className} />
      <b>{value}%</b>
    </div>
  );
}

/** [구간, 일차, 건수, 사기율, 용도] / Chronological data split */
const SPLIT = [
  ['train', '1~101', '356,216', '3.38%', '학습'],
  ['valid', '102~130', '88,957', '4.04%', '모델 선택'],
  ['sim', '131~161', '86,636', '3.26%', '운영 시뮬레이션'],
  ['final', '162~182', '58,731', '3.76%', '최종 테스트'],
];
function DataSplit() {
  return (
    <section className="o-card">
      <CardHeader title="데이터 구간 (시간순)">
        <Tag kind="example" />
      </CardHeader>
      <DataTable columns={['구간', '일차', '건수', '사기율', '용도']}>
        {SPLIT.map(row => (
          <tr key={row[0]}>
            {row.map((cell, i) => (
              <td key={i}>{cell}</td>
            ))}
          </tr>
        ))}
      </DataTable>
      <Source>docs/evaluation/seo-data-model.md §1-2</Source>
    </section>
  );
}

const psi = (value: DriftWindow['amountPsi']) => (value == null ? '제외 (3일 구간)' : value.toFixed(4));
function WeeklyDistribution() {
  const { baselineDays, baselineRows, alertThreshold, windows } = driftBacktest;
  return (
    <section className="o-card">
      <CardHeader title="주간 분포 변화 · 라벨 전 지표 (v1 고정 백테스트)">
        <Tag kind="example" title="고정 백테스트 · 운영 DB 아님" />
      </CardHeader>
      <p className="o-muted">
        기준 {days(baselineDays)}일차(거래일) {count(baselineRows)}건과 7일 단위로 비교 · 같은 v1 점수라 모델 교체 영향
        없이 기간 변화만 봅니다 · 경보 임계값 {alertThreshold ?? '미설정'}
      </p>
      <DataTable columns={['기간', '거래 수', '거래 금액 PSI', 'v1 점수 PSI']}>
        {windows.map(w => (
          <tr key={w.days[0]}>
            <td>{days(w.days)}일차</td>
            <td>{count(w.rows)}</td>
            <td>{psi(w.amountPsi)}</td>
            <td>{psi(w.scorePsi)}</td>
          </tr>
        ))}
      </DataTable>
      <p className="o-note">
        7일 구간 PSI가 모두 0.012 이하로, 이 기간 입력·점수 분포는 거의 그대로입니다. 그런데도 아래 재현율은 검증
        구간보다 낮습니다. 분포만 보면 놓치는 성능 저하가 있어서, 라벨이 확정된 뒤의 재현율을 따로 봅니다.
      </p>
      <Source>docs/evaluation/kyeongho-challenger-monitoring/drift-backtest.json (신경호, 487d1e4)</Source>
    </section>
  );
}
function WeeklyRecall() {
  return (
    <section className="o-card">
      <CardHeader title="주간 재현율 · 라벨 확정 후 지표 (v1 고정 백테스트)">
        <Tag kind="example" title="IEEE-CIS 역사 라벨 · 운영 DB 아님" />
      </CardHeader>
      <DataTable columns={['기간', '거래 수', '실제 사기', '71점 이상 재현율', '81점 이상 재현율']}>
        {driftBacktest.windows
          .filter(w => w.recall81 != null)
          .map(w => (
            <tr key={w.days[0]}>
              <td>{days(w.days)}일차</td>
              <td>{count(w.rows)}</td>
              <td>{w.fraud?.toLocaleString('en-US')}</td>
              <td>{w.recall71}%</td>
              <td>{w.recall81}%</td>
            </tr>
          ))}
      </DataTable>
      <Source>같은 파일 · 162~182일차 저장된 v1 점수와 역사 라벨 연결</Source>
    </section>
  );
}
