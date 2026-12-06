"""Shared builders for rule/skill fixtures and resolved test harnesses."""

from __future__ import annotations

from pathlib import Path

from dotagents import harness as harness_mod
from dotagents.model import HarnessConfig, Source


def write_rule(
    rules_dir: Path,
    name: str,
    frontmatter: str = "alwaysApply: true",
    body: str = "# Title\n\nbody",
) -> Path:
    rules_dir.mkdir(parents=True, exist_ok=True)
    path = rules_dir / f"{name}.mdc"
    path.write_text(f"---\n{frontmatter}\n---\n\n{body}\n", encoding="utf-8")
    return path


def write_skill(
    skills_dir: Path,
    name: str,
    frontmatter: str | None = None,
    body: str = "# Skill\n\ncontent",
) -> Path:
    skills_dir.mkdir(parents=True, exist_ok=True)
    skill_dir = skills_dir / name
    skill_dir.mkdir(exist_ok=True)
    if frontmatter is None:
        frontmatter = f"name: {name}\ndescription: {name} skill"
    (skill_dir / "SKILL.md").write_text(
        f"---\n{frontmatter}\n---\n\n{body}\n",
        encoding="utf-8",
    )
    return skill_dir


def write_skill_file(
    skills_dir: Path,
    name: str,
    frontmatter: str | None = None,
    body: str | None = None,
) -> Path:
    skills_dir.mkdir(parents=True, exist_ok=True)
    if frontmatter is None:
        frontmatter = f"description: {name} skill"
    if body is None:
        body = f"# {name}\n"
    path = skills_dir / f"{name}.skill.md"
    path.write_text(f"---\n{frontmatter}\n---\n\n{body}\n", encoding="utf-8")
    return path


def make_source(root: Path) -> Source:
    return Source(root)


def make_harness(
    tmp_path: Path,
    name: str = "h",
    *,
    enabled: bool = True,
    rule_style: harness_mod.RuleStyle = "single",
    rule_file_name: str = "AGENTS.md",
    output_dir: Path | None = None,
) -> HarnessConfig:
    target = tmp_path / name
    out = output_dir if output_dir is not None else tmp_path / "out"
    return HarnessConfig(
        name=name,
        enabled=enabled,
        target_dir=target,
        rule_style=rule_style,
        rule_file_name=rule_file_name,
        output_dir=out,
    )


def make_export_harness(
    name: str = "opencode",
    *,
    style: harness_mod.RuleStyle = "single",
    rule_file_name: str = "AGENTS.md",
    target: Path | None = None,
) -> harness_mod.HarnessSpec:
    return harness_mod.HarnessSpec(
        name=name,
        rule_style=style,
        rule_file_name=rule_file_name,
        target_dir=target,
    )
