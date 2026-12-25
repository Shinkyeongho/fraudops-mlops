import { FileText, GitBranch, ShieldCheck, SlidersHorizontal } from 'lucide-react';

// 정적 미리보기. 실제 API 응답이 아니다.
// 숫자 출처: fraudops-mlops main 2931921
//   docs/evaluation/seo-data-model.md (3-2 결과표, 3-3 비용표, 3-4 대표 오류 사례, 1-2 분할)
//   ml/docs/04-retrain-model-evidence.md (결과 표, 후보 11개)
// 여기 없는 숫자는 넣지 않는다.
const SOURCE_COMMIT = '2931921';
const SOURCE_FILES = ['docs/evaluation/seo-data-model.md', 'ml/docs/04-retrain-model-evidence.md'];

type Row = {
  name: string;
  ap: number;
  missed: number;
  missedAmt: number;
  blockedLegit: number;
  stepUp: number;
  recall81: string;
  precision81: string;
  approve: string;
  highlight?: boolean;
};
const candidates: Row[] = [
  {
    name: 'v1 (현재 운영)',
    ap: 0.529,
    missed: 1334,
    missedAmt: 261764,
    blockedLegit: 170,
    stepUp: 147,
    recall81: '36.9%',
    precision81: '82.7%',
    approve: '기준',
  },
  {
    name: 'LightGBM 튜닝',
    ap: 0.607,
    missed: 1210,
    missedAmt: 249033,
    blockedLegit: 136,
    stepUp: 117,
    recall81: '42.4%',
    precision81: '87.3%',
    approve: '3/3',
    highlight: true,
  },
  {
    name: 'XGBoost 튜닝',
    ap: 0.595,
    missed: 1203,
    missedAmt: 249322,
    blockedLegit: 152,
    stepUp: 144,
    recall81: '42.6%',
    precision81: '86.1%',
    approve: '3/3',
  },
  {
    name: 'LightGBM 재학습 (v1 설정)',
    ap: 0.588,
    missed: 1142,
    missedAmt: 239794,
    blockedLegit: 199,
    stepUp: 257,
    recall81: '44.0%',
    precision81: '83.0%',
    approve: '3/3',
  },
  {
    name: 'LightGBM + 최근가중치',
    ap: 0.589,
    missed: 1158,
    missedAmt: 243520,
    blockedLegit: 188,
    stepUp: 228,
    recall81: '43.5%',
    precision81: '83.7%',
    approve: '3/3',
  },
  {
    name: 'XGBoost (튜닝 전)',
    ap: 0.566,
    missed: 1132,
    missedAmt: 239038,
    blockedLegit: 262,
    stepUp: 343,
    recall81: '43.9%',
    precision81: '78.8%',
    approve: '0/3',
  },
  {
    name: 'PyTorch MLP (Gold 470)',
    ap: 0.515,
    missed: 865,
    missedAmt: 157781,
    blockedLegit: 1516,
    stepUp: 1233,
    recall81: '53.0%',
    precision81: '43.8%',
    approve: '0/3',
  },
  {
    name: '랜덤포레스트 (mlcamp)',
    ap: 0.509,
    missed: 1399,
    missedAmt: 280666,
    blockedLegit: 136,
    stepUp: 298,
    recall81: '30.4%',
    precision81: '83.2%',
    approve: '불합격',
  },
  {
    name: '결정나무 (mlcamp)',
    ap: 0.357,
    missed: 888,
    missedAmt: 155319,
    blockedLegit: 3296,
    stepUp: 2344,
    recall81: '50.1%',
    precision81: '25.1%',
    approve: '불합격',
  },
  {
    name: '로지스틱 회귀 (mlcamp)',
    ap: 0.166,
    missed: 1046,
    missedAmt: 192354,
    blockedLegit: 2976,
    stepUp: 1612,
    recall81: '43.1%',
    precision81: '24.3%',
    approve: '불합격',
  },
  {
    name: '경호 ③ (원천 6피처)',
    ap: 0.254,
    missed: 2128,
    missedAmt: 337370,
    blockedLegit: 3,
    stepUp: 23,
    recall81: '2.8%',
    precision81: '95.4%',
    approve: '불합격',
  },
];
const v1 = candidates[0],
  cand = candidates[1];

// seo-data-model.md 3-2: 즉시 차단된 사기(81점+ 사기)는 비교표에만 있다.
const blockedFraud = { v1: 815, cand: 936 };

