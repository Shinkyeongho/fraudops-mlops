"""The packages under airflow/dags/fraudops_pipeline only use the layers below them."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from layers import circle, upward_imports  # noqa: E402

PACKAGE = ROOT / 'airflow' / 'dags' / 'fraudops_pipeline'
# Each layer may use itself and the layers named here. requests and monitoring do not use each other.
ALLOWED = {
    'core': set(),
    'rules': {'core'},
    'data': {'core', 'rules'},
    'modeling': {'core', 'rules', 'data'},
    'monitoring': {'core', 'rules', 'data'},
    'requests': {'core', 'rules', 'data', 'modeling'},
}
PROJECT_WORDS = ('fraudops', 'fraud_', 'isFraud', 'FRAUDOPS_', 'transaction')


class PipelineLayersTest(unittest.TestCase):
    def test_every_folder_has_a_layer(self):
        self.assertEqual({path.parent.name for path in PACKAGE.glob('*/*.py')}, set(ALLOWED))

    def test_imports_only_go_down(self):
        self.assertEqual(upward_imports(PACKAGE, ALLOWED), [])

    def test_core_has_no_project_values(self):
        found = [f'{path.name}: {word}' for path in sorted((PACKAGE / 'core').glob('*.py'))
                 for word in PROJECT_WORDS
                 if word.lower() in path.read_text(encoding='utf-8').lower().replace('fraudops_pipeline.core', '')]
        self.assertEqual(found, [])

    def test_modules_do_not_import_each_other_in_a_circle(self):
        self.assertEqual(circle(PACKAGE), ())


if __name__ == '__main__':
    unittest.main()
