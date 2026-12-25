import React, { useCallback, useEffect, useRef, useState } from 'react';
import { RetrainingReview, type ReviewSelection } from './RunHistory';
import { LiveComparison, useCurrentModel, useLatestComparison } from './LiveModelMetrics';
import { createRoot } from 'react-dom/client';
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router-dom';
import {
  Activity,
  ArrowDownLeft,
  ArrowRight,
  Bell,
  Check,
  ChevronRight,
  CreditCard,
  Database,
  LayoutDashboard,
  LogOut,
  MailX,
  RefreshCw,
  Scale,
  Shield,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  X,
  Zap,
} from 'lucide-react';
import {
  Alert,
  ApiError,
  alertKind,
  Dashboard,
  Page,
  Transaction,
  User,
  dateTime,
  initialAlerts,
  initialTransactions,
  labels,
  POLICY_BANDS_LABEL,
  request,
  sampleSources,
  score,
} from './api';
import './style.css';
import { ThemeSelector } from './theme';
import './theme.css';
import { Replay } from './Replay';
import { ErrorCostView, ModelHealthStrip, defaultCosts } from './ModelErrors';
// 거래 시연(Simulation.tsx)은 /replay 와 겹쳐서 모의 결제 화면에서 뺌 (12-16)
import { PaymentCheck } from './PaymentCheck';
import {
  ConnectionView,
  DriftView,
  ModelView,
  PipelineStrip,
  StatusTicker,
  Tag,
  TodoBanner,
  useSystemStatus,
} from './OpsViews';
import './ops.css';
import './simulation.css';

