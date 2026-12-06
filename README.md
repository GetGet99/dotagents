# dotagents

Rules and skills manager

Declare rules and skills once. Works for multiple harnesses


## Install

Requires Python ≥ 3.11.

```sh
uv tool install --editable .
# or: pipx install .
```

This provides the `dotagents` command.

## Use

Create your folders of skills and rules:

```
my-agent-content/
  rules/*.mdc
  skills/<name>/SKILL.md
  skills/<name>.skill.md
```

Skills come in two equivalent forms: a directory `skills/<name>/SKILL.md`
(classic Agent Skills layout) or a single file `skills/<name>.skill.md`.
The single-file form is shorthand for a skill directory that contains only a
`SKILL.md`; dotagents wraps it back into a directory
(`skills/<name>/SKILL.md`) when building or exporting. Use it when a skill
needs no companion files.

For a `skills/<name>.skill.md` file, the skill name defaults to the filename.
Add a `name:` in the frontmatter to make it explicit — it must match the
filename. When `name:` is present (and matching) dotagents build symlinks the
materialized `SKILL.md` to the source file; without it, the content is copied.
A mismatched `name:` is an error.

Then run

```sh
dotagents harness enable cursor
dotagents harness enable codex
dotagents harness enable opencode
dotagents source add path/to/my-agent-content
dotagents build
```

All your coding agents get the same skills and rules. `*.mdc` files are converted to AGENTS.md format for harness not supporting `*.mdc` files.

## Commands

```sh
dotagents source add path/to/my-agent-content # register a source
dotagents source add path/to/agent-content-2  # multiple sources OK
dotagents source list
dotagents harness enable opencode             # built-ins start disabled
dotagents build                               # generate files + symlinks
dotagents build --check                       # CI: fail if outputs differ
dotagents build --include-tags mr-diff        # only tagged rules/skills
dotagents export ~/dotagents-export           # portable snapshot for another machine
dotagents export ./snapshot --exclude-tags cli
dotagents source remove ~/Codes/agent-content-2
```

`dotagents build --source DIR` uses a one-off source instead of the registered
ones. With no registered sources, `build` falls back to the current directory
when it contains `rules/` or `skills/`.

