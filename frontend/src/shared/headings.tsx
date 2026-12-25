import type { PropsWithChildren, ReactNode } from 'react';

/** 운영 화면 제목과 오른쪽 버튼 / Operations page heading */
export function Heading({ title, subtitle, children }: PropsWithChildren<{ title: string; subtitle: string }>) {
  return (
    <div className="heading">
      <div>
        <div className="eyebrow">FRAUD OPERATIONS</div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      <div className="actions">{children}</div>
    </div>
  );
}

/** 모델·상태 화면 제목 / Model and status page heading */
export function PageTitle({ title, subtitle, children }: PropsWithChildren<{ title: string; subtitle: ReactNode }>) {
  return (
    <div className="o-top">
      <div>
        <h1>{title}</h1>
        <p className="o-sub">{subtitle}</p>
      </div>
      {children}
    </div>
  );
}

/** 카드 제목 줄. 오른쪽에 딱지나 버튼을 넣는다 / Card title row with a tag or button on the right */
export function CardHeader({ title, children }: PropsWithChildren<{ title: ReactNode }>) {
  return (
    <div className="o-hd">
      <h2>{title}</h2>
      {children}
    </div>
  );
}
