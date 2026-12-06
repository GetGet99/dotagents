# AGENTS.md

Repo-local brief for coding agents. Read this before changing code. It condenses
the current design docs into the decisions and constraints that are easy to break.
If this file and the code disagree, verify against the tests, then update this file
and the relevant doc.

## Project

`dotagents` manages agent rules and skills from one or more content sources and
delivers them to harnesses (Cursor, OpenCode, Codex, and custom harnesses).

- `dotagents build` installs for the current machine using symlinks.
- `dotagents export` writes a portable snapshot of regular files.

Do not conflate the two. `export` is deliberately a separate command, not a build
flag.

## Source of truth

| Document | Use it for |
|---|---|
| `docs/architecture.md` | Module map, dependency direction, guardrails, managed paths. |
| `docs/portable-export.md` | Export design constraints and manifest/check behavior. |
| `README.md` | User-facing CLI behavior, configuration, output layout, development commands. |
| `tests/test_architecture.py` | Enforced dependency and forbidden-API rules. |
| `scripts/check_duplication.py` | Duplicate-code guardrail. |
| `pyproject.toml` | Ruff/mypy/complexity configuration. |

## Non-negotiables

- No public CLI changes (flags, defaults, exit codes) unless the task explicitly
  asks.
- No changes to rule/skill file formats or generated output formats unless asked.
- No new runtime dependencies. Dev-only tooling is allowed.
- Do not rewrite user-facing `build` or `export` semantics.
- One implementation per concern. Do not reintroduce copies of path resolution,
  TOML reading, frontmatter splitting, string-list normalization, platform
  applicability, tag selection, symlink syncing, or pruning.
- Do not stage or unstage git changes unless asked.
- Do not run a write build against the user's real harness directories unless
  asked. `./compile.sh` without `--check` mutates the local config targets. Use
  `--check`, a temporary `DOTAGENTS_CONFIG_DIR`, or the test suite instead.
- Keep code comments to a minimum. The code and tests are the source of truth.

## Architecture

### Module map

| Module | Responsibility |
|---|---|
| `errors.py` | `DotagentsError(ValueError)` and `ConfigError`, `ContentError`, `ExportError`, `CompletionError`. |
| `config.py` | Config directory, source registry, `config.toml`, TOML reading, path resolution, `safe_resolve`. |
| `harness.py` | `HarnessSpec`, built-in catalog, `harnesses.toml` read/write/validation. |
| `model.py` | Frozen dataclasses (`Rule`, `Skill`, `Source`, `HarnessConfig`, `CompileConfig`), tag selection, `applies_to`. |
| `frontmatter.py` | YAML frontmatter splitting and primitive string-list normalization. |
| `content.py` | Parsing `.mdc` and skill files, discovery, duplicate detection, shared load/tag-selection pipeline. |
| `render.py` | Rule-document rendering: heading demotion, advertising blocks, always blocks. |
| `sync.py` | Filesystem mutation: writes, symlinks, file-skill materialization, pruning. |
| `build.py` | Build configuration resolution, orchestration, single-rule rendering, source inventory helpers. |
| `export.py` | Portable export planning, import script/README rendering, manifest, apply, check. |
| `completion.py` | Bash/zsh completion data and rc-file installation. |
| `cli.py` | Argument parser and dispatch only. |

`compile.py` no longer exists. New build code belongs in `build.py`; new
filesystem mutation belongs in `sync.py`.

### Dependency direction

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

- No cycles.
- `sync` must not import `content` or `render`.
- `export` must not import `sync`.
- Do not import private names (`_foo`) across modules.
- `cli` dispatches; it must not parse content or mutate the filesystem directly.

### Where changes belong

- Parsing or discovery changes: `content.py` / `frontmatter.py`.
- Rendering changes: `render.py`.
- Filesystem writes, links, or pruning: `sync.py`.
- Build orchestration/config: `build.py` and `config.py`.
- Portable snapshot behavior: `export.py`.
- CLI flags and dispatch: `cli.py`.
- Shared exceptions: `errors.py`.

Use `logging.getLogger(__name__)` in modules. Expected failures should derive from
`DotagentsError`; `cli.main` maps them to exit code 2.

## Build and managed-path ownership

For an enabled harness, dotagents owns the symlinks in `<target>/rules/` and
`<target>/skills/`:

- Unexpected symlinks in those directories are pruned.
- Regular files and directories are never touched.
- Disabled harnesses are pruned through the same policy.

`<output_dir>/skills/` is a managed cache for `*.skill.md` materialization.
Generated skill directories are pruned when their source disappears. The cache is
identified heuristically: a directory that is empty or contains only `SKILL.md`.
Document this limitation rather than adding persisted state without a task asking
for it.

## Export constraints

`export` produces a self-contained tree of regular files for a machine without
dotagents or the source checkout.

