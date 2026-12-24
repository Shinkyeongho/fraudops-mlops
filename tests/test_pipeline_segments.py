"""The comparison by transaction group: every transaction is counted once, in the right group."""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
from fraudops_pipeline.modeling.segments import AMOUNT_GROUPS, compare_segments, transaction_groups
from fraudops_pipeline.rules.score_policy import default_policy


def scores(ids, values):
    return pd.DataFrame({'TransactionID': pd.array(ids, dtype='string'), 'risk_score': values})


def by_group(segments, name):
    return {item['group']: item for item in segments if item['segment'] == name}


class TransactionGroupTests(unittest.TestCase):
    def test_a_transaction_on_an_edge_belongs_to_the_higher_amount_group(self):
        groups = transaction_groups(pd.DataFrame({'TransactionAmt': [49.99, 50, 99.99, 100, 299.99, 300]}))
        self.assertEqual(list(groups['amount']), [name for name, count in zip(AMOUNT_GROUPS, (1, 2, 2, 1))
                                                  for _ in range(count)])

    def test_missing_values_are_a_group_and_absent_columns_are_left_out(self):
        rows = pd.DataFrame({'ProductCD': ['W', None], 'addr1': [325.0, np.nan]})
        groups = transaction_groups(rows)
        self.assertEqual(sorted(groups), ['address', 'product'])
        self.assertEqual(list(groups['product']), ['W', 'missing'])
        self.assertEqual(list(groups['address']), ['present', 'missing'])


class CompareSegmentsTests(unittest.TestCase):
    def setUp(self):
        self.labels = pd.DataFrame({'TransactionID': pd.array(['1', '2', '3', '4'], dtype='string'),
                                    'isFraud': [1, 1, 0, 0]})
        # Stored in another order than the labels, with the numeric IDs of the source file.
        self.rows = pd.DataFrame({'TransactionID': [4, 3, 2, 1], 'TransactionAmt': [400., 10., 400., 10.],
                                  'has_identity': [1, 0, 0, 1]})

    def compare(self, reference, candidate, **environment):
        with patch.dict(os.environ, environment):
            return compare_segments(self.rows, self.labels, scores(['1', '2', '3', '4'], reference),
                                    scores(['4', '3', '2', '1'], candidate[::-1]), default_policy())

    def test_a_better_total_does_not_hide_a_worse_group(self):
        # The candidate now finds fraud 1, but misses fraud 2 and blocks the normal transaction 4.
        segments = self.compare([0.70, 0.71, 0.10, 0.80], [0.71, 0.70, 0.10, 0.81])
        amount = by_group(segments, 'amount')
        self.assertEqual(list(amount), ['below_50', '300_or_above'])  # groups without transactions are left out
        self.assertEqual((amount['below_50']['reference'], amount['below_50']['candidate']),
                         ({'fraud_below_auth': 1, 'normal_blocked': 0}, {'fraud_below_auth': 0, 'normal_blocked': 0}))
        self.assertEqual((amount['300_or_above']['reference'], amount['300_or_above']['candidate']),
                         ({'fraud_below_auth': 0, 'normal_blocked': 0}, {'fraud_below_auth': 1, 'normal_blocked': 1}))
        self.assertEqual(by_group(segments, 'identity')['present']['candidate'],
                         {'fraud_below_auth': 0, 'normal_blocked': 1})

    def test_small_groups_are_marked(self):
        same = [0.5, 0.5, 0.5, 0.5]
        self.assertEqual({item['enough_fraud'] for item in self.compare(same, same)}, {False})
        marked = self.compare(same, same, FRAUDOPS_MIN_EVALUATION_FRAUD='1')
        self.assertEqual({item['enough_fraud'] for item in marked}, {True})


if __name__ == '__main__':
    unittest.main()
