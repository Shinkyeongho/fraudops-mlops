import { CardHeader } from '../../shared/headings';
import { FactList } from '../../shared/tables';
import { Source, Tag, UserChip } from '../../shared/tags';
import type { CurrentModel } from './currentModel';

const UNKNOWN = '미확인';

/** 운영 모델 카드: Registry champion과 실제 서빙 버전을 따로 표시 / Current model: registry champion vs serving version */
export function CurrentModelCard({ model }: { model?: CurrentModel }) {
  const serving = model?.serving;
  const champion = model?.registry_version;
  const mismatch = !!(champion && serving && serving.version !== champion);
  return (
    <section className="o-card">
      <CardHeader title="현재 운영 모델">
        <Tag kind={serving || champion ? 'live' : 'backend'} title="관리자 모델 조회 API" />
      </CardHeader>
      <FactList
        items={[
          ['Registry 모델', model?.model_name ?? UNKNOWN],
          ['Registry champion', champion ? `v${champion}` : UNKNOWN],
          [
            '실제 서빙 버전',
            <>
              {serving ? `v${serving.version}` : UNKNOWN}
              {mismatch && <b className="o-warn-text"> · champion과 다름</b>}
            </>,
          ],
          ['응답 인스턴스', serving?.instance ?? UNKNOWN],
          ['알고리즘 · 피처', serving ? `${serving.algorithm ?? UNKNOWN} · ${serving.feature_count}개` : UNKNOWN],
          ['학습일', serving?.trained_at ? serving.trained_at.slice(0, 10) : UNKNOWN],
          ['검증 AP', validationText(serving)],
        ]}
      />
      <Source>관리자 모델 조회 API · 서빙 정보는 이 요청에 응답한 인스턴스 기준</Source>
    </section>
  );
}

function validationText(serving?: CurrentModel['serving']) {
  if (serving?.validation_ap == null) return UNKNOWN;
  const { validation_ap: ap, validation_period: period } = serving;
  return ap.toFixed(3) + (period ? ` (${period}일차(거래일))` : '');
}

/** 샘플 모드에서 보여 주는 문서 기록 / Documented values for sample mode */
export function SampleModelCard() {
  return (
    <section className="o-card">
      <CardHeader title="현재 운영 모델">
        <Tag kind="example" />
      </CardHeader>
      <FactList
        items={[
          ['이름', 'fraud-model'],
          ['버전', 'v1 · @champion'],
          ['알고리즘', 'LightGBM · 피처 470개'],
          ['학습일', '2026-12-11'],
          ['검증 AP', '0.666 (102~130일차(거래일))'],
          ['전환 담당자', <UserChip name="fraudops"> (관리자)</UserChip>],
          ['전환 사유', '첫 배포'],
        ]}
      />
      <Source>docs/evaluation/seo-data-model.md 머리 표</Source>
    </section>
  );
}
