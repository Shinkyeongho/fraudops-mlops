import { Fragment, useState } from 'react';
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { LogOut, Shield, X } from 'lucide-react';
import type { Api } from '../api/client';
import type { User } from '../api/types';
import { defaultCosts } from '../features/costs/costs';
import { useCurrentModel } from '../features/models/currentModel';
import { useLatestComparison } from '../features/retraining/runs';
import { StatusTicker } from '../features/status/StatusTicker';
import { useSystemStatus } from '../features/status/useSystemStatus';
import { POLICY_BANDS_LABEL } from '../shared/decision';
import { Tag } from '../shared/tags';
import { MENU_GROUPS, SCREENS, type ConsoleContext } from './screens';
import { useAlertInbox } from './useAlertInbox';

/** 로그인한 뒤의 틀: 메뉴, 화면, 아래 상태 줄 / The signed-in shell: menu, screen and status ticker */
export function Console(p: { demo: boolean; user: User; api: Api; logout: () => Promise<void> }) {
  const { demo, user, api } = p;
  const [error, setError] = useState('');
  const [costs, setCosts] = useState(defaultCosts);
  const inbox = useAlertInbox(api, demo, setError);
  const status = useSystemStatus(demo, api);
  const path = useLocation().pathname;
  const needs = (!demo && SCREENS.find(screen => screen.path === path)?.needs) || [];
  const comparison = useLatestComparison(api, needs.includes('comparison'));
  const currentModel = useCurrentModel(api, needs.includes('currentModel'));
  const context: ConsoleContext = { demo, api, user, inbox, status, costs, setCosts, comparison, currentModel };
  return (
    <div className="o-app">
      <aside className="o-side">
        <Link className="o-logo" to="/admin">
          <i>F</i>FraudOps
        </Link>
        <Menu context={context} />
        <div className="o-who">
          <span className="o-av">{user.username.slice(0, 1).toUpperCase()}</span>
          <div>
            <b>{user.username}</b>
            <small>{demo ? '샘플 모드' : 'API 연결 모드'}</small>
          </div>
          <button title="로그아웃" className="icon-button" onClick={() => p.logout().catch(e => setError(e.message))}>
            <LogOut size={16} />
          </button>
        </div>
      </aside>
      <main className="o-main">
        {demo && (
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
          {SCREENS.map(screen => (
            <Route key={screen.path} path={screen.path} element={screen.render(context)} />
          ))}
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Routes>
        <footer className="o-foot">
          FraudOps · 조회 기준 Asia/Seoul · <Tag kind="live" /> 서버 응답 <Tag kind="example" /> 설명용 자료{' '}
          <Tag kind="backend" /> 아직 연결되지 않은 기능
        </footer>
      </main>
      <StatusTicker status={status} />
    </div>
  );
}

function Menu({ context }: { context: ConsoleContext }) {
  return MENU_GROUPS.map(group => (
    <Fragment key={group}>
      <div className="o-grp">{group}</div>
      <nav>
        {SCREENS.map(({ path, menu }) => {
          if (menu?.group !== group) return null;
          const badge = menu.badge?.(context);
          return (
            <NavLink key={path} to={path} end={path === '/admin'}>
              <menu.icon size={17} />
              <span>{menu.label}</span>
              {!!badge && <b>{badge}</b>}
            </NavLink>
          );
        })}
      </nav>
    </Fragment>
  ));
}
