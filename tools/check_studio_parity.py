"""Compare a converter output to a native Studio 5000 L5X without normalization."""
import argparse
import hashlib
import json
from pathlib import Path


def check(native_path, actual_path):
    native = Path(native_path).read_bytes()
    actual = Path(actual_path).read_bytes()
    exact = native == actual
    first_difference = None
    if not exact:
        first_difference = next(
            (i for i, (left, right) in enumerate(zip(native, actual)) if left != right),
            min(len(native), len(actual)),
        )
    return {
        "exact": exact,
        "first_difference": first_difference,
        "native_bytes": len(native),
        "actual_bytes": len(actual),
        "native_sha256": hashlib.sha256(native).hexdigest(),
        "actual_sha256": hashlib.sha256(actual).hexdigest(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("actual", type=Path)
    args = parser.parse_args()
    result = check(args.native, args.actual)
    print(json.dumps(result))
    raise SystemExit(0 if result["exact"] else 1)