Both `build` and `export` accept repeatable `--include-tags` and
`--exclude-tags` flags (each also accepts comma-separated values) to
conditionally select content by tag (see
[Tag filtering](#tag-filtering)).

## Harnesses

Built-in harnesses are `cursor`, `opencode`, and `codex`. All built-ins start
disabled, so each machine enables only the harnesses it uses:

```sh
dotagents harness list
dotagents harness enable codex
dotagents harness disable cursor
```

Declare a custom harness interactively:

```sh
dotagents harness add
```

Or non-interactively:

```sh
dotagents harness add claude \
  --target-dir ~/.claude \
  --rule-style single \
  --rule-file-name CLAUDE.md
```

### Built-in catalog

| name | target | rule style | rule file |
|---|---|---|---|
| cursor | `~/.cursor` | `mdc` | `AGENTS.md` (unused) |
| opencode | `~/.config/opencode` | `single` | `AGENTS.md` |
| codex | `~/.codex` | `single` | `AGENTS.md` |

Built-ins cannot be removed; disable them instead.

## Outputs

For each enabled harness, `build` writes:

* `rule_style = "mdc"`: symlinks in `<target>/rules/<slug>.mdc`.
* `rule_style = "single"`: `<output_dir>/autogen-<name>.md`, symlinked as
  `<target>/<rule_file_name>`.
* Skills: symlinks in `<target>/skills/<name>`. Universal skills (no
  `platforms`) are materialized for every harness; tagged skills only for the
  harnesses they name.

`platforms` in rule and skill frontmatter accepts harness names, including
custom ones. Omit `platforms` for content that applies everywhere.

## Tag filtering

Some content depends on external capabilities — for example, a skill that
requires a `mr-diff` CLI that cannot be installed on every machine. Tag that
content with a `tags` frontmatter list on rules (`rules/*.mdc`) and skills
(`skills/<name>/SKILL.md`):

```yaml
---
tags: [mr-diff, cli]
alwaysApply: true
---
```

Then select content in `build` or `export`:

* `--include-tags TAG` (repeatable, comma-separated) is a strict whitelist:
  when non-empty, only content carrying at least one of the named tags is
  included, and untagged content is dropped.
* `--exclude-tags TAG` (repeatable, comma-separated) is a blacklist: content
  carrying any named tag is excluded (untagged content is never affected).

Tags select content globally before per-harness `platforms` filtering, so the
two compose: a rule must match the tag selection and the harness's `platforms`
to be delivered. If a selection filters out all rules or skills, dotagents logs
a warning.

Disabled harnesses are skipped, and their managed symlinks and generated files
are pruned on the next `build` (regular files are never touched).

For an enabled harness, dotagents owns the symlinks in `<target>/rules/` and
`<target>/skills/`: unexpected symlinks there are pruned, while regular files
and directories are left alone. `<output_dir>/skills/` is a managed cache for
single-file skills; generated skill directories are pruned when their source
disappears. A user directory is only treated as generated cache when it is empty
or contains just `SKILL.md`, so keep extra files out of that cache.

## Export for another machine

`build` installs symlinks for the current machine, so its output is not
portable. Use `export` to create a self-contained tree of regular files:

```sh
dotagents export ~/dotagents-export
dotagents export ./snapshot --harness opencode,cursor
dotagents export ./snapshot --all
dotagents export ./snapshot --check
```

The destination is the first positional argument after `export`; it has no
config-file or environment fallback. With no `--harness` and no `--all`,
`export` includes enabled harnesses only, matching `build`. Naming a disabled
harness with `--harness` includes it.

Each top-level directory is named after a harness and mirrors that harness's
target layout:

```text
dotagents-export/
├── import.sh
├── README.md
├── cursor/
│   └── rules/*.mdc
└── opencode/
    ├── AGENTS.md
    └── skills/<name>/...
```

Exported files are regular files, never symlinks. Lazy rules are inlined into
single-style rule documents so they do not point back to source paths. Use
`--no-skills` to export rules only.

The generated `import.sh` installs the snapshot into the local harness
directories, replacing their `rules/` and `skills/`:

```sh
cd ~/dotagents-export
./import.sh          # asks for confirmation
./import.sh --yes    # non-interactive
```

`export` writes `.dotagents-export.json` at the destination root. Re-exporting
prunes only paths recorded in that manifest; unmanaged files are left alone. A
non-empty destination without a manifest is refused unless `--force` is used.
`--check` returns 1 when the destination is missing or out of date without
writing anything.

### Source registry

Sources are stored per machine at
`${XDG_CONFIG_HOME:-~/.config}/dotagents/sources` (one absolute path per line).
`DOTAGENTS_CONFIG_DIR` overrides the whole config directory.

Missing sources are skipped with a warning. Duplicate rule slugs or skill names across
sources are a hard error: shared content must live in exactly one source.

### Settings

Optional settings live at `~/.config/dotagents/config.toml`. See
`config.toml.example` for all keys. Precedence is:

```
built-in defaults < config.toml < DOTAGENTS_* env vars < CLI flags
```

## Development

```sh
uv sync --group dev
uv run pytest
uv run ruff check src tests
uv run mypy src tests
python scripts/check_duplication.py
./compile.sh --check
PYTHONPATH=src python -m dotagents.cli --help
```

See [docs/architecture.md](docs/architecture.md) for the module map and the
dependency rules checked by the test suite. [AGENTS.md](AGENTS.md) is the
agent-facing brief with the same constraints and review order.

### Changing this codebase

Keep parsing in `content.py`, rendering in `render.py`, filesystem mutation in
`sync.py`, and orchestration in `build.py` or `export.py`. Run the complete
development command block above before submitting a change; in particular, the
architecture test and duplication check are what keep the layering from
regressing.
