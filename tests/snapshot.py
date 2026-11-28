"""
Behaviour snapshot used to prove that refactors don't change what Live Stats shows.

With fake readings (tests/fakes.py), it records what the status bar would show
(`_sample()` text and fill of every bar) for every scenario, both sources and all
32 combinations of the five bar toggles; which readers each combination calls;
how Blender's own status bar text is parsed for a set of sample strings; and
the theme color after every source / color setting change. Writes JSON.

    blender --background --factory-startup --python tests/snapshot.py -- <addon_parent_dir> <out.json>

Run it on the old code and on the new code and diff the two files.
"""

import itertools
import json
import os
import sys
import types

import addon_utils
import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, os.path.abspath(ARGS[0]))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
OUT = ARGS[1]
MODULE = "live_stats"

import fakes  # noqa: E402

SHOWS = ("show_cpu", "show_ram", "show_gpu", "show_vram", "show_temp")

STATUSBAR_SAMPLES = [
    "TEMP | Cube | Verts:8 | Objects:1/3 | Memory: 119.7 MiB | VRAM: 0.7/31.4 GiB | 5.3.0",
    "Scene | Memory: 512 KiB | 5.3.0",
    "Memory: 1.5 GiB | VRAM: 12.3/24.0 GiB",
    "Memory: 1,5 GiB | VRAM: 0,7/31,4 GiB",
    "Memory: 900 B",
    "Memory: 2.0 TiB | VRAM: 512/8192 MiB",
    "VRAM: 0.7/31.4 GiB | 5.3.0",
    "Verts:8 | Objects:1/3 | 5.3.0",
    "",
]


def rnd(x):
    return None if x is None else round(x, 9)


def snapshot_sample(m, p):
    out = {}
    for scen, values in fakes.SCENARIOS.items():
        for source in ("SYSTEM", "BLENDER"):
            for combo in itertools.product((False, True), repeat=5):
                fk, restore = fakes.install(m, values)
                try:
                    # Set without triggering the update callback's tick through real readers
                    p.source = source
                    for name, on in zip(SHOWS, combo):
                        setattr(p, name, on)
                    for k in fk.calls:
                        fk.calls[k] = 0
                    shown = m._sample(p)
                    key = "%s|%s|%s" % (scen, source, "".join("1" if c else "0" for c in combo))
                    out[key] = {
                        "bars": [[t, rnd(f)] for t, f in shown],
                        # Which readers ran (not how often: the CPU readers keep both deltas fresh)
                        "readers": sorted(k for k, n in fk.calls.items() if n),
                    }
                finally:
                    restore()
    for name in SHOWS:
        setattr(p, name, True)
    p.source = 'SYSTEM'
    return out


class _Stub:
    """Stands in for `bpy` inside the module so _blender_reported() sees a given status bar text."""

    def __init__(self, text):
        screen = types.SimpleNamespace(statusbar_info=lambda: text)
        window = types.SimpleNamespace(screen=screen)
        self.context = types.SimpleNamespace(window_manager=types.SimpleNamespace(windows=[window]))


def snapshot_statusbar(m):
    out = {}
    real_bpy = m.bpy
    try:
        for text in STATUSBAR_SAMPLES:
            m.bpy = _Stub(text)
            out[text] = [rnd(v) for v in m._blender_reported()]
    finally:
        m.bpy = real_bpy
    return out


def snapshot_colors(m, p):
    wcol = bpy.context.preferences.themes[0].user_interface.wcol_progress
    rows = []
    real = {name: getattr(m, name) for name in fakes.READERS}
    fk, restore = fakes.install(m, fakes.SCENARIOS["typical"])
    try:
        steps = [("source", 'BLENDER'), ("source", 'SYSTEM'), ("source", 'BLENDER'),
                 ("color_bars", False), ("source", 'SYSTEM'), ("source", 'BLENDER'),
                 ("color_bars", True), ("color_blender", (0.1, 0.8, 0.2, 1.0)),
                 ("source", 'SYSTEM'), ("color_pc", (0.5, 0.5, 0.9, 1.0)),
                 ("color_bars", False), ("color_bars", True)]
        for prop, value in steps:
            setattr(p, prop, value)
            rows.append([prop, str(value), [round(c, 4) for c in wcol.item]])
        bpy.ops.livestats.toggle_source()
        rows.append(["toggle", p.source, [round(c, 4) for c in wcol.item]])
        bpy.ops.livestats.toggle_source()
        rows.append(["toggle", p.source, [round(c, 4) for c in wcol.item]])
    finally:
        restore()
        assert all(getattr(m, n) is real[n] for n in real)
    return rows


def snapshot_format(m):
    sizes = [0, 1, 512 * 1024, 999 * 1024 ** 2, 1023.6 * 1024 ** 2, 1024 ** 3, 1.04 * 1024 ** 3,
             9.96 * 1024 ** 3, 123.4 * 1024 ** 3]
    out = {"size": [], "size_gb": [], "pct": []}
    for s in sizes:
        out["size"].append(list(m._size("RAM", s, 64 * 1024 ** 3)))
        out["size_gb"].append(list(m._size("VRAM", s, 32 * 1024 ** 3, always_gb=True)))
        out["size"].append(list(m._size("RAM", s, 0)))
    for f in (0.0, 0.004, 0.005, 0.015, 0.5, 0.995, 1.0, 1.25):
        out["pct"].append(list(m._pct("CPU", f)))
    return out


def main():
    addon_utils.enable(MODULE, default_set=True)
    m = sys.modules[MODULE]
    p = bpy.context.preferences.addons[MODULE].preferences
    data = {
        "sample": snapshot_sample(m, p),
        "statusbar": snapshot_statusbar(m),
        "colors": snapshot_colors(m, p),
        "format": snapshot_format(m),
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True, ensure_ascii=False)
    print("Wrote", OUT, "with", len(data["sample"]), "sample cases")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
