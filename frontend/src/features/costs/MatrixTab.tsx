import { count, percent } from '../../shared/format';
import { Tag } from '../../shared/tags';
import { AUTH, BLOCK, FRAUD, NORMAL, TOTAL, V1, isPolicy, matrix, points, rowAt } from './costs';
import { SEED, TEST_DAYS } from './labels';
import { MatrixPair } from './MatrixTable';

/** 혼동행렬: 고른 기준에서 두 모델 비교 / Confusion matrices at a chosen threshold */
export function MatrixTab({ index, onPick }: { index: number; onPick: (index: number) => void }) {
  const m = matrix(rowAt(V1, BLOCK));
  return (
    <>
      <section className="o-card me-lead">
        <div className="me-hd">
          <h2>
            정확도 {percent(m.acc, 1)}, 그런데 사기는 {percent(m.rec, 0)}만 잡습니다
          </h2>
          <Tag kind="backtest" />
        </div>
        <p>
          테스트 기간 거래 {count(TOTAL)}건 중 사기는 {count(FRAUD)}건({percent(FRAUD / TOTAL, 2)})입니다. 모든 거래를
          정상으로 처리해도 정확도는 {percent(NORMAL / TOTAL, 1)}입니다. 그래서 이 프로젝트는 정확도 대신
          재현율·정밀도·AP와 비용으로 모델을 비교합니다.
        </p>
      </section>
      <section className="o-card">
        <div className="me-hd">
          <h2>오탐·미탐 혼동행렬</h2>
          <span className="me-meta">
            테스트 {TEST_DAYS}일차(거래일) · 운영 v1 vs LightGBM 후보(시드 {SEED}) <Tag kind="backtest" />
          </span>
        </div>
        <div className="me-seg" role="group" aria-label="임계값 선택">
          {V1.map(({ threshold: t }, i) => (
            <button
              key={t}
              type="button"
              aria-pressed={index === i}
              onClick={() => onPick(i)}
              className={isPolicy(t) ? 'policy' : ''}
            >
              {t === AUTH ? '71점 추가 인증' : t === BLOCK ? '81점 차단' : points(t)}
            </button>
          ))}
        </div>
        <MatrixPair index={index} />
        <p className="me-note">
          선택한 점수 이상을 탐지로 셉니다. 이 선택은 위의 고정 정책 요약에 영향을 주지 않습니다. 81점은 정책상 차단,
          71점은 추가 인증 이상입니다. 후보 칸의 ± 는 v1 대비 변화이며 초록은 좋아진 쪽입니다.
        </p>
      </section>
    </>
  );
}
