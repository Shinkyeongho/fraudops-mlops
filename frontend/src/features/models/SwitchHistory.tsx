import { dateTime } from '../../shared/format';
import { CardHeader } from '../../shared/headings';
import { DataTable } from '../../shared/tables';
import { Source, Tag, UserChip } from '../../shared/tags';
import type { Transition } from './transitions';
import type { ModelSwitch } from './useModelSwitch';

const STATE: Record<string, string> = {
  queued: '대기',
  running: '적용 중',
  restoring: '이전 버전 복원 중',
  applied: '적용 완료',
  failed: '실패 · 이전 버전 복원 완료',
  rejected: '요청 거절',
};
const ERRORS: Record<string, string> = {
  operating_version_changed_or_unready: '운영 버전이 바뀌었거나 배포 상태를 확인할 수 없음',
  candidate_not_verified: 'Registry @challenger와 요청 버전이 다르거나 후보 검증 전',
  no_previous_version: '복구할 이전 버전 없음',
  rollout_timeout: '새 모델 서빙 준비 시간 초과',
  transition_failed: '전환 중 오류',
  deployment_version_changed: '배포 대상 버전이 바뀜',
  deployment_not_configured: '서빙 배포에 전환 설정 없음',
  registry_version_changed: 'Registry champion이 바뀜',
  registry_update_unconfirmed: 'Registry champion 갱신 확인 불가',
};
/** 전환 API가 꺼진 환경에서 보여 주는 예시 / Example rows when the transition API is off */
const SAMPLE: [string, string, string, string, string][] = [
  ['2026-12-15 10:20', '전환', 'v1 → v2 (LightGBM 후보)', 'fraudops', '드리프트로 재현율 하락, 후보 AP 개선'],
  ['2026-12-16 15:05', '복구', 'v2 → v1', 'fraudops', '오탐 늘어 원래 모델로 되돌림'],
  ['2026-12-11 14:02', '첫 배포', 'v1', 'fraudops', '첫 배포'],
];

/** 전환·복구 이력 카드 / Transition history card */
export function SwitchHistory({ modelSwitch: { live, items, blocked } }: { modelSwitch: ModelSwitch }) {
  return (
    <section className="o-card">
      <CardHeader title="전환 · 복구 이력">
        {live ? (
          <Tag kind="live" />
        ) : (
          <span>
            <Tag kind="example" /> <Tag kind="backend" title={blocked} />
          </span>
        )}
      </CardHeader>
      {!live ? (
        <SampleHistory />
      ) : items.length ? (
        <LiveHistory items={items} />
      ) : (
        <div className="o-empty">
          아직 승격·복구 요청이 없습니다. 요청하면 담당자·사유·시각·처리 상태가 여기에 남습니다.
        </div>
      )}
      <Source>{live ? '모델 전환 이력 API · 담당자는 서버가 로그인 세션으로 기록' : `예시 이력 · ${blocked}`}</Source>
    </section>
  );
}

function ActionPill({ rollback, children }: { rollback: boolean; children: string }) {
  return <span className={'o-pill ' + (rollback ? 'back' : 'ok')}>{children}</span>;
}

function LiveHistory({ items }: { items: Transition[] }) {
  return (
    <DataTable columns={['접수 시각', '완료 시각', '구분', '버전', '담당자', '사유', '상태']}>
      {items.map(item => {
        const rollback = item.action === 'rollback';
        const to = item.target_version ?? item.requested_version;
        return (
          <tr key={item.id}>
            <td>{dateTime(item.requested_at)}</td>
            <td>{dateTime(item.finished_at)}</td>
            <td>
              <ActionPill rollback={rollback}>{rollback ? '복구' : '승격'}</ActionPill>
            </td>
            <td>
              v{item.previous_version ?? item.expected_version} → {to ? `v${to}` : '직전 버전'}
            </td>
            <td>
              <UserChip name={item.requested_by} />
            </td>
            <td>{item.reason}</td>
            <td>
              {STATE[item.state] ?? item.state}
              {item.error && (
                <>
                  <br />
                  <small className="o-muted">{ERRORS[item.error] ?? item.error}</small>
                </>
              )}
            </td>
          </tr>
        );
      })}
    </DataTable>
  );
}

function SampleHistory() {
  return (
    <DataTable columns={['시각', '구분', '버전', '담당자', '사유']}>
      {SAMPLE.map(([at, action, version, name, reason]) => (
        <tr key={at}>
          <td>{at}</td>
          <td>
            <ActionPill rollback={action === '복구'}>{action}</ActionPill>
          </td>
          <td>{version}</td>
          <td>
            <UserChip name={name} />
          </td>
          <td>{reason}</td>
        </tr>
      ))}
    </DataTable>
  );
}
