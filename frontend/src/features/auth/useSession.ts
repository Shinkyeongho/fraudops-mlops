import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError, request, type Api } from '../../api/client';
import type { User } from '../../api/types';

const LOGIN_PATH = '/admin/login';

/**
 * 관리자 세션: 확인, 로그인, 로그아웃, 샘플 모드 / Admin session and sample mode
 * 화면에는 api를 넘긴다. 어느 화면에서든 세션이 끝나면(401) 로그인 화면으로 보낸다.
 */
export function useSession() {
  const [user, setUser] = useState<User | null>(null),
    [checking, setChecking] = useState(true),
    [demo, setDemo] = useState(false),
    [error, setError] = useState('');
  const navigate = useNavigate();
  useEffect(() => {
    let active = true;
    request<User>('/admin/me')
      .then(u => {
        if (active) setUser(u);
      })
      .catch(e => {
        if (active && e.status !== 401) setError(e.message);
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);
  const api: Api = useCallback(
    async <T>(path: string, init?: RequestInit): Promise<T> => {
      try {
        return await request<T>(path, init);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          setUser(null);
          setError(e.message);
          navigate(LOGIN_PATH, { replace: true });
        }
        throw e;
      }
    },
    [navigate],
  );
  const enter = (next: User) => {
    setUser(next);
    setError('');
    navigate('/admin');
  };
  return {
    user,
    checking,
    demo,
    error,
    api,
    login: async (username: string, password: string) =>
      enter(await request<User>('/admin/login', { method: 'POST', body: JSON.stringify({ username, password }) })),
    enterDemo: () => {
      setDemo(true);
      enter({ username: '샘플 뷰어' });
    },
    logout: async () => {
      if (!demo) await api('/admin/logout', { method: 'POST' });
      setUser(null);
      setDemo(false);
      navigate(LOGIN_PATH, { replace: true });
    },
    passwordChanged: () => setUser(current => current && { ...current, password_change_required: false }),
  };
}
