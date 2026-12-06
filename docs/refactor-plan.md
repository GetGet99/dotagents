# Refactor plan and tech-debt handoff

Status: analysis complete, execution not started.

This document is written to be executed directly by a coding agent or handed to
a contributor. Findings have stable IDs (`TD-xx`) so tasks and reviews can refer
to them. Line references are against commit `20e0514` and may drift as work
lands.

## How to use this document

- For `/goal`: resolve the Phase 0 decisions first, then execute phases in
  order. Do not start a later phase while an earlier phase is red.
- For a human handoff: read Goal, Findings, and Target structure first, then
  work through the Execution plan checkboxes.
- Each phase ends with a green `pytest` run. Keep commits scoped to one phase or
  one finding where practical.
- If a line reference has drifted, locate the symbol by name; the finding ID is
  the stable anchor.

## Goal

Remove duplicated implementations, split the oversized modules, and add
structural guardrails so the same duplication does not reappear.

## Non-goals

- No public CLI changes (flags, defaults, exit codes) except where a task says so.
- No changes to rule/skill file formats or generated output formats.
- No new runtime dependencies. Dev-only tooling is allowed.
- No rewrite of the user-facing `build`/`export` semantics.

## Current state

- `pytest`: **156 passed** at the start of this work.
- Source modules: `cli.py` (567), `compile.py` (1206), `export.py` (726),
  `completion.py` (268), `harness.py` (285), `config.py` (147).
- `compile.py` mixes six responsibilities: model, frontmatter parsing,
  rendering, config resolution, symlink syncing, and run orchestration.
- `ruff` and `mypy` are declared in the `dev` dependency group but were not
  installed in the analysis environment. Install and run them before and after
  each phase:

```sh
uv sync --group dev
uv run pytest
uv run ruff check src tests
uv run mypy src tests
```

## Findings

### P0 — behavior decisions

#### TD-01: Prune policy is inconsistent and can delete foreign symlinks

`sync_link_dir` prunes every unexpected symlink in the managed directory
(`compile.py:827-840`). For skills, `suffix=None`, so every symlink under
`<target>/skills` is eligible. `prune_harness_artifacts` only removes links that
resolve into a source or the output dir (`compile.py:1029-1044`, applied at
`1112-1113`).

Consequences:

- A user-created symlink such as `~/.config/opencode/skills/my-own` can be
  removed by a normal `dotagents build`.
- Disabling a harness uses the conservative rule; building uses the aggressive
  one.
- The current test only covers a stale link pointing into the source tree
  (`test_compile.py:699-700`); the foreign-symlink case is untested.

This is a design decision, not a mechanical refactor. Choose one policy and make
both paths agree.

**Option A — fully managed target directories (default)**

`rules/` and `skills/` under a harness target are owned by dotagents. Prune all
unexpected symlinks there; never touch regular files or directories. Align
`prune_harness_artifacts` with the same rule and document ownership in the
README.

- Pros: simple, cleans up links from removed sources, no new persisted state.
- Cons: user-created symlinks in those directories are deleted.

**Option B — manifest-tracked links (robust)**

Record every link `build` creates in a manifest under the output dir and prune
only recorded links. This preserves foreign symlinks and also gives TD-02 a
home. It adds state, a migration path, and check-mode comparisons.

**Default for this plan:** Option A. Switch to B only if foreign symlinks must
survive.

#### TD-02: Materialized file-skill cache is never pruned

`materialize_file_skills` writes `output_dir/skills/<name>/SKILL.md`, but
nothing removes that directory when the source `.skill.md` disappears.
`run()` prunes the harness link, not the cache. `build --check` does not report
the orphan. This leaks disk space and can leave broken symlinks in the output
cache.

Fix options:

- Option B manifest: record materialized skills and prune them.
- Without a manifest: prune only directories under `output_dir/skills` whose
  contents match a dotagents-generated shape (copy or `SKILL.md` symlink into a
  known source). Document the limitation.

### P1 — safe, mechanical deduplication

