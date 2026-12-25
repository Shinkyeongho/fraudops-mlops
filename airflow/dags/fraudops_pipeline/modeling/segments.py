"""Compare two models within groups of transactions: amount, product, missing address, identity record.

A better total can hide a group where the candidate is worse. The groups are for the administrator who
reviews a candidate; the approval rule does not use them.
"""

import numpy as np
import pandas as pd

from fraudops_pipeline.modeling.evaluation import align_scores
from fraudops_pipeline.rules.settings import min_evaluation_fraud

# In the source's amount unit. The median of the IEEE-CIS evaluation period is about 69, and each of the
# four groups has more than 200 of its frauds.
AMOUNT_EDGES = (50, 100, 300)
AMOUNT_GROUPS = ('below_50', '50_to_below_100', '100_to_below_300', '300_or_above')


def transaction_groups(rows: pd.DataFrame) -> dict[str, pd.Series]:
    """The group of every transaction, for each grouping that the columns allow."""
    groups = {}
    if 'TransactionAmt' in rows:
        amounts = rows.TransactionAmt.astype(float)
        groups['amount'] = pd.cut(amounts, [-np.inf, *AMOUNT_EDGES, np.inf], right=False, labels=AMOUNT_GROUPS)
    if 'ProductCD' in rows:
        products = rows.ProductCD.astype(object)
        groups['product'] = products.where(products.notna(), 'missing').astype('category')
    for name, column in (('address', 'addr1'), ('identity', 'has_identity')):
        if column in rows:
            present = rows[column].notna() if name == 'address' else rows[column].eq(1)
            groups[name] = pd.Series(np.where(present, 'present', 'missing'), index=rows.index, dtype='category')
    return groups


def compare_segments(rows: pd.DataFrame, labels: pd.DataFrame, reference: pd.DataFrame, candidate: pd.DataFrame,
                     score_policy: dict) -> list[dict]:
    """Missed fraud and blocked normal transactions of both models in each group.

    rows are the transactions before feature engineering, labels the evaluation rows. enough_fraud is False
    where the group has fewer frauds than an evaluation needs; its difference may be chance.
    """
    rows = rows.assign(TransactionID=rows.TransactionID.astype('string')).set_index('TransactionID')
    rows = rows.loc[labels.TransactionID]
    fraud = labels.isFraud.to_numpy() == 1
    scores = {name: align_scores(labels.TransactionID, table)
              for name, table in (('reference', reference), ('candidate', candidate))}
    auth, block = score_policy['auth'] / 100, score_policy['block'] / 100
    segments = []
    for segment, groups in transaction_groups(rows).items():
        for group in groups.cat.categories:
            inside = groups.eq(group).to_numpy()
            if not inside.any():
                continue
            count = int((inside & fraud).sum())
            segments.append({
                'segment': segment, 'group': str(group), 'rows': int(inside.sum()), 'fraud': count,
                'enough_fraud': count >= min_evaluation_fraud(),
                **{name: {'fraud_below_auth': int((inside & fraud & (risk < auth)).sum()),
                          'normal_blocked': int((inside & ~fraud & (risk >= block)).sum())}
                   for name, risk in scores.items()}})
    return segments
