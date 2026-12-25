import { Link, useSearchParams } from 'react-router-dom';
import { PageTitle } from '../../shared/headings';
import { LiveComparison } from '../retraining/LiveComparison';
import { ModelEvidence } from './evidence/ModelEvidence';
import { ModelOverview, type ModelViewProps } from './ModelOverview';

/** 모델 관리: 운영 현황과 선정 근거 / Model management: operation and selection evidence */
export function ModelView(p: ModelViewProps) {
  const [params] = useSearchParams();
  const evidence = params.get('view') === 'evidence';
  return (
    <>
      <PageTitle title="모델 관리" subtitle="운영 모델과 후보의 성능, 비용, 승인 결과를 비교합니다." />
      <div className="evidence-tabs" role="group" aria-label="모델 관리 화면">
        <Link to="/admin/models" aria-current={!evidence ? 'page' : undefined}>
          운영 현황
        </Link>
        <Link to="?view=evidence" aria-current={evidence ? 'page' : undefined}>
          선정 근거
        </Link>
      </div>
      {evidence ? (
        <>
          {p.run && <LiveComparison run={p.run} view="evidence" />}
          <ModelEvidence />
        </>
      ) : (
        <ModelOverview {...p} />
      )}
    </>
  );
}
