"""Repeated-run history. Needs the local throwaway database (HISTORY_TEST_DB=1); setup.sh copies this file next to the changed DAG."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
import fraudops_retraining_history as history
from fraudops_retraining_service import newly_usable

ENV = {'FRAUDOPS_DB_HOST': '127.0.0.1', 'FRAUDOPS_DB_PORT': '33306', 'FRAUDOPS_DB_NAME': 'fraudops',
       'FRAUDOPS_HISTORY_DB_USER': 'history', 'FRAUDOPS_HISTORY_DB_PASSWORD': 'local-only',
       'FRAUDOPS_LABEL_DELAY_DAYS': '28'}
SETTINGS = {'train_start': '2026-01-01T00:00:00Z', 'train_end': 'unused', 'calibration_end': 'unused',
            'evaluation_end': 'unused', 'new_after': '2026-01-01T00:00:00Z', 'label_sources': ['review']}


@unittest.skipUnless(os.getenv('HISTORY_TEST_DB'), 'needs the local test database')
class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.prefix = self.id().rsplit('.', 1)[1][:60]
        self.seen = []
        self.addCleanup(self.remove_rows)
        self.remove_rows()

    def remove_rows(self):
        import pymysql

        with pymysql.connect(unix_socket='/tmp/deep-mysql.sock', user='root', database='fraudops') as connection:
            with connection.cursor() as cursor:
                cursor.execute('DELETE FROM retraining_history')
            connection.commit()

    def rows(self):
        connection = history.connect()
        with connection, connection.cursor() as cursor:
            cursor.execute('SELECT request_id, run_status, attempts, previous_run_id, reason FROM retraining_history '
                           'ORDER BY retraining_id')
            return cursor.fetchall()

    def run_request(self, name, as_of, outcome='completed', phase='fetch', write_status=True, connector=history.connect):
        def runner(payload, output, *, settings, **_):
            self.seen.append((name, settings))
            if isinstance(outcome, Exception):
                raise outcome
            status = {'state': outcome, 'reason': 'candidate_ready' if outcome == 'completed' else 'skipped_insufficient_labels'}
            if write_status:
                import hashlib
                folder = self.root / 'service-requests' / hashlib.sha256(name.encode()).hexdigest()[:24]
                folder.mkdir(parents=True, exist_ok=True)
                (folder / 'status.json').write_text(json.dumps(status))
            return status

        return history.run_with_history({'request_id': name, 'as_of_time': as_of}, self.root, run_id=f'run-{name}',
                                        candidate_model='lightgbm', phase=phase, runner=runner, settings=SETTINGS,
                                        connector=connector)

    def start_of(self, index):
        return self.seen[index][1]['new_after'][:10], (self.seen[index][1]['previous_train_end'] or '')[:10]

    def test_only_completed_runs_move_the_starting_point(self):
        self.run_request('a', '2026-05-01T00:00:00Z')
        self.run_request('b', '2026-05-08T00:00:00Z', 'skipped')
        with self.assertRaises(ConnectionError):
            self.run_request('c', '2026-05-15T00:00:00Z', ConnectionError('database'))
        self.run_request('d', '2026-05-22T00:00:00Z')
        self.run_request('e', '2026-05-29T00:00:00Z')
        self.assertEqual(self.start_of(0), ('2026-01-01', ''))
        for index in (1, 2, 3):   # b, c and d all start from a
            self.assertEqual(self.start_of(index)[0], '2026-05-01')
        self.assertEqual(self.start_of(4)[0], '2026-05-22')
        self.assertEqual([row[1] for row in self.rows()], ['completed', 'skipped', 'failed', 'completed', 'completed'])
        self.assertEqual(self.rows()[2][4], 'connection')

    def test_windows_follow_the_request_date(self):
        self.run_request('a', '2026-07-01T09:30:00Z')
        settings = self.seen[0][1]
        self.assertEqual([settings[k][:10] for k in ('train_end', 'calibration_end', 'evaluation_end')],
                         ['2026-04-27', '2026-05-13', '2026-06-03'])

    def test_retry_reads_the_same_windows_and_keeps_one_row(self):
        self.run_request('a', '2026-05-01T00:00:00Z')
        with self.assertRaises(TimeoutError):
            self.run_request('b', '2026-05-08T00:00:00Z', TimeoutError())
        self.run_request('b', '2026-05-08T00:00:00Z')
        self.assertEqual(self.seen[1][1], self.seen[2][1])
        self.assertEqual([row[:3] for row in self.rows()], [('a', 'completed', 1), ('b', 'completed', 2)])

    def test_worker_killed_after_the_result_is_repaired_by_the_next_request(self):
        with patch.object(history, 'finish', side_effect=SystemExit):  # dies before the history row is closed
            with self.assertRaises(SystemExit):
                self.run_request('a', '2026-05-01T00:00:00Z')
        self.assertEqual(self.rows()[0][1], 'running')
        self.run_request('b', '2026-05-08T00:00:00Z')
        self.assertEqual([row[1] for row in self.rows()], ['completed', 'completed'])
        self.assertEqual(self.start_of(1)[0], '2026-05-01')
        self.assertEqual(self.rows()[1][3], 'run-a')

    def test_repeating_a_finished_request_changes_nothing(self):
        self.run_request('a', '2026-05-01T00:00:00Z')
        before = self.rows()
        for phase in ('fetch', 'execute'):
            self.run_request('a', '2026-05-01T00:00:00Z', phase=phase)
            self.assertEqual(self.rows(), before)

    def test_a_second_worker_does_not_close_the_row_of_the_first(self):
        from filelock import Timeout

        self.run_request('a', '2026-05-01T00:00:00Z', 'running')
        with self.assertRaises(Timeout):
            self.run_request('a', '2026-05-01T00:00:00Z', Timeout('request.lock'), phase='execute')
        self.assertEqual(self.rows()[0][1], 'running')

    def test_a_retry_clears_the_earlier_failure(self):
        with self.assertRaises(ConnectionError):
            self.run_request('a', '2026-05-01T00:00:00Z', ConnectionError('database'))
        self.assertEqual(self.rows()[0][1:5:3], ('failed', 'connection'))
        self.run_request('a', '2026-05-01T00:00:00Z', 'running')
        self.assertEqual((self.rows()[0][1], self.rows()[0][4]), ('running', None))


class NewLabelRuleTests(unittest.TestCase):
    def test_rows_that_leave_the_evaluation_split_count_as_new(self):
        day = lambda text: pd.Timestamp(f'2026-{text}T00:00:00Z')
        created = pd.Series([day('01-10'), day('02-10'), day('01-11')])
        labeled = pd.Series([day('02-07'), day('03-10'), day('05-03')])
        settings = {'new_after': '2026-05-01T00:00:00Z', 'previous_train_end': '2026-02-01T00:00:00Z'}
        # trained before / was in the evaluation split / an old transaction labelled late
        self.assertEqual(newly_usable(created, labeled, settings).tolist(), [False, True, True])
        without = {**settings, 'previous_train_end': None}
        self.assertEqual(newly_usable(created, labeled, without).tolist(), [False, False, True])


if __name__ == '__main__':
    unittest.main()
