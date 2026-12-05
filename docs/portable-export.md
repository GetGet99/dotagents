# Portable export

## Problem

`dotagents build` is an install step for the machine it runs on:

- `rule_style = "mdc"` rules are **symlinks** from the harness target into the
  registered source directories.
- `rule_style = "single"` rule documents are generated under
  `<config>/build/autogen-<name>.md` and **symlinked** from the harness target.
- Skills are **symlinks** from `<target>/skills/<name>` into the source tree.
- Lazy (`alwaysApply: false`) rules in a generated single-file document contain
  **absolute paths** to the source `.mdc` files.

Copying those outputs to another computer therefore leaves broken symlinks and
dead source paths. `build --output-dir` only moves the generated-file cache; it
does not make the output portable.

## Goal

Add a separate `dotagents export` command that produces a self-contained tree
of regular files, suitable for copying to a machine that has no dotagents
configuration or source checkout.

Non-goals:

- Replace `dotagents build` or change its symlink-based install behavior.
- Keep an export live-linked to the source tree.
- Sync edits made on the destination machine back to the sources.
- Export files outside the selected harness layouts.

## Proposed CLI

```text
dotagents export DIR [--harness NAME]... [--all]
                 [--source DIR]... [--no-skills]
                 [--check | --dry-run] [--force] [-v]
```

| Option | Meaning |
|---|---|
| `DIR` | Destination directory, as the first positional argument after `export`. Required; there is no config-file, environment, or built-in default. Relative paths resolve from the cwd. |
| `--harness NAME` | Export this harness. Repeatable; also accepts comma-separated names (e.g. `--harness opencode,cursor`). Explicitly naming a disabled harness includes it. Cannot be combined with `--all`. |
| `--all` | Export every configured harness, including disabled ones. |
| *(default)* | With no `--harness` and no `--all`, export enabled harnesses only, matching `build`. |
| `--source DIR` | Use this source for this run instead of the registered sources. Repeatable. Same semantics as `build --source`. |
| `--no-skills` | Export rules only. |
| `--check` | Do not write. Exit 1 if the destination is missing, out of date, or has stale managed files. Mutually exclusive with `--dry-run`. |
| `--dry-run` | Log what would change without writing. Exit 0. Mutually exclusive with `--check`. |
| `--force` | Allow writing into a non-empty destination that has no export manifest. Only planned paths are touched. |
| `-v`, `--verbose` | Debug logging. |

`export` is intentionally a new command rather than a `build` flag. `build`
models per-machine installation through target directories and symlinks;
`export` models a portable snapshot through copied files. Reusing
`build --output-dir` for this would overload an existing flag whose current
meaning is only the generated-file cache.

## Export layout

```text
~/dotagents-export/
├── .dotagents-export.json
├── import.sh                   # generated installer
├── README.md                   # generated notes + destination table
├── cursor/
│   ├── rules/
│   │   └── style.mdc          # regular file, copied
│   └── skills/
│       └── review/
│           └── SKILL.md       # regular file, copied
└── opencode/
    ├── AGENTS.md              # generated, regular file
    └── skills/
        └── review/
            └── SKILL.md
```

Each top-level directory is named after the harness and mirrors that harness's
target layout. The generated `import.sh` installs the snapshot on the
destination machine:

```sh
cd dotagents-export
./import.sh          # asks for confirmation
./import.sh --yes    # non-interactive
```

The script replaces the destination's `rules/` and `skills/` directories, or
the single rule file, for every exported harness. It only touches those managed
paths; unrelated files in the target directory are left alone.

Built-in destinations are mapped to their standard local paths. For custom
harnesses, a target under the source machine's home directory is emitted as
`$HOME/...`; an absolute target outside home is embedded verbatim and may be
edited in `import.sh` if the destination machine differs.

Manual copying is still possible:

```sh
cp -a dotagents-export/opencode/. ~/.config/opencode/
cp -a dotagents-export/cursor/.   ~/.cursor/
```

## Portability rules

