# Portable export design

## Problem

`dotagents build` is an install step for the machine it runs on:

- `rule_style = "mdc"` rules are symlinks from the harness target into the
  registered source directories.
- `rule_style = "single"` rule documents are generated under
  `<config>/build/autogen-<name>.md` and symlinked from the harness target.
- Skills are symlinks from `<target>/skills/<name>` into the source tree.
- Lazy (`alwaysApply: false`) rules in generated single-file documents contain
  absolute paths to the source `.mdc` files.

Copying those outputs to another computer leaves broken symlinks and dead source
paths. `build --output-dir` only moves the generated-file cache; it does not
make the output portable.

## Goal

`dotagents export` produces a self-contained tree of regular files suitable for
copying to a machine that has no dotagents configuration or source checkout.

Non-goals:

- Replace `dotagents build` or change its symlink-based install behavior.
- Keep an export live-linked to the source tree.
- Sync edits made on the destination machine back to the sources.
- Export files outside the selected harness layouts.

## Why a separate command

`export` is intentionally not a `build` flag. `build` models per-machine
installation through target directories and symlinks; `export` models a portable
snapshot through copied files. Reusing `build --output-dir` would overload a
flag whose current meaning is only the generated-file cache.

The command line, layout, and check behavior are documented in the README. This
document records the design constraints behind them.

## Portability rules

1. **Write regular files, never symlinks.** Source files are copied; symlinks
   inside skill directories are dereferenced. Broken symlinks, directory cycles,
   and unsupported special files are an error rather than silently producing an
   incomplete bundle. File modes are preserved so executable helper scripts
   inside skills keep working.
2. **Single-style harnesses inline every applicable rule.** Lazy rules normally
   contain absolute source paths; replacing them with relative paths is
   unreliable because harnesses may resolve those paths against the project
   working directory rather than the rule file's directory. Inlining makes the
   export genuinely standalone.
3. **`mdc` harnesses copy the rule files** to `<harness>/rules/<slug>.mdc`,
   preserving bytes and frontmatter. The harness continues to apply its own
   `alwaysApply`/glob semantics.
4. **Skills are copied** to `<harness>/skills/<name>/`. Universal and
   platform-tagged skill filtering is identical to `build`.
5. **No `autogen-<name>.md` cache file** is written into the export. The final
   rule file is the artifact.
6. **`import.sh` has no dotagents dependency.** It replaces managed rules and
   skills on the destination machine and accepts `--yes` for non-interactive
   use. A short `README.md` records the per-harness destinations.
7. Absolute paths written inside user-authored rule or skill bodies cannot be
   rewritten by dotagents; only dotagents-generated references are made
   portable.

## Manifest and check mode

The destination root contains a deterministic JSON manifest with sorted
directories and files, no timestamps, and no machine-specific paths. It lets a
re-export remove stale managed paths while leaving unmanaged content alone, and
it makes `--check` stable enough to commit.

`--check` plans without writing: it reports missing or changed files by
comparing bytes, stale manifest-managed paths, and a missing or different
manifest. Extra untracked files in the destination are ignored because dotagents
does not manage them.

Export refuses to traverse symlinks while writing, rejects a symlinked
destination root, validates every manifest path as a relative path inside the
destination, and rejects duplicate or file/directory-overlapping manifest
entries before deleting anything.
