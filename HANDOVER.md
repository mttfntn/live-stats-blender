# Handover: Live Stats

## What it is
A Blender add-on (extension format) that draws small CPU, RAM, GPU, VRAM and GPU temperature bars at the right end of the status bar, measured for the whole PC or for this Blender process only, with a button to switch and a bar color per mode. User-facing description: [README.md](README.md).

- Language: Python, one module, no dependencies (system calls through `ctypes`; `psutil` is used on Linux/macOS only if it happens to be installed).
- Supported: **Blender 5.3 only** (manifest `blender_version_min = 5.3.0`, `blender_version_max = 5.4.0`). Code for older Blender versions was removed on purpose.
- Platforms: made and checked on **Windows 11 with an NVIDIA GPU**. Linux runs in CI (headless). macOS is untested.
- License: GPL-3.0-or-later. Not a fork.
- Repository: `github.com/mttfntn/live-stats-blender` (public), branch `main`.

## What you need
- Blender 5.3. On this machine: `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`.
- Python 3 (any recent version) for `build.py`.
- `git` and the GitHub CLI `gh`, logged in, for releases.

## Files

| Path | What it is |
|---|---|
| `live_stats/__init__.py` | The whole add-on: readers, sampling, status bar drawing, theme color, preferences, toggle operator, registration |
| `live_stats/blender_manifest.toml` | Extension manifest. **The only place the version number lives** |
| `tests/test_blender.py` | Blender-side tests (run headless) |
| `tests/fakes.py` | Fake readers with fixed values, used by the tests and the snapshot |
| `tests/snapshot.py` | Behaviour snapshot: dumps what the bars show for every scenario and setting to JSON, to compare two versions of the code |
| `build.py` | Builds `dist/live_stats-<version>.zip` (manifest + module + LICENSE) |
| `.github/workflows/tests.yml` | CI: tests on Blender 5.3.0 without and with `psutil`, build and validate the package |
| `.github/workflows/release.yml` | Release: on a `vX.Y.Z` tag, test, build, publish a GitHub release, update the download-size badge on `main` |
| `.github/scripts/get-blender.sh` | Downloads Blender 5.3.0 for CI with retries, mirrors and a checksum |
| `.github/scripts/update-size-badge.sh` | Release step: writes the zip's size to `.github/badges/size.json` on `main` |
| `.github/badges/size.json` | The download-size badge's data, written by the release job |
| `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md` | Bug report and feature request forms, pull request checklist |
| `CONTRIBUTING.md`, `SECURITY.md` | How to contribute; how to report security problems privately |
| `LICENSE` | GPL-3.0 text (also shipped in the zip) |
| `README.md`, `HANDOVER.md`, `AGENTS.md` | Docs. Not shipped in the zip |

## How it works
1. **Readers.** One small function per number, all returning `None` when unavailable:
   - Whole PC: `_sys_cpu` (Windows `GetSystemTimes` delta; `/proc/stat` or `psutil` elsewhere), `_sys_ram`, `_total_ram`.
   - Blender only: `_proc_cpu` (`os.times()` delta divided by wall time × cores), `_proc_ram_bytes` (working set / RSS).
   - GPU via NVIDIA's NVML (ships with the driver, loaded with `ctypes`): `_gpu_util`, `_gpu_mem`, `_gpu_temp`. Loaded once; if it fails, GPU bars are hidden.
   - Blender's own GPU % and VRAM on Windows: `_proc_gpu` reads the performance counters `\GPU Engine(pid_<pid>_*)\Utilization Percentage` (busiest engine) and `\GPU Process Memory(pid_<pid>_*)\Dedicated Usage` through PDH. That's the same source as Task Manager.
   - Blender's own Memory and VRAM figures: `_blender_reported` parses `Screen.statusbar_info()`, the text Blender's status bar shows.
2. **Timer.** `_tick` is a persistent timer (default every 1 s). It calls `_sample(prefs)`, which runs only the readers that the visible bars need, formats `(text, fill)` pairs and stores them in `_display`. It tags the status bar for redraw only when a shown text changed.
3. **Drawing.** `draw_status`, appended to `STATUSBAR_HT_header`, draws the toggle button and one `layout.progress` bar per `_display` entry. It reads nothing else, so drawing costs nothing.
4. **Modes.** The `source` preference is `SYSTEM` (Whole PC) or `BLENDER`. Changing it (from the button, operator `livestats.toggle_source`, or the preferences) restarts the CPU deltas, closes PDH when leaving Blender Only, recolors and resamples at once. In Blender Only mode RAM and VRAM prefer Blender's own figures and fall back to the Windows numbers when Blender's status bar doesn't show them.
5. **Color.** Blender can't color one widget, so the bars use the theme's progress color `wcol_progress.item`. `_apply_color` writes `color_pc` or `color_blender` into it. On first run, `_apply_color_deferred` copies the theme's existing color into `color_pc` (flag `pc_color_captured`) so a custom theme isn't overwritten. Disabling the add-on writes `color_pc` back.

