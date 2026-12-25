import { useState } from 'react';
import { Link } from 'react-router-dom';
import { cents, count, dollars, percent } from '../../shared/format';
import { CostForm, type CostProps } from './CostForm';
import { BLOCK, CANDIDATE, TOTAL, V1, bill, blockUnit, matrix, rowAt } from './costs';
import { SEED, TEST_DAYS } from './labels';

/** 대시보드 요약 줄 / Dashboard summary of backtest errors and cost */
export function ModelHealthStrip({ a, apply }: CostProps) {
  const [expanded, toggle] = useState(false);
  const v = matrix(rowAt(V1, BLOCK)),
    c = matrix(rowAt(CANDIDATE, BLOCK)),
    cv = bill(V1, a).total,
    cc = bill(CANDIDATE, a).total;
  return (
    <section className="o-card me-strip" aria-label="운영 모델 오탐·미탐 요약">
      <div className="me-strip-hd">
        <b>운영 모델 성능 · 81점 차단 기준 · 백테스트</b>
        <button
          type="button"
          className="secondary"
          aria-expanded={expanded}
          aria-controls="dashboard-costs"
          onClick={() => toggle(!expanded)}
        >
          {expanded ? '비용 가정 닫기 ▴' : '비용 가정 설정 ▾'}
        </button>
        <Link to="/admin/errors" className="me-strip-link">
          성능·비용 상세 분석 →
        </Link>
      </div>
      <dl>
        <div>
          <dt>재현율</dt>
          <dd>
            {percent(v.rec)} <small>후보 {percent(c.rec)}</small>
          </dd>
        </div>
        <div>
          <dt>정밀도</dt>
          <dd>
            {percent(v.prec)} <small>후보 {percent(c.prec)}</small>
          </dd>
        </div>
        <div>
          <dt>오탐 · 막힌 정상</dt>
          <dd>
            {count(v.fp)}건 <small>후보 {count(c.fp)}건</small>
          </dd>
        </div>
        <div>
          <dt>미탐 · 놓친 사기</dt>
          <dd>
            {count(v.fn)}건 <small>후보 {count(c.fn)}건</small>
          </dd>
        </div>
        <div aria-live="polite">
          <dt>예상 비용 · 71점 인증 포함</dt>
          <dd>
            {dollars(cv)} <small>후보 {dollars(cc)}</small>
          </dd>
        </div>
      </dl>
      <p className="me-note">
        {TEST_DAYS}일차(거래일) 평가 거래 {count(TOTAL)}건 · LightGBM v1과 튜닝 후보(시드 {SEED}) · 정상 차단{' '}
        {cents(blockUnit(a))}/건 · 인증 {cents(a.auth)}/회 · 미회수율 {a.loss}% · 인증 방지율 {a.prevent}%
      </p>
      <div id="dashboard-costs" hidden={!expanded}>
        {expanded && (
          <div className="me">
            <CostForm a={a} apply={apply} />
          </div>
        )}
      </div>
    </section>
  );
}
