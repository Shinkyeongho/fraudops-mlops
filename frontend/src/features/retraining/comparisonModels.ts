import type { Comparison, Counts, Matrix, RetrainingRun } from './runs';

/** 비교표의 한 칸(기준 모델 또는 후보) / One compared model */
export type ComparedModel = {
  id: string;
  label: string;
  counts: Counts;
  evaluationAp?: number;
  selectionAp?: number;
};
/** 표를 그릴 때 쓰는 판정 기준. 옛 결과에는 점수가 없을 수 있다 / Score policy; older results may lack it */
export type Threshold = 'auth' | 'block';

export const algorithmName = (algorithm?: string | null) =>
  algorithm === 'lightgbm' ? 'LightGBM' : algorithm === 'xgboost' ? 'XGBoost' : algorithm || '미확인';

/** 기준 모델 다음에 후보를 놓는다. 옛 결과는 후보가 하나뿐이다 / Reference first; older results carry a single candidate */
export function comparedModels(comparison: Comparison): ComparedModel[] {
  const { reference, reference_version: version, candidate } = comparison;
  const candidates: ComparedModel[] = Object.entries(comparison.candidates ?? {}).map(([id, c]) => ({
    id,
    label: algorithmName(id),
    counts: c.policy_counts,
    evaluationAp: c.pr_auc,
    selectionAp: c.selection_ap,
  }));
  if (!candidates.length && candidate)
    candidates.push({
      id: 'candidate',
      label: '후보 모델',
      counts: candidate,
      evaluationAp: candidate.metrics?.pr_auc,
    });
  return [
    {
      id: 'reference',
      label: `기준 모델${version ? ` v${version}` : ''}`,
      counts: reference,
      evaluationAp: reference.metrics?.pr_auc,
    },
    ...candidates,
  ];
}

/** 실행 당시 기준 점수와 표시 이름 / Score policy of the run */
export function scorePolicy(run: RetrainingRun) {
  const policy = run.result?.score_policy ?? run.result?.comparison?.score_policy;
  const points = (score?: number) => (score == null ? undefined : `${score}점`);
  const auth = points(policy?.auth);
  const block = points(policy?.block);
  return {
    version: policy?.policy_version,
    auth: auth ?? '미확인',
    block: block ?? '미확인',
    authLabel: auth ?? '인증 기준',
    blockLabel: block ?? '차단 기준',
    challengeLabel:
      policy?.auth != null && policy.block != null
        ? `${policy.auth}~${policy.block - 1}점 추가 인증`
        : '인증 기준 이상·차단 기준 미만 추가 인증',
  };
}

export function matrixAt({ confusion_matrices: matrices }: Counts, threshold: Threshold): Matrix | undefined {
  return threshold === 'auth' ? (matrices?.at_auth ?? matrices?.at_71) : (matrices?.at_block ?? matrices?.at_81);
}
/** 분모가 0이면 계산하지 않는다 / Undefined when nothing was positive */
export const recall = (m?: Matrix) => (m && m.tp + m.fn ? m.tp / (m.tp + m.fn) : undefined);
export const precision = (m?: Matrix) => (m && m.tp + m.fp ? m.tp / (m.tp + m.fp) : undefined);
