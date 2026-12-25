import { useState } from 'react';
import { Link } from 'react-router-dom';
import { evaluation } from '../../data/backtestResults';
import { count } from '../../shared/format';
import { Tag } from '../../shared/tags';
import { AUTH, BLOCK, TOTAL, indexOf } from './costs';
import { SEED, TEST_DAYS } from './labels';
import { MatrixPair } from './MatrixTable';

/** 모델 관리용 혼동행렬 카드: 정책 기준(71점·81점)만 고름 / Compact confusion matrix card for the model view */
export function ConfusionCard() {
  const [index, pick] = useState(indexOf(BLOCK));
  return (
    <section className="o-card">
      <div className="me-hd">
        <h2>혼동행렬 · v1 vs 재학습 후보</h2>
        <span className="me-meta">
          {evaluation.label} · 테스트 {TEST_DAYS}일차(거래일) {count(TOTAL)}건 · LightGBM 후보(시드 {SEED}){' '}
          <Tag kind="backtest" />
        </span>
      </div>
      <div className="me-seg" role="group" aria-label="기준 점수 선택">
        {[BLOCK, AUTH].map(s => (
          <button
            key={s}
            type="button"
            aria-pressed={index === indexOf(s)}
            onClick={() => pick(indexOf(s))}
            className="policy"
          >
            {s === BLOCK ? '81점 차단 기준' : '71점 추가 인증 이상'}
          </button>
        ))}
      </div>
      <MatrixPair index={index} />
      <p className="me-note">
        후보 칸의 ± 는 v1 대비 변화, 초록은 좋아진 쪽입니다. 아래 비교 표는 시드 {evaluation.seeds.length}개 평균이라
        숫자가 조금 다를 수 있습니다. 다른 기준 점수는 <Link to="/admin/errors">성능·비용 분석</Link>에서 볼 수
        있습니다.
      </p>
    </section>
  );
}
