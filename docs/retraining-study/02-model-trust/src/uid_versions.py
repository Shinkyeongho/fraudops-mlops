"""Does the pandas version alone explain the different inputs of the two experiments?

add_uid() joins card1, addr1 and an account start day as text. pandas 2 turns a missing value into the text 'nan',
so such rows still get a key; pandas 3 keeps it missing, so they get none. Rebuild both keys in one environment and
compare the missing-value counts with the audit that the Airflow run stored.
"""
import json
from paths import *
import numpy as np
import pandas as pd
from preprocessing import features


def key_pandas2(df):
    start = (df['day'] - df['D1']).round()
    text = lambda s: s.astype(str).fillna('nan').astype(object)
    return text(df['card1']) + '_' + text(df['addr1']) + '_' + text(start)


if __name__ == '__main__':
    print('pandas', pd.__version__, pd.Series([315.0, np.nan]).astype(str).tolist())
    s = load_silver()
    s = s[s.day <= 145]
    stored = json.loads((TEAM / 'docs/evaluation/kyeongho-final-evidence/two-candidate/result.json').read_text())
    stored = stored['audit']['train']['feature_null_counts']
    original = features.add_uid
    for name, key in (('installed pandas', original), ('pandas 2 text rule', key_pandas2)):
        features.add_uid = key
        fb = features.FeatureBuilder().fit(s)
        nulls = {c: 0 for c in fb.feature_names}
        for a in range(0, len(s), 120000):
            for c, v in fb.transform(s.iloc[a:a + 120000]).isna().sum().items():
                nulls[c] += int(v)
        wrong = [c for c in nulls if nulls[c] != stored.get(c, 0)]
        print(f'{name}: columns whose missing count differs from the Airflow audit = {len(wrong)}', wrong[:3], flush=True)
        del fb
