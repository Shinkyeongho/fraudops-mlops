import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ShieldCheck } from 'lucide-react';

/** 관리자 로그인과 샘플 모드 입구 / Admin sign-in and the sample mode entry */
export function Login({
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
