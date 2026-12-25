import type { Transaction } from '../../api/types';

/** 새 패턴 검토 이유 코드를 화면 문구로 바꿈 / Turn a review reason code into display text */
const REVIEW_FIELDS: Record<string, string> = {
  id_31: '브라우저',
  DeviceInfo: '기기 정보',
  id_33: '화면 해상도',
  id_30: '운영체제',
  card1: '카드 식별 그룹',
};
export function reviewReason(code: string) {
  const m = /^NEW_CATEGORY:([^=]+)=(.*)$/.exec(code);
  return m ? `처음 보는 ${REVIEW_FIELDS[m[1]] || m[1]} 값 (${m[2]})` : code;
}
/** 확정 여부 표시: pending=미확정, confirmed+true=사기 확정, confirmed+false=정상 확정 / Label status text */
export function labelText(t: Transaction) {
  return t.label_status === 'confirmed'
    ? t.is_fraud
      ? '사기 확정'
      : '정상 확정'
    : t.label_status === 'pending'
      ? '미확정'
      : '제공되지 않음';
}
