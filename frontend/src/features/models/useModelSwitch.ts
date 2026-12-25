/**
 * 승격 승인·이전 버전 복구의 상태와 요청 / State and requests for promotion and rollback
 * - 연결: 백엔드 GET·POST /admin/models/transitions (장기욱 ded9d21). 담당자는 서버가 로그인 세션으로 기록한다.
 *   승격 대상은 Registry @challenger 숫자 버전. /admin/models/current에 challenger_version이 오면 자동으로 채운다.
 * - 화면: 버튼과 확인 창은 SwitchControls.tsx, 이력은 SwitchHistory.tsx.
 */
import { useEffect, useState } from 'react';
import type { Api } from '../../api/client';
import { useIdempotencyKey } from '../../api/idempotency';
import type { CurrentModel } from './currentModel';
import { TRANSITIONS_PATH, isInFlight, useTransitions, type Action, type Transition } from './transitions';

const VERSION = /^[1-9][0-9]{0,19}$/;

export function useModelSwitch({ api, demo, model }: { api: Api; demo: boolean; model?: CurrentModel }) {
  const { enabled, items, error: loadError, add } = useTransitions(api, !demo);
  const [open, setOpen] = useState<false | Action>(false),
    [reason, setReason] = useState(''),
    [checked, setChecked] = useState(false);
  const [target, setTarget] = useState(''),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [done, setDone] = useState('');
  const idempotency = useIdempotencyKey();
  const challenger = model?.challenger_version ?? '';
  useEffect(() => {
    if (challenger) setTarget(challenger);
  }, [challenger]);

  const current = model?.registry_version ?? null;
  const lastApplied = items.find(i => i.state === 'applied');
  const rollbackTo = lastApplied?.target_version === current ? (lastApplied?.previous_version ?? null) : null;

  /** 요청 버튼이 꺼진 이유 (하나만, 가장 먼저 막히는 것) / First reason the submit button is off */
  function blockedReason() {
    if (demo) return '샘플 모드라 요청을 보내지 않습니다.';
    if (!enabled) return '전환 작업자가 꺼진 환경입니다 (백엔드 FRAUDOPS_MODEL_ROLLOUT_ENABLED=1이면 켜짐).';
    if (loadError) return loadError;
    if (!current) return '운영 모델 버전을 확인할 수 없습니다.';
    if (model?.serving?.version !== current)
      return `Registry champion(v${current})과 실제 서빙 버전이 달라 요청할 수 없습니다.`;
    if (items.some(isInFlight)) return '처리 중인 전환 요청이 있습니다.';
    if (open === 'rollback' && !rollbackTo) return '이력에 복구할 이전 버전이 없습니다 (승격 적용 뒤에 쓰는 버튼).';
    return '';
  }
  /** 아직 입력하지 않은 것 / What the form still needs */
  function missingInput() {
    if (!reason.trim()) return '사유를 입력해 주세요.';
    if (open !== 'promote') return '';
    if (!VERSION.test(target)) return '후보 Registry 버전(숫자)을 확인해 주세요.';
    if (target === current) return '운영 중인 버전과 같은 버전입니다.';
    return checked ? '' : '복구 방법 확인에 체크해 주세요.';
  }
  const blocked = blockedReason();
  const missing = missingInput();

  async function submit() {
    if (!open || blocked || missing || busy) return;
    const body = JSON.stringify({
      action: open,
      reason: reason.trim(),
      expected_version: current,
      ...(open === 'promote' ? { target_version: target } : {}),
    });
    setBusy(true);
    setError('');
    try {
      add(await api<Transition>(TRANSITIONS_PATH, { method: 'POST', headers: idempotency.headers(body), body }));
      idempotency.clear();
      setDone(open === 'promote' ? `v${target} 승격 요청을 접수했습니다.` : `v${rollbackTo} 복구 요청을 접수했습니다.`);
      setOpen(false);
      setReason('');
      setChecked(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return {
    /** 전환 API에 연결되어 이력을 서버에서 읽는 중 / Reading real history */
    live: !demo && enabled,
    items,
    current,
    rollbackTo,
    challenger,
    open,
    show: (action: Action) => {
      setOpen(action);
      setDone('');
    },
    close: () => {
      setOpen(false);
      setError('');
    },
    reason,
    setReason,
    target,
    setTarget,
    checked,
    setChecked,
    blocked,
    missing,
    busy,
    error,
    done,
    submit,
  };
}
export type ModelSwitch = ReturnType<typeof useModelSwitch>;
