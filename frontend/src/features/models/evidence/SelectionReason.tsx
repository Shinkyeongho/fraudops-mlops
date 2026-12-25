import { Link } from 'react-router-dom';
import { evaluation } from '../../../data/backtestResults';
import { count } from '../../../shared/format';
import { LIGHTGBM, SELECTION_DAYS, TEST, XGBOOST, money } from './evidenceData';

/** 문장에 쓰는 단가 가정 / Unit costs used in the sentence */
const FEE = 50;
const AUTH = 1;

/** 선정 사유: 1순위 LightGBM, 차순위 XGBoost / Why LightGBM comes first */
export function SelectionReason() {
  const blocked = XGBOOST.blocked - LIGHTGBM.blocked;
  const challenges = XGBOOST.challenges - LIGHTGBM.challenges;
  return (
    <section className="o-card ev-lead">
      <div className="ev-heading">
        <h2>선정 사유 · 1순위 LightGBM, 차순위 XGBoost</h2>
        <span>IEEE-CIS · 고정 백테스트</span>
      </div>
      <p>
        선택 구간({SELECTION_DAYS}일차(거래일)) AP는 LightGBM {LIGHTGBM.selectionAp?.toFixed(3)}, XGBoost{' '}
        {XGBOOST.selectionAp?.toFixed(3)}입니다. 두 후보 모두 시드 {evaluation.seeds.length}개에서 승인 조건을 모두
        충족했습니다.
      </p>
      <p>두 후보가 통과해 선택 구간 AP가 더 높은 LightGBM을 우선 검토합니다. 실제 운영 승격은 확인되지 않았습니다.</p>
      <div className="o-grid2 impact-summary">
        <section className="o-card">
          <h3>정상 고객 불편 최소화 · LightGBM</h3>
          <strong>정상 차단 {blocked}건 ↓</strong>
          <p>
            정상 차단 {LIGHTGBM.blocked} 대 {XGBOOST.blocked}건 · 추가 인증 {LIGHTGBM.challenges} 대{' '}
            {XGBOOST.challenges}건. 차단 {money(FEE)}, 인증 {money(AUTH)}이면 두 항목에서{' '}
            {money(blocked * FEE + challenges * AUTH)} 적게 듭니다.
          </p>
        </section>
        <section className="o-card">
          <h3>사기 탐지 건수 우선 · XGBoost</h3>
          <strong>미탐 {LIGHTGBM.missed - XGBOOST.missed}건 ↓</strong>
          <p>
            71점 미만 사기 {count(XGBOOST.missed)} 대 {count(LIGHTGBM.missed)}건 · 81점 재현율 {XGBOOST.recall}% 대{' '}
            {LIGHTGBM.recall}%. 미탐 금액은 {money(XGBOOST.amount - LIGHTGBM.amount)} 더 큽니다.
          </p>
        </section>
      </div>
      <p>
        위 두 비교는 튜닝 후보의 테스트 시드 {evaluation.seeds.length}개 평균입니다.{' '}
        <Link to="/admin/errors">성능·비용 분석</Link>은 시드 {evaluation.matrixSeed} 한 번의 결과입니다.
      </p>
      <div className="o-diff">
        <b>확인 중 · 결과가 서로 다름</b>
        <p>
          12/16 Airflow 재학습 검증(같은 평가 거래 {count(TEST.total)}건, 로컬 실행·깃 반영 전)에서는 XGBoost가
          71점·81점 재현율 조건에 미달했습니다. 이 화면은 커밋된 백테스트 문서 기준이라 둘 다 통과로 나옵니다. ML 쪽
          확인이 끝나면 맞춥니다.
        </p>
      </div>
    </section>
  );
}
