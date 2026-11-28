# AGENTS.md: Live Stats (Blender add-on)

CPU / RAM / GPU / VRAM / GPU-temp bars at the right of Blender's status bar, for the whole PC or Blender only, with a toggle button and per-mode bar color. Blender **5.3 only**. Extension format, one module, no dependencies (ctypes). Python. GPL-3.0-or-later. Not a fork. Public repo `github.com/mttfntn/live-stats-blender`, branch `main`. Human docs: `HANDOVER.md`.

## Commands
```
blender --background --factory-startup --python tests/test_blender.py [-- <addon_parent_dir>]   # 19 tests, exit 1 on failure
blender --background --factory-startup --python tests/snapshot.py -- <addon_parent_dir> out.json # behaviour dump
python build.py                                                                                  # -> dist/live_stats-<ver>.zip
blender --factory-startup --command extension validate dist/live_stats-<ver>.zip
```
Windows Blender: `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`.

**Isolation** (required): never test in the user's running Blender (it may be reachable through an MCP socket on port 9876; don't use that for tests) or their real profile. Set `BLENDER_USER_CONFIG`, `BLENDER_USER_SCRIPTS` and `BLENDER_USER_EXTENSIONS` to scratch dirs, and use `--factory-startup`. For GUI checks, start a separate Blender with those variables, install the zip with `bpy.ops.extensions.package_install_files`, use a timer to screenshot (`bpy.ops.screen.screenshot` under `temp_override`) and quit.

## Architecture (`live_stats/__init__.py`)
- **Readers** (each returns `None` if unavailable; tests replace them by name via `tests/fakes.py`, keep the names): `_sys_cpu`, `_proc_cpu`, `_sys_ram`, `_total_ram`, `_proc_ram_bytes`, `_gpu_util`, `_gpu_mem`, `_gpu_temp`, `_proc_gpu(want_util, want_mem)`, `_blender_reported()`.
  - Windows: kernel32 via a private `ctypes.WinDLL`. Elsewhere: `psutil` if importable, else `/proc`.
  - NVML (`nvml.dll` / `libnvidia-ml.so.1`), GPU 0, loaded once (`_nvml`: None = untried, False = unavailable).
  - PDH (Windows): wildcard counters `\GPU Engine(pid_<pid>_*)\Utilization Percentage` (max) and `\GPU Process Memory(pid_<pid>_*)\Dedicated Usage` (sum). Opened lazily, closed when leaving Blender Only.
  - `_blender_reported`: regex over `wm.windows[0].screen.statusbar_info()` for `Memory:` and `VRAM: a/b`, units B..TiB, decimal comma accepted.
- **Data flow**: persistent timer `_tick` (every `interval`, 1 s) → `_sample(prefs)` (runs only readers for visible bars; CPU always sampled in both modes to keep deltas fresh) → `_display = [(text, fill 0..1)]` → status bar `tag_redraw()` only if the texts changed → `draw_status` (appended to `STATUSBAR_HT_header`) draws toggle button + `layout.progress` bars from `_display` only.
- Blender Only: RAM/VRAM prefer Blender's own figures; fallback `_proc_ram_bytes` / PDH. Text in MB/GB (`_size`; VRAM always GB), fill = share of total. Whole PC: percentages (`_pct`).
- **Color**: theme `wcol_progress.item` = `color_pc` or `color_blender` (`_apply_color`). First run copies the theme's own color into `color_pc` (`_capture_theme_color`, hidden flag `pc_color_captured`, only in SYSTEM mode). `unregister` restores `color_pc`.
- Preferences `LIVESTATS_Preferences` (`bl_idname = __name__`): `source` (SYSTEM/BLENDER, update `_on_source_change`), `show_cpu/ram/gpu/vram/temp`, `show_toggle`, `bar_width`, `interval`, `color_bars`, `color_pc`, `color_blender`, `pc_color_captured`. Operator `livestats.toggle_source`.

