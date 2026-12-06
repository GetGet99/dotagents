"""Filesystem mutation: generated files, symlinks, materialized skills, pruning."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Literal

from dotagents import config as config_mod
from dotagents.errors import DotagentsError
from dotagents.model import HarnessConfig, Rule, Skill, applies_to

RegularPolicy = Literal["skip", "replace"]

SKILL_FILENAME = "SKILL.md"

logger = logging.getLogger(__name__)


def write_if_changed(path: Path, content: str, *, dry_run: bool = False) -> bool:
    """Write ``content`` to ``path`` if it differs; return True when changed."""
    existing: str | None = None
    if path.is_file():
        existing = path.read_text(encoding="utf-8")
    if existing == content:
        logger.info("unchanged %s", path)
        return False
    if dry_run:
        logger.info("would write %s (%d bytes)", path, len(content.encode("utf-8")))
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    logger.info("wrote %s", path)
    return True


def _same_target(link: Path, target: Path) -> bool:
    return config_mod.safe_resolve(link) == config_mod.safe_resolve(target)


def sync_symlink(
    link: Path,
    target: Path,
    *,
    on_regular: RegularPolicy,
    dry_run: bool = False,
    create_dir: bool = True,
) -> bool:
    """Point ``link`` at ``target``; return True when it would change."""
    if link.is_symlink():
        if _same_target(link, target):
            logger.debug("kept %s", link)
            return False
        if dry_run:
            logger.info("would update symlink %s -> %s", link, target)
        else:
            link.unlink()
            link.symlink_to(target, target_is_directory=target.is_dir())
            logger.info("updated symlink %s -> %s", link, target)
        return True

    if link.exists():
        if on_regular == "skip":
            logger.warning("not touching regular file %s", link)
            return False
        if dry_run:
            logger.info("would replace %s with symlink -> %s", link, target)
        else:
            link.unlink()
            link.symlink_to(target, target_is_directory=target.is_dir())
            logger.info("replaced %s with symlink -> %s", link, target)
        return True

    if not link.parent.exists():
        if dry_run:
            logger.info("would create directory %s", link.parent)
        elif not create_dir:
            logger.warning(
                "%s missing and create_target_dirs=false; skipping link",
                link.parent,
            )
            return False
        else:
            link.parent.mkdir(parents=True, exist_ok=True)
            logger.info("created directory %s", link.parent)

    if dry_run:
        logger.info("would link %s -> %s", link, target)
        return True
    link.symlink_to(target, target_is_directory=target.is_dir())
    logger.info("linked %s -> %s", link, target)
    return True


def sync_link_dir(
    expected: dict[str, Path],
    target_dir: Path,
    *,
    kind: str,
    empty_message: str,
    dry_run: bool = False,
    prune_stale: bool = True,
    create_dir: bool = True,
) -> tuple[int, int, int]:
    """Sync ``target_dir`` to contain symlinks for ``expected``.

    Returns ``(created, kept, pruned)``. The directory is fully managed for
    symlinks: unexpected symlinks are pruned, while regular files and
    directories are left alone and merely logged.
    """
    created = kept = pruned = 0

    if not expected:
        logger.info(empty_message)
        if prune_stale and target_dir.is_dir() and not target_dir.is_symlink():
            return (0, 0, _prune_stale_links(target_dir, expected, dry_run=dry_run))
        return (0, 0, 0)

    if not target_dir.exists():
        if dry_run:
            logger.info("would create directory %s", target_dir)
            return (1, 0, 0)
        if not create_dir:
            logger.warning(
                "%s missing and create_target_dirs=false; skipping %s links",
                target_dir,
                kind,
            )
            return (0, 0, 0)
        target_dir.mkdir(parents=True, exist_ok=True)
        logger.info("created directory %s", target_dir)
    elif not target_dir.is_dir():
        raise DotagentsError(f"target path is not a directory: {target_dir}")

    for name, target in sorted(expected.items()):
        link = target_dir / name
        if sync_symlink(link, target, on_regular="skip", dry_run=dry_run, create_dir=create_dir):
            created += 1
        elif link.is_symlink():
            kept += 1
            logger.debug("kept %s", link)

    if prune_stale:
        pruned = _prune_stale_links(target_dir, expected, dry_run=dry_run)

    return (created, kept, pruned)


def _prune_stale_links(
    target_dir: Path,
    expected: dict[str, Path],
    *,
    dry_run: bool,
) -> int:
    pruned = 0
    for entry in sorted(target_dir.iterdir()):
        if entry.name in expected:
            continue
        if entry.is_symlink():
            if dry_run:
                logger.info("would prune stale symlink %s", entry)
            else:
                entry.unlink()
                logger.info("pruned stale symlink %s", entry)
            pruned += 1
        else:
            logger.warning("not pruning regular file %s", entry)
    return pruned


def sync_mdc_rule_links(
    rules: Sequence[Rule],
    harness: HarnessConfig,
    *,
    dry_run: bool = False,
    prune_stale: bool = True,
    create_dir: bool = True,
) -> tuple[int, int, int]:
    """Sync `.mdc` rule symlinks; return ``(created, kept, pruned)``."""
    if harness.rules_dir is None:
        raise DotagentsError(f"harness {harness.name!r} does not use .mdc rules")
    expected: dict[str, Path] = {
        f"{rule.slug}.mdc": rule.source_path for rule in rules if applies_to(rule, harness.name)
    }
    return sync_link_dir(
        expected,
        harness.rules_dir,
        kind=f"{harness.name} rule",
        empty_message=f"no {harness.name}-applicable rules",
        dry_run=dry_run,
        prune_stale=prune_stale,
        create_dir=create_dir,
    )


def sync_single_link(
    link: Path,
    target: Path,
    *,
    dry_run: bool = False,
    create_dir: bool = True,
) -> bool:
    """Point ``link`` at ``target``; return True when it would change."""
    return sync_symlink(
        link,
        target,
        on_regular="skip",
        dry_run=dry_run,
        create_dir=create_dir,
    )


def sync_skill_links(
    skills: Sequence[Skill],
    target_dir: Path,
    *,
    harness_name: str,
    dry_run: bool = False,
    prune_stale: bool = True,
    create_dir: bool = True,
) -> tuple[int, int, int]:
    """Sync skill directory symlinks; return ``(created, kept, pruned)``."""
    selected = [skill for skill in skills if applies_to(skill, harness_name)]
    expected: dict[str, Path] = {skill.name: skill.source for skill in selected}
    return sync_link_dir(
        expected,
        target_dir,
        kind="skill",
        empty_message=f"no {harness_name}-applicable skills",
        dry_run=dry_run,
        prune_stale=prune_stale,
        create_dir=create_dir,
    )


def _is_generated_skill_cache(entry: Path) -> bool:
    """Return True when *entry* looks like a dotagents materialized skill."""
    if not entry.is_dir() or entry.is_symlink():
        return False
    contents = sorted(entry.iterdir(), key=lambda path: path.name)
    if not contents:
        return True
    if len(contents) != 1 or contents[0].name != SKILL_FILENAME:
        return False
    skill_file = contents[0]
    return skill_file.is_symlink() or skill_file.is_file()


def _prune_materialized_skills(
    skills_dir: Path,
    expected: set[str],
    *,
    dry_run: bool,
) -> int:
    if not skills_dir.is_dir():
        return 0
    pruned = 0
    for entry in sorted(skills_dir.iterdir()):
        if entry.name in expected or not _is_generated_skill_cache(entry):
            continue
        if dry_run:
            logger.info("would prune stale materialized skill %s", entry)
        else:
            for child in entry.iterdir():
                child.unlink()
            entry.rmdir()
            logger.info("pruned stale materialized skill %s", entry)
        pruned += 1
    return pruned


def materialize_file_skills(
    skills: Sequence[Skill],
    output_dir: Path,
    *,
    dry_run: bool = False,
) -> tuple[list[Skill], bool]:
    """Wrap `.skill.md` skills into directories; return ``(skills, changed)``.

    Each file-form skill becomes ``<output_dir>/skills/<name>/SKILL.md`` and is
    returned as a directory-form skill pointing at that directory, so build
    symlinks can target a real directory. When the skill declared a matching
    ``name:`` in frontmatter, ``SKILL.md`` is a symlink to the source file;
    otherwise the file content is copied. Stale generated skill directories are
    pruned heuristically; regular user directories are left alone.
    """
    materialized: list[Skill] = []
    changed = False
    expected: set[str] = set()
    for skill in skills:
        if skill.source_file is None:
            materialized.append(skill)
            continue
        expected.add(skill.name)
        dest = output_dir / "skills" / skill.name / SKILL_FILENAME
        if skill.explicit_name:
            if sync_symlink(
                dest,
                skill.source_file,
                on_regular="replace",
                dry_run=dry_run,
                create_dir=True,
            ):
                changed = True
        else:
            content = skill.source_file.read_text(encoding="utf-8")
            if write_if_changed(dest, content, dry_run=dry_run):
                changed = True
        materialized.append(replace(skill, source_dir=dest.parent, source_file=None))

    if _prune_materialized_skills(output_dir / "skills", expected, dry_run=dry_run):
        changed = True
    return materialized, changed


def _prune_links_in(directory: Path, *, dry_run: bool) -> int:
    if not directory.is_dir():
        return 0
    pruned = 0
    for entry in sorted(directory.iterdir()):
        if not entry.is_symlink():
            continue
        if dry_run:
            logger.info("would prune stale symlink %s", entry)
        else:
            entry.unlink()
            logger.info("pruned stale symlink %s", entry)
        pruned += 1
    return pruned


def prune_harness_artifacts(harness: HarnessConfig, *, dry_run: bool = False) -> int:
    """Remove links and generated files managed for one harness."""
    pruned = 0

    if harness.rule_style == "mdc":
        if harness.rules_dir is not None:
            pruned += _prune_links_in(harness.rules_dir, dry_run=dry_run)
    else:
        link = harness.target_dir / harness.rule_file_name
        if (
            link.is_symlink()
            and harness.rule_output is not None
            and _same_target(link, harness.rule_output)
        ):
            if dry_run:
                logger.info("would prune stale symlink %s", link)
            else:
                link.unlink()
                logger.info("pruned stale symlink %s", link)
            pruned += 1
        if (
            harness.rule_output is not None
            and harness.rule_output.is_file()
            and not harness.rule_output.is_symlink()
        ):
            if dry_run:
                logger.info("would remove %s", harness.rule_output)
            else:
                harness.rule_output.unlink()
                logger.info("removed %s", harness.rule_output)
            pruned += 1

    pruned += _prune_links_in(harness.skills_dir, dry_run=dry_run)
    return pruned