| ID | Finding | Copies | Locations | Action |
|---|---|---|---|---|
| TD-03 | Symlink install/update state machine | 3 | `compile.py:800-825`, `879-913`, `990-1019` | one `sync_symlink(link, target, *, on_regular, dry_run, create_dir)` |
| TD-04 | "resolve, else absolute" | 5–6 | `compile.py:313-316`, `417-420`, `451-454`, `1022-1026`; `config.py:85-86`; `cli.py:425-428` | `config.safe_resolve(path)` |
| TD-05 | TOML table reading | 2 | `config.py:89-101`; `harness.py:98-114` | `config.read_toml_table(path)` |
| TD-06 | YAML frontmatter parsing | 2 | `compile.py:261-279`; `363-371` | `frontmatter.split_frontmatter(text, path)` |
| TD-07 | String-list normalizers | 3 | `compile.py:204-218`, `221-235`, `238-258` | `normalize_string_list(...)` with flags for CSV and empty-as-None |
| TD-08 | Platform applicability | 2 | `compile.py:356-360`; `518-522` | `applies_to(platforms, harness_name)` + `Platformed` protocol |
| TD-09 | Content load → tag filter → warnings | 2 | `compile.py:1137-1154`; `export.py:94-103` | `content.load_selected_content(...)` |
| TD-10 | CLI source/tag option blocks | 2 | `cli.py:89-117` vs `153-174` | `add_content_options(parser, ...)` |
| TD-11 | Source resolution fallback | 2 | `cli.py:379-390` vs `393-402` | `resolve_sources(config_dir, cwd, cli_sources=None)` |
| TD-12 | Redundant `ExportHarness` type | 3 | `export.py:38-45`; `cli.py:462-470`; `test_export.py:69-81` | pass `harness.HarnessSpec` directly |
| TD-13 | Test content builders | 4+ | `test_compile.py:39-56`; `test_export.py:15-66`; `test_cli.py:13-17` | shared `tests/support/content.py` |

Notes:

- TD-03: all three copies implement: correct symlink → keep; broken/wrong link →
  recreate; existing regular file → policy-dependent; missing parent → create.
  Only the regular-file policy differs. Use one helper with
  `on_regular="skip" | "replace"`.
- TD-09: both paths also duplicate the "tag selection excluded all rules/skills"
  warnings. Sharing the pipeline keeps build and export aligned by construction.
- TD-12: `ExportHarness` has only `name`, `rule_style`, `rule_file_name`, and
  `target_dir`, all already on `HarnessSpec`. Export never uses `enabled`.

### P2 — structural debt

| ID | Finding | Action |
|---|---|---|
| TD-14 | `compile.py` is a god module (1206 lines, six concerns) | split into model/frontmatter/content/render/sync/build; keep a facade during migration |
| TD-15 | `HarnessConfig` stores derivable `rules_dir`, `rule_output`, `skills_dir` | store `output_dir` and derive properties, or add a single factory |
| TD-16 | `Skill` documents "exactly one of source_dir/source_file" but does not enforce it | add a `source` property that returns the one set path and raises otherwise |
| TD-17 | Exception hierarchy is inconsistent (`ConfigError(ValueError)`, `CompletionError(RuntimeError)`, bare `ValueError`) | add `errors.DotagentsError(ValueError)` and subclasses; map to exit codes in one place |
| TD-18 | Logger names are inconsistent (`compile`, `export`, `dotagents`) | use `logging.getLogger(__name__)` everywhere |
| TD-19 | `load_config` reads `config.toml` twice (`compile.py:712` and inside `resolve_output_dir` at `664`) | pass the loaded settings down |
| TD-20 | Export plan populates `dirs` in two places (`export.py:111-117` and `135-139`) | derive once; add empty directories explicitly |

### P3 — robustness and documentation

| ID | Finding | Action |
|---|---|---|
| TD-21 | Export destination root may be a symlink despite the "never follow" rule | reject `dest.is_symlink()` or document the exception |
| TD-22 | Export manifest does not reject duplicate or file/dir-overlapping entries | validate before deleting |
| TD-23 | CLI `--source` paths are not canonicalized like registered sources | canonicalize with the same helper |
| TD-24 | `docs/portable-export.md` still contains an implementation plan/rollout that is already implemented | trim to design rationale; avoid duplicating README behavior docs |
| TD-25 | Empty frontmatter is accepted for rules but rejected for skills | unify via `split_frontmatter` |

## Target structure

