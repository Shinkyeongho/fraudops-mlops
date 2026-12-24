"""Mail the administrator when a monitoring run reaches the PSI action level.

The mail asks for a review. Retraining is still requested by a person, because a changed distribution
does not show by itself that a new model would be better.
"""

import logging

from fraudops_pipeline.monitoring.alerts import send_once

LOGGER = logging.getLogger(__name__)
FIELD_NAMES = {'transaction_amount': '거래 금액', 'risk_score': '위험 점수', 'decision_band': '결제 단계'}


def notify_action_level(report: dict, run_id: str) -> bool:
    """Send at most one mail per run. A failed mail is logged; the measured report stays valid."""
    if report['run_purpose'] != 'monitoring':
        return False
    reached = [entry for entry in report['distribution'] if entry['level'] == 'action']
    if not reached:
        return False
    try:
        sent = send_once(run_id, lambda: notice_text(report, reached, run_id), folder='drift-notices')
    except Exception as error:
        LOGGER.error('drift_notice_failed run_id=%s error_type=%s', run_id, type(error).__name__)
        return False
    if sent:
        LOGGER.info('drift_notice_sent run_id=%s fields=%s', run_id, [entry['field'] for entry in reached])
    return sent


def notice_text(report: dict, reached: list[dict], run_id: str) -> tuple[str, str]:
    subject = f'[FraudOps 드리프트] 모델 v{report["model_version"]} 거래 분포 확인 필요'
    windows = {name: f'{report[name]["start"]} ~ {report[name]["end"]} ({report[name]["rows"]:,}건)'
               for name in ('baseline', 'current')}
    body = '\n'.join([
        f'최근 거래의 분포가 기준 기간과 달라져 조치 기준(PSI {report["psi_policy"]["action"]})을 넘었습니다.',
        '',
        *(f'- {FIELD_NAMES[entry["field"]]}: PSI {entry["value"]:.4f}' for entry in reached),
        '',
        f'기준 기간(UTC): {windows["baseline"]}',
        f'최근 기간(UTC): {windows["current"]}',
        f'확정 라벨 재현율: {recall_text(report["recall_trend"][-1])}',
        f'Run ID: {run_id}',
        '',
        '관리자 화면의 드리프트 메뉴에서 확인한 뒤 재학습이 필요한지 판단해 주세요. 자동으로 재학습하지 않습니다.',
    ])
    return subject, body


def recall_text(point: dict) -> str:
    """PSI looks at inputs and scores only; a falling recall may not show there, so the mail names both."""
    if point['state'] != 'available':
        return '아직 판단할 수 없음 (확정 라벨 부족)'
    return f'추가 인증 기준 이상 {point["recall_at_71"]:.1%}, 차단 기준 이상 {point["recall_at_81"]:.1%}'
