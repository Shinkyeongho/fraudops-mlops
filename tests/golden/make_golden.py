"""Write the recorded behavior from a checkout of the code before the refactoring.

    git worktree add ../original fce59f1
    python tests/golden/make_golden.py dags ../original
    python tests/golden/make_golden.py backend ../original

Run it against the original only. Writing it from refactored code would make the comparison meaningless.
"""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

FILES = {name: Path(__file__).with_name(f'original_{file}.json')
         for name, file in {'dags': 'behavior', 'backend': 'backend'}.items()}


def record_dags(original):
    sys.path[:0] = [str(original / 'airflow' / 'dags'), str(original / 'ml')]
    os.environ['FRAUDOPS_ML_SOURCE'] = str(original / 'ml')
    from scenarios import record_behavior

    with TemporaryDirectory() as directory:
        return record_behavior(Path(directory).resolve())


def record_backend(original):
    sys.path.insert(0, str(original))
    import backend_scenarios

    return backend_scenarios.record_backend()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('part', choices=FILES)
    parser.add_argument('original', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    record = {'dags': record_dags, 'backend': record_backend}[args.part]
    behavior = json.dumps(record(args.original.resolve()), ensure_ascii=False, indent=1, sort_keys=True)
    (args.output or FILES[args.part]).write_text(behavior + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
