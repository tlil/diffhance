# diffhance

A tiny, cross-platform utility that preprocesses each side of a diff
before diffing — so a noisy single-line JSON diff becomes a clean,
field-by-field diff, an unformatted XML diff becomes a structural diff,
and so on.

It follows the UNIX philosophy: it does one thing, it composes with
`git`, `diff`, `delta`, `difft`, `hunk`, and friends, and it exits with the same
codes `diff(1)` does (0 = identical, 1 = differ, ≥2 = error).

## Install

Download a [release binary](https://github.com/tlil/diffhance/releases/latest)
for Linux (x86-64 or ARM64), macOS (Apple Silicon, macOS 15+), or Windows
(x86-64 or ARM64). Windows support is experimental. Put `diffhance` or
`diffhance.exe` on your `PATH`. Install `diff` and any preprocessors or
renderers you use separately.

To build from source, install [Blood](https://github.com/anomalyco/blood)
and the native build tools for your platform. `package.blood` pins the
compiler version. From the repository root:

```sh
blood build --release -o diffhance
./diffhance --help
```

### Test and benchmark

On macOS or Linux, with Python 3, Git and standard shell tools:

```sh
blood test
blood check
blood lint
python3 cli_test.py ./diffhance
python3 bench.py ./diffhance --sequential ./diffhance
```

The benchmark uses temporary fixtures and checks exit codes and matching stdout.
It rotates executable order and reports median wall and child CPU times across
31 runs after three warmups per case. Times include process startup, staging,
shells and external tools. The JSON case runs only when `jq` is on `PATH`.

## Quick start

```sh
# Diff two JSON files after running jq on both
diffhance --pre 'jq -S .' old.json new.json

# Pipe through delta for a pretty side-by-side view
diffhance --pre 'jq -S .' -d 'delta --paging=never' old.json new.json

# Review the preprocessed pair interactively in Hunk
diffhance --pre 'jq -S .' -d hunk old.json new.json

# Only preprocess files whose basename matches a glob
diffhance -r '*.json:jq -S .' -r '*.xml:xmllint --format -' a b

# Load preprocessing rules from a config file
diffhance --config ~/.config/diffhance/rules a.json b.json

# Inspect the resolved rule set in application order
diffhance --print-rules

# Inspect default config file locations
diffhance --print-config-dirs

# Just emit the preprocessed file paths and pipe them yourself
read L R < <(diffhance --print --pre 'jq -S .' a.json b.json)
diff -u "$L" "$R"
```

## Use as a `git` external diff driver

`git` invokes its external diff with 7 positional args
(`path old-file old-hex old-mode new-file new-hex new-mode`).
The `--git` flag tells diffhance to interpret them.

```sh
# One-off (note: GIT_EXTERNAL_DIFF is split on whitespace by git, so the
# diffhance binary must live at a path without spaces — symlink it if needed)
GIT_EXTERNAL_DIFF="diffhance --git --rule '*.json:jq -S .'" git diff HEAD~1 HEAD

# Pipe the result through delta
GIT_EXTERNAL_DIFF="diffhance --git -r '*.json:jq -S .'" git diff HEAD~1 HEAD | delta
```

In `--git` mode diffhance exits 0 when the files differ, because git treats
any non-zero exit from an external diff as fatal. Real preprocessing or diff
backend errors still return non-zero.

### `git` shorthand

`diffhance [flags] git [args...]` is shorthand for the one-off invocation
above: it runs `git diff [args...]` (resolving `git` from your `PATH` as
usual) with `GIT_EXTERNAL_DIFF` set to this diffhance binary in `--git`
mode. Any flags given before `git` are forwarded to the external-diff
command, and diffhance exits with `git diff`'s exit code.

```sh
# Equivalent to GIT_EXTERNAL_DIFF="diffhance --git -r '*.json:jq -S .'" git diff HEAD~1 HEAD
diffhance -r '*.json:jq -S .' git HEAD~1 HEAD

# Args after "git" pass straight through to git diff
diffhance git --staged -- path/to/file.json
```

## Use with Hunk

Install [Hunk](https://www.hunk.dev/docs/start/install/) first. For a single
file pair, use `hunk` as the diff backend:

```sh
diffhance --pre 'jq -S .' --diff hunk old.json new.json
```

Diffhance invokes `hunk difftool -- LEFT RIGHT PATH`, passing Hunk the staged
preprocessed files plus the original display path. You can include Hunk review
options by spelling out the subcommand:

```sh
diffhance --pre 'jq -S .' --diff 'hunk difftool --theme github-dark-default' old.json new.json
```

For Git changes that need preprocessing, choose between two workflows:

```sh
# Open one Hunk review per changed file. The git shorthand disables Git's
# pager so Hunk retains direct access to the terminal.
diffhance -r '*.json:jq -S .' --diff hunk git --staged

# Review the entire preprocessed changeset in one Hunk session (recommended
# when preprocessing a full changeset).
diffhance -r '*.json:jq -S .' git --staged | hunk patch -
```

These are preprocessing-aware alternatives to Hunk's native Git integrations.
Hunk's official pair-oriented Git difftool setup, which does not run diffhance,
is:

```sh
git config --global diff.tool hunk
git config --global difftool.hunk.cmd 'hunk difftool "$LOCAL" "$REMOTE" "$MERGED"'
git config --global difftool.prompt false
git difftool
```

Use `diffhance --diff hunk git ...` instead when those file pairs need
preprocessing. For an ordinary full changeset that needs no preprocessing,
Hunk recommends its native `hunk diff` command.

To make full-changeset reviews automatic, configure Hunk as your Git pager as
described in its [Git pager guide](https://www.hunk.dev/docs/workflows/git-pager-and-difftool/):

```sh
git config --global core.pager "hunk pager"
diffhance -r '*.json:jq -S .' git --staged
```

With pager integration, `git diff` supplies the complete patch to Hunk. Use
the direct `--diff hunk` backend instead when pair-by-pair review is preferable.

## Flags

| Flag                                | Description                                                                                                              |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `-p, --pre CMD`                     | Shell pipeline applied to both sides (file streamed on stdin)                                                            |
| `--pre-left CMD`, `--pre-right CMD` | Per-side overrides                                                                                                       |
| `-r, --rule GLOB:CMD`               | Apply `CMD` when the file's basename matches `GLOB` (repeatable; matching rules are chained in order). Ignored if `--pre`/`--pre-*` is set. |
| `-c, --config PATH`                 | Read rules from `PATH`, one `GLOB:CMD` per line. Blank lines and lines starting with `#` are ignored.                    |
| `-d, --diff CMD`                    | Diff backend (default `diff -u`). Receives the two preprocessed paths; bare `hunk` invokes `hunk difftool` with the original display path. |
| `--git`                             | Treat positional args as git's external-diff invocation                                                                  |
| `git [args...]`                     | Shorthand: run `git diff [args...]` with `GIT_EXTERNAL_DIFF` set to this binary; preceding flags are forwarded           |
| `--print`                           | Skip diffing; print `LEFT-PATH\tRIGHT-PATH` of the preprocessed files                                                    |
| `--print-rules`                     | Print resolved rules to stdout, one per line, then exit                                                                  |
| `--print-config-dirs`               | Print default config file locations checked, one per line, then exit                                                     |
| `--no-color`                        | Don't auto-inject `--color=always` into the default `diff` backend                                                       |
| `--sequential`                      | Finish left preprocessing before starting the right side.                                                               |
| `--version`                         | Print the release name (`dev` for local builds).                                                                         |
| `-h, --help`                        | Show help                                                                                                                |

## Rules config

Rules config files use the same `GLOB:CMD` format as `--rule`, one rule per
line. Existing default configs are loaded automatically from `diffhance/rules`
under the platform config directories, then appended after any explicit
`--rule` or `--config` rules.

When multiple rules match the file basename, diffhance applies them in resolved
rule order as a shell pipeline. For example, `-r '*.json:jq -S .'
-r 'config.*:grep -v secret'` runs `jq -S . | grep -v secret` for
`config.json`.

Default locations:

| Platform | Locations |
| -------- | --------- |
| macOS | `~/Library/Application Support/diffhance/rules`, `~/.config/diffhance/rules`, `/Library/Application Support/diffhance/rules` |
| Linux/Unix | `$XDG_CONFIG_HOME/diffhance/rules` or `~/.config/diffhance/rules`, plus each `$XDG_CONFIG_DIRS/diffhance/rules` or `/etc/xdg/diffhance/rules` |
| Windows | `%AppData%\diffhance\rules`, `%ProgramData%\diffhance\rules` |

## How preprocessing works

Diffhance runs left and right preprocessing concurrently when both
sides have commands. Each side still runs its rules in order. Diagnostics
are reported left first. Use `--sequential` when commands
share state or the right command must not run if the left fails.

Each side is streamed through the preprocessor as
`sh -c "<CMD>"` (or `cmd /C` on Windows) with the source file on
stdin and the captured stdout written to a temp file. That means any
pipeline works:

```sh
diffhance --pre 'jq -S . | grep -v "id":' a.json b.json
diffhance -r '*.proto:buf format -' a.proto b.proto
diffhance -r '*.png:identify -verbose -' a.png b.png
```

Temp files are deleted on exit unless `--print` is given.

## License

MIT
