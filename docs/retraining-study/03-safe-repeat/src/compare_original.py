"""Are the eight runs of the unchanged DAG the same work repeated? Compares inputs, scores and decisions run by run."""
import csv
import json
from paths import HERE

rows = []
for path in (HERE / 'run/repeat-original/candidate-comparisons').glob('*/result.json'):
    result = json.loads(path.read_text())
    scores = list(csv.DictReader(open(path.parent / 'candidate_scores.csv')))
    rows.append((result['as_of_day'], result, scores))
rows.sort(key=lambda r: r[0])
first = rows[0]
print('columns', list(first[2][0]))
for day, result, scores in rows:
    same = [k for k in result['input_sha256'] if result['input_sha256'][k] != first[1]['input_sha256'][k]]
    keys = [k for k in first[2][0] if [r[k] for r in scores] != [r[k] for r in first[2]]]
    gap = {}
    for k in keys:
        try:
            gap[k] = max(abs(float(a[k]) - float(b[k])) for a, b in zip(scores, first[2]))
        except ValueError:
            gap[k] = (scores[0][k], first[2][0][k])
    print(day, 'inputs that differ', same, 'score columns that differ', gap, len(scores))
