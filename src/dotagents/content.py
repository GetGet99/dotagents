"""Rule/skill parsing, discovery, duplicate detection, and selection."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Sequence
from pathlib import Path

from dotagents import config as config_mod
from dotagents.errors import ContentError
from dotagents.frontmatter import (
    normalize_globs,
    normalize_platforms,
    normalize_tags,
    split_frontmatter,
)
from dotagents.model import Rule, Skill, Source, TagSelector

ALLOWED_FRONTMATTER_KEYS: frozenset[str] = frozenset(
    {"alwaysApply", "description", "platforms", "globs", "tags"}
)

TITLE_RE = re.compile(r"^#\s+(?P<title>.+?)\s*$", re.MULTILINE)

SKILL_FILENAME = "SKILL.md"
SKILL_FILE_SUFFIX = ".skill.md"

logger = logging.getLogger(__name__)


def parse_rule(path: Path) -> Rule:
    """Parse one ``.mdc`` file into a :class:`Rule`."""
    text = path.read_text(encoding="utf-8")
    fm, body_raw = split_frontmatter(text, path)
    body = body_raw.strip()
    if not body:
        raise ContentError(f"{path}: rule body is empty")

    unknown = set(fm) - ALLOWED_FRONTMATTER_KEYS
    if unknown:
        raise ContentError(
            f"{path}: unknown frontmatter key(s) {sorted(unknown)}; "
            f"allowed: {sorted(ALLOWED_FRONTMATTER_KEYS)} "
            f"(did you mean 'platforms' plural?)"
        )

    always_raw: object = fm.get("alwaysApply", False)
    if not isinstance(always_raw, bool):
        raise ContentError(f"{path}: 'alwaysApply' must be a boolean")
    always_apply: bool = always_raw

    desc_raw: object = fm.get("description")
    description: str | None = None
    if desc_raw is not None:
        if not isinstance(desc_raw, str):
            raise ContentError(f"{path}: 'description' must be a string")
        description = desc_raw.strip() or None

    if not always_apply and description is None:
        logger.warning("%s: non-always rule has no 'description'", path)

    platforms = normalize_platforms(fm.get("platforms"), path)
    globs = normalize_globs(fm.get("globs"), path)
    tags = normalize_tags(fm.get("tags"), path)

    title: str | None = None
    title_match = TITLE_RE.search(body)
    if title_match is not None:
        title = title_match.group("title").strip()

    return Rule(
        slug=path.stem,
        source_path=config_mod.safe_resolve(path),
        body=body,
        title=title,
        always_apply=always_apply,
        description=description,
        platforms=platforms,
        globs=globs,
        tags=tags,
    )


def load_rules(sources: Sequence[Source]) -> list[Rule]:
    """Load rules from every source, rejecting duplicate slugs."""
    by_slug: dict[str, Rule] = {}
    for source in sources:
        rules_dir = source.rules_dir
        if not rules_dir.is_dir():
            logger.debug("source has no rules directory: %s", source.path)
            continue
        files = sorted(rules_dir.glob("*.mdc"))
        if not files:
            logger.warning("no *.mdc files found in %s", rules_dir)
        for path in files:
            rule = parse_rule(path)
            existing = by_slug.get(rule.slug)
            if existing is not None:
                raise ContentError(
                    f"duplicate rule {rule.slug!r}: {existing.source_path} and {rule.source_path}"
                )
            by_slug[rule.slug] = rule
    rules = list(by_slug.values())
    # always-apply first, then alphabetical by slug — deterministic output.
    rules.sort(key=lambda r: (not r.always_apply, r.slug))
    return rules


def _build_skill(
    name: str,
    fm: dict[str, object],
    path: Path,
    *,
    source_dir: Path | None,
    source_file: Path | None,
    explicit_name: bool = False,
) -> Skill:
    desc_raw: object = fm.get("description")
    if not isinstance(desc_raw, str) or not desc_raw.strip():
        raise ContentError(f"{path}: 'description' must be a non-empty string")
    platforms = normalize_platforms(fm.get("platforms"), path)
    tags = normalize_tags(fm.get("tags"), path)
    return Skill(
        name=name,
        description=desc_raw.strip(),
        platforms=platforms,
        source_dir=source_dir,
        source_file=source_file,
        explicit_name=explicit_name,
        tags=tags,
    )


def parse_skill(skill_dir: Path) -> Skill:
    """Parse one `skills/<name>/` directory into a :class:`Skill`."""
    path = skill_dir / SKILL_FILENAME
    if not path.is_file():
        raise ContentError(f"{skill_dir}: missing {SKILL_FILENAME}")
    fm, _ = split_frontmatter(path.read_text(encoding="utf-8"), path)

    name_raw: object = fm.get("name")
    if not isinstance(name_raw, str) or not name_raw.strip():
        raise ContentError(f"{path}: 'name' must be a non-empty string")
    if name_raw.strip() != skill_dir.name:
        logger.warning(
            "%s: frontmatter name %r != directory name %r; using directory name",
            path,
            name_raw.strip(),
            skill_dir.name,
        )

    return _build_skill(
        skill_dir.name,
        fm,
        path,
        source_dir=config_mod.safe_resolve(skill_dir),
        source_file=None,
    )


def parse_skill_file(path: Path) -> Skill:
    """Parse one `<name>.skill.md` file into a :class:`Skill`."""
    if not path.name.endswith(SKILL_FILE_SUFFIX):
        raise ContentError(f"{path}: expected a `<name>.skill.md` file")
    name = path.name[: -len(SKILL_FILE_SUFFIX)]
    if not name:
        raise ContentError(f"{path}: empty skill name")
    fm, _ = split_frontmatter(path.read_text(encoding="utf-8"), path)

    explicit_name = False
    fm_name: object = fm.get("name")
    if fm_name is not None:
        if not isinstance(fm_name, str) or not fm_name.strip():
            raise ContentError(f"{path}: 'name' must be a non-empty string")
        if fm_name.strip() != name:
            raise ContentError(f"{path}: frontmatter name {fm_name.strip()!r} != filename {name!r}")
        explicit_name = True

    return _build_skill(
        name,
        fm,
        path,
        source_dir=None,
        source_file=config_mod.safe_resolve(path),
        explicit_name=explicit_name,
    )


def iter_skill_sources(skills_dir: Path) -> Iterator[tuple[str, Path]]:
    """Yield every skill under ``skills_dir`` as ``(kind, path)``.

    ``kind`` is ``"dir"`` for a directory containing a ``SKILL.md`` or
    ``"file"`` for a `<name>.skill.md` file. Skills may nest arbitrarily deep
    below ``skills/``; any directory with a ``SKILL.md`` or any ``*.skill.md``
    file is treated as a skill. Intermediate grouping directories without a
    ``SKILL.md`` are traversed but not yielded. Siblings are visited
    breadth-first in alphabetical order, so a flat layout yields exactly the
    same order as before nesting was supported.
    """
    queue: list[Path] = [skills_dir]
    while queue:
        directory = queue.pop(0)
        for entry in sorted(directory.iterdir()):
            if entry.name.startswith((".", "_")):
                continue
            if entry.is_dir():
                if (entry / SKILL_FILENAME).is_file():
                    yield ("dir", entry)
                else:
                    queue.append(entry)
            elif entry.is_file() and entry.name.endswith(SKILL_FILE_SUFFIX):
                yield ("file", entry)


def load_skills(sources: Sequence[Source]) -> list[Skill]:
    """Load skills from every source, rejecting duplicate names."""
    by_name: dict[str, Skill] = {}
    seen_skills_dir = False
    for source in sources:
        skills_dir = source.skills_dir
        if not skills_dir.is_dir():
            logger.debug("source has no skills directory: %s", source.path)
            continue
        seen_skills_dir = True
        for kind, path in iter_skill_sources(skills_dir):
            skill = parse_skill(path) if kind == "dir" else parse_skill_file(path)
            existing = by_name.get(skill.name)
            if existing is not None:
                raise ContentError(
                    f"duplicate skill {skill.name!r}: {existing.source} and {skill.source}"
                )
            by_name[skill.name] = skill
    skills = list(by_name.values())
    if not skills and seen_skills_dir:
        logger.warning("no skills found in %s", [str(s.path) for s in sources])
    return skills


def scan_source_names(source: Source) -> tuple[list[str], list[str]]:
    """Return rule slugs and skill names in *source* without parsing them."""
    slugs = (
        sorted(path.stem for path in source.rules_dir.glob("*.mdc"))
        if source.rules_dir.is_dir()
        else []
    )
    names: list[str] = []
    if source.skills_dir.is_dir():
        for kind, path in iter_skill_sources(source.skills_dir):
            if kind == "dir":
                names.append(path.name)
            else:
                names.append(path.name[: -len(SKILL_FILE_SUFFIX)])
    return slugs, names


def find_duplicate_names(sources: Sequence[Source]) -> list[str]:
    """Report duplicate rule slugs and skill names across *sources*."""
    rule_owners: dict[str, list[Path]] = {}
    skill_owners: dict[str, list[Path]] = {}
    for source in sources:
        slugs, names = scan_source_names(source)
        for slug in slugs:
            rule_owners.setdefault(slug, []).append(source.path)
        for name in names:
            skill_owners.setdefault(name, []).append(source.path)
    reports: list[str] = []
    for kind, owners in (("rule", rule_owners), ("skill", skill_owners)):
        for name, paths in sorted(owners.items()):
            if len(paths) > 1:
                joined = ", ".join(str(path) for path in paths)
                reports.append(f"duplicate {kind} {name!r} in {joined}")
    return reports


def existing_sources(sources: Sequence[Source]) -> list[Source]:
    """Filter to sources that exist, warning about missing ones."""
    existing: list[Source] = []
    for source in sources:
        if source.path.is_dir():
            existing.append(source)
        else:
            logger.warning("source not found, skipping: %s", source.path)
    if sources and not existing:
        raise ContentError("none of the configured sources exist")
    return existing


def load_selected_content(
    sources: Sequence[Source],
    *,
    include_skills: bool,
    tag_selector: TagSelector,
) -> tuple[list[Rule], list[Skill]]:
    """Load content and apply tag selection in one place."""
    existing = existing_sources(sources)
    loaded_rules = load_rules(existing)
    loaded_skills = load_skills(existing) if include_skills else []
    rules = [rule for rule in loaded_rules if tag_selector.select(rule.tags)]
    skills = [skill for skill in loaded_skills if tag_selector.select(skill.tags)]
    if tag_selector.include or tag_selector.exclude:
        if loaded_rules and not rules:
            logger.warning("tag selection excluded all rules")
        if loaded_skills and not skills:
            logger.warning("tag selection excluded all skills")
    return rules, skills


__all__ = [
    "ALLOWED_FRONTMATTER_KEYS",
    "SKILL_FILENAME",
    "SKILL_FILE_SUFFIX",
    "existing_sources",
    "find_duplicate_names",
    "iter_skill_sources",
    "load_rules",
    "load_selected_content",
    "load_skills",
    "parse_rule",
    "parse_skill",
    "parse_skill_file",
    "scan_source_names",
]
