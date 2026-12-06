"""Command-line entry point for dotagents."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from dotagents import compile as compile_mod
from dotagents import completion as completion_mod
from dotagents import config as config_mod
from dotagents import export as export_mod
from dotagents import harness as harness_mod

logger = logging.getLogger("dotagents")


class SplitAppendAction(argparse.Action):
    """Append values, also splitting each occurrence on commas."""

    def __call__(self, parser, namespace, values, option_string=None):
        items = getattr(namespace, self.dest, None)
        if items is None:
            items = []
        for part in values.split(","):
            part = part.strip()
            if part:
                items.append(part)
        setattr(namespace, self.dest, items)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dotagents",
        description=(
            "Manage agent rules and skills from one or more content sources. "
            "A source is a directory containing rules/ and/or skills/."
        ),
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="override the config directory (default: XDG config/dotagents)",
    )
    parser.add_argument(
        "--print-completion",
        choices=["bash", "zsh"],
        default=None,
        help="Print shell completion script and exit.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    source = subparsers.add_parser("source", help="manage content sources")
    source_sub = source.add_subparsers(dest="source_command", required=True)

    add = source_sub.add_parser("add", help="register a content source")
    add.add_argument("path", type=Path, help="source directory to add")

    remove = source_sub.add_parser("remove", help="unregister a content source")
    remove.add_argument("path", type=Path, help="source directory to remove")

    source_sub.add_parser("list", help="list registered sources")

    harness = subparsers.add_parser("harness", help="manage harnesses")
    harness_sub = harness.add_subparsers(dest="harness_command", required=True)

    harness_sub.add_parser("list", help="list built-in and custom harnesses")

    enable = harness_sub.add_parser("enable", help="enable a harness")
    enable.add_argument("name", help="harness name")

    disable = harness_sub.add_parser("disable", help="disable a harness")
    disable.add_argument("name", help="harness name")

    add_harness = harness_sub.add_parser("add", help="declare a custom harness")
    add_harness.add_argument("name", nargs="?", default=None)
    add_harness.add_argument("--target-dir", type=Path, default=None)
    add_harness.add_argument("--rule-style", choices=("mdc", "single"), default=None)
    add_harness.add_argument("--rule-file-name", default=None)

    remove_harness = harness_sub.add_parser("remove", help="remove a custom harness")
    remove_harness.add_argument("name", help="harness name")

    build = subparsers.add_parser("build", help="generate rule files and symlinks")
    build.add_argument(
        "--source",
        type=Path,
        action="append",
        default=None,
        help="use this source for this run instead of the registered sources (repeatable)",
    )
    build.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="generated-rule cache (default: config/dotagents/build); "
        "use 'dotagents export DIR' for portable output",
    )
    build.add_argument("--no-skills", action="store_true", help="skip skills symlink management")
    build.add_argument(
        "--include-tags",
        action=SplitAppendAction,
        default=None,
        metavar="TAG",
        help="only include content tagged with this tag (repeatable, comma-separated); untagged content is excluded",
    )
    build.add_argument(
        "--exclude-tags",
        action=SplitAppendAction,
        default=None,
        metavar="TAG",
        help="exclude content tagged with this tag (repeatable, comma-separated)",
    )
    build.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if generated files would change (no writes)",
    )
    build.add_argument(
        "--dry-run",
        action="store_true",
        help="log actions without touching the filesystem",
    )
    build.add_argument("-v", "--verbose", action="store_true")

    export = subparsers.add_parser(
        "export",
        help="export a portable regular-file snapshot for another machine",
    )
    export.add_argument(
        "dest",
        type=Path,
        metavar="DIR",
        help="destination directory",
    )
    selection = export.add_mutually_exclusive_group()
    selection.add_argument(
        "--harness",
        action=SplitAppendAction,
        default=None,
        metavar="NAME",
        help="export this harness (repeatable, comma-separated); includes disabled harnesses",
    )
    selection.add_argument(
        "--all",
        action="store_true",
        help="export every configured harness, including disabled ones",
    )
    export.add_argument(
        "--source",
        type=Path,
        action="append",
        default=None,
        help="use this source for this run instead of the registered sources (repeatable)",
    )
    export.add_argument("--no-skills", action="store_true", help="export rules only")
    export.add_argument(
        "--include-tags",
        action=SplitAppendAction,
        default=None,
        metavar="TAG",
        help="only include content tagged with this tag (repeatable, comma-separated); untagged content is excluded",
    )
    export.add_argument(
        "--exclude-tags",
        action=SplitAppendAction,
        default=None,
        metavar="TAG",
        help="exclude content tagged with this tag (repeatable, comma-separated)",
    )
    mode = export.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if the destination is missing or out of date (no writes)",
    )
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="log actions without touching the filesystem",
    )
    export.add_argument(
        "--force",
        action="store_true",
        help="allow a non-empty destination without an export manifest",
    )
    export.add_argument("-v", "--verbose", action="store_true")

    completion = subparsers.add_parser("completion", help="Install or remove shell completion")
    completion_sub = completion.add_subparsers(dest="completion_command", required=False)
    completion_install = completion_sub.add_parser(
        "install",
        help="Append dotagents completion to your shell rc file",
    )
    completion_install.add_argument(
        "--shell",
        dest="shells",
        action="append",
        choices=["bash", "zsh"],
        default=None,
        help="Shell to configure (repeatable; default: current $SHELL).",
    )
    completion_install.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would change without writing.",
    )
    completion_uninstall = completion_sub.add_parser(
        "uninstall", help="Remove the managed completion block again"
    )
    completion_uninstall.add_argument(
        "--shell",
        dest="shells",
        action="append",
        choices=["bash", "zsh"],
        default=None,
        help="Shell to clean (repeatable; default: current $SHELL).",
    )
    completion_sub.add_parser("status", help="Show completion install state per shell")
    return parser


def _prompt(label: str, default: str | None = None) -> str:
    while True:
        suffix = f" [{default}]" if default else ""
        raw = input(f"{label}{suffix}: ").strip()
        if raw:
            return raw
        if default is not None:
            return default
        logger.error("%s is required", label)


def _prompt_bool(label: str, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        raw = input(f"{label} [{hint}]: ").strip().lower()
        if not raw:
            return default
        if raw in {"y", "yes"}:
            return True
        if raw in {"n", "no"}:
            return False
        logger.error("please answer y or n")


def _cmd_source_add(args: argparse.Namespace, config_dir: Path) -> int:
    source = config_mod.add_source(config_dir, args.path)
    if not (source / "rules").is_dir() and not (source / "skills").is_dir():
        logger.warning("source has neither rules/ nor skills/: %s", source)
    sources = [compile_mod.Source(path) for path in config_mod.read_sources(config_dir)]
    for report in compile_mod.find_duplicate_names(sources):
        logger.warning(report)
    logger.info("added source %s", source)
    return 0


def _cmd_source_remove(args: argparse.Namespace, config_dir: Path) -> int:
    source = config_mod.remove_source(config_dir, args.path)
    logger.info("removed source %s; run 'dotagents build' to prune links", source)
    return 0


def _cmd_source_list(args: argparse.Namespace, config_dir: Path) -> int:
    _ = args
    paths = config_mod.read_sources(config_dir)
    if not paths:
        print("No sources registered. Run 'dotagents source add <path>'.")
        return 0
    sources = [compile_mod.Source(path) for path in paths]
    for source in sources:
        status = "ok" if source.path.is_dir() else "missing"
        rules, skills = compile_mod.scan_source_names(source)
        print(f"{source.path} ({status}, {len(rules)} rule(s), {len(skills)} skill(s))")
    duplicates = compile_mod.find_duplicate_names(sources)
    if duplicates:
        print()
        print("Duplicates:")
        for report in duplicates:
            print(f"  {report}")
    return 0


def _cmd_harness_list(args: argparse.Namespace, config_dir: Path) -> int:
    _ = args
    specs = harness_mod.read_harnesses(config_dir)
    if not specs:
        print("No harnesses configured.")
        return 0
    rows: list[tuple[str, ...]] = [
        ("NAME", "STATUS", "SOURCE", "TARGET", "RULE STYLE", "RULE FILE")
    ]
    for name in sorted(specs):
        spec = specs[name]
        rows.append(
            (
                name,
                "enabled" if spec.enabled else "disabled",
                "builtin" if name in harness_mod.BUILTIN_HARNESSES else "custom",
                str(spec.target_dir) if spec.target_dir is not None else "-",
                spec.rule_style,
                spec.rule_file_name if spec.rule_style == "single" else "-",
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for row in rows:
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip())
    return 0


def _cmd_harness_enable(args: argparse.Namespace, config_dir: Path) -> int:
    harness_mod.set_enabled(config_dir, args.name, True)
    logger.info("enabled harness %s", args.name)
    return 0


def _cmd_harness_disable(args: argparse.Namespace, config_dir: Path) -> int:
    harness_mod.set_enabled(config_dir, args.name, False)
    _prune_harness(args.name, config_dir)
    logger.info("disabled harness %s", args.name)
    return 0


def _cmd_harness_add(args: argparse.Namespace, config_dir: Path) -> int:
    name = args.name
    while name is None:
        try:
            name = _prompt("Harness name")
            harness_mod.validate_name(name)
        except ValueError as exc:
            logger.error("%s", exc)
            name = None

    target = args.target_dir
    if target is None:
        target = Path(_prompt("Target folder", f"~/.{name}"))
    resolved_target = config_mod.resolve_path(target, Path.cwd())

    if args.rule_style is None:
        rule_style: harness_mod.RuleStyle = (
            "mdc" if _prompt_bool("Supports .mdc rules?", False) else "single"
        )
    else:
        rule_style = cast("harness_mod.RuleStyle", args.rule_style)

    rule_file_name = args.rule_file_name
    if rule_file_name is None:
        if rule_style == "single":
            rule_file_name = _prompt("Rule file name", "AGENTS.md")
        else:
            rule_file_name = "AGENTS.md"

    spec = harness_mod.HarnessSpec(
        name=name,
        target_dir=resolved_target,
        rule_style=rule_style,
        rule_file_name=rule_file_name,
    )
    harness_mod.add_harness(config_dir, spec)
    logger.info("added harness %s", name)
    return 0


def _cmd_harness_remove(args: argparse.Namespace, config_dir: Path) -> int:
    if args.name in harness_mod.BUILTIN_HARNESSES:
        raise config_mod.ConfigError(
            f"{args.name!r} is a built-in harness; disable it instead of removing it"
        )
    _prune_harness(args.name, config_dir)
    harness_mod.remove_harness(config_dir, args.name)
    logger.info("removed harness %s", args.name)
    return 0


def _prune_harness(name: str, config_dir: Path) -> None:
    cwd = Path.cwd()
    spec = harness_mod.read_harnesses(config_dir).get(name)
    if spec is None:
        return
    output_dir = compile_mod.resolve_output_dir(config_dir, cwd=cwd)
    harness = compile_mod.resolve_harness(spec, output_dir)
    sources = config_mod.read_sources(config_dir)
    if not sources and ((cwd / "rules").is_dir() or (cwd / "skills").is_dir()):
        sources = [cwd]
    existing = [compile_mod.Source(path) for path in sources if path.is_dir()]
    compile_mod.prune_harness_artifacts(harness, existing, output_dir)


def _resolve_sources(args: argparse.Namespace, config_dir: Path, cwd: Path) -> list[Path]:
    if args.source:
        return [config_mod.resolve_path(path, cwd) for path in args.source]
    sources = config_mod.read_sources(config_dir)
    if sources:
        return sources
    if (cwd / "rules").is_dir() or (cwd / "skills").is_dir():
        logger.info("no sources registered; using current directory: %s", cwd)
        return [cwd]
    raise config_mod.ConfigError("no sources registered; run 'dotagents source add <path>'")


def _select_harnesses(
    specs: dict[str, harness_mod.HarnessSpec],
    names: Sequence[str] | None,
    *,
    include_all: bool,
) -> list[str]:
    if names:
        unknown = sorted(set(names) - set(specs))
        if unknown:
            raise config_mod.ConfigError(f"unknown harness(es): {', '.join(unknown)}")
        return sorted(set(names))
    if include_all:
        return sorted(specs)
    enabled = sorted(name for name, spec in specs.items() if spec.enabled)
    if not enabled:
        raise config_mod.ConfigError("no enabled harnesses; use --harness NAME or --all")
    return enabled


def _validate_export_dest(dest: Path, sources: Sequence[Path]) -> None:
    dest_resolved = dest.resolve(strict=False)
    for source in sources:
        for managed in (source / "rules", source / "skills"):
            managed_resolved = managed.resolve(strict=False)
            try:
                dest_resolved.relative_to(managed_resolved)
            except ValueError:
                continue
            raise config_mod.ConfigError(
                f"destination must not be inside a source rules/ or skills/ directory: {dest}"
            )


def _cmd_build(args: argparse.Namespace, config_dir: Path) -> int:
    cwd = Path.cwd()
    sources = _resolve_sources(args, config_dir, cwd)
    config = compile_mod.load_config(
        sources,
        config_dir=config_dir,
        cwd=cwd,
        cli_output_dir=args.output_dir,
        cli_no_skills=args.no_skills,
        cli_include_tags=args.include_tags,
        cli_exclude_tags=args.exclude_tags,
    )
    return compile_mod.run(config, check=args.check, dry_run=args.dry_run)


def _cmd_export(args: argparse.Namespace, config_dir: Path) -> int:
    cwd = Path.cwd()
    source_paths = _resolve_sources(args, config_dir, cwd)
    specs = harness_mod.read_harnesses(config_dir)
    names = _select_harnesses(specs, args.harness, include_all=args.all)

    dest = export_mod.resolve_export_dir(args.dest, cwd=cwd)
    _validate_export_dest(dest, source_paths)

    harnesses = tuple(
        export_mod.ExportHarness(
            name=name,
            rule_style=specs[name].rule_style,
            rule_file_name=specs[name].rule_file_name,
            target_dir=specs[name].target_dir,
        )
        for name in names
    )
    plan = export_mod.build_export_plan(
        [compile_mod.Source(path) for path in source_paths],
        harnesses,
        include_skills=not args.no_skills,
        tag_selector=compile_mod.make_tag_selector(args.include_tags, args.exclude_tags),
    )
    return export_mod.run_export(
        plan,
        dest,
        check=args.check,
        dry_run=args.dry_run,
        force=args.force,
    )


def _resolve_shells(shells: Sequence[str] | None) -> list[str] | None:
    """Deduplicated shells, or the current ``$SHELL``; None (+stderr) if unknown."""
    if shells:
        resolved: list[str] = []
        for shell in shells:
            if shell not in resolved:
                resolved.append(shell)
        return resolved
    detected = completion_mod.detect_shell()
    if detected is None:
        print(
            "error: cannot detect shell from $SHELL — pass --shell bash|zsh",
            file=sys.stderr,
        )
        return None
    return [detected]


def _cmd_completion_install(args: argparse.Namespace, config_dir: Path) -> int:
    resolved = _resolve_shells(args.shells)
    if resolved is None:
        return 2
    return completion_mod.install_completion(resolved, dry_run=args.dry_run)


def _cmd_completion_uninstall(args: argparse.Namespace, config_dir: Path) -> int:
    resolved = _resolve_shells(args.shells)
    if resolved is None:
        return 2
    return completion_mod.uninstall_completion(resolved)


def main(argv: Sequence[str] | None = None) -> int:
    completed = completion_mod.handle_print_completion(argv)
    if completed is not None:
        return completed
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if getattr(args, "verbose", False) else logging.INFO,
        format="%(levelname)s %(message)s",
    )
    config_dir = (args.config_dir or config_mod.default_config_dir()).expanduser()
    config_dir = config_dir.resolve(strict=False)
    try:
        if args.command == "source":
            if args.source_command == "add":
                return _cmd_source_add(args, config_dir)
            if args.source_command == "remove":
                return _cmd_source_remove(args, config_dir)
            if args.source_command == "list":
                return _cmd_source_list(args, config_dir)
            raise config_mod.ConfigError(f"unknown source command: {args.source_command}")
        if args.command == "harness":
            if args.harness_command == "list":
                return _cmd_harness_list(args, config_dir)
            if args.harness_command == "enable":
                return _cmd_harness_enable(args, config_dir)
            if args.harness_command == "disable":
                return _cmd_harness_disable(args, config_dir)
            if args.harness_command == "add":
                return _cmd_harness_add(args, config_dir)
            if args.harness_command == "remove":
                return _cmd_harness_remove(args, config_dir)
            raise config_mod.ConfigError(f"unknown harness command: {args.harness_command}")
        if args.command == "build":
            return _cmd_build(args, config_dir)
        if args.command == "export":
            return _cmd_export(args, config_dir)
        if args.command == "completion":
            if args.completion_command == "install":
                return _cmd_completion_install(args, config_dir)
            if args.completion_command == "uninstall":
                return _cmd_completion_uninstall(args, config_dir)
            return completion_mod.completion_status()
        raise config_mod.ConfigError(f"unknown command: {args.command}")
    except ValueError as exc:
        logger.error("error: %s", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