```
src/dotagents/
├── __init__.py
├── cli.py            # argparse + dispatch only
├── errors.py         # DotagentsError, ConfigError, ContentError, ExportError
├── config.py         # config dir, source registry, settings, TOML, path helpers
├── harness.py        # HarnessSpec, built-in catalog, harnesses.toml registry
├── model.py          # Rule, Skill, Source, TagSelector, HarnessConfig, CompileConfig
├── frontmatter.py    # split_frontmatter + normalize_* (pure parsing)
├── content.py        # parse/load rules & skills, scanning, duplicates, selection
├── render.py         # markdown rendering for rule documents
├── sync.py           # filesystem mutation: write, symlink, materialize, prune
├── build.py          # config resolution + run orchestration
├── export.py         # portable plan/apply/check
├── completion.py     # shell completion
└── completions/      # package data
```

`__init__.py` is optional: the package currently works as a namespace package.
Add it only if an explicit public surface is wanted.

Optional, only if TD-01 Option B or TD-02 needs persisted state:

```
└── manifest.py       # managed-path records shared by build and export
```

### Module responsibilities

- `errors.py`: `DotagentsError(ValueError)` as the base;
  `ConfigError`, `ContentError`, `ExportError`, and `CompletionError` subclass
  it. CLI catches `DotagentsError` and maps it to exit code 2.
- `config.py`: config dir resolution, `sources` file, `config.toml`, TOML
  reading, `resolve_path`, `safe_resolve`, `pick_path`. No content or harness
  logic.
- `harness.py`: `HarnessSpec`, built-ins, `harnesses.toml` read/write,
  validation. No content logic.
- `model.py`: frozen dataclasses and tag selection. No filesystem I/O.
- `frontmatter.py`: frontmatter splitting and primitive normalization. No
  model-object construction. Imports `harness` only for the harness-name pattern
  used by `platforms` validation.
- `content.py`: parse `.mdc`/`SKILL.md`/`.skill.md` into model objects, discover
  skills, scan names, report duplicates, load + tag-filter content.
- `render.py`: heading demotion, advertising/always blocks, `render_agents_md`.
  No filesystem I/O.
- `sync.py`: `write_if_changed`, `sync_symlink`, `sync_link_dir`,
  `sync_mdc_rule_links`, `sync_skill_links`, `materialize_file_skills`,
  `prune_harness_artifacts`. Filesystem mutation only; no rendering, no content
  parsing.
- `build.py`: `resolve_output_dir`, `resolve_harness`, `load_config`, `run`,
  and the `sync_single_rule` orchestration that combines render + sync.
- `export.py`: export plan, import script/README rendering, manifest, apply,
  check. Uses `content` + `render`; must not import `sync`.
- `cli.py`: parser and dispatch. May import `build`, `export`, `config`,
  `harness`, `completion`, `errors`. Must not parse content or touch files
  directly.

### Dependency direction

```
cli      -> config, harness, build, export, completion, errors
build    -> config, harness, content, render, sync, model, errors
export   -> config, harness, content, render, model, errors
content  -> config, frontmatter, model, errors
frontmatter -> harness, errors
render   -> model
sync     -> config, model, errors
model    -> harness (RuleStyle only)
harness  -> config, errors
config   -> errors
completion -> errors
```

Rules:

- No cycles.
- `sync` must not import `content` or `render`.
- `export` must not import `sync`.
- Do not import private names (`_foo`) across modules.
- `compile.py` may remain only as a re-export facade during migration. Delete it
  once all imports are updated, or keep it below ~100 lines of re-exports.

## Guardrails to prevent recurrence

These are the mechanisms that make the cleanup stick. Add them in Phase 6, after
the structure is in place.

1. **Import-direction test** (`tests/test_architecture.py`):
   - Parse `src/dotagents/*.py` with `ast`.
   - Assert every intra-package import matches the dependency table above.
   - Assert no cross-module private imports.
   - Assert `compile.py` (if present) contains only imports and re-exports.

2. **Forbidden-API tests** in the same file (scanning `src/` only):
   - `tomllib.load` only in `config.py`.
   - `yaml.safe_load` and the frontmatter regex only in `frontmatter.py`.
   - `Path.symlink_to` only in `sync.py`.
   - `Path.absolute()` only in `config.py`.
   - Tag filtering/logging only through `content.load_selected_content`.