const errorCases = [
  {
    type: '놓친 사기',
    id: 3550264,
    day: 172,
    amt: '$3,133',
    product: 'W · discover credit',
    identity: '없음',
    v1: 1,
    cand: 1,
    note: '고액이지만 정상처럼 보임. 둘 다 놓침',
  },
  {
    type: '놓친 사기',
    id: 3567759,
    day: 179,
    amt: '$2,680',
    product: 'W · visa debit',
    identity: '없음',
    v1: 50,
    cand: 60,
    note: '위험 신호 구간(51~71)까지만 올라감',
  },
  {
    type: '놓친 사기',
    id: 3571743,
    day: 180,
    amt: '$2,480',
    product: 'W · discover credit',
    identity: '없음',
    v1: 1,
    cand: 0,
    note: '3550264와 비슷한 패턴',
  },
  {
    type: '막힌 정상',
    id: 3551698,
    day: 173,
    amt: '$77',
    product: 'C · visa credit',
    identity: '있음(mobile)',
    v1: 99,
    cand: 99,
    note: '사기가 많은 C 상품 + 모바일 패턴과 비슷',
  },
  {
    type: '막힌 정상',
    id: 3568818,
    day: 179,
    amt: '$23',
    product: 'C · mastercard debit',
    identity: '있음(mobile)',
    v1: 99,
    cand: 99,
    note: '같음',
  },
  {
    type: '막힌 정상',
    id: 3569136,
    day: 179,
    amt: '$32',
    product: 'C · visa credit',
    identity: '있음(mobile)',
    v1: 99,
    cand: 99,
    note: '같음',
  },
  {
    type: '개선 사례',
    id: 3566631,
    day: 178,
    amt: '$1,651',
    product: 'W · visa debit',
    identity: '없음',
    v1: 21,
    cand: 99,
    note: 'v1은 놓치고 후보는 차단',
  },
];

const approveRules = [
  'AP +0.005 이상',
  '81점+ 재현율 유지',
  '71점+ 재현율 유지',
  '81점+ 정밀도 하락 2%p 이내',
  '81점+ 비율 변화 30% 이내',
];

// 팀 정책(backend/checkout/decision.py choose_action): 점수는 0~100 정수.
const band = (s: number) =>
  s >= 81
    ? ['차단', 'blocked']
    : s >= 71
      ? ['PASS 추가 인증', 'auth_required']
      : s >= 51
        ? ['정상 + 위험 신호', 'proceed']
        : ['정상', 'proceed'];
const n = (v: number) => v.toLocaleString('en-US');
const diff = (a: number, b: number, money = false) => {
  const d = b - a;
  return (d > 0 ? '+' : d < 0 ? '−' : '') + (money ? '$' : '') + n(Math.abs(d));
};

