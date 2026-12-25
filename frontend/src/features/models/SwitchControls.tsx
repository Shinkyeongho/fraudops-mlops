import type { ReactNode } from 'react';
import { Tag } from '../../shared/tags';
import type { Action } from './transitions';
import type { ModelSwitch } from './useModelSwitch';

type Props = { modelSwitch: ModelSwitch; username: string; candidate: string; pass: string };

/**
 * 비교표 아래 버튼과 확인 창 / Buttons below the comparison and the confirm dialog
 * 샘플 모드나 전환 작업자가 꺼진 환경에서도 그대로 보이고, 요청 버튼만 꺼진다.
 * Same UI in every mode; only the submit button depends on the transition worker being enabled.
 */
export function SwitchControls(props: Props) {
  const { modelSwitch: s, candidate, pass } = props;
  return (
    <>
      <div className="o-actions">
        <span className="o-pass">{pass}</span>
        <button className="secondary" onClick={() => s.show('promote')}>
          {candidate} 승격 승인 요청
        </button>
        <button className="secondary" onClick={() => s.show('rollback')}>
          이전 버전으로 복구
        </button>
        {s.live ? <Tag kind="live" title="승격·복구 요청 API" /> : <Tag kind="backend" title={s.blocked} />}
      </div>
      {s.done && (
        <p className="o-note" role="status">
          {s.done} 처리 상태는 아래 이력에서 확인할 수 있습니다.
        </p>
      )}
      {s.open && <ConfirmDialog {...props} action={s.open} />}
    </>
  );
}

/** 승격과 복구에서 다른 문구만 모음 / Only the wording differs between the two actions */
const TEXT: Record<Action, { label: string; reason: string; placeholder: string; submit: string }> = {
  promote: {
    label: '승격 승인 확인',
    reason: '승인 사유 (필수)',
    placeholder: '예: 교체 조건 5개 통과, 81점 재현율 개선',
    submit: '승인',
  },
  rollback: {
    label: '이전 버전 복구 확인',
    reason: '복구 사유 (필수)',
    placeholder: '예: 배포 뒤 오탐(막힌 정상 결제)이 늘어 직전 버전으로 되돌림',
    submit: '복구 요청',
  },
};

function ConfirmDialog({ modelSwitch: s, username, candidate, pass, action }: Props & { action: Action }) {
  const text = TEXT[action];
  const problem = s.blocked || s.missing;
  const promoting = action === 'promote';
  return (
    <div className="o-modal" role="dialog" aria-label={text.label}>
      {promoting ? (
        <Explain title={`${candidate} 후보 승격을 승인할까요?`}>
          {pass} · 승인하면 자동 파이프라인(Registry champion 변경 → K8s 재배포 → 서빙 버전 확인)이 교체합니다. 사람이
          직접 모델 파일을 바꾸지 않습니다. 실패하면 이전 버전으로 자동 복원됩니다.
        </Explain>
      ) : (
        <Explain title="이전 운영 버전으로 복구할까요?">
          복구 대상: {s.rollbackTo ? `v${s.rollbackTo} (직전 운영 버전)` : '직전 운영 버전'} · 지금 운영{' '}
          {s.current ? `v${s.current}` : '버전 미확인'} · 복구도 같은 자동 파이프라인(Registry champion 변경 → K8s
          재배포)이 처리합니다. 담당자 판단으로 바로 요청할 수 있고, 사유가 이력에 남습니다.
        </Explain>
      )}
      <label className="o-field">
        담당자
        <input value={`${username} (로그인한 관리자, 자동)`} readOnly />
      </label>
      {promoting && (
        <label className="o-field">
          후보 Registry 버전 (@challenger){s.challenger ? ' · 자동' : ''}
          <input
            inputMode="numeric"
            value={s.target}
            readOnly={!!s.challenger}
            onChange={e => s.setTarget(e.target.value.trim())}
            placeholder="예: 2 · Registry @challenger 숫자 버전"
          />
        </label>
      )}
      <label className="o-field">
        {text.reason}
        <textarea
          rows={2}
          maxLength={500}
          value={s.reason}
          onChange={e => s.setReason(e.target.value)}
          placeholder={text.placeholder}
        />
      </label>
      {promoting && (
        <label className="o-check">
          <input type="checkbox" checked={s.checked} onChange={e => s.setChecked(e.target.checked)} />
          되돌리기(복구) 방법을 확인했습니다
        </label>
      )}
      {s.error && (
        <p className="error" role="alert">
          {s.error}
        </p>
      )}
      <div className="o-actions">
        <span className="o-muted" style={{ marginRight: 'auto' }}>
          {problem || '승인·복구 모두 담당자·사유·시각이 이력에 남습니다.'}
        </span>
        <button className="secondary" onClick={s.close}>
          취소
        </button>
        <button className="primary" disabled={!!problem || s.busy} title={problem || undefined} onClick={s.submit}>
          {s.busy ? '요청 중…' : text.submit}
        </button>
      </div>
    </div>
  );
}

function Explain({ title, children }: { title: string; children: ReactNode }) {
  return (
    <>
      <b>{title}</b>
      <p className="o-muted">{children}</p>
    </>
  );
}
