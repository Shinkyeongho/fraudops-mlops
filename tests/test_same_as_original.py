"""The refactored DAGs must behave like the code before the refactoring (commit fce59f1).

tests/golden/original_behavior.json was recorded from that commit. This test runs the same scenarios
against the current code and compares results, status files, SQL, connection options and alert mails.
"""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'airflow' / 'dags'), str(ROOT / 'ml'), str(ROOT / 'tests' / 'golden')]

from compare import differences  # noqa: E402
from scenarios import record_behavior  # noqa: E402

# Result fields added after the refactoring; every other difference still fails the test.
ADDED_FIELDS = ('versions', 'segments')


class SameAsOriginalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        golden = ROOT / 'tests' / 'golden' / 'original_behavior.json'
        cls.original = json.loads(golden.read_text(encoding='utf-8'))
        with TemporaryDirectory() as directory, patch.dict(os.environ, {'FRAUDOPS_ML_SOURCE': str(ROOT / 'ml')}):
            cls.current = record_behavior(Path(directory).resolve())

    def assert_same(self, part):
        found = [line for line in differences(self.original[part], self.current[part], part)
                 if not line.endswith(tuple(f'/{field}: only in the current result' for field in ADDED_FIELDS))]
        self.assertFalse(found, f'{len(found)} differences:\n' + '\n'.join(found[:20]))

    def test_dag_structure(self):
        self.assert_same('dags')

    def test_service_requests(self):
        self.assert_same('service')

    def test_snapshot_and_admin_requests(self):
        self.assert_same('snapshot')

    def test_drift_monitor(self):
        self.assert_same('drift')

    def test_comparison_reports_a_changed_value(self):
        self.assertEqual(differences({'a': [1, 0.5]}, {'a': [1, 0.6]}), ['/a[1]: 0.5 -> 0.6'])
        self.assertEqual(differences({'a': 1}, {'b': 1}), ['/a: only in the original result',
                                                          '/b: only in the current result'])


if __name__ == '__main__':
    unittest.main()
