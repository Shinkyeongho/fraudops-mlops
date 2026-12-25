"""Follow-up to A: the whole team preprocessing under real pandas 2.3.3, compared with the 'text' inputs value by value."""
from paths import OUT
import numpy as np
import pandas as pd
from preprocessing.features import FeatureBuilder
s = pd.read_parquet(f'{OUT}/silver.parquet')  # the cleaned table of the team code; only the feature step depends on the key rule
stored = np.load(f'{OUT}/labels.npz')
print('pandas', pd.__version__, 'numpy', np.__version__, 'same row order', bool((s.TransactionID.to_numpy() == stored['transaction_id']).all()), flush=True)
fb = FeatureBuilder().fit(s[s.day <= 145])
other = np.load(f'{OUT}/versions/text.npy', mmap_mode='r')
X = np.lib.format.open_memmap(f'{OUT}/versions/pandas2.npy', mode='w+', dtype=np.float32, shape=(len(s), len(fb.feature_names)))
for a in range(0, len(s), 60000):
    X[a:a + 60000] = fb.transform(s.iloc[a:a + 60000]).to_numpy(dtype=np.float32)
X.flush()
for j, name in enumerate(fb.feature_names):
    a, b = np.array(X[:, j]), np.array(other[:, j])
    same = (a == b) | (np.isnan(a) & np.isnan(b))
    if not same.all():
        both = ~same & ~np.isnan(a) & ~np.isnan(b)
        print(name, 'rows', int((~same).sum()), 'missing pattern', int((np.isnan(a) != np.isnan(b)).sum()),
              'largest gap', float(np.abs(a[both] - b[both]).max()) if both.any() else 0)