## How to make a change
1. Edit `live_stats/__init__.py`.
2. Run the tests (below). Add a test for any behaviour you change or bug you fix.
3. If the change should not alter results, run the behaviour snapshot on the old and new code and compare (below).
4. To try it by hand, build the zip and install it in a **scratch profile**, never your everyday one (below).
5. Commit small, clear steps and push to `main`. CI must be green.

## How to run the tests
Always isolated: a scratch profile and `--factory-startup`, never a running Blender or your real profile.

```bash
export BLENDER_USER_CONFIG=/tmp/ls/config BLENDER_USER_SCRIPTS=/tmp/ls/scripts BLENDER_USER_EXTENSIONS=/tmp/ls/extensions
blender --background --factory-startup --python tests/test_blender.py
```
This prints `PASS`/`FAIL` per test, then `N/N passed` (19 tests). The exit code is 1 on any failure. `test_real_readers_on_this_machine` prints the real readings, which shows which code path ran.

Behaviour comparison between two versions:
```bash
mkdir -p /tmp/old && git archive <old-commit> live_stats | tar -x -C /tmp/old
blender --background --factory-startup --python tests/snapshot.py -- /tmp/old old.json
blender --background --factory-startup --python tests/snapshot.py -- .        new.json
```
Then compare the two files: identical means no change. The snapshot is deterministic (two runs of the same code are identical). It covers 5 reading scenarios × 2 modes × all 32 combinations of the bar toggles, plus status bar parsing, colors and number formatting.

Trying the built package by hand, in a throwaway profile:
```bash
python build.py
blender --factory-startup --command extension validate dist/live_stats-<version>.zip
```
Then start Blender with the same `BLENDER_USER_*` variables and install the zip from **Preferences › Get Extensions › Install from Disk**.

## How to make a release
1. Bump `version` in `live_stats/blender_manifest.toml`.
2. Nothing to change in `README.md`: the badges read GitHub, the manifest and `.github/badges/size.json`.
3. Run the tests locally. Commit and push to `main`. Wait for the Tests workflow to pass (`gh run list`).
4. Create an **annotated** tag whose message is the release notes, and push it:
   ```bash
   git tag -a vX.Y.Z -m "What changed"
   git push origin vX.Y.Z
   ```
5. The Release workflow tests again, checks that the tag matches the manifest version, builds the zip, publishes the release with the tag message as notes, and commits the zip's size to `.github/badges/size.json` on `main` (`.github/scripts/update-size-badge.sh`). Pull afterwards (`git pull`), since that adds a commit. Check with `gh release view vX.Y.Z`.

## Bringing in updates from the original project
Not applicable: this project is not a fork.

## Things to know
- **`.github/badges/size.json` is written by the release job.** The README's download-size badge reads it (shields.io can't read release-download URLs). Don't edit or delete it by hand. After a release, `main` has one extra commit from `github-actions[bot]`, so pull before your next change.
- **Theme colors are 8-bit.** Writing `wcol_progress.item` and reading it back gives a slightly different float (0.050 → 0.051). Compare with `_same_color`, not `==`. Every theme write marks the preferences as changed (`is_dirty`), so `_apply_color` writes only when the color really differs (tested).
- **`AddonPreferences` doesn't support `prefs["key"] = value`** ("id properties not supported for this type"). Assign the property; its update callback will run.
- **`ctypes.windll` is shared with every other add-on.** This module uses its own `ctypes.WinDLL("kernel32")` so setting `argtypes` can't break anyone else. `GetCurrentProcess` returns a pseudo-handle (-1), which needs `restype = HANDLE` or ctypes overflows.
- **NVML can't report per-process VRAM on Windows** (WDDM): it returns "not available". That's why Blender Only uses PDH and Blender's own figures.
- **Blender 5.3 on Windows uses Vulkan by default**, so OpenGL memory queries return nothing. `statusbar_info()` is the reliable way to get Blender's own VRAM figure.
- **Headless Blender has no windows**, so `_blender_reported()` returns `None` and the timer's one-shot color function never runs by itself. The tests call `_sample()` and `_apply_color_deferred()` directly, with fake readers.
- **Don't give operator or preferences classes docstrings.** Blender shows them as tooltips. Use `#` comments.
- `bl_info` was removed on purpose: extensions read the manifest.
- An earlier single-file version was installed as a legacy add-on in `scripts/addons/live_stats.py`. It has the same module name but isn't the extension; if both are enabled, the bars are drawn twice.

## Known limits
- GPU, VRAM and temperature need an NVIDIA GPU (NVML). Only GPU 0 is read.
- Blender Only GPU % (and the VRAM fallback) needs Windows (PDH). On Linux those are hidden unless Blender's status bar shows VRAM.
- macOS is untested. Without `psutil`, Whole PC CPU stays at 0% and RAM is hidden there, because the fallback reads `/proc`.
- The Blender Only colour also recolors every other progress bar in Blender while it's active (theme-wide).
- The bars were checked visually in Blender 5.3 on Windows only. CI runs headless on Linux, so it can't test drawing.
