/** 모델 비교 그래프 2개 (교체 조건 · 탐지 결과) / Model comparison charts
 * 예시 데이터: docs/evaluation/02-retrain-seed-results.md (시드 42), 같은 거래 162~182일차(거래일) 58,731건.
 * 고정 예시라 SVG 파일로 둠. 화면 색(CSS 변수)을 따르도록 글자 그대로 끼워 넣음. 실제 비교 API가 생기면 값으로 그리도록 바꿈. */
import type { ReactNode } from 'react';
import { CardHeader } from '../../shared/headings';
import decisionOutcome from './decisionOutcome.svg?raw';
import replaceConditions from './replaceConditions.svg?raw';

export function ModelCharts({ tag }: { tag: ReactNode }) {
  return (
    <div className="o-grid2 o-mcharts">
      <section className="o-card">
        <CardHeader title="교체 조건 5개 · 모두 통과해야 교체 대상">{tag}</CardHeader>
        <p className="o-muted o-mlegend">
          커밋된 고정 백테스트 기준 (시드 42) · 세로선 = 기준 · 오른쪽이면 통과 <b className="lg">● LightGBM</b>{' '}
          <b className="xg">◆ XGBoost</b>
        </p>
        <div dangerouslySetInnerHTML={{ __html: replaceConditions }} />
      </section>
      <section className="o-card">
        <CardHeader title="판정 결과 비교 · 사기 확정 기준 58,731건">{tag}</CardHeader>
        <p className="o-muted o-mlegend">
          확정 정답(약 120일 뒤)으로 채점 · 낮을수록 좋음 · % = v1 대비 <b className="v1">■ v1</b>{' '}
          <b className="lg">■ LightGBM</b> <b className="xg">■ XGBoost</b>
        </p>
        <div dangerouslySetInnerHTML={{ __html: decisionOutcome }} />
      </section>
    </div>
  );
}
