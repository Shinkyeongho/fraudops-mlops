/** 관리자 API가 주고받는 값의 모양 / Shapes exchanged with the admin API */
export type Transaction = {
  transaction_id: number;
  risk_score: number | null;
  status: string;
  reason: string;
  model_version: string | null;
  policy_version: string | null;
  authentication: { method: string; status: string; attempt: number; expires_at: string | null } | null;
  review_reasons?: string[];
  review_model_version?: string | null;
  review_detected_at?: string | null;
  label_status?: 'pending' | 'confirmed';
  is_fraud?: boolean | null;
  labeled_at?: string | null;
};
// Alert responses contain the decision snapshot, not model/authentication details.
export type Alert = Pick<Transaction, 'transaction_id' | 'risk_score' | 'status' | 'reason'> & {
  alert_id: number;
  created_at: string;
  read_at: string | null;
};
export type Dashboard = {
  risk_detected_count: number;
  high_risk_blocked_count: number;
  confirmed_fraud_count: number;
  unread_alert_count: number;
};
export type Page<T> = { items: T[]; next_before_id: number | null };
export type User = { username: string; password_change_required?: boolean };
