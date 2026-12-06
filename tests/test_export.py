"""Tests for dotagents.export."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import dotagents.compile as compile_mod
import dotagents.export as export_mod


def write_rule(
    root: Path,
    name: str,
    frontmatter: str = "alwaysApply: true",
    body: str = "# Title\n\nbody",
) -> Path:
    rules = root / "rules"
    rules.mkdir(parents=True, exist_ok=True)
    path = rules / f"{name}.mdc"
    path.write_text(f"---\n{frontmatter}\n---\n\n{body}\n", encoding="utf-8")
    return path


def write_skill(
    root: Path,
    name: str,
    *,
    platforms: str | None = None,
    tags: str | None = None,
) -> Path:
    skills = root / "skills"
    skill = skills / name
    skill.mkdir(parents=True)
    frontmatter = f"name: {name}\ndescription: {name} skill"
    if platforms is not None:
        frontmatter += f"\nplatforms: [{platforms}]"
    if tags is not None:
        frontmatter += f"\ntags: [{tags}]"
    (skill / "SKILL.md").write_text(
        f"---\n{frontmatter}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return skill


def write_skill_file(
    root: Path,
    name: str,
    *,
    platforms: str | None = None,
    tags: str | None = None,
) -> Path:
    skills = root / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    frontmatter = f"description: {name} skill"
    if platforms is not None:
        frontmatter += f"\nplatforms: [{platforms}]"
    if tags is not None:
        frontmatter += f"\ntags: [{tags}]"
    path = skills / f"{name}.skill.md"
    path.write_text(f"---\n{frontmatter}\n---\n\n# {name}\n", encoding="utf-8")
    return path


def harness(
    name: str = "opencode",
    *,
    style: str = "single",
    rule_file_name: str = "AGENTS.md",
    target: Path | None = None,
) -> export_mod.ExportHarness:
    return export_mod.ExportHarness(
        name=name,
        rule_style=style,  # type: ignore[arg-type]
        rule_file_name=rule_file_name,
        target_dir=target,
    )


def plan_for(
    source: Path,
    harnesses: list[export_mod.ExportHarness],
    *,
    include_skills: bool = True,
    tag_selector: compile_mod.TagSelector | None = None,
) -> export_mod.ExportPlan:
    return export_mod.build_export_plan(
        [compile_mod.Source(source)],
        harnesses,
        include_skills=include_skills,
        tag_selector=tag_selector or compile_mod.TagSelector(),
    )


def test_single_export_is_regular_file_and_inlines_lazy_rules(tmp_path: Path) -> None:
    source = tmp_path / "source"
    rule_path = write_rule(
        source,
        "lazy",
        "alwaysApply: false\ndescription: lazy rule",
        "# Lazy\n\nlazy body",
    )

    plan = plan_for(source, [harness()], include_skills=False)
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    output = dest / "opencode" / "AGENTS.md"
    assert output.is_file()
    assert not output.is_symlink()
    text = output.read_text(encoding="utf-8")
    assert "lazy body" in text
    assert str(rule_path) not in text
    assert "When you work on the relevant areas" not in text

    assert (dest / "import.sh").is_file()
    assert (dest / "import.sh").stat().st_mode & 0o111
    assert (dest / "README.md").is_file()
    assert (dest / export_mod.MANIFEST_NAME).is_file()


def test_mdc_export_copies_matching_rules_only(tmp_path: Path) -> None:
    source = tmp_path / "source"
    cursor_rule = write_rule(source, "cursor", "platforms: [cursor]")
    write_rule(source, "other", "platforms: [opencode]")
    universal = write_rule(source, "universal")

    plan = plan_for(source, [harness("cursor", style="mdc")], include_skills=False)
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    rules_dir = dest / "cursor" / "rules"
    assert (rules_dir / "cursor.mdc").read_bytes() == cursor_rule.read_bytes()
    assert (rules_dir / "universal.mdc").read_bytes() == universal.read_bytes()
    assert not (rules_dir / "other.mdc").exists()
    assert not (dest / "cursor" / "AGENTS.md").exists()


def test_skill_export_copies_nested_files_modes_and_dereferences_symlinks(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    skill = write_skill(source, "review")
    (skill / "notes").mkdir()
    (skill / "notes" / "nested.txt").write_text("nested", encoding="utf-8")
    script = skill / "run.sh"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    linked = skill / "linked.txt"
    linked.write_text("linked content", encoding="utf-8")
    (skill / "link.txt").symlink_to(linked)

    plan = plan_for(source, [harness()])
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    exported = dest / "opencode" / "skills" / "review"
    assert (exported / "SKILL.md").is_file()
    assert (exported / "notes" / "nested.txt").read_text(encoding="utf-8") == "nested"
    assert (exported / "run.sh").stat().st_mode & 0o111
    assert (exported / "link.txt").read_text(encoding="utf-8") == "linked content"
    assert not (exported / "link.txt").is_symlink()


def test_platform_filtered_skills_are_skipped(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_skill(source, "cursor-only", platforms="cursor")
    write_skill(source, "everywhere")

    plan = plan_for(source, [harness("opencode")])
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    skills = dest / "opencode" / "skills"
    assert (skills / "everywhere" / "SKILL.md").is_file()
    assert not (skills / "cursor-only").exists()


def test_file_skill_export_wraps_into_directory(tmp_path: Path) -> None:
    source = tmp_path / "source"
    file_skill = write_skill_file(source, "context-mr")

    plan = plan_for(source, [harness()])
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    exported = dest / "opencode" / "skills" / "context-mr" / "SKILL.md"
    assert exported.is_file()
    assert not exported.is_symlink()
    assert exported.read_bytes() == file_skill.read_bytes()


def test_file_skill_export_respects_platforms_and_tags(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_skill_file(source, "cursor-only", platforms="cursor")
    write_skill_file(source, "everywhere")
    write_skill_file(source, "tagged", tags="mr-diff")

    plan = plan_for(
        source,
        [harness("opencode")],
        tag_selector=compile_mod.TagSelector(exclude=("mr-diff",)),
    )
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    skills = dest / "opencode" / "skills"
    assert (skills / "everywhere" / "SKILL.md").is_file()
    assert not (skills / "cursor-only").exists()
    assert not (skills / "tagged").exists()


def test_file_skill_export_prunes_stale_wrapped_dir(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_skill_file(source, "keep")
    removed = write_skill_file(source, "remove")

    dest = tmp_path / "out"
    first = plan_for(source, [harness()])
    assert export_mod.run_export(first, dest) == 0
    assert (dest / "opencode" / "skills" / "remove" / "SKILL.md").is_file()

    removed.unlink()
    second = plan_for(source, [harness()])
    assert export_mod.run_export(second, dest) == 0
    assert (dest / "opencode" / "skills" / "keep" / "SKILL.md").is_file()
    assert not (dest / "opencode" / "skills" / "remove").exists()


def test_export_tag_selector_filters_rules_and_skills(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source, "needs-cli", "tags: [mr-diff]\nalwaysApply: true")
    write_rule(source, "plain", "alwaysApply: true")
    write_skill(source, "needs-cli-skill", tags="mr-diff")
    write_skill(source, "plain-skill")

    plan = plan_for(
        source,
        [harness()],
        tag_selector=compile_mod.TagSelector(exclude=("mr-diff",)),
    )
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    agents = dest / "opencode" / "AGENTS.md"
    text = agents.read_text(encoding="utf-8")
    assert "## plain" in text
    assert "needs-cli" not in text

    skills = dest / "opencode" / "skills"
    assert (skills / "plain-skill" / "SKILL.md").is_file()
    assert not (skills / "needs-cli-skill").exists()


def test_export_tag_selector_strict_whitelist_filters_mdc(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source, "needs-cli", "tags: [mr-diff]\nalwaysApply: true")
    write_rule(source, "plain", "alwaysApply: true")

    plan = plan_for(
        source,
        [harness("cursor", style="mdc")],
        include_skills=False,
        tag_selector=compile_mod.TagSelector(include=("mr-diff",)),
    )
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    rules_dir = dest / "cursor" / "rules"
    assert (rules_dir / "needs-cli.mdc").exists()
    assert not (rules_dir / "plain.mdc").exists()


def test_broken_symlink_fails(tmp_path: Path) -> None:
    source = tmp_path / "source"
    skill = write_skill(source, "review")
    (skill / "broken").symlink_to(tmp_path / "missing")

    with pytest.raises(ValueError, match="broken symlink"):
        plan_for(source, [harness()])


def test_directory_cycle_fails(tmp_path: Path) -> None:
    source = tmp_path / "source"
    skill = write_skill(source, "review")
    (skill / "loop").symlink_to(skill)

    with pytest.raises(ValueError, match="cycle"):
        plan_for(source, [harness()])


def test_non_empty_destination_without_manifest_requires_force(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source, "r")
    plan = plan_for(source, [harness()], include_skills=False)
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "keep.txt").write_text("keep", encoding="utf-8")

    with pytest.raises(ValueError, match="not empty"):
        export_mod.run_export(plan, dest)

    assert export_mod.run_export(plan, dest, force=True) == 0
    assert (dest / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert (dest / "opencode" / "AGENTS.md").is_file()


def test_re_export_prunes_stale_managed_paths_only(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source, "keep")
    removed_rule = write_rule(source, "remove")
    write_skill(source, "keep-skill")
    removed_skill = write_skill(source, "remove-skill")

    dest = tmp_path / "out"
    first = plan_for(source, [harness("cursor", style="mdc")])
    assert export_mod.run_export(first, dest) == 0
    (dest / "unmanaged.txt").write_text("mine", encoding="utf-8")

    removed_rule.unlink()
    (removed_skill / "SKILL.md").unlink()
    removed_skill.rmdir()

    second = plan_for(source, [harness("cursor", style="mdc")])
    assert export_mod.run_export(second, dest) == 0

    rules = dest / "cursor" / "rules"
    assert (rules / "keep.mdc").is_file()
    assert not (rules / "remove.mdc").exists()
    assert (dest / "cursor" / "skills" / "keep-skill" / "SKILL.md").is_file()
    assert not (dest / "cursor" / "skills" / "remove-skill").exists()
    assert (dest / "unmanaged.txt").read_text(encoding="utf-8") == "mine"


def test_check_reports_clean_and_changed_without_writing(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source, "r")
    plan = plan_for(source, [harness()], include_skills=False)
    dest = tmp_path / "out"

    assert export_mod.run_export(plan, dest, check=True) == 1
    assert not dest.exists()

    assert export_mod.run_export(plan, dest) == 0
    assert export_mod.run_export(plan, dest, check=True) == 0

    output = dest / "opencode" / "AGENTS.md"
    output.write_text("changed\n", encoding="utf-8")
    assert export_mod.run_export(plan, dest, check=True) == 1
    assert output.read_text(encoding="utf-8") == "changed\n"


def test_dry_run_does_not_write(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source, "r")
    plan = plan_for(source, [harness()], include_skills=False)
    dest = tmp_path / "out"

    assert export_mod.run_export(plan, dest, dry_run=True) == 0
    assert not dest.exists()


def test_manifest_rejects_unsafe_paths(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source, "r")
    plan = plan_for(source, [harness()], include_skills=False)
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    manifest = dest / export_mod.MANIFEST_NAME
    manifest.write_text(
        '{"version": 1, "dirs": [], "files": ["../escape"]}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid export path"):
        export_mod.run_export(plan, dest, check=True)


def test_import_script_replaces_managed_paths_and_keeps_unmanaged_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    write_rule(source, "r", body="# Rule\n\nexported rule")
    write_skill(source, "review")

    home = tmp_path / "home"
    target = home / ".config" / "opencode"
    target.mkdir(parents=True)
    (target / "AGENTS.md").write_text("old rules\n", encoding="utf-8")
    old_skill = target / "skills" / "old"
    old_skill.mkdir(parents=True)
    (old_skill / "SKILL.md").write_text("old skill\n", encoding="utf-8")
    (target / "keep.txt").write_text("keep\n", encoding="utf-8")

    dest = tmp_path / "out"
    plan = plan_for(source, [harness(target=target)])
    assert export_mod.run_export(plan, dest) == 0

    env = {key: value for key, value in os.environ.items() if key != "XDG_CONFIG_HOME"}
    env["HOME"] = str(home)
    subprocess.run(
        ["sh", str(dest / "import.sh"), "--yes"],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )

    assert "exported rule" in (target / "AGENTS.md").read_text(encoding="utf-8")
    assert (target / "skills" / "review" / "SKILL.md").is_file()
    assert not (target / "skills" / "old").exists()
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep\n"


def test_resolve_export_dir_uses_only_cli_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        '[export]\ndest = "from-config"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("DOTAGENTS_EXPORT_DIR", str(tmp_path / "from-env"))

    assert export_mod.resolve_export_dir(Path("snapshot"), cwd=tmp_path) == tmp_path / "snapshot"
