"""Tests for dotagents.export."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

import dotagents.export as export_mod
from dotagents import harness as harness_mod
from tests.support.content import (
    make_export_harness,
    write_rule,
    write_skill,
    write_skill_file,
)


def plan_for(
    source: Path,
    harnesses: list[harness_mod.HarnessSpec],
    *,
    include_skills: bool = True,
    include_tags: Sequence[str] | None = None,
    exclude_tags: Sequence[str] | None = None,
) -> export_mod.ExportPlan:
    return export_mod.build_export_plan(
        [source],
        harnesses,
        include_skills=include_skills,
        include_tags=include_tags,
        exclude_tags=exclude_tags,
    )


def test_single_export_is_regular_file_and_inlines_lazy_rules(tmp_path: Path) -> None:
    source = tmp_path / "source"
    rule_path = write_rule(
        source / "rules",
        "lazy",
        "alwaysApply: false\ndescription: lazy rule",
        "# Lazy\n\nlazy body",
    )

    plan = plan_for(source, [make_export_harness()], include_skills=False)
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
    cursor_rule = write_rule(source / "rules", "cursor", "platforms: [cursor]")
    write_rule(source / "rules", "other", "platforms: [opencode]")
    universal = write_rule(source / "rules", "universal")

    plan = plan_for(source, [make_export_harness("cursor", style="mdc")], include_skills=False)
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
    skill = write_skill(source / "skills", "review")
    (skill / "notes").mkdir()
    (skill / "notes" / "nested.txt").write_text("nested", encoding="utf-8")
    script = skill / "run.sh"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    linked = skill / "linked.txt"
    linked.write_text("linked content", encoding="utf-8")
    (skill / "link.txt").symlink_to(linked)

    plan = plan_for(source, [make_export_harness()])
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
    write_skill(
        source / "skills",
        "cursor-only",
        "name: cursor-only\ndescription: cursor-only skill\nplatforms: [cursor]",
    )
    write_skill(source / "skills", "everywhere")

    plan = plan_for(source, [make_export_harness("opencode")])
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    skills = dest / "opencode" / "skills"
    assert (skills / "everywhere" / "SKILL.md").is_file()
    assert not (skills / "cursor-only").exists()


def test_file_skill_export_wraps_into_directory(tmp_path: Path) -> None:
    source = tmp_path / "source"
    file_skill = write_skill_file(source / "skills", "context-mr")

    plan = plan_for(source, [make_export_harness()])
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    exported = dest / "opencode" / "skills" / "context-mr" / "SKILL.md"
    assert exported.is_file()
    assert not exported.is_symlink()
    assert exported.read_bytes() == file_skill.read_bytes()


def test_file_skill_export_respects_platforms_and_tags(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_skill_file(
        source / "skills",
        "cursor-only",
        "description: cursor-only skill\nplatforms: [cursor]",
    )
    write_skill_file(source / "skills", "everywhere")
    write_skill_file(
        source / "skills",
        "tagged",
        "description: tagged skill\ntags: [mr-diff]",
    )

    plan = plan_for(
        source,
        [make_export_harness("opencode")],
        exclude_tags=("mr-diff",),
    )
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    skills = dest / "opencode" / "skills"
    assert (skills / "everywhere" / "SKILL.md").is_file()
    assert not (skills / "cursor-only").exists()
    assert not (skills / "tagged").exists()


def test_file_skill_export_prunes_stale_wrapped_dir(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_skill_file(source / "skills", "keep")
    removed = write_skill_file(source / "skills", "remove")

    dest = tmp_path / "out"
    first = plan_for(source, [make_export_harness()])
    assert export_mod.run_export(first, dest) == 0
    assert (dest / "opencode" / "skills" / "remove" / "SKILL.md").is_file()

    removed.unlink()
    second = plan_for(source, [make_export_harness()])
    assert export_mod.run_export(second, dest) == 0
    assert (dest / "opencode" / "skills" / "keep" / "SKILL.md").is_file()
    assert not (dest / "opencode" / "skills" / "remove").exists()


def test_export_tag_selector_filters_rules_and_skills(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source / "rules", "needs-cli", "tags: [mr-diff]\nalwaysApply: true")
    write_rule(source / "rules", "plain", "alwaysApply: true")
    write_skill(
        source / "skills",
        "needs-cli-skill",
        "name: needs-cli-skill\ndescription: needs-cli-skill skill\ntags: [mr-diff]",
    )
    write_skill(source / "skills", "plain-skill")

    plan = plan_for(
        source,
        [make_export_harness()],
        exclude_tags=("mr-diff",),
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
    write_rule(source / "rules", "needs-cli", "tags: [mr-diff]\nalwaysApply: true")
    write_rule(source / "rules", "plain", "alwaysApply: true")

    plan = plan_for(
        source,
        [make_export_harness("cursor", style="mdc")],
        include_skills=False,
        include_tags=("mr-diff",),
    )
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0

    rules_dir = dest / "cursor" / "rules"
    assert (rules_dir / "needs-cli.mdc").exists()
    assert not (rules_dir / "plain.mdc").exists()


def test_broken_symlink_fails(tmp_path: Path) -> None:
    source = tmp_path / "source"
    skill = write_skill(source / "skills", "review")
    (skill / "broken").symlink_to(tmp_path / "missing")

    with pytest.raises(ValueError, match="broken symlink"):
        plan_for(source, [make_export_harness()])


def test_directory_cycle_fails(tmp_path: Path) -> None:
    source = tmp_path / "source"
    skill = write_skill(source / "skills", "review")
    (skill / "loop").symlink_to(skill)

    with pytest.raises(ValueError, match="cycle"):
        plan_for(source, [make_export_harness()])


def test_non_empty_destination_without_manifest_requires_force(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source / "rules", "r")
    plan = plan_for(source, [make_export_harness()], include_skills=False)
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
    write_rule(source / "rules", "keep")
    removed_rule = write_rule(source / "rules", "remove")
    write_skill(source / "skills", "keep-skill")
    removed_skill = write_skill(source / "skills", "remove-skill")

    dest = tmp_path / "out"
    first = plan_for(source, [make_export_harness("cursor", style="mdc")])
    assert export_mod.run_export(first, dest) == 0
    (dest / "unmanaged.txt").write_text("mine", encoding="utf-8")

    removed_rule.unlink()
    (removed_skill / "SKILL.md").unlink()
    removed_skill.rmdir()

    second = plan_for(source, [make_export_harness("cursor", style="mdc")])
    assert export_mod.run_export(second, dest) == 0

    rules = dest / "cursor" / "rules"
    assert (rules / "keep.mdc").is_file()
    assert not (rules / "remove.mdc").exists()
    assert (dest / "cursor" / "skills" / "keep-skill" / "SKILL.md").is_file()
    assert not (dest / "cursor" / "skills" / "remove-skill").exists()
    assert (dest / "unmanaged.txt").read_text(encoding="utf-8") == "mine"


def test_check_reports_clean_and_changed_without_writing(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source / "rules", "r")
    plan = plan_for(source, [make_export_harness()], include_skills=False)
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
    write_rule(source / "rules", "r")
    plan = plan_for(source, [make_export_harness()], include_skills=False)
    dest = tmp_path / "out"

    assert export_mod.run_export(plan, dest, dry_run=True) == 0
    assert not dest.exists()


def test_export_rejects_symlinked_destination_root(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source / "rules", "r")
    plan = plan_for(source, [make_export_harness()], include_skills=False)
    real = tmp_path / "real"
    real.mkdir()
    dest = tmp_path / "link"
    dest.symlink_to(real, target_is_directory=True)

    with pytest.raises(ValueError, match="must not be a symlink"):
        export_mod.run_export(plan, dest)


def test_manifest_rejects_duplicate_and_overlapping_entries(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source / "rules", "r")
    plan = plan_for(source, [make_export_harness()], include_skills=False)
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0
    manifest = dest / export_mod.MANIFEST_NAME

    manifest.write_text(
        '{"version": 1, "dirs": [], "files": ["a", "a"]}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate file entries"):
        export_mod.run_export(plan, dest, check=True)

    manifest.write_text(
        '{"version": 1, "dirs": ["a/b"], "files": ["a"]}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="both a file and a parent path"):
        export_mod.run_export(plan, dest, check=True)


def test_manifest_rejects_file_directory_overlap(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source / "rules", "r")
    plan = plan_for(source, [make_export_harness()], include_skills=False)
    dest = tmp_path / "out"
    assert export_mod.run_export(plan, dest) == 0
    manifest = dest / export_mod.MANIFEST_NAME
    manifest.write_text(
        '{"version": 1, "dirs": ["a"], "files": ["a"]}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="both file and directory"):
        export_mod.run_export(plan, dest, check=True)


def test_manifest_rejects_unsafe_paths(tmp_path: Path) -> None:
    source = tmp_path / "source"
    write_rule(source / "rules", "r")
    plan = plan_for(source, [make_export_harness()], include_skills=False)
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
    write_rule(source / "rules", "r", body="# Rule\n\nexported rule")
    write_skill(source / "skills", "review")

    home = tmp_path / "home"
    target = home / ".config" / "opencode"
    target.mkdir(parents=True)
    (target / "AGENTS.md").write_text("old rules\n", encoding="utf-8")
    old_skill = target / "skills" / "old"
    old_skill.mkdir(parents=True)
    (old_skill / "SKILL.md").write_text("old skill\n", encoding="utf-8")
    (target / "keep.txt").write_text("keep\n", encoding="utf-8")

    dest = tmp_path / "out"
    plan = plan_for(source, [make_export_harness(target=target)])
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
