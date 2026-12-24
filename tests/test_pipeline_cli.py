"""The commands written in the documents are accepted by the command line."""

from pathlib import Path
import re
import shlex
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
from fraudops_pipeline.cli import parser

DOCUMENTS = ('docs/retraining-candidate.md', 'airflow/README-service-retraining.md',
             'docs/evaluation/kyeongho-challenger-monitoring/README.md')
COMMAND = re.compile(r'python -m fraudops_pipeline\.cli ((?:[^\n]*\\\n)*[^\n]*)')


class DocumentedCommandsTest(unittest.TestCase):
    def test_documented_commands_parse(self):
        used = set()
        for name in DOCUMENTS:
            for written in COMMAND.findall((ROOT / name).read_text(encoding='utf-8')):
                with self.subTest(document=name, command=written):
                    arguments = shlex.split(written.replace('\\\n', ' '))
                    used.add(parser().parse_args(arguments).command)
        self.assertEqual(used, {'build-demo', 'export-mysql', 'score-reference', 'score-team-v1', 'train-candidate',
                                'compare-scores', 'register-challenger', 'service-request'})


if __name__ == '__main__':
    unittest.main()
