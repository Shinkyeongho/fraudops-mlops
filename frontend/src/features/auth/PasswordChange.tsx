import { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import type { Api } from '../../api/client';

/** 처음 로그인한 관리자가 비밀번호를 바꾸는 화면 / First sign-in password change */
export function PasswordChange({ api, done }: { api: Api; done: () => void }) {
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
