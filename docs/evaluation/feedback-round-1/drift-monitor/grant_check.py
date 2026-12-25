"""Airflow 계정으로 감시 쿼리를 실행해 조회 권한을 확인한다 (FRAUDOPS_DB_* 환경 변수 사용).
사용(저장소 루트, PYTHONPATH=.:airflow/dags): python docs/evaluation/feedback-round-1/drift-monitor/grant_check.py"""
from datetime import datetime, timezone

from fraudops_pipeline.monitoring.drift_report import query_rows, read_windows
from fraudops_pipeline.rules.score_policy import read_database_policy
from fraudops_pipeline.rules.settings import database_connection

print('checked_at', datetime.now(timezone.utc).isoformat(timespec='seconds'))
windows = read_windows({'baseline_start': '2026-11-23T00:00:00Z', 'baseline_end': '2026-12-19T00:00:00Z',
                        'current_start': '2026-12-19T00:00:00Z', 'current_end': '2026-12-26T00:00:00Z'},
                       datetime.now(timezone.utc))
try:
    with database_connection() as connection:
        rows = query_rows(connection, windows)
    print('drift query ok, rows', len(rows))
    print('score policy', read_database_policy(database_connection))
except Exception as error:  # 권한 오류 번호를 그대로 남긴다
    print('drift query refused', type(error).__name__, error.args[0], str(error.args[1])[:100])
# 부여하지 않은 컬럼은 계속 거부되는지 확인한다.
with database_connection() as connection, connection.cursor() as cursor:
    try:
        cursor.execute('SELECT prediction_status FROM predictions LIMIT 1')
        print('prediction_status readable (grant is wider than the handoff)')
    except Exception as error:
        print('prediction_status refused', type(error).__name__, error.args[0])
