"""ml/ 최초 학습의 예외처리: 후보 실패, 서빙 묶음 검증, champion 보호.

mlflow 가 있는 환경에서 실행한다. 임시 폴더의 sqlite 만 쓰며 공유 MLflow 에는 접속하지 않는다.
"""
import json
import sys
import types
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("mlflow")
ML = Path(__file__).resolve().parents[1] / "ml"
sys.path.insert(0, str(ML))
try:
    import lightgbm  # noqa: F401
except ImportError:  # 후보를 sklearn 모델로 바꿔 시험하므로 import 만 통과시킨다
    sys.modules["lightgbm"] = types.ModuleType("lightgbm")

import mlflow
from mlflow.exceptions import MlflowException
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.tree import DecisionTreeClassifier

from preprocessing import gold, silver
from serving.predictor import FraudPredictor, ScoreError
from training import package, results, train

NAME = "fraud-model"


class Broken(DecisionTreeClassifier):
    def fit(self, X, y):
        raise MemoryError("test")


def tree(depth=3):
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                         DecisionTreeClassifier(max_depth=depth, random_state=42))


def raw_tables():
    rng = np.random.default_rng(0)
    n = 1820
    day = np.arange(n) % 182 + 1
    amount = rng.uniform(1, 500, n).round(2)
    tx = pd.DataFrame({
        "TransactionID": np.arange(n), "TransactionDT": day * 86400 + 60, "TransactionAmt": amount,
        "isFraud": ((amount > 420) ^ (rng.random(n) < 0.05)).astype(int), "card1": rng.integers(1, 30, n), "card2": rng.integers(1, 9, n).astype(float),
        "addr1": rng.integers(1, 9, n).astype(float), "D1": rng.integers(0, 5, n).astype(float),
        "C1": rng.integers(0, 5, n).astype(float), "ProductCD": rng.choice(list("WCR"), n)})
    return tx, pd.DataFrame({"TransactionID": np.arange(0, n, 2), "DeviceType": "mobile"})


class InitialTrainingTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.artifacts = root / "artifacts"
        self.artifacts.mkdir()
        (root / "silver").mkdir()
        uri = f"sqlite:///{(root / 'mlflow.db').as_posix()}"
        for module, names in ((gold, ("SILVER_DIR", "GOLD_DIR", "ARTIFACT_DIR")),
                              (results, ("GOLD_DIR", "ARTIFACT_DIR")),
                              (train, ("ARTIFACT_DIR", "MLFLOW_TRACKING_URI", "MLFLOW_ARTIFACT_LOCATION")),
                              (package, ("SILVER_DIR", "ARTIFACT_DIR", "MLFLOW_TRACKING_URI"))):
            values = {"SILVER_DIR": root / "silver", "GOLD_DIR": root / "gold", "ARTIFACT_DIR": self.artifacts,
                      "MLFLOW_TRACKING_URI": uri, "MLFLOW_ARTIFACT_LOCATION": (root / "runs").as_uri()}
            for name in names:
                patcher = patch.object(module, name, values[name])
                patcher.start()
                self.addCleanup(patcher.stop)
        silver.build(*raw_tables()).to_parquet(root / "silver" / "train.parquet", index=False)
        gold.run()
        mlflow.set_tracking_uri(uri)
        self.client = mlflow.MlflowClient()

    def train(self, models=None):
        with patch.object(train, "candidates", lambda _: models or {"decision_tree": tree()}):
            train.main()

    def champion(self):
        return str(self.client.get_model_version_by_alias(NAME, "champion").version)

    def meta(self):
        return json.loads((self.artifacts / "meta.json").read_text(encoding="utf-8"))

    def test_rerun_registers_version_and_keeps_champion(self):
        self.train()
        package.main()
        self.assertEqual((self.meta()["model_version"], self.champion()), ("1", "1"))
        self.train()  # 새 버전으로 등록되고 운영 별칭은 그대로
        package.main()
        self.assertEqual((self.meta()["model_version"], self.champion()), ("2", "1"))
        package.main(set_champion=True)
        self.assertEqual(self.champion(), "2")
        self.assertEqual({p.name for p in (self.artifacts / "models").iterdir()}, {"1", "2"})

    def test_failed_candidate_is_recorded_without_automatic_champion(self):
        self.train({"broken": Broken(), "decision_tree": tree()})
        package.main()
        self.assertEqual(self.meta()["failed_candidates"], {"broken": "MemoryError"})
        with self.assertRaises(MlflowException):
            self.champion()
        with self.assertRaisesRegex(RuntimeError, "모든 후보 학습 실패"):
            self.train({"broken": Broken()})

    def test_failed_check_keeps_previous_bundle_and_champion(self):
        self.train()
        package.main()
        bundle = self.artifacts / "models" / "1"
        before = {p.name: p.read_bytes() for p in bundle.iterdir()}
        with patch.object(FraudPredictor, "self_check", side_effect=ScoreError("test")), self.assertRaises(ScoreError):
            package.main(set_champion=True)
        self.assertEqual({p.name: p.read_bytes() for p in bundle.iterdir()}, before)
        self.assertEqual([p.name for p in bundle.parent.iterdir()], ["1"])

    def test_registry_error_is_not_treated_as_missing_champion(self):
        client = types.SimpleNamespace(get_model_version_by_alias=lambda *_: (_ for _ in ()).throw(MlflowException("down")))
        with self.assertRaises(MlflowException):
            package.update_champion(client, NAME, "2", {}, False)

    def test_bundle_damage_and_model_errors_raise_score_error(self):
        self.train()
        package.main()
        root = self.artifacts / "models"
        predictor = FraudPredictor.load("1", artifacts_root=str(root))
        record = predictor.samples[0]["input"]
        with patch.object(predictor.fb, "transform", side_effect=KeyError("x")), self.assertRaisesRegex(ScoreError, "KeyError"):
            predictor.score([record])
        with patch.object(predictor.fb, "transform", side_effect=MemoryError()), self.assertRaises(MemoryError):
            predictor.score([record])
        manifest = root / "1" / "manifest.json"
        content = manifest.read_bytes()
        manifest.unlink()  # 이전 묶음은 경고만
        with self.assertLogs("serving.predictor", "WARNING"):
            FraudPredictor.load("1", artifacts_root=str(root)).self_check()
        manifest.write_bytes(content)
        with (root / "1" / "feature_builder.pkl").open("ab") as f:
            f.write(b"x")
        with patch("serving.predictor.pickle.load") as load, self.assertRaisesRegex(ScoreError, "손상"):
            FraudPredictor.load("1", artifacts_root=str(root))
        load.assert_not_called()


class ReplaceDirTest(unittest.TestCase):
    def test_failed_move_restores_previous_folder(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "1").mkdir()
            (root / "1" / "a").write_text("old")
            with self.assertRaises(OSError):
                package.replace_dir(root / "missing", root / "1")
            self.assertEqual((root / "1" / "a").read_text(), "old")
            (root / "1").rename(root / ".old-1")  # 이전 실행이 교체 도중 종료된 상태
            with self.assertRaises(OSError):
                package.replace_dir(root / "missing", root / "1")
            self.assertEqual((root / "1" / "a").read_text(), "old")


class DuplicateTransactionTest(unittest.TestCase):
    def test_duplicate_transaction_id_stops(self):
        tx, identity = raw_tables()
        with self.assertRaisesRegex(ValueError, "TransactionID 중복 1건"):
            silver.build(pd.concat([tx, tx.head(1)]), identity)


if __name__ == "__main__":
    unittest.main()
