import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Play, Square } from 'lucide-react';

type Sample = { source_id: number; amount: number; label: number; features: Record<string, unknown> };
type Dataset = { source: string; selection: string; items: Sample[] };

export function Simulation() {
  return (
    <div className="simulation">
      <h1>거래 시연</h1>
      <p className="muted">
        IEEE-CIS 저장 데이터를 재생합니다. 실시간 데이터가 아닙니다. 시간별 흐름은{' '}
        <Link to="/replay">과거 거래 재생</Link>에서 볼 수 있습니다.
      </p>
      <CardReplay />
    </div>
  );
}

function CardReplay() {
  const [data, setData] = useState<Dataset | null>(null),
    [error, setError] = useState(''),
    [count, setCount] = useState(0),
    [running, setRunning] = useState(false),
    [selected, setSelected] = useState<Sample | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/card-samples.json', { signal: controller.signal })
      .then(r => {
        if (!r.ok) throw new Error('카드 데이터 파일을 읽을 수 없습니다.');
        return r.json();
      })
      .then(setData)
      .catch(e => {
        if (e.name !== 'AbortError') setError(e.message);
      });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    if (!running || !data) return;
    if (count >= data.items.length) {
      setRunning(false);
      return;
    }
    const timer = setTimeout(() => setCount(c => c + 1), 1000);
    return () => clearTimeout(timer);
  }, [running, count, data]);
  const download = () => {
    if (!selected) return;
    const blob = new Blob(
      [JSON.stringify({ amount: selected.amount, currency: 'USD', features: selected.features }, null, 2)],
      { type: 'application/json' },
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `ieee-${selected.source_id}-request.json`;
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <section className="panel detail">
      <div className="panel-title">
        <div>
          <h2>실제 카드 거래 재생</h2>
          <p>{data?.source || '데이터 불러오는 중…'}</p>
        </div>
        <span className="subtle-tag">REAL DATA · REPLAY</span>
      </div>
      <div className="notice">
        실제 데이터셋의 저장된 거래를 1초에 1건씩 재생합니다. 모델 예측은 아직 연결되지 않았습니다. 정답 라벨은 평가
        참고용이며 예측 점수가 아닙니다.
      </div>
      {error && <p className="error">{error}</p>}
      {data && (
        <>
          <p className="fine">
            {data.selection} · {count} / {data.items.length}건 표시
          </p>
          <div className="actions">
            <button className="primary" disabled={count >= data.items.length} onClick={() => setRunning(r => !r)}>
              {running ? <Square size={14} /> : <Play size={14} />}
              {running ? '일시정지' : '재생'}
            </button>
            <button
              className="secondary"
              onClick={() => {
                setRunning(false);
                setCount(0);
                setSelected(null);
              }}
            >
              처음부터
            </button>
            <button
              className="secondary"
              onClick={() => {
                setRunning(false);
                setCount(data.items.length);
              }}
            >
              전체 보기
            </button>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>원본 거래 ID</th>
                  <th>금액 (USD)</th>
                  <th>원본 상대 시간</th>
                  <th>정답 라벨</th>
                  <th>모델 예측</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.items.slice(0, count).map(row => (
                  <tr key={row.source_id}>
                    <td>#{row.source_id}</td>
                    <td>{row.amount.toLocaleString('en-US')}</td>
                    <td>{String(row.features.TransactionDT)}초</td>
                    <td>{row.label === 1 ? '사기 (데이터셋 정답)' : '정상 (데이터셋 정답)'}</td>
                    <td>예측 대기</td>
                    <td>
                      <button className="secondary" onClick={() => setSelected(row)}>
                        입력 확인
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {count === 0 && <div className="empty">재생을 누르면 실제 카드 거래가 표시됩니다.</div>}
          </div>
        </>
      )}
      {selected && (
        <div className="card-input">
          <h2>원본 거래 #{selected.source_id} · 모델 입력 후보</h2>
          <p className="fine">
            거래 ID와 정답은 features에서 제외했습니다. 모델팀의 전처리 입력 계약 확인 후 API에 연결합니다. 신원 데이터
            조인은 아직 적용되지 않았습니다.
          </p>
          <button className="secondary" onClick={download}>
            요청 JSON 내려받기
          </button>
          <pre>
            {JSON.stringify({ amount: selected.amount, currency: 'USD', features: selected.features }, null, 2)}
          </pre>
        </div>
      )}
    </section>
  );
}
