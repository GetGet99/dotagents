"""Frozen data model and pure selection helpers."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dotagents import harness as harness_mod
from dotagents.errors import ContentError


class Platformed(Protocol):
    """Anything that can be restricted to a set of harness names."""

    @property
    def platforms(self) -> tuple[str, ...] | None: ...


@dataclass(frozen=True, slots=True)
class Rule:
    """A single parsed ``rules/*.mdc`` file."""

    slug: str
    source_path: Path  # absolute, resolved
    body: str  # markdown after frontmatter, stripped
    title: str | None  # first `# ...` in body, if any
    always_apply: bool
    description: str | None
    platforms: tuple[str, ...] | None  # None = everywhere
    globs: tuple[str, ...]  # () = no restriction
    tags: tuple[str, ...] = ()  # () = untagged


@dataclass(frozen=True, slots=True)
class Skill:
    """A single skill: either a `skills/<name>/` directory or a `name.skill.md` file.

    Exactly one of :attr:`source_dir` and :attr:`source_file` is set. The
    directory form is the classic Agent Skills layout; the file form is a
    single ``SKILL.md`` that dotagents wraps into a directory on build/export.
    """

    name: str  # filesystem reality wins over frontmatter
    description: str | None
    platforms: tuple[str, ...] | None  # None = universal
    source_dir: Path | None = None  # absolute, resolved directory (dir form)
    source_file: Path | None = None  # absolute, resolved `.skill.md` file
    explicit_name: bool = False  # file form declared a matching `name:` in frontmatter
    tags: tuple[str, ...] = ()  # () = untagged

    @property
    def source(self) -> Path:
        """Return the one source path, rejecting an ambiguous skill."""
        if (self.source_dir is None) == (self.source_file is None):
            raise ContentError(
                f"skill {self.name!r} must set exactly one of source_dir/source_file"
            )
        if self.source_dir is not None:
            return self.source_dir
        assert self.source_file is not None
        return self.source_file


@dataclass(frozen=True, slots=True)
class Source:
    """A registered content directory holding ``rules/`` and/or ``skills/``."""

    path: Path

    @property
    def rules_dir(self) -> Path:
        return self.path / "rules"

    @property
    def skills_dir(self) -> Path:
        return self.path / "skills"


@dataclass(frozen=True, slots=True)
class TagSelector:
    """Select content by tag, independent of per-harness ``platforms``.

    ``include`` is a strict whitelist: when non-empty, only content carrying at
    least one of the tags is kept, and untagged content is dropped. ``exclude``
    is a blacklist: content carrying any excluded tag is dropped (untagged
    content is never affected by ``exclude``). Exclude wins on a tie.
    """

    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()

    def select(self, tags: tuple[str, ...]) -> bool:
        if self.exclude and any(tag in self.exclude for tag in tags):
            return False
        return not (self.include and not any(tag in self.include for tag in tags))


def make_tag_selector(
    include: Sequence[str] | None,
    exclude: Sequence[str] | None,
) -> TagSelector:
    """Build a :class:`TagSelector` from optional CLI tag lists."""
    return TagSelector(
        include=tuple(tag for tag in (include or ()) if tag),
        exclude=tuple(tag for tag in (exclude or ()) if tag),
    )


def applies_to(item: Platformed, harness_name: str) -> bool:
    """Return True when *item* should be delivered to ``harness_name``."""
    if item.platforms is None:
        return True
    return harness_name in item.platforms


@dataclass(frozen=True, slots=True)
class HarnessConfig:
    """A resolved harness with absolute output paths."""

    name: str
    enabled: bool
    target_dir: Path
    rule_style: harness_mod.RuleStyle
    rule_file_name: str
    output_dir: Path

    @property
    def rules_dir(self) -> Path | None:
        return self.target_dir / "rules" if self.rule_style == "mdc" else None

    @property
    def rule_output(self) -> Path | None:
        return self.output_dir / f"autogen-{self.name}.md" if self.rule_style == "single" else None

    @property
    def skills_dir(self) -> Path:
        return self.target_dir / "skills"


@dataclass(frozen=True, slots=True)
class CompileConfig:
    """Fully resolved configuration."""

    sources: tuple[Source, ...]
    harnesses: tuple[HarnessConfig, ...]
    output_dir: Path
    prune_stale: bool = True
    create_target_dirs: bool = True
    enable_skills: bool = True
    tag_selector: TagSelector = TagSelector()
