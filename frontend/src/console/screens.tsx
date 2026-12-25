/**
 * 콘솔 화면 등록표: 주소, 메뉴, 필요한 조회, 보여 줄 화면을 한곳에 적는다.
 * Screen registry: path, menu entry, data needs and element in one place.
 * 화면을 더하거나 빼려면 이 표만 고친다. 메뉴와 주소는 Console.tsx가 이 표를 읽어 만든다.
 */
import type { ReactNode } from 'react';
import {
  Activity,
  Bell,
  CreditCard,
  Database,
  LayoutDashboard,
  Scale,
  ShieldAlert,
  SlidersHorizontal,
  Zap,
  type LucideIcon,
} from 'lucide-react';
import type { Api } from '../api/client';
import type { User } from '../api/types';
import { sampleTransactions } from '../data/samples';
import { AlertsView } from '../features/alerts/AlertsView';
import { ErrorCostView } from '../features/costs/ErrorCostView';
import { ModelHealthStrip } from '../features/costs/ModelHealthStrip';
import type { Assumptions } from '../features/costs/costs';
import { DashboardView } from '../features/dashboard/DashboardView';
import { PipelineStrip } from '../features/dashboard/PipelineStrip';
import { TodoBanner } from '../features/dashboard/TodoBanner';
import { DriftView } from '../features/drift/DriftView';
import { ModelView } from '../features/models/ModelView';
import type { CurrentModel } from '../features/models/currentModel';
import { PaymentCheck } from '../features/payment/PaymentCheck';
import { Replay } from '../features/replay/Replay';
import { LiveComparison } from '../features/retraining/LiveComparison';
import { RetrainingReview } from '../features/retraining/RetrainingReview';
import type { LatestComparison } from '../features/retraining/runs';
import { ConnectionView } from '../features/status/ConnectionView';
import type { SystemStatus } from '../features/status/useSystemStatus';
import { TransactionDetail } from '../features/transactions/TransactionDetail';
import { Transactions } from '../features/transactions/Transactions';
import type { AlertInbox } from './useAlertInbox';

/** 화면에 넘겨 주는 값 / Everything a screen may need */
export type ConsoleContext = {
  demo: boolean;
  api: Api;
  user: User;
  inbox: AlertInbox;
  status: SystemStatus;
  costs: Assumptions;
  setCosts: (value: Assumptions) => void;
  comparison: LatestComparison;
  currentModel?: CurrentModel;
};
type Screen = {
  path: string;
  render: (context: ConsoleContext) => ReactNode;
  /** 이 화면이 열려 있을 때만 조회할 값 / Polled only while this screen is open */
  needs?: ('comparison' | 'currentModel')[];
  /** 없으면 메뉴에 나오지 않는다 / Hidden from the menu when missing */
  menu?: { group: string; label: string; icon: LucideIcon; badge?: (context: ConsoleContext) => number };
};

export const SCREENS: Screen[] = [
  {
    path: '/admin',
    menu: { group: '운영', label: '대시보드', icon: LayoutDashboard },
    render: ({ demo, api, inbox, status, costs, setCosts }) => (
      <DashboardView
        demo={demo}
        api={api}
        samples={sampleTransactions}
        alerts={inbox.alerts}
        refreshAlerts={inbox.refresh}
        top={
          <>
            <TodoBanner demo={demo} api={api} alerts={inbox.alerts} />
            <PipelineStrip status={status} demo={demo} api={api} />
            <ModelHealthStrip a={costs} apply={setCosts} />
          </>
        }
      />
    ),
  },
  {
    path: '/admin/transactions',
    menu: { group: '운영', label: '거래 내역', icon: CreditCard },
    render: ({ demo, api }) => <Transactions demo={demo} api={api} samples={sampleTransactions} />,
  },
  {
    path: '/admin/transactions/:id',
    render: ({ demo, api, inbox }) => (
      <TransactionDetail demo={demo} api={api} samples={sampleTransactions} alerts={inbox.alerts} read={inbox.read} />
    ),
  },
  {
    path: '/admin/alerts',
    menu: {
      group: '운영',
      label: '고위험 알림',
      icon: Bell,
      badge: ({ inbox }) => inbox.alerts.filter(a => !a.read_at).length,
    },
    render: ({ demo, api, inbox }) => <AlertsView demo={demo} api={api} {...inbox} />,
  },
  {
    path: '/admin/drift',
    menu: { group: '모델', label: '드리프트', icon: Activity },
    render: ({ demo, api }) => <DriftView demo={demo} api={api} />,
  },
  {
    path: '/admin/review',
    menu: { group: '모델', label: '재학습 검토', icon: ShieldAlert },
    render: ({ demo, api }) => (
      <RetrainingReview demo={demo} api={api}>
        {selection => (
          <Transactions demo={demo} api={api} samples={sampleTransactions} reviewMode selection={selection} />
        )}
      </RetrainingReview>
    ),
  },
  {
    path: '/admin/models',
    menu: { group: '모델', label: '모델 관리', icon: Database },
    needs: ['comparison', 'currentModel'],
    render: ({ demo, api, user, currentModel, comparison }) => (
      <ModelView
        demo={demo}
        api={api}
        username={user.username}
        model={currentModel}
        run={comparison.run}
        message={comparison.message}
      />
    ),
  },
  {
    path: '/admin/errors',
    menu: { group: '모델', label: '성능·비용 분석', icon: Scale },
    needs: ['comparison'],
    render: ({ demo, comparison, costs, setCosts }) => (
      <>
        {comparison.run && <LiveComparison run={comparison.run} view="cost" />}
        {!demo && !comparison.run && <p className="o-note">{comparison.message} · 아래는 고정 백테스트 자료입니다.</p>}
        <ErrorCostView a={costs} apply={setCosts} />
      </>
    ),
  },
  {
    path: '/replay',
    menu: { group: '테스트', label: '거래 재생 스트림', icon: Activity },
    render: () => <Replay />,
  },
  {
    path: '/payment',
    menu: { group: '테스트', label: '모의 결제', icon: Zap },
    render: () => <PaymentCheck />,
  },
  {
    path: '/admin/connections',
    menu: {
      group: '관리',
      label: '시스템 상태',
      icon: SlidersHorizontal,
      badge: ({ status }) => status.checks.filter(c => c.state === 'down').length,
    },
    render: ({ status }) => <ConnectionView status={status} />,
  },
];
export const MENU_GROUPS = [...new Set(SCREENS.flatMap(screen => screen.menu?.group ?? []))];