1. **Write regular files, never symlinks.** Source files are copied; symlinks
   inside skill directories are dereferenced. Broken symlinks, directory
   cycles, and unsupported special files are an error rather than silently
   producing an incomplete bundle. File modes are preserved so executable
   helper scripts inside skills keep working.
2. **Single-style harnesses inline every applicable rule.** The exported
   `<harness>/<rule_file_name>` is generated with all `alwaysApply` values
   treated as `true`. This is the important difference from `build`: lazy rules
   normally contain absolute source paths, and replacing them with relative
   paths is unreliable because harnesses may resolve those paths against the
   project working directory rather than the rule file's directory. Inlining
   makes the export genuinely standalone.
3. **`mdc` harnesses copy the rule files** to `<harness>/rules/<slug>.mdc`,
   preserving bytes and frontmatter. The harness continues to apply its own
   `alwaysApply`/glob semantics.
4. **Skills are copied** to `<harness>/skills/<name>/`. Universal and
   platform-tagged skill filtering is identical to `build`.
5. **No `autogen-<name>.md` cache file** is written into the export. The final
   rule file is the artifact.
6. **Generate a standalone `import.sh`.** The script has no dotagents
   dependency, replaces managed rules/skills on the destination machine, and
   accepts `--yes` for non-interactive use. A short `README.md` records the
   per-harness destinations.
7. Absolute paths written inside user-authored rule or skill bodies cannot be
   rewritten by dotagents; only dotagents-generated references are made
   portable.

The inlining behavior can later be made configurable (for example
`--keep-lazy` for users whose harness resolves paths relative to the rules
file), but the safe default for export should be fully self-contained.

## Export manifest and incremental updates

Write a deterministic JSON manifest at the destination root:

```json
{
  "version": 1,
  "dirs": [
    "opencode",
    "opencode/skills",
    "opencode/skills/review"
  ],
  "files": [
    "opencode/AGENTS.md",
    "opencode/skills/review/SKILL.md"
  ]
}
```

Properties:

- Sorted keys and sorted paths; no timestamps, source paths, or machine names,
  so `--check` is stable and the manifest can be committed.
- If a manifest exists, a re-export:
  - overwrites managed files whose bytes changed,
  - removes files listed in the old manifest but not in the new plan,
  - removes now-empty directories listed in the old manifest,
  - leaves unmanaged files and directories alone.
- If the destination is non-empty and has no manifest, refuse unless `--force`.
  With `--force`, write the new plan and leave unmanaged content untouched.
- Never follow a symlink while writing into the destination. A managed path
  that is a symlink is replaced with a regular file; a file/directory type
  conflict is an error.
- Validate every manifest path as a relative path inside the destination
  (reject absolute paths and `..`) before deleting anything.

## Check mode

`--check` performs the same planning pass without writing:

- Report missing expected files.
- Report changed expected files by comparing bytes, not mtimes.
- Report files/directories listed in the old manifest that are no longer part
  of the plan.
- Report a missing or different manifest.
- Return 1 when anything differs, otherwise 0.

Extra untracked files in the destination are not considered because they are
not managed by dotagents. This keeps CI checks from failing on unrelated files.

## Implementation plan

### 1. Renderer support (`src/dotagents/compile.py`)

Add an explicit inline mode:

```python
def render_agents_md(
    rules: Sequence[Rule],
    harness_name: str,
    *,
    inline_all: bool = False,
) -> str:
    ...
    if inline_all or rule.always_apply:
        lines.append(render_always_block(rule))
    else:
        lines.append(render_advertising_block(rule))
```

`build` keeps the current default (`inline_all=False`). `export` passes
`inline_all=True`, which removes generated absolute-path references.

### 2. New export module (`src/dotagents/export.py`)

Suggested structure:

```python
@dataclass(frozen=True, slots=True)
class ExportHarness:
    name: str
    target_dir: Path
    rule_style: harness_mod.RuleStyle
    rule_file_name: str


@dataclass(frozen=True, slots=True)
class ExportPlan:
    files: dict[str, ExportFile]   # POSIX relative path -> bytes or source file
    dirs: set[str]
    harnesses: tuple[ExportHarness, ...]


def build_export_plan(
    sources: Sequence[compile_mod.Source],
    harnesses: Sequence[ExportHarness],
    *,
    include_skills: bool,
) -> ExportPlan: ...


def run_export(
    plan: ExportPlan,
    dest: Path,
    *,
    check: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> int: ...
```

