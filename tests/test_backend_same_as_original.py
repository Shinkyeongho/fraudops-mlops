"""The refactored backend must answer like the code before the refactoring (commit fce59f1).

tests/golden/original_backend.json was recorded from that commit. This test sends the same requests to the
current code and compares the answers, the stored rows, the mails and the requests to Airflow.
"""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests' / 'golden')]

from backend_scenarios import SCENARIOS, record_backend  # noqa: E402
from compare import differences  # noqa: E402


class BackendSameAsOriginalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads((ROOT / 'tests' / 'golden' / 'original_backend.json').read_text(encoding='utf-8'))
        cls.current = record_backend()

    def test_every_part_was_recorded(self):
        parts = {scenario.__name__ for scenario in SCENARIOS} | {
            'model_scoring', 'model_rollout', 'configuration_errors', 'demo_server', 'routes'}
        self.assertEqual(set(self.original), parts)
        self.assertEqual(set(self.current), parts)

    def test_behavior(self):
        for part in self.original:
            with self.subTest(part=part):
                found = differences(self.original[part], self.current[part], part)
                self.assertFalse(found, f'{len(found)} differences:\n' + '\n'.join(found[:20]))


if __name__ == '__main__':
    unittest.main()