3. **Duplication check** (`scripts/check_duplication.py`):
   - Reuse the normalized line-window scan used for this analysis: ignore blank
     lines and comments, hash windows of 8 lines, and report any window that
     appears at two distinct locations in `src/`.
   - Fail with exit 1 when duplicate blocks are found; allow an explicit
     baseline file only for intentional cases.
   - Run it in CI. If CI is not configured, document the command in the README
     development section.

4. **Complexity budget**:
   - Add `C90` to `ruff` lint selection and set
     `[tool.ruff.lint.mccabe] max-complexity = 12`.
   - Optional: a test that fails when a source module exceeds 500 lines, with a
     temporary allowlist during migration.

5. **Shared test builders** (`tests/support/content.py`):
   - `write_rule`, `write_skill`, `write_skill_file`, `make_source`,
     `make_harness`, `make_export_harness`.
   - Add package `__init__.py` files if needed so test modules import them
     cleanly.
   - This removes the current divergence in defaults between test modules.

6. **Architecture document** (`docs/architecture.md`):
   - Module map, responsibilities, and dependency rules.
   - Link it from `README.md` under Development.
   - Keep behavioral docs in the README; keep design rationale in `docs/`.

## Execution plan

Execute phases in order. Each phase must leave `pytest` green. Do not start a
later phase while an earlier phase is red.

### Phase 0 — Lock the behavior decision

- [ ] Resolve TD-01: choose Option A or B. Default is A.
- [ ] Add regression tests for the chosen policy:
  - foreign symlink in a managed directory,
  - stale symlink from a removed source,
  - regular file and directory left untouched.
- [ ] Document directory ownership in the README.
- [ ] Resolve TD-02 scope: fix with a manifest, prune heuristically, or document
  the leak.

### Phase 1 — Shared primitives (no behavior change)

- [ ] TD-17: add `errors.py`; move `ConfigError`; make `CompletionError` derive
  from the shared base when safe.
- [ ] TD-04: add `config.safe_resolve`; replace ad hoc resolve/absolute code.
- [ ] TD-05: add `config.read_toml_table`; use it in `config` and `harness`.
- [ ] TD-06 / TD-25: create `frontmatter.py` with `split_frontmatter`; use it in
  `parse_rule` and `parse_skill_frontmatter`; unify empty-mapping behavior.
- [ ] TD-07: add `normalize_string_list`; refactor globs/tags/platforms.
- [ ] TD-12: delete `ExportHarness`; pass `HarnessSpec` in `cli` and tests.
- [ ] TD-10: add `add_content_options` and reuse it for `build` and `export`.
- [ ] TD-11: add `resolve_sources`; use it from `_cmd_build`, `_cmd_export`, and
  `_prune_harness`.
- [ ] TD-13: move test builders to `tests/support/content.py`.

Acceptance: `pytest` green, no CLI behavior change, no duplicated helper left
in the touched areas.

### Phase 2 — Shared content pipeline

- [ ] TD-14: create `model.py` and move the dataclasses/tag selection.
- [ ] TD-08: add the `Platformed` protocol and one `applies_to`; remove
  `skill_applies_to` or keep it as a thin alias during migration.
- [ ] TD-14: create `content.py` and `render.py`; move parsing/discovery into
  `content` and rendering into `render` (`frontmatter.py` already exists).
- [ ] TD-09: add `load_selected_content`; use it in `build.run` and
  `export.build_export_plan`.
- [ ] TD-16: add `Skill.source` and replace repeated union handling.
- [ ] Keep `compile.py` as a re-export facade so tests and callers can migrate
  incrementally.

Acceptance: import and export selection/warnings are produced by one function;
existing tests pass unchanged where possible.

### Phase 3 — Filesystem layer

- [ ] TD-03: create `sync.py` with one `sync_symlink`; make
  `sync_link_dir`, `sync_single_link`, and `_materialize_skill_symlink` use it.
- [ ] Move `write_if_changed`, `materialize_file_skills`, and pruning helpers
  into `sync.py`.
- [ ] Implement the Phase 0 prune policy in both build and disable paths.
- [ ] TD-02: implement stale materialized-skill cleanup or document it.
- [ ] Add regression tests for foreign symlinks and cache pruning.

