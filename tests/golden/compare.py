"""Compare a recorded behavior with the current one."""

import math


def differences(expected, actual, path=''):
    """List every place where two JSON documents differ, as 'path: expected -> actual'."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        found = []
        for key in sorted({*expected, *actual}):
            if key not in actual or key not in expected:
                found.append(f'{path}/{key}: only in the {"original" if key in expected else "current"} result')
            else:
                found += differences(expected[key], actual[key], f'{path}/{key}')
        return found
    if isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        return [line for i, pair in enumerate(zip(expected, actual)) for line in differences(*pair, f'{path}[{i}]')]
    if isinstance(expected, float) and isinstance(actual, float):
        # Another CPU or numpy build may round the last digits of a sum differently.
        same = math.isclose(expected, actual, rel_tol=1e-9, abs_tol=1e-12)
    else:
        same = type(expected) is type(actual) and expected == actual
    return [] if same else [f'{path}: {str(expected)[:200]} -> {str(actual)[:200]}']
