"""
Blender-side tests for the Live Stats add-on.

Run headless, from the repository root, in a scratch profile:
    blender --background --factory-startup --python tests/test_blender.py [-- <addon_parent_dir>]

The add-on is imported from the repository (or from <addon_parent_dir>) and
enabled with addon_utils so its preferences exist. System readings are replaced
by fakes (tests/fakes.py) where a test needs fixed numbers; one test runs the
real readers of the machine it runs on. Exits with code 1 on failure.
"""

import os
import sys
import traceback
import types

import addon_utils
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
sys.path.insert(0, os.path.abspath(ARGS[0] if ARGS else os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
MODULE = "live_stats"

import fakes  # noqa: E402

GIB, MIB = fakes.GIB, fakes.MIB
SHOWS = ("show_cpu", "show_ram", "show_gpu", "show_vram", "show_temp")


def mod():
    return sys.modules[MODULE]


def prefs():
    return bpy.context.preferences.addons[MODULE].preferences


ORANGE = (0.91, 0.49, 0.05, 1.0)
BLUE = (0.278, 0.447, 0.702, 1.0)


def theme_is(color):
    """Theme colors are stored as 8-bit, so compare within 1/255."""
    item = bpy.context.preferences.themes[0].user_interface.wcol_progress.item
    return all(abs(a - b) <= 1.01 / 255 for a, b in zip(item, color))


class with_fakes:
    """Context manager: fake readers with the given scenario (or overrides)."""

    def __init__(self, scenario="typical", **overrides):
        self.values = dict(fakes.SCENARIOS[scenario], **overrides)

    def __enter__(self):
        self.fakes, self.restore = fakes.install(mod(), self.values)
        return self.fakes

    def __exit__(self, *exc):
        self.restore()


def reset_prefs():
    p = prefs()
    with with_fakes():
        p.source = 'SYSTEM'
        for name in SHOWS:
            setattr(p, name, True)
        p.color_bars = True
        p.show_toggle = True
    return p


def texts(shown):
    return [t for t, _ in shown]


# --------------------------------------------------------------------------
def test_registered():
    m = mod()
    assert hasattr(bpy.ops.livestats, "toggle_source")
    assert bpy.app.timers.is_registered(m._tick)
    assert m.draw_status in bpy.types.STATUSBAR_HT_header._dyn_ui_initialize()


def test_pref_defaults():
    p = prefs()
    assert p.source == 'SYSTEM'
    assert all(getattr(p, n) for n in SHOWS)
    assert p.show_toggle and p.color_bars
    assert abs(p.bar_width - 4.0) < 1e-6 and abs(p.interval - 1.0) < 1e-6
    assert tuple(round(c, 3) for c in p.color_pc) == (0.278, 0.447, 0.702, 1.0)
    assert tuple(round(c, 3) for c in p.color_blender) == (0.91, 0.49, 0.05, 1.0)


def test_whole_pc_bars():
    p = reset_prefs()
    with with_fakes():
        assert texts(mod()._sample(p)) == ["CPU 27%", "RAM 37%", "GPU 4%", "VRAM 10%", "TEMP 43°"]


def test_blender_only_uses_blenders_own_figures():
    p = reset_prefs()
    with with_fakes() as fk:
        p.source = 'BLENDER'
        shown = mod()._sample(p)
        assert texts(shown) == ["CPU 3%", "RAM 120 MB", "GPU 2%", "VRAM 0.7 GB", "TEMP 43°"], shown
        # Bar fill = share of the total: RAM of total RAM, VRAM of Blender's VRAM total
        assert abs(shown[1][1] - 119.7 * MIB / (64 * GIB)) < 1e-9
        assert abs(shown[3][1] - 0.7 / 31.4) < 1e-9
        # Blender reported VRAM, so the Windows counters are only asked for GPU %, not memory
        assert fk.calls["_proc_ram_bytes"] == 0
    p.source = 'SYSTEM'


def test_blender_only_falls_back_without_blender_text():
    p = reset_prefs()
    with with_fakes(blender=(None, None, None)) as fk:
        p.source = 'BLENDER'
        shown = mod()._sample(p)
        assert texts(shown) == ["CPU 3%", "RAM 1.4 GB", "GPU 2%", "VRAM 1.0 GB", "TEMP 43°"], shown
        assert fk.calls["_proc_ram_bytes"] >= 1
        # VRAM fill falls back to the GPU's total from NVML
        assert abs(shown[3][1] - 1.02 / 31.84) < 1e-9
    p.source = 'SYSTEM'


def test_hidden_bars_are_not_read():
    p = reset_prefs()
    with with_fakes() as fk:
        for name in ("show_ram", "show_gpu", "show_vram", "show_temp"):
            setattr(p, name, False)
        for k in fk.calls:
            fk.calls[k] = 0
        assert texts(mod()._sample(p)) == ["CPU 27%"]
        for name in ("_sys_ram", "_gpu_util", "_gpu_mem", "_gpu_temp", "_proc_gpu", "_blender_reported"):
            assert fk.calls[name] == 0, (name, fk.calls)
        p.show_cpu = False
        assert mod()._sample(p) == []
    reset_prefs()


def test_no_gpu_hides_gpu_bars():
    p = reset_prefs()
    with with_fakes("no_gpu_no_blender_text"):
        assert texts(mod()._sample(p)) == ["CPU 50%", "RAM 60%"]
        p.source = 'BLENDER'
        assert texts(mod()._sample(p)) == ["CPU 25%", "RAM 2.5 GB"]
    reset_prefs()


def test_first_cpu_sample_shows_zero():
    p = reset_prefs()
    with with_fakes("first_sample"):
        assert texts(mod()._sample(p))[0] == "CPU 0%"


def test_fill_is_clamped():
    p = reset_prefs()
    with with_fakes("over"):
        for source in ('SYSTEM', 'BLENDER'):
            p.source = source
            for _t, f in mod()._sample(p):
                assert 0.0 <= f <= 1.0, (source, _t, f)
    reset_prefs()


def test_size_and_percent_format():
    m = mod()
    assert m._size("RAM", 119.7 * MIB, 64 * GIB)[0] == "RAM 120 MB"
    assert m._size("RAM", 1.4 * GIB, 64 * GIB)[0] == "RAM 1.4 GB"
    assert m._size("VRAM", 0.7 * GIB, 31.4 * GIB, always_gb=True)[0] == "VRAM 0.7 GB"
    assert m._size("RAM", GIB, 0) == ("RAM 1.0 GB", 0.0)  # unknown total -> empty bar
    assert m._pct("CPU", 0.271)[0] == "CPU 27%"


class _BpyStub:
    def __init__(self, text):
        screen = types.SimpleNamespace(statusbar_info=lambda: text)
        self.context = types.SimpleNamespace(
            window_manager=types.SimpleNamespace(windows=[types.SimpleNamespace(screen=screen)]))


def test_parses_blender_status_bar():
    m = mod()
    real = m.bpy
    try:
        m.bpy = _BpyStub("Cube | Memory: 119.7 MiB | VRAM: 0.7/31.4 GiB | 5.3.0")
        mem, vram, total = m._blender_reported()
        assert abs(mem - 119.7 * MIB) < 1 and abs(vram - 0.7 * GIB) < 1 and abs(total - 31.4 * GIB) < 1
        m.bpy = _BpyStub("Memory: 1,5 GiB")
        assert m._blender_reported() == (1.5 * GIB, None, None)
        m.bpy = _BpyStub("Verts:8 | 5.3.0")
        assert m._blender_reported() == (None, None, None)
    finally:
        m.bpy = real
    # Headless Blender has no windows: no crash, nothing reported
    assert m._blender_reported() == (None, None, None)


def test_colors_follow_source():
    p = reset_prefs()
    with with_fakes():
        assert theme_is(BLUE)
        p.source = 'BLENDER'
        assert theme_is(ORANGE)
        p.color_bars = False  # restores the Whole PC color
        assert theme_is(BLUE)
        p.color_bars = True
        assert theme_is(ORANGE)
        p.source = 'SYSTEM'
        assert theme_is(BLUE)


def test_keeps_users_own_theme_color():
    # Regression: enabling the add-on used to overwrite a custom progress color with Blender's blue.
    m = mod()
    p = reset_prefs()
    red = (0.8, 0.1, 0.1, 1.0)
    try:
        bpy.context.preferences.themes[0].user_interface.wcol_progress.item = red
        if hasattr(p, "pc_color_captured"):
            p.pc_color_captured = False  # as on a first run
        m._apply_color_deferred()        # what the startup timer runs
        assert theme_is(red), "the theme's own color was overwritten"
        assert all(abs(a - b) <= 1.01 / 255 for a, b in zip(p.color_pc, red))
        with with_fakes():
            p.source = 'BLENDER'
            p.source = 'SYSTEM'
        assert theme_is(red), "switching back should restore the user's color"
    finally:
        p.color_pc = BLUE
        bpy.context.preferences.themes[0].user_interface.wcol_progress.item = BLUE


def test_unchanged_color_does_not_dirty_preferences():
    # Regression: theme colors are 8-bit, so an exact comparison always "changed" and rewrote the
    # theme, marking the preferences as modified (saved again on quit with auto-save).
    m = mod()
    reset_prefs()
    prefs_ = bpy.context.preferences
    m._apply_color()
    prefs_.is_dirty = False
    m._apply_color()
    assert not prefs_.is_dirty


def test_toggle_operator():
    p = reset_prefs()
    with with_fakes():
        assert bpy.ops.livestats.toggle_source() == {'FINISHED'}
        assert p.source == 'BLENDER' and theme_is(ORANGE)
        bpy.ops.livestats.toggle_source()
        assert p.source == 'SYSTEM' and theme_is(BLUE)


def test_tick_updates_display_and_interval():
    m = mod()
    p = reset_prefs()
    with with_fakes():
        p.interval = 2.5
        assert abs(m._tick() - 2.5) < 1e-6
        assert texts(m._display) == ["CPU 27%", "RAM 37%", "GPU 4%", "VRAM 10%", "TEMP 43°"]
        assert m._last_texts == tuple(texts(m._display))
        p.interval = 1.0


def test_tick_survives_reader_errors():
    m = mod()
    p = reset_prefs()

    def boom(*a, **k):
        raise RuntimeError("reader failed")

    with with_fakes():
        saved = m._sys_ram
        m._sys_ram = boom
        try:
            assert m._tick() == p.interval  # no exception escapes the timer
        finally:
            m._sys_ram = saved


def test_real_readers_on_this_machine():
    """The real readers must not raise, and give sane values or None."""
    m = mod()
    p = reset_prefs()
    path = "windows" if m.IS_WIN else ("psutil" if m.psutil else "/proc")
    print("    reader path:", path)
    # CI runs once with psutil on PYTHONPATH and sets this to make sure that path really ran
    if os.environ.get("LIVE_STATS_EXPECT_PSUTIL") == "1":
        assert path == "psutil", path
    for source in ('SYSTEM', 'BLENDER'):
        p.source = source
        for _ in range(2):  # second sample has a CPU delta
            shown = m._sample(p)
        for text, f in shown:
            assert 0.0 <= f <= 1.0, (text, f)
        assert texts(shown)[0].startswith("CPU "), shown
        assert any(t.startswith("RAM ") for t in texts(shown)), shown
        print("   ", source, texts(shown))
    reset_prefs()


def test_unregister_restores_theme():
    p = reset_prefs()
    with with_fakes():
        p.source = 'BLENDER'
    assert theme_is(ORANGE)
    m = mod()
    addon_utils.disable(MODULE, default_set=True)
    assert theme_is(BLUE)
    assert not bpy.app.timers.is_registered(m._tick)
    assert m.draw_status not in bpy.types.STATUSBAR_HT_header._dyn_ui_initialize()
    assert not hasattr(bpy.types, "LIVESTATS_OT_toggle_source")
    addon_utils.enable(MODULE, default_set=True)
    prefs().source = 'SYSTEM'


TESTS = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]


def main():
    addon_utils.enable(MODULE, default_set=True)
    failed = 0
    for t in TESTS:
        try:
            t()
            print("PASS", t.__name__)
        except Exception:
            failed += 1
            print("FAIL", t.__name__)
            traceback.print_exc()
    print("%d/%d passed" % (len(TESTS) - failed, len(TESTS)))
    sys.stdout.flush()
    if failed:
        sys.exit(1)


try:
    main()
except SystemExit:
    raise
except Exception:
    traceback.print_exc()
    sys.exit(1)
