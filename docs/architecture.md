# Architecture

dotagents is a small Python package. This document describes the current module
boundaries and the dependency rules enforced by `tests/test_architecture.py`.

## Module map

| Module | Responsibility |
|---|---|
| `errors.py` | `DotagentsError(ValueError)` and its `ConfigError`, `ContentError`, `ExportError`, and `CompletionError` subclasses. |
| `config.py` | Config directory, source registry, `config.toml`, TOML reading, path resolution, and `safe_resolve`. |
| `harness.py` | `HarnessSpec`, the built-in harness catalog, and `harnesses.toml` read/write/validation. |
| `model.py` | Frozen dataclasses (`Rule`, `Skill`, `Source`, `HarnessConfig`, `CompileConfig`), tag selection, and the shared `applies_to` check. |
| `frontmatter.py` | YAML frontmatter splitting and primitive string-list normalization. |
| `content.py` | Parsing `.mdc` and skill files, skill discovery, duplicate detection, and the shared load/tag-selection pipeline. |
| `render.py` | Rule-document rendering: heading demotion, advertising blocks, always blocks. |
| `sync.py` | Filesystem mutation: writes, symlinks, file-skill materialization, and pruning. |
| `build.py` | Build configuration resolution, orchestration, single-rule rendering, and source inventory helpers used by the CLI. |
| `export.py` | Portable export planning, import script/README rendering, manifest handling, apply, and check. |
| `completion.py` | Bash/zsh completion data and rc-file installation. |
| `cli.py` | Argument parser and dispatch only. |

## Dependency direction

```text
cli          -> config, harness, build, export, completion, errors
build        -> config, harness, content, render, sync, model, errors
export       -> config, harness, content, render, model, errors
content      -> config, frontmatter, model, errors
frontmatter  -> harness, errors
render       -> model
sync         -> config, model, errors
model        -> harness, errors
harness      -> config, errors
config       -> errors
completion   -> errors
```

Rules:

- No cycles.
- `sync` must not import `content` or `render`.
- `export` must not import `sync`.
- Do not import private names (`_foo`) across modules.
- `compile.py` no longer exists. New build code belongs in `build.py`; new
  filesystem mutation belongs in `sync.py`.

## Guardrails

- `tests/test_architecture.py` checks dependency direction, cross-module private
  imports, and that the following stay in one module:
  - `tomllib.load` in `config.py`,
  - `yaml.safe_load` and the frontmatter regex in `frontmatter.py`,
  - `Path.symlink_to` in `sync.py`,
  - `Path.absolute()` in `config.py`,
  - tag selection and its warnings in `content.load_selected_content`.
- `scripts/check_duplication.py` fails on repeated 8-line code blocks in
  `src/`.
- `ruff` runs the `C90` (mccabe) rules with `max-complexity = 12`.
- Source modules must stay under 500 lines. `cli.py` and `export.py` are
  allowlisted until their next focused split.

## Managed paths

For an enabled harness, dotagents owns symlinks in `<target>/rules/` and
`<target>/skills/`. Unexpected symlinks there are pruned; regular files and
directories are never touched. The `<output_dir>/skills/` tree is a managed
cache for `*.skill.md` materialization, and generated skill directories are
pruned when their source disappears.
