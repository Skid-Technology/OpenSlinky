#!/usr/bin/env python3
"""Compatibility gate for the generated OneClient/Calamus mapping manifest."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from generate_oneclient_calamus_mappings import generate


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    if not args.jar.is_file():
        print(f"BLOCKED: runtime jar not found: {args.jar}")
        return 2
    if not args.manifest.is_file():
        print(f"BLOCKED: mapping manifest not found: {args.manifest}")
        return 2

    saved = json.loads(args.manifest.read_text(encoding="utf-8"))
    current, missing = generate(args.jar)
    if saved.get("jar_sha256") != current["jar_sha256"]:
        print("FAIL: mapping manifest was generated from a different runtime jar")
        print(f"manifest hash: {saved.get('jar_sha256')}")
        print(f"actual hash:   {current['jar_sha256']}")
        return 1
    if saved.get("mappings") != current.get("mappings"):
        print("FAIL: mapping entries differ from the authoritative runtime jar")
        return 1
    if missing:
        print(f"FAIL: missing required mappings: {missing}")
        return 1

    print("LINK OK")
    print(f"runtime: {current['runtime']}")
    print(f"namespace: {current['namespace']}")
    print(f"required classes: {len({row['owner'] for row in current['mappings']})} present")
    print("required methods/fields: all present")
    print("missing required mappings: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
