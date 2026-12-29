# AGENTS.md

## Repo Shape
- Single-package Blood CLI at the repo root. `package.blood` pins the toolchain. `main.blood` coordinates staging, `options.blood` and `glob.blood` resolve rules, and `stage.blood`, `process.blood` and `backend.blood` handle file and child-process I/O.
- Unit tests live in `*_tests.blood`; `cli_test.py` exercises the executable on Linux and macOS.
- Avoid committing local executables and `dist/` artifacts.

## Commands
- Run `blood test` while iterating. Finish with `blood check` and `blood lint`.
- Build local CLI: `blood build --release -o diffhance`.
- Run integration tests against the fresh build: `python3 cli_test.py ./diffhance`.
- Compare default and sequential preprocessing: `python3 bench.py ./diffhance --sequential ./diffhance`.

## Verification And Landing
- Retain the cheap full suite for Blood changes, including exit-code, shell, Git and backend regressions. Documentation-only edits do not require tests or builds.
- Use native tests and a local build as appropriate during iteration. Do not replay CI's platform/release matrix locally for unrelated edits; platform-sensitive or release-build changes warrant the relevant additional checks. Keep CI's full matrix and release checks.
- Record successful verification commands and the revision or worktree state tested. Reuse those results when landing if the relevant code, configuration and toolchain inputs are unchanged; committing alone does not require rerunning them.
- After a rebase, inspect upstream changes and conflict resolutions and rerun checks whose inputs changed. Follow required repository and upstream checks, confirm required CI outcomes for the landed revision, and report any verification omissions accurately.
- Preserve the existing guarded toolchain installation and download cache. Do not add a cache layer or clear caches or snapshots without evidence of a problem.

## Behavior To Preserve
- Exit codes intentionally mirror `diff(1)`: `0` identical, `1` different, `>1` error.
- In `--git` mode, a backend diff exit code of `1` is swallowed to `0` because Git treats non-zero external diff exits as fatal.
- Preprocessors and diff backends run through a shell: `/bin/sh -c` except Windows, where `ComSpec /C` or `cmd /C` is used.
- `--rule GLOB:CMD` matches only `filepath.Base(displayPath)`; all matching rules are applied in resolved order as a shell pipeline; explicit `--pre` / `--pre-left` / `--pre-right` override rules.
- Staged temp paths preserve safe relative `displayPath` directories under `l/` and `r/` so diff headers remain meaningful; unsafe or unrelated absolute display paths fall back to a basename.
- `--config PATH` reads rules as one `GLOB:CMD` per line, ignoring blank lines and lines starting with `#`; config rules are inserted where the flag appears.
- Existing default rules configs are auto-loaded from platform config locations as `diffhance/rules` and appended after explicit `--rule` / `--config` rules; missing default config files are ignored.
- `--print` keeps temp files and prints their paths separated by a tab; normal diff mode deletes temp files on exit.
- `--print-rules` prints the resolved rules to stdout, one per line, after explicit and default configs are loaded; it exits without requiring positional file args or running preprocess/diff.
- `--print-config-dirs` prints the default config file paths checked, one per line, without reading them; it exits without requiring positional file args or running preprocess/diff.
- Default diff backend is `diff -u`; color injection only appends `--color=always` for bare `diff` when stdout is a terminal and `NO_COLOR` is unset.
- Bare `diff` backends get `--label l/... --label r/...` for clean unified diff headers; `delta` backends receive a labeled `diff -u` stream; other non-Hunk custom backends and already-labeled diff commands are left unchanged.
- Bare `hunk` backends expand to `hunk difftool -- LEFT RIGHT PATH`; explicit `hunk difftool` options are preserved, staged paths supply the content, and the unsanitized right display path supplies `PATH`. Diffhance compares the staged files for its `0`/`1` result because Hunk uses exit `1` for application errors, and the `git` shorthand disables Git's pager for direct Hunk backends so Hunk retains terminal access.
- `diffhance [flags] git [args...]` runs `git diff [args...]` with `GIT_EXTERNAL_DIFF` set to the current binary in `--git` mode. Forward flags with POSIX quoting even on Windows, propagate Git's exit code, and honor `--` before `git`.
- Preprocess both sides concurrently only when both have commands and `--sequential` is absent. Keep scratch paths independent, join before cleanup, and report diagnostics left first.

## CI
- `.github/workflows/build.yml` runs Blood and CLI tests before building `linux-{amd64,arm64}`, `windows-{amd64,arm64}`, and `macos-arm64` artifacts under `dist/<target>/`.
- When updating the compiler pin, update `.agents/setup` with the corresponding release archive checksums.
