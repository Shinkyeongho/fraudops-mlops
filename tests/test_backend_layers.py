"""The folders of backend/ only use the ones below them: api, then checkout, serving and admin, then db."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from layers import circle, upward_imports  # noqa: E402

BACKEND = ROOT / 'backend'
ALLOWED = {
    'db': set(),
    'admin': set(),
    'checkout': {'db', 'smtp_mail'},
    'serving': {'db'},
    'api': {'admin', 'checkout', 'serving', 'db'},
}


class BackendLayersTest(unittest.TestCase):
    def test_every_folder_has_a_layer(self):
        self.assertEqual({path.parent.name for path in BACKEND.glob('*/*.py')}, set(ALLOWED))

    def test_imports_only_go_down(self):
        self.assertEqual(upward_imports(BACKEND, ALLOWED), [])

    def test_database_code_does_not_know_about_http(self):
        found = [path.name for path in sorted((BACKEND / 'db').glob('*.py'))
                 if 'fastapi' in path.read_text(encoding='utf-8')]
        self.assertEqual(found, [])

    def test_modules_do_not_import_each_other_in_a_circle(self):
        self.assertEqual(circle(BACKEND), ())

    def test_smtp_mail_stands_alone(self):
        """The Airflow image copies this file without the rest of the backend."""
        self.assertNotIn('backend.', (BACKEND / 'smtp_mail.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