Responsibilities:

- Collect applicable rules/skills with the existing `load_rules`,
  `load_skills`, `applies_to`, and `skill_applies_to` helpers.
- Render single-style rule documents with `inline_all=True`.
- Walk skill trees deterministically, preserving empty directories, file
  modes, and dereferencing file/directory symlinks.
- Generate `import.sh` and `README.md` as managed root files.
- Compare/write bytes and prune manifest-managed stale paths.
- Never delete a destination path that is not listed in the manifest.

### 3. CLI wiring (`src/dotagents/cli.py`)

- Add the `export` subparser and `_cmd_export`.
- Extract the duplicated source-resolution logic from `_cmd_build` into a
  helper shared by `build` and `export`.
- Select harnesses: explicit `--harness` names override `enabled`; otherwise
  use enabled harnesses; `--all` uses every configured harness.
- Make the destination a required positional argument; no `config.toml` or
  environment fallback.
- Reject a destination inside a source `rules/` or `skills/` directory.
- Update the `build --output-dir` help text to say it is the generated-rule
  cache and point users to `dotagents export DIR` for portable output.

### 4. Configuration (`src/dotagents/config.py`)

Export has no config-file settings. The destination is command-line only. Promote the
small `_section` / `_pick_path` helpers currently in `compile.py` so `build`
retains its documented precedence, and resolve export destinations directly
from the CLI value.

### 5. Documentation (`README.md`)

Add an "Export for another machine" section covering:

- `dotagents export ~/dotagents-export`
- the per-harness layout and copy commands,
- why lazy rules are inlined,
- `--harness`, `--all`, `--no-skills` (all `--harness` flags accept
  comma-separated names),
- manifest-based pruning and `--force`,
- `--check` for CI,
- the difference between `build --output-dir` and `export DIR`.

## Test plan

Renderer:

- `inline_all=True` inlines a lazy rule and emits no absolute source path.
- `inline_all=False` preserves the existing advertising block.

Export:

- Single-style export writes a regular `AGENTS.md`, not a symlink.
- `mdc` export copies rules as regular files and filters by platform.
- Lazy rules are inlined in exported single-style documents.
- Skills are copied, including nested skills, extra files, and empty
  directories; platform filtering matches `build`.
- Source symlinks are dereferenced; broken links/cycles fail clearly.
- Destination is created when missing.
- Non-empty destination without a manifest fails; `--force` succeeds and leaves
  unmanaged files.
- Re-export prunes stale manifest-managed files but preserves unmanaged files.
- `--check` returns 0 for a clean export and 1 for changed/missing/stale
  output without writing.
- `--dry-run` reports changes without writing.
- `--no-skills`, `--source`, and cwd fallback behavior match `build`.
- Harness selection: default = enabled; `--harness` includes disabled names
  (repeatable and comma-separated);
  `--all` includes all; unknown names fail.
- Manifest path traversal and file/directory type conflicts are rejected.
- `import.sh` is generated, executable, maps built-in destinations, and
  replaces only managed rule/skill paths.
- Omitting the destination fails, even when `[export] dest` or
  `DOTAGENTS_EXPORT_DIR` is present.

CLI:

- Parser accepts the new command and options.
- `dotagents export --help` documents the portable semantics.
- Existing `build` tests remain unchanged.

## Rollout

1. Add `inline_all` to the renderer and its unit tests.
2. Add `export.py` planning/writing/pruning/check logic and unit tests.
3. Wire the CLI and add end-to-end CLI tests.
4. Update README.
5. Release as a minor version bump; no breaking changes to `build`.

## Deferred ideas

- A `--keep-lazy` or `--inline/--no-inline` override.
- A custom destination layout (`--layout home`) or archive output
  (`--tar`, `--zip`).
- Content hashes in the manifest (not needed while `--check` compares bytes).
