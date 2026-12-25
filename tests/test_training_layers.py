"""The folders of ml/ only use the ones below them: training, then serving, then preprocessing, then config."""

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from layers import imports  # noqa: E402

ML = ROOT / 'ml'
ALLOWED = {
    'preprocessing': {'config'},
    'serving': {'config', 'preprocessing'},
    'training': {'config', 'preprocessing', 'serving'},
}


def files_used(path: Path) -> set[Path]:
    """The files of ml/ that this one imports, directly or through another."""
    found, waiting = set(), [path]
    while waiting:
        for module, _ in imports(waiting.pop(), ''):
            parts = module.split('.')
            for end in range(1, len(parts) + 1):
                used = ML.joinpath(*parts[:end]).with_suffix('.py')
                if used.is_file() and used not in found:
                    found.add(used)
                    waiting.append(used)
    return found


class TrainingLayersTest(unittest.TestCase):
    def test_imports_only_go_down(self):
        found = [f'{path.relative_to(ML)}:{line} uses {module}'
                 for folder, below in ALLOWED.items() for path in sorted((ML / folder).glob('*.py'))
                 for module, line in imports(path, '')
                 if module.split('.')[0] in ALLOWED.keys() - {folder, *below}]
        self.assertEqual(found, [])

    def test_backend_image_has_every_file_the_predictor_uses(self):
        copied = re.findall(r'^COPY --from=ml (.+) \S+$', (ROOT / 'backend' / 'Dockerfile').read_text(encoding='utf-8'), re.M)
        names = {name for line in copied for name in line.split()}
        used = {'/' + path.relative_to(ML).as_posix() for path in files_used(ML / 'serving' / 'predictor.py')}
        self.assertIn('/preprocessing/features.py', names)
        self.assertEqual(used - names, set())


if __name__ == '__main__':
    unittest.main()
