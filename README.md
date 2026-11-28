# Live Stats for Blender

[![Blender](https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fmttfntn%2Flive-stats-blender%2Fmain%2Flive_stats%2Fblender_manifest.toml&query=%24.blender_version_min&label=Blender&color=E87D0D&logo=blender&logoColor=white)](https://www.blender.org/download/)
[![Release](https://img.shields.io/github/v/release/mttfntn/live-stats-blender)](https://github.com/mttfntn/live-stats-blender/releases/latest)
[![Download size](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fmttfntn%2Flive-stats-blender%2Fmain%2F.github%2Fbadges%2Fsize.json)](https://github.com/mttfntn/live-stats-blender/releases/latest)
[![Tests](https://github.com/mttfntn/live-stats-blender/actions/workflows/tests.yml/badge.svg)](https://github.com/mttfntn/live-stats-blender/actions/workflows/tests.yml)
[![License](https://img.shields.io/github/license/mttfntn/live-stats-blender)](LICENSE)
[![Language](https://img.shields.io/github/languages/top/mttfntn/live-stats-blender)](https://github.com/mttfntn/live-stats-blender)

Small **CPU, RAM, GPU, VRAM and GPU temperature** bars at the right end of Blender's status bar, for the **whole PC** or for **Blender only**.

```
Memory: 119.7 MiB | VRAM: 0.7/31.4 GiB | 5.3.0   🖥 [CPU 3%] [RAM 31%] [GPU 1%] [VRAM 10%] [TEMP 43°]
```

- **🖥 Whole PC** (blue bars): usage of the whole computer, like Task Manager's Performance tab. Percentages.
- **Blender Only** (orange bars, Blender logo): usage of this Blender. RAM and VRAM show **Blender's own Memory and VRAM figures**, the same numbers as the text next to the bars, and each bar fills by its share of the total.
- Click the icon before the bars to switch. The bars update once per second.

**Requires Blender 5.3.** No other version is supported. Works best on **Windows with an NVIDIA GPU** (see [Good to know](#good-to-know)).

## Installation
1. Download `live_stats-<version>.zip` from the [latest release](https://github.com/mttfntn/live-stats-blender/releases/latest).
2. In Blender, open **Edit › Preferences › Get Extensions**.
3. Open the **▾** menu at the top right, choose **Install from Disk…** and pick the zip.
4. The add-on is enabled automatically. If not, enable it under **Add-ons** (search "Live Stats").

To update, install the new zip the same way. It replaces the old version.

## Settings
In **Edit › Preferences › Add-ons › Live Stats**:

| Setting | Default | What it does |
|---|---|---|
| Measure | Whole PC | Whole PC or Blender Only (same as the icon before the bars) |
| CPU, RAM, GPU, VRAM, GPU Temp | all on | Which bars to show. Hidden bars aren't measured |
| Toggle Button | on | Show the Whole PC / Blender Only icon before the bars |
| Bar Width | 4 | Width of each bar |
| Update Interval | 1 s | How often the bars refresh |
| Color by Mode | on | Bar color follows the mode |
| Whole PC / Blender Only colors | your theme's color / orange | The two bar colors |

## Good to know
- **What Blender Only measures.** RAM and VRAM are Blender's own *Memory* and *VRAM* figures from its status bar, so they match exactly. If you hide those in Blender's status bar settings, the bars fall back to what Windows reports for Blender (larger, because it also counts Python, libraries and render engines). CPU is Blender's share of all cores. GPU is Blender's busiest GPU engine, as in Task Manager. GPU temperature is always the whole GPU.
- **The bar color is your theme's progress-bar color.** Blender can't color one widget, so in Blender Only mode other progress bars (such as render progress) also turn orange. Your own color comes back when you switch to Whole PC or disable the add-on.
- **GPU, VRAM and temperature need an NVIDIA GPU** (they're read from the NVIDIA driver). Without one, those bars are hidden.
- **Platforms.** Made and checked on Windows. On Linux, CPU and RAM work (tested in CI) and Blender Only GPU % isn't available. macOS isn't tested; there, Whole PC CPU and RAM need the `psutil` module.
- **Cost:** one update takes about 13 µs in Whole PC mode and about 60 µs in Blender Only mode, once per second. The status bar is only redrawn when a number changes.
- It doesn't add anything to your files. Settings live in your Blender preferences.

## Contributing
Bug reports, ideas and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Security problems go through [SECURITY.md](SECURITY.md).

## For developers
- [HANDOVER.md](HANDOVER.md): how the project works and how to change, test and release it.
- [AGENTS.md](AGENTS.md): the same, compact, for AI coding assistants.

## License
[GPL-3.0-or-later](LICENSE). © Matteo Fontana.