Acceptance: all sync/prune tests pass; build and disable use the same policy.

### Phase 4 — Config resolution and orchestration

- [ ] TD-14: create `build.py`; move `resolve_output_dir`, `resolve_harness`,
  `load_config`, `run`, and `sync_single_rule`.
- [ ] TD-19: remove the double `read_settings` by passing settings down.
- [ ] TD-15: derive `HarnessConfig` paths or add one factory used by build and
  tests.
- [ ] Update imports in `cli`, `export`, and tests.

Acceptance: `compile.py` is only a facade; `build`/`export` still produce
identical output for the existing fixtures.

### Phase 5 — Cleanup

- [ ] Delete `compile.py` or reduce it to re-exports below ~100 lines.
- [ ] TD-18: use `logging.getLogger(__name__)` everywhere.
- [ ] TD-17: map `DotagentsError` to exit codes in one place in `cli`.
- [ ] TD-20: derive export `dirs` once.
- [ ] TD-21: reject a symlinked export destination root, or document the
  exception.
- [ ] TD-22: validate duplicate and overlapping manifest entries.
- [ ] TD-23: canonicalize `--source` paths with the same helper as registered
  sources.
- [ ] TD-24: trim stale implementation/rollout sections from
  `docs/portable-export.md`.
- [ ] Add `docs/architecture.md` and link it from the README.

Acceptance: no duplicated implementations remain; docs describe the current
design only.

### Phase 6 — Guardrails

- [ ] Add `tests/test_architecture.py` with the import and forbidden-API checks.
- [ ] Add `scripts/check_duplication.py` and wire it into CI or the documented
  dev commands.
- [ ] Add `C90`/mccabe configuration and the optional module-size test.
- [ ] Run `uv run ruff check src tests` and `uv run mypy src tests`; fix or
  explicitly baseline every finding.
- [ ] Add a short "Changing this codebase" section to the README pointing at the
  architecture doc and the checks.

## Open decisions

| Decision | Default | Alternative |
|---|---|---|
| TD-01 prune policy | Option A: target dirs fully managed, align both paths | Option B: manifest-tracked links |
| TD-02 stale skill cache | Document if Option A; fix with manifest if Option B | Heuristic auto-prune |
| `compile.py` after migration | Delete | Keep as a permanent facade |
| TD-21 export destination symlink | Reject | Document as allowed |
| TD-17 exception base | `DotagentsError(ValueError)` | Keep current hierarchy |
| TD-18 logger name | `__name__` | Single `dotagents` logger |

## Acceptance criteria

- `uv run pytest` passes.
- `uv run ruff check src tests` and `uv run mypy src tests` pass (or have an
  explicit, reviewed baseline).
- `src/dotagents/compile.py` is gone or is a small re-export facade.
- One implementation each for: path resolution, TOML reading, frontmatter
  splitting, string-list normalization, platform applicability, tag selection,
  symlink syncing, and pruning.
- `build --check` and `export --check` behave as before, except for the
  documented prune-policy change.
- New tests cover the chosen prune policy and stale materialized skills.
- `tests/test_architecture.py` and the duplication check run in CI or in the
  documented dev workflow.
- README and `docs/architecture.md` describe the current structure; stale design
  sections are removed.

## Review order

Review in dependency order, configuration first, entry point second, inner
functionality last:

1. `src/dotagents/errors.py` — shared exception base.
2. `src/dotagents/config.py` — TOML reader, path helpers, source registry.
3. `src/dotagents/harness.py` — harness spec and registry.
4. `src/dotagents/cli.py` — shared parser options and source resolution.
5. `src/dotagents/model.py` — data model and tag selection.
6. `src/dotagents/frontmatter.py` — frontmatter and normalizers.
7. `src/dotagents/content.py` — parsing, discovery, duplicates, selection.
8. `src/dotagents/render.py` — rule document rendering.
9. `src/dotagents/sync.py` — symlink/file mutation and pruning.
10. `src/dotagents/build.py` — config resolution and orchestration.
11. `src/dotagents/export.py` — plan/apply/check and manifest.
12. `src/dotagents/completion.py` — only if touched.
13. `tests/` — shared builders, architecture checks, regression tests.
14. `README.md` and `docs/` — current behavior and architecture.
