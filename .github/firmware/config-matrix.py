#!/usr/bin/env python3
"""Expand the workflow_dispatch config input into a GitHub Actions matrix.

Input (CONFIG env var): one config name, a comma/space-separated list, or "all".
Output: `matrix=<json>` and `configs=<comma-separated names>` on stdout, so the
workflow can append this to $GITHUB_OUTPUT.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path


def main() -> int:
    available = sorted(p.name[:-7] for p in Path("configs").glob("*.config"))
    if not available:
        print("config-matrix: no configs/*.config found", file=sys.stderr)
        return 2

    raw = os.environ.get("CONFIG", "").strip()
    words = [w for w in re.split(r"[\s,]+", raw) if w]
    if not words:
        print("config-matrix: the config input is empty", file=sys.stderr)
        return 2

    if "all" in words:
        names = available
    else:
        names = []
        for word in words:
            name = word[:-7] if word.endswith(".config") else word
            if name not in available:
                print(
                    f"config-matrix: unknown config '{word}'. "
                    f"Available: {', '.join(available)}",
                    file=sys.stderr,
                )
                return 2
            if name not in names:
                names.append(name)

    matrix = {"include": [{"config": name} for name in names]}
    print("matrix=" + json.dumps(matrix, separators=(",", ":")))
    print("configs=" + ",".join(names))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
