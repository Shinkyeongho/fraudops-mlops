import { Navigate, Route, Routes } from 'react-router-dom';
import { Shield } from 'lucide-react';
import { Console } from './console/Console';
import { Login } from './features/auth/Login';
import { PasswordChange } from './features/auth/PasswordChange';
import { useSession } from './features/auth/useSession';
import { PaymentCheck } from './features/payment/PaymentCheck';

/** 세션 상태에 따라 로그인, 비밀번호 변경, 콘솔 중 하나를 보여 준다 / Pick a screen from the session state */
export function App() {
  const session = useSession();
  const { user, api, demo } = session;
  if (session.checking)
    return (
      <div className="center">
        <Shield size={38} />
        <p>관리자 세션 확인 중…</p>
      </div>
    );
  if (!user)
    return (
      <Routes>
        <Route path="/payment" element={<PaymentCheck />} />
        <Route
          path="/admin/login"
          element={<Login error={session.error} onDemo={session.enterDemo} onLogin={session.login} />}
        />
        <Route path="*" element={<Navigate to="/admin/login" replace />} />
      </Routes>
    );
  if (user.password_change_required) return <PasswordChange api={api} done={session.passwordChanged} />;
  return <Console demo={demo} user={user} api={api} logout={session.logout} />;
}