export function ModelComparison() {
  const kpis: [string, number, number, string, boolean?][] = [
    ['놓친 사기 (71점 미만 사기)', v1.missed, cand.missed, '건'],
    ['놓친 사기 금액', v1.missedAmt, cand.missedAmt, 'USD', true],
    ['막힌 정상 결제 (81점+ 정상)', v1.blockedLegit, cand.blockedLegit, '건'],
    ['본인 확인 요청 (71~81점)', v1.stepUp, cand.stepUp, '건'],
  ];
  return (
    <>
      <div className="heading">
        <div>
          <div className="eyebrow">MODEL · POLICY</div>
          <h1>모델·정책 비교</h1>
          <p>
            현재 모델 v1과 재학습 후보를 같은 거래(162~182일차(거래일), 58,731건 · 사기 2,209건)로 비교한 결과입니다.
          </p>
        </div>
        <div className="actions">
          <span className="subtle-tag">STATIC PREVIEW</span>
        </div>
      </div>
      <div className="notice">
        <FileText size={13} style={{ verticalAlign: -2, marginRight: 6 }} />
        정적 미리보기입니다. 실제 API 응답이 아니며, 서정길님 결과서의 숫자를 그대로 옮겼습니다. 출처: fraudops-mlops{' '}
        <b>main {SOURCE_COMMIT}</b> ·{' '}
        {SOURCE_FILES.map((f, i) => (
          <code key={f}>
            {i ? ', ' : ''}
            {f}
          </code>
        ))}
        . 시드 3개(42·11·101) 평균, 161일차까지 라벨 확정으로 가정한 백테스트입니다.
      </div>

      <section className="panel detail" style={{ marginBottom: 22 }}>
        <div className="panel-title">
          <h2>
            <GitBranch size={18} />
            교체 판단 상태
          </h2>
          <span className="badge auth_required">
            <i />
            후보 선정 · DAG 반영·서빙 검증 전
          </span>
        </div>
        <dl>
          <div>
            <dt>현재 운영 모델</dt>
            <dd>MLflow fraud-model 버전 1 (@champion) · LightGBM · 피처 470개 · 2026-12-11 학습</dd>
          </div>
          <div>
            <dt>재학습 1순위 후보</dt>
            <dd>LightGBM (잎 255, min_child_samples 200)</dd>
          </div>
          <div>
            <dt>재학습 2순위 후보</dt>
            <dd>XGBoost (깊이 12, min_child_weight 10)</dd>
          </div>
          <div>
            <dt>교체 조건 approve()</dt>
            <dd>5개 조건 모두 · 후보 시드 3개 중 3개 통과</dd>
          </div>
          <div>
            <dt>남은 단계</dt>
            <dd>재학습 DAG 반영(신경호) → 후보 로드·샘플 점수 대조 후 교체 결정(장기욱)</dd>
          </div>
          <div>
            <dt>MLflow 실험 링크</dt>
            <dd>연동 대기 (공유 서버 미정)</dd>
          </div>
        </dl>
        <p className="fine">
          approve() 조건: {approveRules.map((r, i) => `${'①②③④⑤'[i]} ${r}`).join(' · ')} (ml/training/evaluate.py)
        </p>
      </section>

      <div className="stats">
        {kpis.map(([label, a, b, unit, money]) => (
          <div className="stat" key={label}>
            <div>
              <span>{label}</span>
            </div>
            <strong>
              {money ? '$' : ''}
              {n(b)}
              <small>{money ? '' : unit}</small>
            </strong>
            <p>
              v1 {money ? '$' : ''}
              {n(a)} → 후보 · 차이 {diff(a, b, money)}
              {money ? '' : unit}
            </p>
          </div>
        ))}
      </div>

      <div className="dashboard-grid">
        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>v1 vs LightGBM 후보</h2>
              <p>테스트 162~182일차(거래일) · 시드 3개 평균</p>
            </div>
            <span className="subtle-tag">결과서 3-2</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>구분</th>
                  <th>v1 (현재)</th>
                  <th>LightGBM 후보</th>
                  <th>차이</th>
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    ['놓친 사기 (71점 미만 사기)', n(v1.missed), n(cand.missed), diff(v1.missed, cand.missed)],
                    [
                      '놓친 사기 금액',
                      '$' + n(v1.missedAmt),
                      '$' + n(cand.missedAmt),
                      diff(v1.missedAmt, cand.missedAmt, true),
                    ],
                    [
                      '막힌 정상 결제 (81점+ 정상)',
                      n(v1.blockedLegit),
                      n(cand.blockedLegit),
                      diff(v1.blockedLegit, cand.blockedLegit),
                    ],
                    ['본인 확인 요청 (71~81점)', n(v1.stepUp), n(cand.stepUp), diff(v1.stepUp, cand.stepUp)],
                    [
                      '즉시 차단된 사기 (81점+ 사기)',
                      n(blockedFraud.v1),
                      n(blockedFraud.cand),
                      diff(blockedFraud.v1, blockedFraud.cand),
                    ],
                    ['AP', '0.529', '0.607', '+0.078'],
                    ['81점+ 재현율 / 정밀도', '36.9% / 82.7%', '42.4% / 87.3%', '+5.5%p / +4.6%p'],
                    ['approve()', '기준', '통과 (3/3)', '교체 제안'],
                  ] as string[][]
                ).map(r => (
                  <tr key={r[0]}>
                    <td>{r[0]}</td>
                    <td className="mono">{r[1]}</td>
                    <td className="mono">
                      <b>{r[2]}</b>
                    </td>
                    <td className="mono">{r[3]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>
                <SlidersHorizontal size={17} />
                비용표 (건수·금액)
              </h2>
              <p>건당 단가는 팀 합의 전이라 금액으로 환산하지 않습니다.</p>
            </div>
            <span className="subtle-tag">결과서 3-3</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>비용 항목</th>
                  <th>v1</th>
                  <th>후보</th>
                  <th>누가 부담</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>놓친 사기 금액</td>
                  <td className="mono">${n(v1.missedAmt)}</td>
                  <td className="mono">${n(cand.missedAmt)}</td>
                  <td>회사 (사기 손실)</td>
                </tr>
                <tr>
                  <td>막힌 정상 결제</td>
                  <td className="mono">{v1.blockedLegit}건</td>
                  <td className="mono">{cand.blockedLegit}건</td>
                  <td>고객 불편·매출 손실</td>
                </tr>
                <tr>
                  <td>본인 확인 요청</td>
                  <td className="mono">{v1.stepUp}건</td>
                  <td className="mono">{cand.stepUp}건</td>
                  <td>고객 불편 (경미)</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div className="panel-foot">
            비용 = 놓친 사기 금액 + 막힌 정상 건수 × 단가A + 본인 확인 건수 × 단가B · 단가A·B 연동 대기(팀 합의 필요)
          </div>
        </section>
      </div>

      <section className="panel" style={{ marginBottom: 22 }}>
        <div className="panel-title">
          <div>
            <h2>재학습 후보 11개 비교</h2>
            <p>같은 테스트 거래 · AP 높을수록, 막힌 정상이 적을수록 좋음</p>
          </div>
          <span className="subtle-tag">04 결과서</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>모델</th>
                <th>AP</th>
                <th>놓친 사기</th>
                <th>놓친 금액</th>
                <th>막힌 정상</th>
                <th>본인 확인</th>
                <th>81점+ 재현율</th>
                <th>81점+ 정밀도</th>
                <th>approve</th>
              </tr>
            </thead>
            <tbody>
              {candidates.map(c => (
                <tr key={c.name} style={c.highlight ? { background: '#f5f8ff' } : undefined}>
                  <td>{c.highlight ? <b>{c.name}</b> : c.name}</td>
                  <td className="mono">{c.ap.toFixed(3)}</td>
                  <td className="mono">{n(c.missed)}</td>
                  <td className="mono">${n(c.missedAmt)}</td>
                  <td className="mono">{n(c.blockedLegit)}</td>
                  <td className="mono">{n(c.stepUp)}</td>
                  <td className="mono">{c.recall81}</td>
                  <td className="mono">{c.precision81}</td>
                  <td>{c.approve}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="panel-foot">
          불합격 사유(결과서): MLP·결정나무·로지스틱 = 정상 차단 폭증, 랜덤포레스트 = 재현율 하락, 경호 ③ = 81점을 거의
          넘지 않아 차단 불가
        </div>
      </section>

      <section className="panel" style={{ marginBottom: 22 }}>
        <div className="panel-title">
          <div>
            <h2>대표 오류 사례</h2>
            <p>후보 LightGBM 시드 42 · 거래 ID는 IEEE 원본 TransactionID · 점수는 0~100 정수</p>
          </div>
          <span className="subtle-tag">결과서 3-4</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>유형</th>
                <th>TransactionID</th>
                <th>거래일</th>
                <th>금액</th>
                <th>상품·카드</th>
                <th>신원</th>
                <th>v1 점수</th>
                <th>후보 점수</th>
                <th>후보 정책 구간</th>
                <th>해석</th>
              </tr>
            </thead>
            <tbody>
              {errorCases.map(e => {
                const [label, cls] = band(e.cand);
                return (
                  <tr key={e.id}>
                    <td>{e.type}</td>
                    <td className="mono">{e.id}</td>
                    <td className="mono">{e.day}</td>
                    <td className="mono">{e.amt}</td>
                    <td>{e.product}</td>
                    <td>{e.identity}</td>
                    <td className="mono">{e.v1}</td>
                    <td className="mono">
                      <b>{e.cand}</b>
                    </td>
                    <td>
                      <span className={'badge ' + cls}>
                        <i />
                        {label}
                      </span>
                    </td>
                    <td>{e.note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="panel-foot">
          결과서 요약: 놓친 사기의 61%가 10점 미만, 57%가 W 상품 → 신원 정보 없는 W 상품 사기가 약점. v1이 놓친 사기 중
          후보가 81점 이상으로 잡은 건 129건, 반대는 23건.
        </div>
      </section>

      <section className="panel detail" style={{ marginBottom: 22 }}>
        <div className="panel-title">
          <h2>
            <ShieldCheck size={18} />
            점수 정책 (고정 백테스트 기준)
          </h2>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>점수 (floor(확률×100))</th>
                <th>대응</th>
                <th>결과서 비교표에서의 집계</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className="mono">0~50</td>
                <td>
                  <span className="badge proceed">
                    <i />
                    정상
                  </span>
                </td>
                <td rowSpan={2}>71점 미만 = 통과 (사기면 "놓친 사기")</td>
              </tr>
              <tr>
                <td className="mono">51~70</td>
                <td>
                  <span className="badge proceed">
                    <i />
                    정상 + 위험 신호
                  </span>
                </td>
              </tr>
              <tr>
                <td className="mono">71~80</td>
                <td>
                  <span className="badge auth_required">
                    <i />
                    PASS 추가 인증
                  </span>
                </td>
                <td>본인 확인 요청</td>
              </tr>
              <tr>
                <td className="mono">81~100</td>
                <td>
                  <span className="badge blocked">
                    <i />
                    즉시 차단
                  </span>
                </td>
                <td>정상이면 "막힌 정상", 사기면 "즉시 차단된 사기"</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