## Rules and pitfalls
- No docstrings on Operator/AddonPreferences classes (tooltips). Use `#` comments.
- No fallbacks for old Blender (`layout.progress` exists since 4.0; 5.3 only).
- Theme colors are 8-bit: compare with `_same_color` (±0.5/255). Each theme write sets `prefs.is_dirty` (tested), so don't write unchanged colors.
- `AddonPreferences["key"] = v` raises "id properties not supported for this type". Assign the property.
- Don't hide errors in one-shot paths: they print with `traceback.print_exc()`. The hot `_tick` path catches and clears `_display` so a failing reader never breaks the UI timer.
- `GetCurrentProcess()` needs `restype = HANDLE` (pseudo-handle -1 overflows otherwise). Never set attributes on the shared `ctypes.windll`.
- NVML has no per-process VRAM on Windows WDDM. Blender 5.3 on Windows uses Vulkan, so OpenGL memory queries don't work; use `statusbar_info()`.
- Headless: no windows, so `_blender_reported()` → `None`; the one-shot `_apply_color_deferred` timer doesn't fire. Call it directly in tests.
- Manifest `tagline` max 64 chars.
- The version lives only in `blender_manifest.toml`. No `bl_info`.

## How changes were verified (handover pass, Nov 2026)
- Baseline = commit `12d5ee2` (the single-file add-on exactly as installed, SHA-256 identical). 17 tests written against it: 17/17. Two regression tests added later fail on the baseline. Final: 19/19.
- `tests/snapshot.py` (320 sample cases + parsing, colors, formatting): **identical** between the baseline and the final code; two runs of each identical.
- Bugs reproduced, then fixed: enabling overwrote a custom theme color (red → blue); re-applying an unchanged color set `is_dirty`.
- `except` blocks instrumented over the tests plus 4,000 real `_tick` calls: only the test's injected error fired.
- Timing (`_sample`, 2,000 calls): Whole PC 12.6 → 12.8 µs, Blender Only 60.5 → 60.8 µs (unchanged).
- Isolated GUI Blender 5.3 on Windows (scratch profile): zip installs as `bl_ext.user_default.live_stats`; Whole PC blue bars; toggle → orange bars, `RAM 39 MB` / `VRAM 0.7 GB` matching `Memory: 39.2 MiB | VRAM: 0.7/31.4 GiB`; disable restores the theme color. Checked by screenshot.

## Release checklist
1. Bump `version` in `live_stats/blender_manifest.toml` (README badges read it and the release; the release job writes `.github/badges/size.json`).
2. Run the tests locally. Commit and push to `main`. Confirm Tests is green (`gh run list`).
3. `git tag -a vX.Y.Z -m "<notes>"`, then `git push origin vX.Y.Z`.
4. Watch Release (`gh run watch`). Check `gh release view vX.Y.Z` has the zip, and the download-size badge updated. `git pull` (the release adds the badge commit).

## Git and CI
- Single branch `main`, remote `origin`; no other branches. The release job commits `.github/badges/size.json` to `main` as `github-actions[bot]` (via `.github/scripts/update-size-badge.sh`, rebase + retry), so `git pull` after a release. Don't hand-edit that file. Small commits, clear messages. `.gitattributes` forces LF.
- `tests.yml`: push to main, PRs, manual, and `workflow_call`. Blender 5.3.0 via `.github/scripts/get-blender.sh` (official server + 3 mirrors, curl retries, SHA-256 check); only the tarball is cached. Tests run twice: without `psutil` (`/proc` path) and with `psutil` (installed to a dir, `--python-use-system-env` + `PYTHONPATH`, `LIVE_STATS_EXPECT_PSUTIL=1` makes the test assert it was used). Build + `extension validate`. **No workflow artifacts**.
- `release.yml`: on tag `v*.*.*` → reuses tests → fetches the tag object explicitly (checkout only gets the commit) → tag must equal the manifest version and be annotated → notes from the tag message → `gh release create --verify-tag` with the zip → size to `.github/badges/size.json` on `main` (job-token pushes don't trigger Tests).
- `dist/` and `*.zip` are gitignored.
