import type { ReactNode } from 'react';
import { labelOf } from './decision';

export type TagKind = 'live' | 'example' | 'backend' | 'backtest' | 'sim' | 'assume';
const TAG_TEXT: Record<TagKind, string> = {
  live: '연결됨',
  example: '예시',
  backend: '미연동',
  backtest: '백테스트',
  sim: '시뮬레이션',
  assume: '비용 가정',
};

/** 데이터 출처 딱지: 연결됨(서버 응답) · 예시(문서 숫자) · 미연동 / Data source tag */
export function Tag({ kind, title, children }: { kind: TagKind; title?: string; children?: ReactNode }) {
  return (
    <span className={'o-tag ' + kind} title={title}>
      {children ?? TAG_TEXT[kind]}
    </span>
  );
}

/** 출처 줄 / Source line under a card */
export function Source({ children }: { children: ReactNode }) {
  return <p className="o-source">출처 · {children}</p>;
}

/** 거래 대응 상태 / Decision status */
export function Badge({ status }: { status: string }) {
  return (
    <span className={'badge ' + status.toLowerCase()}>
      <i />
      {labelOf(status)}
    </span>
  );
}

/** 담당자 이름표 / Admin name chip */
export function UserChip({ name, children }: { name: string; children?: ReactNode }) {
  return (
    <span className="o-who-chip">
      <i>{name.slice(0, 1).toUpperCase()}</i>
      {name}
      {children}
    </span>
  );
}
