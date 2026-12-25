"""The packages under airflow/dags/fraudops_pipeline only use the layers below them."""

import ast
from pathlib import Path
import unittest

PACKAGE = Path(__file__).resolve().parents[1] / 'airflow' / 'dags' / 'fraudops_pipeline'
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


def imported_layers(path):
    """Layers named in the import statements, including the ones inside functions."""
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.ImportFrom):
            modules = [f'{node.module}.{alias.name}' for alias in node.names]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            if module.startswith('fraudops_pipeline.'):
                yield module.split('.')[1], node.lineno


class PipelineLayersTest(unittest.TestCase):
    def test_every_folder_has_a_layer(self):
        folders = {path.parent.name for path in PACKAGE.glob('*/*.py')}
        self.assertEqual(folders, set(ALLOWED))

    def test_imports_only_go_down(self):
        wrong = [f'{path.relative_to(PACKAGE)}:{line} uses {used}'
                 for layer, allowed in ALLOWED.items()
                 for path in sorted((PACKAGE / layer).glob('*.py'))
                 for used, line in imported_layers(path)
                 if used != layer and used not in allowed]
        self.assertEqual(wrong, [])

    def test_core_has_no_project_values(self):
        found = [f'{path.name}: {word}' for path in sorted((PACKAGE / 'core').glob('*.py'))
                 for word in PROJECT_WORDS
                 if word.lower() in path.read_text(encoding='utf-8').lower().replace('fraudops_pipeline.core', '')]
        self.assertEqual(found, [])

    def test_modules_do_not_import_each_other_in_a_circle(self):
        uses = {}
        for path in PACKAGE.glob('*/*.py'):
            name = '.'.join(('fraudops_pipeline', path.parent.name, path.stem))
            uses[name] = {node.module for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
                          if isinstance(node, ast.ImportFrom)}

        def visit(name, trail):
            self.assertNotIn(name, trail, ' -> '.join((*trail, name)))
            for used in uses.get(name, set()) & set(uses):
                visit(used, (*trail, name))

        for name in uses:
            visit(name, ())


if __name__ == '__main__':
    unittest.main()
