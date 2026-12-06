"""Configuration resolution and build orchestration."""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from pathlib import Path

from dotagents import config as config_mod
from dotagents import content as content_mod
from dotagents import harness as harness_mod
from dotagents import render as render_mod
from dotagents import sync as sync_mod
from dotagents.errors import ConfigError
from dotagents.model import (
    CompileConfig,
    HarnessConfig,
    Rule,
    Source,
    make_tag_selector,
)

logger = logging.getLogger(__name__)


def _output_dir_from_settings(
    settings: dict[str, object],
    config_dir: Path,
    *,
    cwd: Path,
    cli_output_dir: Path | None,
) -> Path:
    build_cfg = config_mod.read_section(settings, "build")
    return config_mod.pick_path(
        build_cfg.get("output_dir"),
        config_dir / "build",
        env_value=os.environ.get("DOTAGENTS_OUTPUT_DIR"),
        cli_value=cli_output_dir,
        config_base=config_dir,
        cli_base=cwd,
        setting="build output directory ([build] output_dir or DOTAGENTS_OUTPUT_DIR)",
    )


def resolve_output_dir(
    config_dir: Path,
    *,
    cwd: Path,
    cli_output_dir: Path | None = None,
) -> Path:
    """Resolve ``[build] output_dir`` without validating harness settings."""
    settings = config_mod.read_settings(config_dir)
    return _output_dir_from_settings(
        settings,
        config_dir,
        cwd=cwd,
        cli_output_dir=cli_output_dir,
    )


def resolve_harness(
    spec: harness_mod.HarnessSpec,
    output_dir: Path,
) -> HarnessConfig:
    if spec.target_dir is None:
        raise ConfigError(f"harness {spec.name!r} has no target directory")
    return HarnessConfig(
        name=spec.name,
        enabled=spec.enabled,
        target_dir=spec.target_dir,
        rule_style=spec.rule_style,
        rule_file_name=spec.rule_file_name,
        output_dir=output_dir,
    )


def load_config(
    sources: Sequence[Path],
    *,
    config_dir: Path,
    cwd: Path,
    cli_output_dir: Path | None = None,
    cli_no_skills: bool = False,
    cli_include_tags: Sequence[str] | None = None,
    cli_exclude_tags: Sequence[str] | None = None,
) -> CompileConfig:
    """Resolve configuration with documented precedence.

    Precedence (low → high): built-in defaults → ``config.toml`` → CLI flags.
    Harness definitions come from ``harnesses.toml`` plus the built-in catalog.
    """
    settings = config_mod.read_settings(config_dir)
    behavior_cfg = config_mod.read_section(settings, "behavior")
    output_dir = _output_dir_from_settings(
        settings,
        config_dir,
        cwd=cwd,
        cli_output_dir=cli_output_dir,
    )

    specs = harness_mod.read_harnesses(config_dir)
    harnesses = [resolve_harness(specs[name], output_dir) for name in sorted(specs)]

    prune_raw: object = behavior_cfg.get("prune_stale_symlinks", True)
    if not isinstance(prune_raw, bool):
        raise ConfigError("[behavior] prune_stale_symlinks must be a boolean")
    create_raw: object = behavior_cfg.get("create_target_dirs", True)
    if not isinstance(create_raw, bool):
        raise ConfigError("[behavior] create_target_dirs must be a boolean")

    return CompileConfig(
        sources=tuple(Source(path) for path in sources),
        harnesses=tuple(harnesses),
        output_dir=output_dir,
        prune_stale=prune_raw,
        create_target_dirs=create_raw,
        enable_skills=not cli_no_skills,
        tag_selector=make_tag_selector(cli_include_tags, cli_exclude_tags),
    )


def sync_single_rule(
    rules: Sequence[Rule],
    harness: HarnessConfig,
    *,
    dry_run: bool = False,
    create_dir: bool = True,
) -> bool:
    """Generate and link a single-file rule document; return True on change."""
    if harness.rule_output is None:
        raise ConfigError(f"harness {harness.name!r} does not use a single rule file")
    content = render_mod.render_agents_md(rules, harness.name)
    changed = sync_mod.write_if_changed(harness.rule_output, content, dry_run=dry_run)
    link = harness.target_dir / harness.rule_file_name
    if sync_mod.sync_single_link(
        link,
        harness.rule_output,
        dry_run=dry_run,
        create_dir=create_dir,
    ):
        changed = True
    return changed


def source_inventory(
    paths: Sequence[Path],
) -> list[tuple[Path, bool, list[str], list[str]]]:
    """Return ``(path, exists, rule slugs, skill names)`` for source listing."""
    inventory: list[tuple[Path, bool, list[str], list[str]]] = []
    for path in paths:
        slugs, names = content_mod.scan_source_names(Source(path))
        inventory.append((path, path.is_dir(), slugs, names))
    return inventory


def duplicate_source_names(paths: Sequence[Path]) -> list[str]:
    """Report duplicate rule/skill names across the given source paths."""
    return content_mod.find_duplicate_names([Source(path) for path in paths])


def prune_harness(
    spec: harness_mod.HarnessSpec,
    *,
    config_dir: Path,
    cwd: Path,
) -> int:
    output_dir = resolve_output_dir(config_dir, cwd=cwd)
    return sync_mod.prune_harness_artifacts(resolve_harness(spec, output_dir))


def run(config: CompileConfig, *, check: bool = False, dry_run: bool = False) -> int:
    """Execute generation + symlink sync. Returns process exit code."""
    effective_dry = dry_run or check
    rules, skills = content_mod.load_selected_content(
        config.sources,
        include_skills=config.enable_skills,
        tag_selector=config.tag_selector,
    )
    logger.info(
        "loaded %d rule(s), %d skill(s)",
        len(rules),
        len(skills),
    )

    if config.enable_skills:
        skills, materialized_changed = sync_mod.materialize_file_skills(
            skills, config.output_dir, dry_run=effective_dry
        )
    else:
        materialized_changed = False

    changed = materialized_changed

    for harness in config.harnesses:
        if not harness.enabled:
            logger.info("skipped %s (disabled)", harness.name)
            if sync_mod.prune_harness_artifacts(harness, dry_run=effective_dry):
                changed = True
            continue

        if harness.rule_style == "mdc":
            created, _, pruned = sync_mod.sync_mdc_rule_links(
                rules,
                harness,
                dry_run=effective_dry,
                prune_stale=config.prune_stale,
                create_dir=config.create_target_dirs,
            )
            if created or pruned:
                changed = True
        elif sync_single_rule(
            rules,
            harness,
            dry_run=effective_dry,
            create_dir=config.create_target_dirs,
        ):
            changed = True

        if not config.enable_skills:
            logger.info("skipped %s skills (--no-skills)", harness.name)
            continue
        created, _, pruned = sync_mod.sync_skill_links(
            skills,
            harness.skills_dir,
            harness_name=harness.name,
            dry_run=effective_dry,
            prune_stale=config.prune_stale,
            create_dir=config.create_target_dirs,
        )
        if created or pruned:
            changed = True

    if check and changed:
        return 1
    return 0
