"""Every result names the code, libraries and CPU that made it, and the registry repeats the same record."""

import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
from fraudops_pipeline.modeling import versions


class RunVersionsTests(unittest.TestCase):
    def test_commit_comes_from_the_image_and_is_empty_without_one(self):
        with patch.dict(os.environ, {'FRAUDOPS_CODE_VERSION': 'abc123'}):
            self.assertEqual(versions.run_versions(ROOT / 'ml')['code_commit'], 'abc123')
        with patch.dict(os.environ, {'FRAUDOPS_CODE_VERSION': ''}):  # the Dockerfile default
            self.assertIsNone(versions.run_versions(ROOT / 'ml')['code_commit'])

    def test_code_hash_changes_with_the_rules_that_the_model_owner_keeps(self):
        with TemporaryDirectory() as directory:
            ml = Path(directory) / 'ml'
            for name in versions.ML_FILES:
                (ml / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / 'ml' / name, ml / name)
            same = versions.run_versions(ml)['code_sha256']
            self.assertEqual(same, versions.run_versions(ROOT / 'ml')['code_sha256'])
            with (ml / 'config.py').open('a', encoding='utf-8') as config:
                config.write('\nCHANGED = True\n')
            self.assertNotEqual(same, versions.run_versions(ml)['code_sha256'])

    def test_record_names_every_library_that_the_comparison_key_uses(self):
        record = versions.run_versions(None)
        self.assertEqual(record['libraries'], versions.library_versions())
        self.assertEqual(set(record['libraries']), set(versions.LIBRARIES))
        self.assertIsInstance(record['cpu_features'], list)
        json.dumps(record)  # it is written to result.json


class MlflowTagTests(unittest.TestCase):
    def test_tags_repeat_the_record_and_the_input_hashes(self):
        record = {**versions.run_versions(None), 'code_commit': None}
        tags = versions.mlflow_tags({'versions': record, 'input_sha256': {'train.parquet': 'a' * 64}})
        self.assertEqual(tags['fraudops.code_sha256'], record['code_sha256'])
        self.assertEqual(json.loads(tags['fraudops.libraries']), record['libraries'])
        self.assertEqual(json.loads(tags['fraudops.data_sha256']), {'train.parquet': 'a' * 64})
        self.assertNotIn('fraudops.code_commit', tags)  # unknown is not written as a value
        self.assertTrue(all(isinstance(value, str) for value in tags.values()))

    def test_result_from_before_the_record_can_still_be_registered(self):
        self.assertEqual(versions.mlflow_tags({'input_sha256': {}}), {})


if __name__ == '__main__':
    unittest.main()
