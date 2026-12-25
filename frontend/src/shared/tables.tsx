import { Fragment, type ReactNode } from 'react';

/** 가로로 넘치면 밀어 볼 수 있는 표. 줄(tr)은 화면이 넣는다 / Scrollable table; each screen supplies its rows */
export function DataTable({
  columns,
  className,
  wrapClass,
  label,
  children,
}: {
  columns: ReactNode[];
  className?: string;
  wrapClass?: string;
  /** 있으면 키보드로 밀어 볼 수 있는 영역이 된다 / Makes the wrapper a labelled, focusable region */
  label?: string;
  children: ReactNode;
}) {
  return (
    <div
      className={'o-table' + (wrapClass ? ' ' + wrapClass : '')}
      {...(label ? { tabIndex: 0, role: 'region', 'aria-label': label } : {})}
    >
      <table className={className}>
        <thead>
          <tr>
            {columns.map((column, i) => (
              <th key={i}>{column}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

/** 이름과 값 한 쌍씩 / Label and value pairs */
export function Pairs({ items, className }: { items: [string, ReactNode][]; className?: string }) {
  return (
    <dl className={className}>
      {items.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** 카드 안의 두 칸짜리 이름·값 목록 / Two-column label and value list inside a card */
export function FactList({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="o-dl">
      {items.map(([label, value]) => (
        <Fragment key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}
