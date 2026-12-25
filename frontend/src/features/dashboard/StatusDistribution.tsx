import { ShieldCheck } from 'lucide-react';
import type { Transaction } from '../../api/types';
import { STATUS_COLORS, labels } from '../../shared/decision';

const STATUSES = Object.entries(STATUS_COLORS);
const countOf = (items: Transaction[], status: string) => items.filter(t => t.status === status).length;

/** 실제 판정 비율로 도넛 색 나눔 / Donut colours from real status shares */
function donutBackground(items: Transaction[]) {
  let at = 0;
  const parts = STATUSES.map(([status, color]) => {
    const from = at;
    at += (countOf(items, status) / items.length) * 100;
    return `${color} ${from}% ${at}%`;
  });
  return `conic-gradient(${parts.join(',')})`;
}

/** 거래가 어떤 판정을 받았는지 도넛과 범례로 / Decision shares as a donut and legend */
export function StatusDistribution({ items, demo, busy }: { items: Transaction[]; demo: boolean; busy: boolean }) {
  return (
    <section className="panel">
      <div className="panel-title">
        <div>
          <h2>거래 대응 현황</h2>
          <p>{demo ? '샘플 거래의 정책 대응 분포' : '최근 거래 100건의 판정 분포 · 날짜와 무관'}</p>
        </div>
        <span className="subtle-tag">{demo ? 'SAMPLE' : 'LATEST 100'}</span>
      </div>
      {items.length ? (
        <Distribution items={items} title={demo ? '전체 샘플 거래' : '최근 거래'} fixedDonut={demo} />
      ) : (
        <div className="empty">
          {busy
            ? '거래 조회 중…'
            : '아직 들어온 거래가 없습니다. 과거 거래 재생에서 결제 API로 보내기를 누르면 채워집니다.'}
        </div>
      )}
      <div className="panel-foot">
        <ShieldCheck size={15} />
        정책 판정은 서버의 상태와 사유를 기준으로 표시합니다.
        {!demo && ' 날짜별 판정 분포 API가 없어서 거래 목록 최신 100건으로 셉니다.'}
      </div>
    </section>
  );
}

/** fixedDonut: 샘플 모드에서는 스타일 파일의 고정 그림을 쓴다 / Sample mode keeps the stylesheet's fixed donut */
function Distribution({ items, title, fixedDonut }: { items: Transaction[]; title: string; fixedDonut: boolean }) {
  return (
    <div className="distribution">
      <div className="donut" style={fixedDonut ? undefined : { background: donutBackground(items) }}>
        <div>
          <small>{title}</small>
          <strong>
            {items.length}
            <span>건</span>
          </strong>
        </div>
      </div>
      <div className="legend">
        {STATUSES.map(([status, color]) => (
          <div key={status}>
            <i style={{ background: color }} />
            <span>{labels[status]}</span>
            <b>
              {countOf(items, status)}
              <small>건</small>
            </b>
          </div>
        ))}
      </div>
    </div>
  );
}
