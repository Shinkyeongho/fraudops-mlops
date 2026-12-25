import { useState } from 'react';
import { Link } from 'react-router-dom';
import { days, evaluation } from '../../data/backtestResults';
import { caseById } from '../../data/errorCases';
import { cents } from '../../shared/format';
import { LABEL_DELAY_DAYS, caseCost, decide, isFraud, type Assumptions } from './costs';
import { SEED } from './labels';

/** 개선, 오탐, 미탐을 하나씩 / One improvement, one false positive, one miss */
const PICKED = [3566631, 3551698, 3550264];

/** 사례 분석: 같은 거래에 두 모델이 준 점수와 비용 / One transaction scored by both models */
export function CaseTab({
  a,
  onCost,
  onDetail,
}: {
  a: Assumptions;
  onCost: () => void;
  onDetail: (id: number) => void;
}) {
  const [id, choose] = useState<number>(PICKED[0]);
  const [revealed, reveal] = useState(true);
  const item = caseById(id);
  const { amt, day, prod, idn, v1, c } = item;
  const fraud = isFraud(item);
  const loss = (score: number) => caseCost(item, score, a);
  const delta = loss(v1) - loss(c);
  const verdict = (s: number) =>
    fraud ? (s >= 81 ? '사기 차단 · TP' : '사기 미탐 · FN') : s >= 81 ? '정상 차단 · FP' : '정상 통과 · TN';
  const judged = (score: number) => ({
    score,
    verdict: revealed ? verdict(score) : '정답 대기',
    cost: revealed ? cents(loss(score)) : '산정 전',
  });
  return (
    <section className="o-card case-lab">
      <div className="me-hd">
        <h2>LightGBM 재학습 전후 판정 비교</h2>
        <div className="me-seg" role="group" aria-label="대표 거래 선택">
          {PICKED.map(key => (
            <button key={key} aria-pressed={key === id} onClick={() => choose(key)}>
              #{key} · {cents(caseById(key).amt)}
            </button>
          ))}
        </div>
      </div>
      <p>
        두 모델이 학습에 쓰지 않은 같은 거래에 매긴 점수를 비교합니다. 71점 이상은 추가 인증, 81점 이상은 즉시 차단으로
        판정하고 원본 정답과 대조합니다.
      </p>
      <div className="me-hd case-origin">
        <div>
          <b>
            #{id}　{cents(amt)}
          </b>
          <p>
            상품·카드 {prod}　신원 정보 {idn}
          </p>
        </div>
        <div className="me-seg" role="group" aria-label="정답 공개 시점">
          <button aria-pressed={!revealed} onClick={() => reveal(false)}>
            {day}일차 · 결제 당시
          </button>
          <button aria-pressed={revealed} onClick={() => reveal(true)}>
            {day + LABEL_DELAY_DAYS}일차 · 정답 확인
          </button>
        </div>
      </div>
      <div aria-live="polite">
        <div className="case-scale">
          <span>0</span>
          <span>71 인증</span>
          <span>81 차단</span>
        </div>
        <CaseRow model="기존 모델" name="LightGBM v1" run={evaluation.baseline} {...judged(v1)} />
        <CaseRow model={'재학습 후보 · 시드 ' + SEED} name="LightGBM 튜닝" run={evaluation.candidate} {...judged(c)} />
        <div className="case-result">
          <div>
            <b>
              {!revealed
                ? '원본 정답 공개 전'
                : delta > 0
                  ? '사기 거래를 후보가 차단했습니다'
                  : fraud
                    ? '두 모델 모두 사기를 놓쳤습니다'
                    : '두 모델 모두 정상 거래를 차단했습니다'}
            </b>
            <p>
              {!revealed
                ? '점수와 결제 판정만 알 수 있습니다. 정답 확인을 누르면 오탐·미탐과 비용이 표시됩니다.'
                : fraud
                  ? '차단하지 못한 사기 금액 ' + cents(amt) + ' × 미회수율 ' + a.loss + '% = ' + cents(loss(v1))
                  : '정상 차단 건당 ' +
                    cents(a.fee) +
                    ' + 결제액 ' +
                    cents(amt) +
                    ' × ' +
                    a.rate +
                    '% = ' +
                    cents(loss(v1))}
            </p>
          </div>
          {revealed && <strong>{delta > 0 ? '예상 절감 ' + cents(delta) : '예상 비용 동일'}</strong>}
        </div>
      </div>
      <p>
        후보는 {days(evaluation.selectionDays)}일차(거래일)의 평균 정밀도(AP)로 설정을 골랐습니다. 학습 기간도
        늘었으므로 성능 차이에는 데이터 증가와 튜닝의 영향이 함께 반영됩니다.{' '}
        <Link to="/admin/models?view=evidence">LightGBM 세 가지 실험 비교 →</Link>
      </p>
      <div className="me-hd">
        <p>팀 보고서 §3-4의 평가 사례 · 정답 공개는 거래 120일 후로 가정합니다.</p>
        <div className="me-seg">
          <button onClick={() => onDetail(id)}>오류 거래 7건 보기</button>
          <button onClick={onCost}>비용 가정 변경</button>
        </div>
      </div>
    </section>
  );
}

function CaseRow({
  model,
  name,
  run,
  score,
  verdict,
  cost,
}: {
  model: string;
  name: string;
  run: { trainDays: [number, number] };
  score: number;
  verdict: string;
  cost: string;
}) {
  return (
    <div className="case-row">
      <div className="case-model">
        <small>{model}</small>
        <b>{name}</b>
        <small>{days(run.trainDays) + '일 학습'}</small>
      </div>
      <div className="case-track">
        <div style={{ width: score + '%' }} />
      </div>
      <strong>{score}점</strong>
      <div>
        <b>{decide(score)[0]}</b>
        <small>{verdict}</small>
      </div>
      <div>
        <small>예상 비용</small>
        <b>{cost}</b>
      </div>
    </div>
  );
}
