#!/usr/bin/env python3
"""Fail when two distinct locations in ``src/`` share an 8-line code block."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

WINDOW = 8


def _normalized_lines(path: Path) -> list[str]:
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


def _blocks(root: Path) -> dict[str, list[tuple[str, int]]]:
    blocks: dict[str, list[tuple[str, int]]] = {}
    for path in sorted(root.rglob("*.py")):
        lines = _normalized_lines(path)
        for start in range(0, len(lines) - WINDOW + 1):
            window = "\n".join(lines[start : start + WINDOW])
            digest = hashlib.sha256(window.encode("utf-8")).hexdigest()
            blocks.setdefault(digest, []).append((str(path.relative_to(root)), start + 1))
    return blocks


def _duplicates(blocks: dict[str, list[tuple[str, int]]]) -> dict[str, list[tuple[str, int]]]:
    duplicates: dict[str, list[tuple[str, int]]] = {}
    for digest, locations in blocks.items():
        if len(locations) < 2:
            continue
        first_file, first_line = locations[0]
        distinct = [
            location
            for location in locations[1:]
            if location[0] != first_file or abs(location[1] - first_line) >= WINDOW
        ]
        if distinct:
            duplicates[digest] = [locations[0], *distinct]
    return duplicates


def _load_baseline(path: Path | None) -> set[str]:
    if path is None or not path.is_file():
        return set()
    data: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise SystemExit(f"invalid baseline: {path}")
    return set(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("src"))
    parser.add_argument("--baseline", type=Path, default=None)
    args = parser.parse_args(argv)

    duplicates = _duplicates(_blocks(args.root))
    baseline = _load_baseline(args.baseline)
    unexpected = {digest: locs for digest, locs in duplicates.items() if digest not in baseline}
    if not unexpected:
        print(f"no unexpected duplicate code blocks ({len(duplicates)} baselined)")
        return 0

    for digest, locations in sorted(unexpected.items()):
        first = locations[0]
        print(f"duplicate code block {digest[:12]} at {first[0]}:{first[1]}")
        for file_name, line in locations[1:]:
            print(f"  also at {file_name}:{line}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
