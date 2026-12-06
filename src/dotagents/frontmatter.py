"""YAML frontmatter splitting and primitive normalization."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from dotagents import harness as harness_mod
from dotagents.errors import ContentError

FRONTMATTER_RE = re.compile(
    r"\A---[ \t]*\r?\n(?P<fm>.*?)(?:\r?\n)?---[ \t]*\r?\n(?P<body>.*)\Z",
    re.DOTALL,
)


def split_frontmatter(text: str, path: Path) -> tuple[dict[str, object], str]:
    """Return the frontmatter mapping and body for *text*.

    Empty frontmatter is accepted and yields an empty mapping.
    """
    match = FRONTMATTER_RE.match(text)
    if match is None:
        raise ContentError(f"{path}: missing YAML frontmatter (expected --- fences)")
    try:
        loaded: object = yaml.safe_load(match.group("fm"))
    except yaml.YAMLError as exc:
        raise ContentError(f"{path}: invalid YAML frontmatter: {exc}") from exc
    if loaded is None:
        fm: dict[str, object] = {}
    elif isinstance(loaded, dict):
        fm = {str(key): value for key, value in loaded.items()}
    else:
        raise ContentError(f"{path}: frontmatter must be a YAML mapping")
    return fm, match.group("body")


def normalize_string_list(
    raw: object,
    path: Path,
    *,
    key: str,
    allow_csv: bool = False,
    empty_as_none: bool = False,
    harness_names: bool = False,
) -> tuple[str, ...] | None:
    """Normalize a frontmatter string list.

    ``allow_csv`` accepts a comma-separated string as well as a list.
    ``empty_as_none`` maps an absent or empty value to ``None`` instead of ``()``.
    ``harness_names`` rejects names that are not valid harness identifiers.
    """
    if raw is None:
        return None if empty_as_none else ()

    items: list[object]
    if isinstance(raw, str):
        if not allow_csv:
            raise ContentError(f"{path}: '{key}' must be a list of strings")
        items = [part.strip().strip("\"'") for part in raw.split(",")]
        allow_empty = True
    elif isinstance(raw, list):
        items = raw
        allow_empty = False
    else:
        expected = "a string or list of strings" if allow_csv else "a list of strings"
        raise ContentError(f"{path}: '{key}' must be {expected}")

    if not items and empty_as_none:
        return None

    normalized: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise ContentError(f"{path}: '{key}' items must be strings")
        value = item.strip()
        if not value:
            if allow_empty:
                continue
            raise ContentError(f"{path}: '{key}' items must be non-empty strings")
        if harness_names and not harness_mod.HARNESS_NAME_RE.match(value):
            raise ContentError(
                f"{path}: invalid harness name {item!r}; use letters, digits, '-' or '_'"
            )
        normalized.append(value)

    if not normalized and empty_as_none:
        return None
    return tuple(normalized)


def normalize_globs(raw: object, path: Path) -> tuple[str, ...]:
    """Normalize the ``globs`` frontmatter value to a tuple of patterns."""
    normalized = normalize_string_list(raw, path, key="globs", allow_csv=True)
    return normalized if normalized is not None else ()


def normalize_tags(raw: object, path: Path) -> tuple[str, ...]:
    """Normalize ``tags`` to a tuple of non-empty strings; absent/empty => ()."""
    normalized = normalize_string_list(raw, path, key="tags")
    return normalized if normalized is not None else ()


def normalize_platforms(raw: object, path: Path) -> tuple[str, ...] | None:
    """Normalize ``platforms``; None means the rule applies everywhere."""
    return normalize_string_list(
        raw,
        path,
        key="platforms",
        empty_as_none=True,
        harness_names=True,
    )
