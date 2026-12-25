"""Write original_behavior.json from a checkout of the code before the refactoring.

    git worktree add ../original fce59f1
    python tests/golden/make_golden.py --dags ../original/airflow/dags --ml ../original/ml

Run it against the original only. Writing it from refactored code would make the comparison meaningless.
"""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

GOLDEN = Path(__file__).with_name('original_behavior.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dags', type=Path, required=True)
    parser.add_argument('--ml', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=GOLDEN)
    args = parser.parse_args()
    sys.path[:0] = [str(args.dags.resolve()), str(args.ml.resolve())]
    os.environ['FRAUDOPS_ML_SOURCE'] = str(args.ml.resolve())
    from scenarios import record_behavior

    with TemporaryDirectory() as directory:
        behavior = record_behavior(Path(directory).resolve())
    args.output.write_text(json.dumps(behavior, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