function Badge({ status }: { status: string }) {
  return (
    <span className={'badge ' + status.toLowerCase()}>
      <i />
      {labels[status] || status}
    </span>
  );
}
function App() {
  const [user, setUser] = useState<User | null>(null),
    [checking, setChecking] = useState(true),
    [demo, setDemo] = useState(false),
    [sessionError, setSessionError] = useState('');
  const [transactions, setTransactions] = useState(initialTransactions),
    [alerts, setAlerts] = useState(initialAlerts);
  const navigate = useNavigate();
  useEffect(() => {
    let active = true;
    request<User>('/admin/me')
      .then(u => {
        if (active) setUser(u);
      })
      .catch(e => {
        if (active && e.status !== 401) setSessionError(e.message);
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);
  const api = useCallback(
    async <T,>(path: string, init?: RequestInit): Promise<T> => {
      try {
        return await request<T>(path, init);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          setUser(null);
          setSessionError(e.message);
          navigate('/admin/login', { replace: true });
        }
        throw e;
      }
    },
    [navigate],
  );
  const enterDemo = () => {
    setDemo(true);
    setUser({ username: '샘플 뷰어' });
    setSessionError('');
    navigate('/admin');
  };
  const logout = async () => {
    if (!demo) await api('/admin/logout', { method: 'POST' });
    setUser(null);
    setDemo(false);
    setAlerts(initialAlerts);
    setTransactions(initialTransactions);
    navigate('/admin/login', { replace: true });
  };
  if (checking)
    return (
      <div className="center">
        <Shield size={38} />
        <p>관리자 세션 확인 중…</p>
      </div>
    );
  if (!user)
    return (
      <Routes>
        <Route path="/payment" element={<Payment demo={false} api={api} onCreate={() => {}} />} />
        <Route
          path="/admin/login"
          element={
            <Login
              error={sessionError}
              onDemo={enterDemo}
              onLogin={async (username, password) => {
                const u = await request<User>('/admin/login', {
                  method: 'POST',
                  body: JSON.stringify({ username, password }),
                });
                setUser(u);
                setSessionError('');
                navigate('/admin');
              }}
            />
          }
        />
        <Route path="*" element={<Navigate to="/admin/login" replace />} />
      </Routes>
    );
  if (user.password_change_required)
    return <PasswordChange api={api} done={() => setUser({ ...user, password_change_required: false })} />;
  return (
    <Console
      demo={demo}
      user={user}
      logout={logout}
      api={api}
      transactions={transactions}
      alerts={alerts}
      setAlerts={setAlerts}
      onCreate={t => {
        setTransactions(ts => [t, ...ts]);
        if (t.reason === 'HIGH_RISK')
          setAlerts(as => [{ ...t, alert_id: Date.now(), created_at: new Date().toISOString(), read_at: null }, ...as]);
      }}
    />
  );
}
type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
function Login({
  error,
  onLogin,
  onDemo,
}: {
  error: string;
  onLogin: (u: string, p: string) => Promise<void>;
  onDemo: () => void;
}) {
  const [busy, setBusy] = useState(false),
    [message, setMessage] = useState(error);
  return (
    <div className="login">
      <div className="login-story">
        <div className="brand">
          <ShieldCheck />
          FraudOps<span>CONSOLE</span>
        </div>
        <div>
          <span className="eyebrow">INTELLIGENT FRAUD OPERATIONS</span>
          <h1>
            오늘의 판정,
            <br />
            120일 뒤의 정답.
          </h1>
          <p>
            확정된 사기 결과로 모델 성능을 확인하고
            <br />
            재학습 시점을 관리합니다.
          </p>
          <div className="orb">
            <ShieldCheck size={90} />
          </div>
        </div>
        <small>Fraud detection · Response · Operations</small>
      </div>
      <div className="login-form">
        <div className="login-box">
          <span className="eyebrow">WELCOME BACK</span>
          <h2>관리자 로그인</h2>
          <p className="muted">FraudOps 운영 콘솔에 접속합니다.</p>
          <form
            onSubmit={async e => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              setBusy(true);
              setMessage('');
              try {
                await onLogin(String(data.get('username')), String(data.get('password')));
              } catch (e) {
                setMessage((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            <label>
              아이디
              <input name="username" autoComplete="username" placeholder="관리자 아이디" required />
            </label>
            <label>
              비밀번호
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                placeholder="비밀번호 입력"
                required
              />
            </label>
            {message && (
              <div className="error" role="alert">
                {message}
              </div>
            )}
            <button className="primary full" disabled={busy}>
              {busy ? '로그인 중…' : '로그인'}
              <ArrowRight size={17} />
            </button>
          </form>
          <div className="divider">화면 미리보기</div>
          <button className="secondary full" onClick={onDemo}>
            샘플 데이터로 둘러보기 <ArrowRight size={16} />
          </button>
          <p className="fine">샘플 모드는 실제 인증·모델·DB와 연결되지 않습니다.</p>
          <Link className="text-link" to="/payment">
            모의 결제 화면으로 이동 ↗
          </Link>
        </div>
      </div>
    </div>
  );
}
function PasswordChange({ api, done }: { api: Api; done: () => void }) {
  const [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  return (
    <div className="center">
      <form
        className="panel password"
        onSubmit={async e => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          if (f.get('new_password') !== f.get('confirm')) {
            setError('새 비밀번호가 일치하지 않습니다.');
            return;
          }
          setBusy(true);
          try {
            await api('/admin/auth/password', {
              method: 'POST',
              body: JSON.stringify({
                current_password: f.get('current_password'),
                new_password: f.get('new_password'),
              }),
            });
            done();
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <ShieldCheck />
        <h2>최초 비밀번호 변경</h2>
        <label>
          현재 비밀번호
          <input name="current_password" type="password" required autoComplete="current-password" />
        </label>
        <label>
          새 비밀번호
          <input name="new_password" type="password" required autoComplete="new-password" />
        </label>
        <label>
          새 비밀번호 확인
          <input name="confirm" type="password" required autoComplete="new-password" />
        </label>
        {error && <p className="error">{error}</p>}
        <button className="primary" disabled={busy}>
          변경 후 계속
        </button>
      </form>
    </div>
  );
}
type ConsoleProps = {
  demo: boolean;
  user: User;
  logout: () => Promise<void>;
  api: Api;
  transactions: Transaction[];
  alerts: Alert[];
  setAlerts: React.Dispatch<React.SetStateAction<Alert[]>>;
  onCreate: (t: Transaction) => void;
};
function Console(p: ConsoleProps) {
  const [remoteAlerts, setRemoteAlerts] = useState<Alert[]>([]),
    [error, setError] = useState('');
  const alerts = p.demo ? p.alerts : remoteAlerts;
  const refresh = useCallback(async () => {
    if (!p.demo) {
      const data = await p.api<Page<Alert>>('/admin/alerts?unread_only=false&limit=25');
      setRemoteAlerts([...new Map(data.items.map(a => [a.alert_id, a])).values()]);
    }
  }, [p.demo, p.api]);
  useEffect(() => {
    let stopped = false,
      timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        await refresh();
      } catch (e) {
        if (!stopped) setError((e as Error).message);
      }
      if (!stopped) timer = setTimeout(poll, 20000);
    };
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [refresh]);
  const read = async (id: number) => {
    if (p.demo)
      p.setAlerts(as =>
        as.map(a => (a.alert_id === id ? { ...a, read_at: a.read_at || new Date().toISOString() } : a)),
      );
    else {
      await p.api(`/admin/alerts/${id}/read`, { method: 'POST' });
      await refresh();
    }
  };
  const unread = alerts.filter(a => !a.read_at).length;
  const status = useSystemStatus(p.demo, p.api);
  // 모델 관리·성능 비용 화면에서만 재학습 비교 결과와 운영 모델을 조회 / Poll comparison and current model only on the screens that use them
  const path = useLocation().pathname;
  const comparison = useLatestComparison(p.api, !p.demo && ['/admin/models', '/admin/errors'].includes(path));
  const currentModel = useCurrentModel(p.api, !p.demo && path === '/admin/models');
  const [costs, setCosts] = useState(defaultCosts);
  const nav = (to: string, icon: React.ReactNode, text: string, badge?: number, end = false) => (
    <NavLink to={to} end={end}>
      {icon}
      <span>{text}</span>
      {!!badge && <b>{badge}</b>}
    </NavLink>
  );
  return (
    <div className="o-app">
      <aside className="o-side">
        <Link className="o-logo" to="/admin">
          <i>F</i>FraudOps
        </Link>
        <div className="o-grp">운영</div>
        <nav>
          {nav('/admin', <LayoutDashboard size={17} />, '대시보드', 0, true)}
          {nav('/admin/transactions', <CreditCard size={17} />, '거래 내역')}
          {nav('/admin/alerts', <Bell size={17} />, '고위험 알림', unread)}
        </nav>
        <div className="o-grp">모델</div>
        <nav>
          {nav('/admin/drift', <Activity size={17} />, '드리프트')}
          {nav('/admin/review', <ShieldAlert size={17} />, '재학습 검토')}
          {nav('/admin/models', <Database size={17} />, '모델 관리')}
          {nav('/admin/errors', <Scale size={17} />, '성능·비용 분석')}
        </nav>
        <div className="o-grp">테스트</div>
        <nav>
          {nav('/replay', <Activity size={17} />, '거래 재생 스트림')}
          {nav('/payment', <Zap size={17} />, '모의 결제')}
        </nav>
        <div className="o-grp">관리</div>
        <nav>
          {nav(
            '/admin/connections',
            <SlidersHorizontal size={17} />,
            '시스템 상태',
            status.checks.filter(c => c.state === 'down').length,
          )}
        </nav>
        <div className="o-who">
          <span className="o-av">{p.user.username.slice(0, 1).toUpperCase()}</span>
          <div>
            <b>{p.user.username}</b>
            <small>{p.demo ? '샘플 모드' : 'API 연결 모드'}</small>
          </div>
          <button title="로그아웃" className="icon-button" onClick={() => p.logout().catch(e => setError(e.message))}>
            <LogOut size={16} />
          </button>
        </div>
      </aside>
      <main className="o-main">
        {p.demo && (
          <div className="o-mode">
            <Shield size={14} />
            샘플 데이터 미리보기입니다(실제 API 응답 아님). 정책 {POLICY_BANDS_LABEL}.
          </div>
        )}
        {error && (
          <div className="error" role="alert">
            {error}
            <button onClick={() => setError('')} aria-label="오류 닫기">
              <X size={14} />
            </button>
          </div>
        )}
        <Routes>
          <Route
            path="/admin"
            element={
              <DashboardView
                {...p}
                alerts={alerts}
                read={read}
                refreshAlerts={refresh}
                top={
                  <>
                    <TodoBanner demo={p.demo} api={p.api} alerts={alerts} />
                    <PipelineStrip status={status} demo={p.demo} api={p.api} />
                    <ModelHealthStrip a={costs} apply={setCosts} />
                  </>
                }
              />
            }
          />
          <Route
            path="/admin/transactions"
            element={<Transactions demo={p.demo} api={p.api} samples={p.transactions} />}
          />
          <Route
            path="/admin/transactions/:id"
            element={<Detail demo={p.demo} api={p.api} samples={p.transactions} alerts={alerts} read={read} />}
          />
          <Route
            path="/admin/alerts"
            element={<AlertsView demo={p.demo} api={p.api} alerts={alerts} read={read} refresh={refresh} />}
          />
          <Route
            path="/admin/review"
            element={
              <>
                <RetrainingReview demo={p.demo} api={p.api}>
                  {selection => (
                    <Transactions demo={p.demo} api={p.api} samples={p.transactions} reviewMode selection={selection} />
                  )}
                </RetrainingReview>
              </>
            }
          />
          <Route
            path="/admin/errors"
            element={
              <>
                {comparison.run && <LiveComparison run={comparison.run} view="cost" />}
                {!p.demo && !comparison.run && (
                  <p className="o-note">{comparison.message} · 아래는 고정 백테스트 자료입니다.</p>
                )}
                <ErrorCostView a={costs} apply={setCosts} />
              </>
            }
          />
          <Route
            path="/admin/models"
            element={
              <ModelView
                username={p.user.username}
                api={p.api}
                demo={p.demo}
                model={currentModel}
                run={comparison.run}
                message={comparison.message}
              />
            }
          />
          <Route path="/admin/drift" element={<DriftView demo={p.demo} api={p.api} />} />
          <Route path="/admin/connections" element={<ConnectionView status={status} />} />
          <Route path="/replay" element={<Replay />} />
          <Route path="/payment" element={<Payment demo={p.demo} api={p.api} onCreate={p.onCreate} />} />
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Routes>
        <footer className="o-foot">
          FraudOps · 조회 기준 Asia/Seoul · <span className="o-tag live">연결됨</span> 서버 응답{' '}
          <span className="o-tag example">예시</span> 설명용 자료 <span className="o-tag backend">미연동</span> 아직
          연결되지 않은 기능
        </footer>
      </main>
      <StatusTicker status={status} />
    </div>
  );
}
function Heading({ title, subtitle, children }: React.PropsWithChildren<{ title: string; subtitle: string }>) {
  return (
    <div className="heading">
      <div>
        <div className="eyebrow">FRAUD OPERATIONS</div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      <div className="actions">{children}</div>
    </div>
  );
}
function DashboardView(
  p: ConsoleProps & { read: (id: number) => Promise<void>; refreshAlerts: () => Promise<void>; top?: React.ReactNode },
) {
  const [day, setDay] = useState(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date())),
    [data, setData] = useState<Dashboard | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [updated, setUpdated] = useState<string | null>(null);
  const [recent, setRecent] = useState<Transaction[]>([]);
  const [latest, setLatest] = useState<Transaction[]>([]);
  const [live, setLive] = useState(false);
  const [revision, refreshNow] = useState(0);
  useEffect(() => {
    if (p.demo || !day) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    // 새 거래가 들어오는 중이면 5초, 조용하면 20초마다 읽음. 탭으로 돌아오면 바로 읽음
    // 5 s while new transactions keep arriving, 20 s when quiet; re-read at once when the tab becomes visible
    let lastTop = -1,
      fast = false;
    const controller = new AbortController();
    async function poll() {
      clearTimeout(timer);
      setBusy(true);
      const init = { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]) };
      try {
        const [summary, page] = await Promise.all([
          p.api<Dashboard>(`/admin/dashboard?day=${day}`, init),
          p.api<Page<Transaction>>('/admin/transactions?limit=100', init),
        ]);
        if (!active) return;
        setData(summary);
        setRecent(page.items.slice(0, 5));
        setLatest(page.items);
        const top = page.items[0]?.transaction_id ?? -1;
        fast = lastTop !== -1 && top !== lastTop;
        lastTop = top;
        setLive(fast);
        setUpdated(new Date().toISOString());
        setError('');
      } catch (e) {
        if (active) setError('집계와 최근 거래 갱신 실패 · ' + (e as Error).message);
      } finally {
        if (active) {
          setBusy(false);
          timer = setTimeout(poll, fast ? 5000 : 20000);
        }
      }
    }
    const onShow = () => {
      if (document.visibilityState === 'visible') void poll();
    };
    document.addEventListener('visibilitychange', onShow);
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
      document.removeEventListener('visibilitychange', onShow);
    };
  }, [day, p.api, p.demo, revision]);
  const load = () => {
    refreshNow(v => v + 1);
    void p.refreshAlerts().catch(e => setError(e.message));
  };
  const stats = p.demo
    ? {
        risk_detected_count: p.transactions.filter(t => t.reason !== 'LOW_RISK' && t.status !== 'HELD').length,
        high_risk_blocked_count: p.transactions.filter(t => t.reason === 'HIGH_RISK').length,
        confirmed_fraud_count: 0,
        unread_alert_count: p.alerts.filter(a => !a.read_at).length,
      }
    : data;
  const cards = [
    {
      label: '위험 탐지',
      field: 'risk_detected_count',
      icon: Activity,
      color: 'blue',
      caption: '위험 신호 · 추가 인증 · 고위험 차단',
    },
    {
      label: '고위험 차단',
      field: 'high_risk_blocked_count',
      icon: ShieldAlert,
      color: 'red',
      caption: '81점 이상 즉시 차단만 (이메일 인증 실패 제외)',
    },
    {
      label: '확정 사기',
      field: 'confirmed_fraud_count',
      icon: ShieldCheck,
      color: 'purple',
      caption: '사후 확정 기준 · 모델 판정과 구분',
    },
    {
      label: '미확인 알림',
      field: 'unread_alert_count',
      icon: Bell,
      color: 'orange',
      caption: '이전 날짜 포함 · 이메일 인증 실패 차단 포함',
    },
  ];
  return (
    <>
      <Heading
        title="운영 대시보드"
        subtitle={
          p.demo
            ? '샘플 데이터'
            : live
              ? '새 거래 들어오는 중 · 5초마다 갱신'
              : '선택일 집계 · 최근 거래는 날짜와 무관하게 최신 5건 · 20초마다 자동 갱신 (새 거래가 들어오면 5초)'
        }
      >
        <Link to="/replay" className="secondary">
          과거 거래 재생
        </Link>
        <input
          aria-label="조회 날짜"
          type="date"
          value={day}
          onChange={e => {
            if (e.target.value && e.target.value !== day) {
              setDay(e.target.value);
              setData(null);
              setUpdated(null);
            }
          }}
        />
        <button className="secondary" disabled={busy} onClick={load}>
          <RefreshCw size={15} className={busy ? 'spin' : ''} />
          새로고침
        </button>
      </Heading>
      {p.top}
      {p.demo && <p className="fine sample-date">샘플 집계는 날짜 필터와 무관한 화면 예시입니다.</p>}
      {error && <div className="error">{error}</div>}
      <div className="stats">
        {cards.map(c => (
          <div className="stat" key={c.field}>
            <div>
              <span>{c.label}</span>
              <span className={'stat-icon ' + c.color}>
                <c.icon size={19} />
              </span>
            </div>
            <strong>
              {stats ? stats[c.field as keyof Dashboard].toLocaleString() : busy ? '…' : '—'}
              <small>건</small>
            </strong>
            <p>{c.caption}</p>
          </div>
        ))}
      </div>
      <div className="dashboard-grid">
        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>거래 대응 현황</h2>
              <p>{p.demo ? '샘플 거래의 정책 대응 분포' : '최근 거래 100건의 판정 분포 · 날짜와 무관'}</p>
            </div>
            <span className="subtle-tag">{p.demo ? 'SAMPLE' : 'LATEST 100'}</span>
          </div>
          {p.demo ? (
            <div className="distribution">
              <div className="donut">
                <div>
                  <small>전체 샘플 거래</small>
                  <strong>
                    {p.transactions.length}
                    <span>건</span>
                  </strong>
                </div>
              </div>
              <div className="legend">
                {[
                  ['PROCEED', '#4479f2'],
                  ['AUTH_REQUIRED', '#e9ad4d'],
                  ['BLOCKED', '#e16c77'],
                  ['HELD', '#abb7c8'],
                ].map(([s, color]) => (
                  <div key={s}>
                    <i style={{ background: color }} />
                    <span>{labels[s]}</span>
                    <b>
                      {p.transactions.filter(t => t.status === s).length}
                      <small>건</small>
                    </b>
                  </div>
                ))}
              </div>
            </div>
          ) : latest.length ? (
            <div className="distribution">
              <div className="donut" style={{ background: donutBg(latest) }}>
                <div>
                  <small>최근 거래</small>
                  <strong>
                    {latest.length}
                    <span>건</span>
                  </strong>
                </div>
              </div>
              <div className="legend">
                {[
                  ['PROCEED', '#4479f2'],
                  ['AUTH_REQUIRED', '#e9ad4d'],
                  ['BLOCKED', '#e16c77'],
                  ['HELD', '#abb7c8'],
                ].map(([s, color]) => (
                  <div key={s}>
                    <i style={{ background: color }} />
                    <span>{labels[s]}</span>
                    <b>
                      {latest.filter(t => t.status === s).length}
                      <small>건</small>
                    </b>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="empty">
              {busy
                ? '거래 조회 중…'
                : '아직 들어온 거래가 없습니다. 과거 거래 재생에서 결제 API로 보내기를 누르면 채워집니다.'}
            </div>
          )}
          <div className="panel-foot">
            <ShieldCheck size={15} />
            정책 판정은 서버의 상태와 사유를 기준으로 표시합니다.
            {!p.demo && ' 날짜별 판정 분포 API가 없어서 거래 목록 최신 100건으로 셉니다.'}
          </div>
        </section>
        <section className="panel risk-panel">
          <div className="panel-title">
            <div>
              <h2>
                <span className="dot red-dot" />
                고위험 알림
              </h2>
              <p>우선 확인이 필요한 차단 거래</p>
            </div>
            <Link to="/admin/alerts">
              전체 보기 <ChevronRight size={14} />
            </Link>
          </div>
          <div className="alert-preview">
            {p.alerts
              .filter(a => !a.read_at)
              .slice(0, 3)
              .map(a => (
                <Link
                  to={`/admin/transactions/${a.transaction_id}`}
                  key={a.alert_id}
                  className={`alert-${alertKind(a.reason).cls}`}
                >
                  <span className="alert-symbol">
                    {alertKind(a.reason).cls === 'otp' ? <MailX size={19} /> : <ShieldAlert size={19} />}
                  </span>
                  <div>
                    <strong>
                      {alertKind(a.reason).cls === 'otp' ? '이메일 인증 실패' : '고위험 거래 감지'}{' '}
                      <span>#{a.transaction_id}</span>
                    </strong>
                    <p>
                      {labels[a.reason] || a.reason} · {dateTime(a.created_at)}
                    </p>
                  </div>
                  <b>
                    {score(a.risk_score)}
                    <small>위험 점수</small>
                  </b>
                  <ChevronRight size={16} />
                </Link>
              ))}
            {!p.alerts.some(a => !a.read_at) && (
              <div className="empty">
                <Check size={27} />
                <p>미확인 알림이 없습니다.</p>
              </div>
            )}
          </div>
          <div className="panel-foot">
            <RefreshCw size={14} />
            20초 간격 자동 조회 · 요청 완료 후 다음 갱신
          </div>
        </section>
      </div>
      <section className="panel recent">
        <div className="panel-title">
          <div>
            <h2>최근 거래</h2>
            <p>거래별 위험 점수와 최신 대응 상태를 확인하세요.</p>
          </div>
          <Link to="/admin/transactions">
            모든 거래 <ArrowRight size={15} />
          </Link>
        </div>
        {p.demo ? (
          <TransactionTable items={p.transactions.slice(0, 5)} />
        ) : busy && !recent.length ? (
          <div className="empty">거래 조회 중…</div>
        ) : (
          <TransactionTable items={recent} />
        )}
      </section>
      <div className="bottom-strip">
        <div>
          <Database size={18} />
          <span>
            모델 버전 <b>{p.demo ? '미확인 (샘플)' : '거래별 응답 참조'}</b>
          </span>
        </div>
        <div>
          <SlidersHorizontal size={18} />
          <span>
            정책 버전 <b>{p.demo ? 'draft-v1-block-81 (샘플)' : '거래별 응답 참조'}</b>
          </span>
        </div>
        {!p.demo && <small>마지막 성공 {dateTime(updated)}</small>}
      </div>
    </>
  );
}
/** 실제 판정 비율로 도넛 색 나눔 / Donut colours from real status shares */
function donutBg(items: Transaction[]) {
  let at = 0;
  const parts = (
    [
      ['PROCEED', '#4479f2'],
      ['AUTH_REQUIRED', '#e9ad4d'],
      ['BLOCKED', '#e16c77'],
      ['HELD', '#abb7c8'],
    ] as const
  ).map(([s, c]) => {
    const w = (items.filter(t => t.status === s).length / items.length) * 100,
      from = at;
    at += w;
    return `${c} ${from}% ${at}%`;
  });
  return `conic-gradient(${parts.join(',')})`;
}
/** 새 패턴 검토 이유 코드를 화면 문구로 바꿈 / Turn a review reason code into display text */
const REVIEW_FIELDS: Record<string, string> = {
  id_31: '브라우저',
  DeviceInfo: '기기 정보',
  id_33: '화면 해상도',
  id_30: '운영체제',
  card1: '카드 식별 그룹',
};
function reviewReason(code: string) {
  const m = /^NEW_CATEGORY:([^=]+)=(.*)$/.exec(code);
  return m ? `처음 보는 ${REVIEW_FIELDS[m[1]] || m[1]} 값 (${m[2]})` : code;
}
/** 확정 여부 표시: pending=미확정, confirmed+true=사기 확정, confirmed+false=정상 확정 / Label status text */
function labelText(t: Transaction) {
  return t.label_status === 'confirmed'
    ? t.is_fraud
      ? '사기 확정'
      : '정상 확정'
    : t.label_status === 'pending'
      ? '미확정'
      : '제공되지 않음';
}
function TransactionTable({
  items,
  review = false,
  selection,
}: {
  items: Transaction[];
  review?: boolean;
  selection?: ReviewSelection;
}) {
  const navigate = useNavigate(),
    here = useLocation().pathname;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {selection && <th scope="col">선택</th>}
            <th>거래 ID</th>
            <th>위험 점수</th>
            <th>대응 상태</th>
            <th>판정 사유</th>
            {review && (
              <>
                <th>검토 이유</th>
                <th>확정 여부</th>
              </>
            )}
            <th>모델 / 정책</th>
            <th>인증 상태</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map(t => (
            <tr
              key={t.transaction_id}
              className="row-link"
              onClick={e => {
                if (!(e.target as HTMLElement).closest('a, input'))
                  navigate(`/admin/transactions/${t.transaction_id}`, {
                    state: { from: here === '/admin/review' ? 'review' : 'transactions' },
                  });
              }}
            >
              {selection && (
                <td>
                  <input
                    type="checkbox"
                    aria-label={`거래 ${t.transaction_id} 선택`}
                    checked={selection.ids.includes(t.transaction_id)}
                    disabled={
                      !selection.ids.includes(t.transaction_id) &&
                      (t.label_status !== 'confirmed' || selection.ids.length >= 100)
                    }
                    onChange={() => selection.toggle(t.transaction_id)}
                  />
                </td>
              )}
              <td>
                <Link className="transaction-id" to={`/admin/transactions/${t.transaction_id}`}>
                  #{t.transaction_id}
                </Link>
              </td>
              <td>
                <div className="score">
                  <b>{score(t.risk_score)}</b>
                  {t.risk_score !== null && (
                    <span>
                      <i
                        style={{
                          width: `${Math.min(100, Math.max(0, t.risk_score))}%`,
                          background:
                            t.status === 'BLOCKED' ? '#e16c77' : t.status === 'AUTH_REQUIRED' ? '#e9ad4d' : '#4479f2',
                        }}
                      />
                    </span>
                  )}
                </div>
              </td>
              <td>
                <Badge status={t.status} />
              </td>
              <td>{labels[t.reason] || t.reason}</td>
              {review && (
                <>
                  <td>{(t.review_reasons || []).map(reviewReason).join(', ') || '—'}</td>
                  <td>{labelText(t)}</td>
                </>
              )}
              <td className="mono">
                {t.model_version === null ? '버전 미확인' : `v${t.model_version}`}{' '}
                <span className="muted">/ {t.policy_version || '버전 미확인'}</span>
              </td>
              <td>{t.authentication ? `${t.authentication.method} · ${t.authentication.status}` : '해당 없음'}</td>
              <td>
                <Link aria-label={`거래 ${t.transaction_id} 상세`} to={`/admin/transactions/${t.transaction_id}`}>
                  <ChevronRight size={16} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {items.length === 0 && (
        <div className="empty">
          {review ? (
            <>
              처음 보는 값(새 브라우저·기기·카드 그룹 등)이 들어온 거래가 아직 없습니다.
              <br />
              과거 거래 재생으로 거래를 보내면, 학습 때 없던 값이 들어온 거래가 여기 쌓입니다.
            </>
          ) : (
            <>
              아직 들어온 거래가 없습니다.
              <br />
              과거 거래 재생에서 "결제 API로 보내기"를 누르거나 모의 결제를 하면 채워집니다.
            </>
          )}
        </div>
      )}
    </div>
  );
}
function Transactions({
  demo,
  api,
  samples,
  compact = false,
  reviewMode = false,
  selection,
}: {
  demo: boolean;
  api: Api;
  samples: Transaction[];
  compact?: boolean;
  reviewMode?: boolean;
  selection?: ReviewSelection;
}) {
  const [items, setItems] = useState<Transaction[]>([]),
    [next, setNext] = useState<number | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [review, setReview] = useState(reviewMode);
  const load = useCallback(
    async (before?: number) => {
      setBusy(true);
      setError('');
      if (!before) setItems([]);
      try {
        const result = await api<Page<Transaction>>(
          `/admin/transactions?limit=25${before ? `&before_id=${before}` : ''}${review ? '&review_only=true' : ''}`,
        );
        setItems(old =>
          before ? [...new Map([...old, ...result.items].map(t => [t.transaction_id, t])).values()] : result.items,
        );
        setNext(result.next_before_id);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [api, review],
  );
  useEffect(() => {
    if (!demo) void load();
  }, [demo, load]);
  // 20초마다 첫 페이지만 조용히 다시 읽음. '더 보기'로 이전 거래를 펼쳤으면 읽던 자리를 지키려고 멈춤
  // Quietly refresh page 1 every 20 s; paused once older pages are loaded so the list doesn't jump
  const [polled, setPolled] = useState<Date | null>(null);
  useEffect(() => {
    if (demo || items.length > 25) return;
    const t = setInterval(async () => {
      try {
        const r = await api<Page<Transaction>>(`/admin/transactions?limit=25${review ? '&review_only=true' : ''}`);
        setItems(r.items);
        setNext(r.next_before_id);
        setPolled(new Date());
      } catch {
        /* 다음 주기에 다시 시도 */
      }
    }, 20000);
    return () => clearInterval(t);
  }, [demo, api, review, items.length]);
  return (
    <>
      {!compact && (
        <Heading
          title={reviewMode ? '재학습 검토' : '거래 내역'}
          subtitle={
            (reviewMode
              ? '처음 보는 값이 들어온 거래를 확인하고 재학습 대상으로 고릅니다.'
              : '서버의 최신 거래 판정과 인증 상태를 확인하세요.') +
            (demo
              ? ''
              : items.length > 25
                ? ' · 이전 거래를 펼쳐서 자동 갱신 멈춤'
                : ` · 20초마다 자동 갱신${polled ? ` (마지막 ${polled.toLocaleTimeString('ko-KR')})` : ''}`)
          }
        >
          <button className="secondary" disabled={busy} onClick={() => (demo ? undefined : load())}>
            <RefreshCw size={15} />
            새로고침
          </button>
        </Heading>
      )}
      {!compact && !demo && !reviewMode && (
        <div className="tabs">
          <button className={!review ? 'active' : ''} onClick={() => setReview(false)}>
            전체 거래
          </button>
          <button className={review ? 'active' : ''} onClick={() => setReview(true)}>
            새 패턴 검토 대상
          </button>
          <small>{review ? '처음 보는 값이 들어온 거래 · 결제 판정과 별도' : ''}</small>
        </div>
      )}
      {error && (
        <div className="error">
          {error}
          <button onClick={() => load()}>재시도</button>
        </div>
      )}
      {busy && !items.length ? (
        <div className="empty">거래 불러오는 중…</div>
      ) : (
        <div className={compact ? '' : 'panel'}>
          <TransactionTable items={demo ? samples : items} review={review && !demo} selection={selection} />
        </div>
      )}
      {next !== null && !demo && (
        <button className="secondary load-more" disabled={busy} onClick={() => load(next)}>
          다음 거래 불러오기
        </button>
      )}
    </>
  );
}
function AlertsView({
  demo,
  api,
  alerts,
  read,
  refresh,
}: {
  demo: boolean;
  api: Api;
  alerts: Alert[];
  read: (id: number) => Promise<void>;
  refresh: () => Promise<void>;
}) {
  const [unread, setUnread] = useState(true),
    [items, setItems] = useState<Alert[]>([]),
    [next, setNext] = useState<number | null>(null),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const load = useCallback(
    async (before?: number) => {
      if (demo) return;
      setBusy(true);
      setError('');
      try {
        const r = await api<Page<Alert>>(
          `/admin/alerts?unread_only=${unread}&limit=25${before ? `&before_id=${before}` : ''}`,
        );
        setItems(old => (before ? [...new Map([...old, ...r.items].map(a => [a.alert_id, a])).values()] : r.items));
        setNext(r.next_before_id);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [demo, api, unread],
  );
  useEffect(() => {
    let stopped = false,
      timer: ReturnType<typeof setTimeout>;
    const run = async () => {
      await load();
      if (!stopped) timer = setTimeout(run, 20000);
    };
    void run();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [load, alerts]);
  const list = (demo ? alerts : items).filter(a => !unread || !a.read_at);
  return (
    <>
      <Heading
        title="고위험 알림"
        subtitle="81점 즉시 차단과 이메일 인증 실패로 차단된 거래를 검토하고 읽음 상태를 관리하세요."
      >
        <button
          className="secondary"
          disabled={busy}
          onClick={() => {
            void load();
            void refresh();
          }}
        >
          <RefreshCw size={15} />
          새로고침
        </button>
      </Heading>
      <div className="tabs">
        <button className={unread ? 'active' : ''} onClick={() => setUnread(true)}>
          미확인
        </button>
        <button className={!unread ? 'active' : ''} onClick={() => setUnread(false)}>
          전체 알림
        </button>
        <small>20초 자동 갱신 · Asia/Seoul</small>
      </div>
      {error && <div className="error">{error}</div>}
      <section className="panel">
        {busy && !list.length ? (
          <div className="empty">알림 불러오는 중…</div>
        ) : (
          list.map(a => (
            <div className={`alert-row alert-${alertKind(a.reason).cls}`} key={a.alert_id}>
              <div className="alert-symbol">
                {alertKind(a.reason).cls === 'otp' ? <MailX size={22} /> : <ShieldAlert size={22} />}
              </div>
              <div className="alert-body">
                <Link to={`/admin/transactions/${a.transaction_id}`}>
                  <strong>거래 #{a.transaction_id}</strong>{' '}
                  <span className="alert-kind">{alertKind(a.reason).text}</span> <ChevronRight size={14} />
                </Link>
                <p>
                  {labels[a.reason] || a.reason} · 위험 점수 {score(a.risk_score)}
                </p>
                <small>
                  발생 {dateTime(a.created_at)} · 읽음 {dateTime(a.read_at)}
                </small>
              </div>
              <Badge status={a.status} />
              <button
                className="secondary"
                disabled={busy || !!a.read_at}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await read(a.alert_id);
                    await load();
                  } catch (e) {
                    setError((e as Error).message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <Check size={15} />
                {a.read_at ? '읽음' : '읽음 처리'}
              </button>
            </div>
          ))
        )}
        {!busy && !list.length && (
          <div className="empty">
            <ShieldCheck size={32} />
            <p>확인할 알림이 없습니다.</p>
          </div>
        )}
      </section>
      {next !== null && !demo && (
        <button className="secondary load-more" disabled={busy} onClick={() => load(next)}>
          다음 알림 불러오기
        </button>
      )}
    </>
  );
}
function Detail({
  demo,
  api,
  samples,
  alerts,
  read,
}: {
  demo: boolean;
  api: Api;
  samples: Transaction[];
  alerts: Alert[];
  read: (id: number) => Promise<void>;
}) {
  const fromReview = (useLocation().state as { from?: string } | null)?.from === 'review';
  const { id } = useParams();
  const [t, setT] = useState<Transaction | null>(null),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    setT(null);
    setError('');
    if (demo) {
      const found = samples.find(t => String(t.transaction_id) === id);
      setT(found || null);
      if (!found) setError('거래를 찾을 수 없습니다.');
    } else
      api<Transaction>(`/admin/transactions/${id}?include_review=true`)
        .then(t => {
          if (active) setT(t);
        })
        .catch(e => {
          if (active) setError(e.message);
        });
    return () => {
      active = false;
    };
  }, [id, demo, api, samples]);
  return (
    <>
      <Link className="text-link" to={fromReview ? '/admin/review' : '/admin/transactions'}>
        {fromReview ? '← 재학습 검토' : '← 거래 목록'}
      </Link>
      <Heading title={`거래 #${id}`} subtitle="최신 거래 판정과 최근 인증 정보를 확인하세요." />
      {error && <div className="error">{error}</div>}
      {t ? (
        <div className="detail-grid">
          <section className="panel detail">
            <div className="panel-title">
              <h2>거래 판정</h2>
              <Badge status={t.status} />
            </div>
            <div className="big-score">
              {score(t.risk_score)}
              <small>{t.risk_score !== null && '/ 100'}</small>
            </div>
            <dl>
              {[
                ['거래 ID', `#${t.transaction_id}`],
                ['판정 사유', `${labels[t.reason] || t.reason} (${t.reason})`],
                ['모델 버전', t.model_version ?? '버전 미확인'],
                ['정책 버전', t.policy_version ?? '버전 미확인'],
                ['금액 · 생성 시각', '현재 관리자 API에서 미제공'],
                ...(demo && sampleSources[t.transaction_id]
                  ? [['샘플 출처', 'ml/serving/examples/' + sampleSources[t.transaction_id]]]
                  : []),
              ].map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section className="panel detail">
            <div className="panel-title">
              <h2>최근 인증</h2>
              <ShieldCheck size={19} />
            </div>
            {t.authentication ? (
              <dl>
                {[
                  ['인증 방식', t.authentication.method],
                  ['인증 상태', t.authentication.status],
                  ['시도 번호', t.authentication.attempt],
                  ['만료 시각', dateTime(t.authentication.expires_at)],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <div className="empty">이 거래에는 인증 정보가 없습니다.</div>
            )}
            <div className="notice">전체 판정·인증 이력은 API 제공 후 연결됩니다.</div>
          </section>
          {!demo && (
            <section className="panel detail">
              <div className="panel-title">
                <h2>새 패턴 검토</h2>
                <span className="subtle-tag">결제 판정과 별도</span>
              </div>
              <dl>
                {[
                  [
                    '검토 이유',
                    (t.review_reasons || []).length
                      ? (t.review_reasons || []).map(reviewReason).join(', ')
                      : '검토 대상 아님',
                  ],
                  ['확정 여부', labelText(t)],
                  ['감지 시각', dateTime(t.review_detected_at ?? null)],
                  ['검토 모델 버전', t.review_model_version ?? '—'],
                  ['확정 시각', dateTime(t.labeled_at ?? null)],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
          <section className="panel detail">
            <h2>연결된 알림</h2>
            {alerts
              .filter(a => a.transaction_id === t.transaction_id)
              .map(a => (
                <div className="linked-alert" key={a.alert_id}>
                  <p>
                    알림 #{a.alert_id} · 읽음 {dateTime(a.read_at)}
                  </p>
                  <button
                    className="secondary"
                    disabled={busy || !!a.read_at}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await read(a.alert_id);
                      } catch (e) {
                        setError((e as Error).message);
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    <Check size={15} />
                    {a.read_at ? '읽음 완료' : '읽음 처리'}
                  </button>
                </div>
              ))}
            {!alerts.some(a => a.transaction_id === t.transaction_id) && (
              <p className="muted">현재 조회된 연결 알림이 없습니다.</p>
            )}
          </section>
        </div>
      ) : (
        !error && <div className="empty">거래 조회 중…</div>
      )}
    </>
  );
}
function Payment({ demo, api, onCreate }: { demo: boolean; api: Api; onCreate: (t: Transaction) => void }) {
  return (
    <>
      <PaymentCheck />
    </>
  );
}
createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="*" element={<App />} />
      </Routes>
      <ThemeSelector />
    </BrowserRouter>
  </React.StrictMode>,
);
