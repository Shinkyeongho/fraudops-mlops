/**
 * 성능·비용 분석 / Error and cost analysis
 * - 오탐·미탐 혼동행렬, 임계값별 예상 비용, 단가 민감도, 대표 오류 사례, 라벨 지연
 * - 서버 API를 호출하지 않는다. 화면 숫자는 백테스트 결과와 사용자가 고른 비용 가정으로만 계산한다.
 */
import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { count, dollars, percent } from '../../shared/format';
import { Tag } from '../../shared/tags';
import { CaseTab } from './CaseTab';
import { CompareTable } from './CompareTable';
import type { CostProps } from './CostForm';
import { CostTab } from './CostTab';
import { ErrorCasesTab, type CaseKind } from './ErrorCasesTab';
import { LabelDelayTab } from './LabelDelayTab';
import { MatrixTab } from './MatrixTab';
import { ThresholdTab } from './ThresholdTab';
import { BLOCK, CANDIDATE, TOTAL, V1, bill, indexOf, matrix, rowAt, saving, type Assumptions } from './costs';
import { SEED, TEST_DAYS } from './labels';

const SRC = 'https://github.com/GitJANG961013/fraudops-mlops/blob/3b2312728f50532b6b4fa7edcee18acc3436fa12/';
const TABS = ['사례 분석', '비용 분석', '오류 거래', '혼동행렬', '임계값 비교', '라벨 지연'] as const;
type TabName = (typeof TABS)[number];

export function ErrorCostView({ a, apply }: CostProps) {
  const [tab, open] = useState<TabName>('사례 분석');
  // 탭을 옮겨도 고른 값이 남도록 여기에 둔다 / Kept here so choices survive switching tabs
  const [threshold, pickThreshold] = useState(indexOf(BLOCK));
  const [picked, pickCase] = useState<{ kind: CaseKind; id: number }>({ kind: '전체', id: 3551698 });
  const tabs: Record<TabName, () => ReactNode> = {
    '사례 분석': () => (
      <CaseTab
        a={a}
        onCost={() => open('비용 분석')}
        onDetail={id => {
          pickCase({ kind: '전체', id });
          open('오류 거래');
        }}
      />
    ),
    '비용 분석': () => <CostTab a={a} apply={apply} />,
    '오류 거래': () => (
      <ErrorCasesTab a={a} kind={picked.kind} selected={picked.id} onSelect={(kind, id) => pickCase({ kind, id })} />
    ),
    혼동행렬: () => <MatrixTab index={threshold} onPick={pickThreshold} />,
    '임계값 비교': () => <ThresholdTab a={a} index={threshold} onPick={pickThreshold} />,
    '라벨 지연': () => <LabelDelayTab />,
  };
  return (
    <div className="me">
      <div className="me-hd">
        <div>
          <h1>성능·비용 분석</h1>
          <p>
            기존 LightGBM v1과 재학습 후보 LightGBM 튜닝(시드 {SEED}) 비교 · IEEE-CIS {TEST_DAYS}일차(거래일) 평가 거래{' '}
            {count(TOTAL)}건 <Tag kind="backtest" />
          </p>
        </div>
        <Link to="/admin/models?view=evidence">모델 선정 근거 →</Link>
      </div>
      <PolicySummary a={a} />
      <div className="me-seg impact-nav">
        {TABS.map(name => (
          <button key={name} aria-pressed={tab === name} onClick={() => open(name)}>
            {name}
          </button>
        ))}
      </div>
      {tabs[tab]()}
      <Sources />
    </div>
  );
}

/** 탭을 바꿔도 그대로 보이는 71·81점 정책 요약 / Policy summary above the tabs */
function PolicySummary({ a }: { a: Assumptions }) {
  const v = matrix(rowAt(V1, BLOCK)),
    k = matrix(rowAt(CANDIDATE, BLOCK));
  const first = bill(V1, a),
    second = bill(CANDIDATE, a),
    diff = first.total - second.total;
  return (
    <div className="me-mxs impact-summary">
      <section className="o-card">
        <h2>모델 성능 · 81점 이상 차단</h2>
        <strong>정상 차단 {count(v.fp - k.fp)}건 감소</strong>
        <CompareTable
          rows={[
            ['정밀도 · 차단 중 사기', percent(v.prec), percent(k.prec)],
            ['재현율 · 사기 중 차단', percent(v.rec), percent(k.rec)],
            ['오탐 FP · 정상 차단', count(v.fp) + '건', count(k.fp) + '건'],
            ['미탐 FN · 미차단 사기', count(v.fn) + '건', count(k.fn) + '건'],
          ]}
        />
        <p>미차단 사기에는 추가 인증 대상도 포함됩니다.</p>
      </section>
      <section className="o-card">
        <h2>예상 업무 비용 · 71점 인증 + 81점 차단</h2>
        <strong>
          {saving(diff)} {first.total > 0 && '(' + percent(Math.abs(diff) / first.total, 2) + ')'}
        </strong>
        <CompareTable
          rows={[
            ['정상 차단 비용', dollars(first.blocked), dollars(second.blocked)],
            ['미탐 손실 · 71점 미만', dollars(first.missed), dollars(second.missed)],
            ['추가 인증 비용', dollars(first.challenge), dollars(second.challenge)],
            ['인증 후 남는 손실', dollars(first.residual), dollars(second.residual)],
            ['총 예상 비용', dollars(first.total), dollars(second.total)],
          ]}
        />
        <p>가정값 기준 · 실제 손실액과 고객 이탈은 측정하지 않았습니다.</p>
      </section>
    </div>
  );
}

function Sources() {
  return (
    <p className="o-source">
      출처 ·{' '}
      <a href={SRC + 'docs/evaluation/seo-data-model.md'} target="_blank" rel="noreferrer">
        데이터와 모델 검증 §3-3-1·§3-4
      </a>{' '}
      ·{' '}
      <a href={SRC + 'ml/experiments/retrain_evidence/results/threshold_table.csv'} target="_blank" rel="noreferrer">
        임계값별 원본 CSV
      </a>{' '}
      ·{' '}
      <a href={SRC + 'ml/config.py'} target="_blank" rel="noreferrer">
        ml/config.py
      </a>{' '}
      · 서버 API 호출 없음
    </p>
  );
}