1. Write regular files, never symlinks. Dereference symlinks inside skill trees;
   fail on broken symlinks, directory cycles, and special files.
2. Single-style harnesses inline every applicable rule so no source paths leak.
3. `mdc` harnesses copy rule files to `<harness>/rules/<slug>.mdc`, preserving
   bytes and frontmatter.
4. Skills are copied to `<harness>/skills/<name>/`, with the same platform/tag
   filtering as `build`.
5. Do not write `autogen-<name>.md` into an export. The final rule file is the
   artifact.
6. `import.sh` must not require dotagents; it accepts `--yes`.
7. Only dotagents-generated references are made portable. Absolute paths inside
   user-authored bodies are not rewritten.

The destination manifest is deterministic and contains sorted dirs/files with no
timestamps or machine paths. `--check` compares bytes and modes without writing;
re-export prunes only manifest-managed paths. Export rejects a symlinked
destination root, refuses to traverse symlinks, validates every path as relative,
and rejects duplicate or file/directory-overlapping manifest entries before
deleting anything.

## Configuration

- Sources are registered at `${XDG_CONFIG_HOME:-~/.config}/dotagents/sources`, one
  absolute path per line. `DOTAGENTS_CONFIG_DIR` overrides the config directory.
- Settings live in `<config-dir>/config.toml`; harness definitions live in
  `<config-dir>/harnesses.toml`.
- Precedence: built-in defaults < `config.toml` < `DOTAGENTS_*` environment
  variables < CLI flags.
- Missing sources are skipped with a warning. Duplicate rule slugs or skill names
  across sources are a hard error; shared content must live in one source.

## Tag and platform selection

- `platforms` is per-harness applicability. Absent means everywhere.
- `tags` is global selection for `--include-tags` / `--exclude-tags`.
- Include is a strict whitelist (untagged content is dropped); exclude is a
  blacklist (untagged content is unaffected).
- Tag selection and its warnings live in `content.load_selected_content`; do not
  duplicate that pipeline in build or export.

## Development commands

```sh
uv sync --group dev
uv run pytest
uv run ruff check src tests
uv run mypy src tests
python scripts/check_duplication.py
./compile.sh --check
PYTHONPATH=src python -m dotagents.cli --help
```

If `uv sync` cannot build the dev dependencies in this environment (for example,
no Rust toolchain), use the existing environment:

```sh
uv run --no-sync pytest
uv run --no-sync ruff check src tests
uv run --no-sync mypy src tests
# or: python3 -m pytest -q
```

For CLI smoke tests, isolate configuration:

```sh
DOTAGENTS_CONFIG_DIR=$(mktemp -d) PYTHONPATH=src python3 -m dotagents.cli ...
```

## Guardrails

- `tests/test_architecture.py` enforces dependency direction, no cross-module
  private imports, and centralization of:
  - `tomllib.load` in `config.py`,
  - `yaml.safe_load` and the frontmatter regex in `frontmatter.py`,
  - `Path.symlink_to` in `sync.py`,
  - `Path.absolute()` in `config.py`,
  - tag selection and warnings in `content.load_selected_content`.
- `scripts/check_duplication.py` fails on repeated 8-line code blocks in `src/`.
- `ruff` runs `C90` with `max-complexity = 12`.
- Source modules must stay under 500 lines. `cli.py` and `export.py` are
  allowlisted until their next focused split.
- `pytest`, `ruff`, `mypy`, and the duplication check must be green before
  returning work.

## Changing this codebase

Keep parsing in `content.py`, rendering in `render.py`, filesystem mutation in
`sync.py`, and orchestration in `build.py` or `export.py`. Run the complete
development command block above before submitting a change; in particular, the
architecture test and duplication check are what keep the layering from
regressing.

## Review order

Review in dependency order, configuration first, entry point second, inner
functionality last:

1. `src/dotagents/errors.py` — shared exception base.
2. `src/dotagents/config.py` — TOML reader, path helpers, source registry.
3. `src/dotagents/harness.py` — harness spec and registry.
4. `src/dotagents/cli.py` — parser options, dispatch, source resolution.
5. `src/dotagents/model.py` — data model, tag selection, `applies_to`.
6. `src/dotagents/frontmatter.py` — frontmatter and normalizers.
7. `src/dotagents/content.py` — parsing, discovery, duplicates, selection.
8. `src/dotagents/render.py` — rule document rendering.
9. `src/dotagents/sync.py` — symlink/file mutation and pruning.
10. `src/dotagents/build.py` — config resolution and orchestration.
11. `src/dotagents/export.py` — plan/apply/check and manifest.
12. `src/dotagents/completion.py` — only if touched.
13. `tests/` — shared builders, architecture checks, regression tests.
14. `README.md` and `docs/` — current behavior and architecture.
