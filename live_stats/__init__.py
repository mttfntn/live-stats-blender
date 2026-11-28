"""
Live Stats: compact usage bars in Blender's status bar.

Shows CPU, RAM, GPU, VRAM and GPU temperature as small progress bars at the
right end of the status bar, measured either for the whole PC or for this
Blender process only (switched with a button before the bars, or in the
add-on preferences). The bar color follows the mode.

How it fits together:
- Readers (one small function per number) query the system through ctypes:
  Windows kernel32 for CPU/RAM (or /proc or psutil elsewhere), NVIDIA's NVML
  for GPU %, VRAM and temperature, Windows performance counters (PDH) for
  Blender's own GPU % and VRAM, and Blender's status bar text
  (Screen.statusbar_info) for Blender's own Memory and VRAM figures.
- A persistent timer (_tick) calls _sample(), which runs only the readers the
  visible bars need and builds _display, a list of (text, fill). It redraws
  the status bar only when a shown text changed.
- draw_status, appended to STATUSBAR_HT_header, only reads _display, so
  drawing costs nothing.
- Blender has no per-widget color, so the bar color is the theme's progress
  bar color (wcol_progress.item), switched with the mode and restored when
  the add-on is disabled.
"""

import os
import re
import sys
import time
import traceback
import ctypes as _ct

import bpy

IS_WIN = sys.platform == "win32"
GIB = 1024 ** 3
_NCPU = os.cpu_count() or 1

# What the status bar shows: list of (text, factor). Built in the timer so drawing stays trivial.
_display = []
_last_texts = None


# ---------------------------------------------------------------------------
# Whole-PC CPU / RAM
# ---------------------------------------------------------------------------

if IS_WIN:
    from ctypes import wintypes

    class _FILETIME(_ct.Structure):
        _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    class _MEMSTATUS(_ct.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", _ct.c_ulonglong),
            ("ullAvailPhys", _ct.c_ulonglong),
            ("ullTotalPageFile", _ct.c_ulonglong),
            ("ullAvailPageFile", _ct.c_ulonglong),
            ("ullTotalVirtual", _ct.c_ulonglong),
            ("ullAvailVirtual", _ct.c_ulonglong),
            ("ullAvailExtendedVirtual", _ct.c_ulonglong),
        ]

    class _PROCMEM(_ct.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", _ct.c_size_t),
            ("WorkingSetSize", _ct.c_size_t),
            ("QuotaPeakPagedPoolUsage", _ct.c_size_t),
            ("QuotaPagedPoolUsage", _ct.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", _ct.c_size_t),
            ("QuotaNonPagedPoolUsage", _ct.c_size_t),
            ("PagefileUsage", _ct.c_size_t),
            ("PeakPagefileUsage", _ct.c_size_t),
        ]

    # Private instance so setting argtypes here can't affect other add-ons using ctypes.windll
    _k32 = _ct.WinDLL("kernel32")
    _k32.GetCurrentProcess.restype = wintypes.HANDLE
    _k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, _ct.c_void_p, wintypes.DWORD]
    _k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
    _ft_idle, _ft_kernel, _ft_user = _FILETIME(), _FILETIME(), _FILETIME()
    _memstatus = _MEMSTATUS()
    _memstatus.dwLength = _ct.sizeof(_MEMSTATUS)
    _procmem = _PROCMEM()
    _procmem.cb = _ct.sizeof(_PROCMEM)
    _prev_sys_times = None

    def _ft(ft):
        """FILETIME -> 100 ns ticks."""
        return (ft.hi << 32) | ft.lo

    def _sys_cpu():
        """Whole-PC CPU use since the previous call, 0..1; None on the first call."""
        global _prev_sys_times
        if not _k32.GetSystemTimes(_ct.byref(_ft_idle), _ct.byref(_ft_kernel), _ct.byref(_ft_user)):
            return None
        cur = (_ft(_ft_idle), _ft(_ft_kernel), _ft(_ft_user))
        prev, _prev_sys_times = _prev_sys_times, cur
        if prev is None:
            return None
        d_total = (cur[1] - prev[1]) + (cur[2] - prev[2])  # kernel time includes idle
        if d_total <= 0:
            return None
        return 1.0 - (cur[0] - prev[0]) / d_total

    def _total_ram():
        """Installed physical RAM in bytes, or None."""
        if not _k32.GlobalMemoryStatusEx(_ct.byref(_memstatus)):
            return None
        return _memstatus.ullTotalPhys

    def _sys_ram():
        """Whole-PC RAM in use, 0..1, or None."""
        if not _k32.GlobalMemoryStatusEx(_ct.byref(_memstatus)):
            return None
        return _memstatus.dwMemoryLoad / 100.0

    def _proc_ram_bytes():
        """Blender's working set: the physical RAM Blender is using right now."""
        if not _k32.K32GetProcessMemoryInfo(_k32.GetCurrentProcess(), _ct.byref(_procmem), _procmem.cb):
            return None
        return _procmem.WorkingSetSize

    def _reset_sys_cpu():
        """Forget the previous CPU sample, so the next delta starts fresh."""
        global _prev_sys_times
        _prev_sys_times = None

else:
    try:
        import psutil
    except ImportError:
        psutil = None

    _prev_proc_stat = None

    def _sys_cpu():
        """Whole-PC CPU use since the previous call, 0..1; None on the first call."""
        global _prev_proc_stat
        if psutil:
            return psutil.cpu_percent(None) / 100.0
        try:
            with open("/proc/stat") as f:
                vals = [int(v) for v in f.readline().split()[1:]]
        except OSError:
            return None
        idle, total = vals[3] + vals[4], sum(vals)
        prev, _prev_proc_stat = _prev_proc_stat, (idle, total)
        if prev is None or total == prev[1]:
            return None
        return 1.0 - (idle - prev[0]) / (total - prev[1])

    def _meminfo():
        """/proc/meminfo as {field: bytes}."""
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0]) * 1024
        return info

    def _total_ram():
        """Installed physical RAM in bytes, or None."""
        if psutil:
            return psutil.virtual_memory().total
        try:
            return _meminfo()["MemTotal"]
        except (OSError, KeyError, ValueError):
            return None

    def _sys_ram():
        """Whole-PC RAM in use, 0..1, or None."""
        if psutil:
            return psutil.virtual_memory().percent / 100.0
        try:
            info = _meminfo()
            return 1.0 - info["MemAvailable"] / info["MemTotal"]
        except (OSError, KeyError, ValueError):
            return None

    def _proc_ram_bytes():
        """Blender's resident memory (RSS) in bytes, or None."""
        if psutil:
            return psutil.Process().memory_info().rss
        try:
            with open("/proc/self/statm") as f:
                return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        except (OSError, ValueError):
            return None

    def _reset_sys_cpu():
        """Forget the previous CPU sample, so the next delta starts fresh."""
        global _prev_proc_stat
        _prev_proc_stat = None
        if psutil:
            psutil.cpu_percent(None)


# Blender-only CPU: process CPU time / (wall time * cores), same as Task Manager.
_prev_proc_cpu = None


def _proc_cpu():
    """Blender's CPU use since the previous call, 0..1 of all cores; None on the first call."""
    global _prev_proc_cpu
    t = os.times()
    cur = (t.user + t.system, time.perf_counter())
    prev, _prev_proc_cpu = _prev_proc_cpu, cur
    if prev is None or cur[1] <= prev[1]:
        return None
    return (cur[0] - prev[0]) / ((cur[1] - prev[1]) * _NCPU)


# ---------------------------------------------------------------------------
# Whole-GPU stats (NVIDIA, via NVML which ships with the driver)
# ---------------------------------------------------------------------------

_nvml = None          # None = not tried yet, False = unavailable
_nvml_handle = None


class _NvUtil(_ct.Structure):
    _fields_ = [("gpu", _ct.c_uint), ("memory", _ct.c_uint)]


class _NvMem(_ct.Structure):
    _fields_ = [("total", _ct.c_ulonglong), ("free", _ct.c_ulonglong), ("used", _ct.c_ulonglong)]


_nv_util, _nv_mem, _nv_temp = _NvUtil(), _NvMem(), _ct.c_uint()


def _nvml_init():
    """Load NVML and open GPU 0 once. True when NVIDIA stats are available."""
    global _nvml, _nvml_handle
    if _nvml is not None:
        return bool(_nvml)
    names = (["nvml.dll", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"] if IS_WIN
             else ["libnvidia-ml.so.1", "libnvidia-ml.so"])
    lib = None
    for name in names:
        try:
            lib = _ct.CDLL(name)
            break
        except OSError:
            continue
    _nvml = False
    if lib is None:
        return False
    try:
        if lib.nvmlInit_v2() != 0:
            return False
        handle = _ct.c_void_p()
        if lib.nvmlDeviceGetHandleByIndex_v2(0, _ct.byref(handle)) != 0:
            lib.nvmlShutdown()
            return False
    except Exception:
        return False
    _nvml, _nvml_handle = lib, handle
    return True


def _nvml_shutdown():
    """Release NVML; the next reader call loads it again."""
    global _nvml, _nvml_handle
    if _nvml:
        try:
            _nvml.nvmlShutdown()
        except Exception:
            pass
    _nvml = None
    _nvml_handle = None


def _gpu_util():
    """Whole-GPU utilization, 0..1, or None."""
    if _nvml_init() and _nvml.nvmlDeviceGetUtilizationRates(_nvml_handle, _ct.byref(_nv_util)) == 0:
        return _nv_util.gpu / 100.0
    return None


def _gpu_mem():
    """(used_bytes, total_bytes) for the whole GPU, or (None, None)."""
    if _nvml_init() and _nvml.nvmlDeviceGetMemoryInfo(_nvml_handle, _ct.byref(_nv_mem)) == 0 and _nv_mem.total:
        return _nv_mem.used, _nv_mem.total
    return None, None


def _gpu_temp():
    """GPU temperature in degrees Celsius, or None."""
    if _nvml_init() and _nvml.nvmlDeviceGetTemperature(_nvml_handle, 0, _ct.byref(_nv_temp)) == 0:
        return float(_nv_temp.value)
    return None


# ---------------------------------------------------------------------------
# Blender-only GPU / VRAM (Windows performance counters, same source as Task Manager)
# ---------------------------------------------------------------------------

_pdh = None           # None = not opened, False = unavailable
_pdh_query = None
_pdh_mem = None
_pdh_eng = None
_pdh_buf = None

if IS_WIN:
    class _PdhValue(_ct.Structure):
        _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", _ct.c_double)]

    class _PdhItem(_ct.Structure):
        _fields_ = [("szName", _ct.c_wchar_p), ("FmtValue", _PdhValue)]

_PDH_FMT_DOUBLE_NOCAP = 0x00000200 | 0x00008000
_PDH_MORE_DATA = 0x800007D2


def _pdh_open():
    """Open the PDH query for this process's GPU memory and engine counters once (Windows only)."""
    global _pdh, _pdh_query, _pdh_mem, _pdh_eng
    if _pdh is not None:
        return bool(_pdh)
    _pdh = False
    if not IS_WIN:
        return False
    try:
        lib = _ct.WinDLL("pdh")
        q, cm, ce = _ct.c_void_p(), _ct.c_void_p(), _ct.c_void_p()
        if lib.PdhOpenQueryW(None, 0, _ct.byref(q)) != 0:
            return False
        pid = os.getpid()
        r1 = lib.PdhAddEnglishCounterW(q, rf"\GPU Process Memory(pid_{pid}_*)\Dedicated Usage", 0, _ct.byref(cm))
        r2 = lib.PdhAddEnglishCounterW(q, rf"\GPU Engine(pid_{pid}_*)\Utilization Percentage", 0, _ct.byref(ce))
        if r1 != 0 or r2 != 0:
            lib.PdhCloseQuery(q)
            return False
        lib.PdhCollectQueryData(q)  # prime the rate counter
    except Exception:
        return False
    _pdh, _pdh_query, _pdh_mem, _pdh_eng = lib, q, cm, ce
    return True


def _pdh_close():
    """Close the PDH query; it is reopened when Blender Only mode needs it again."""
    global _pdh, _pdh_query, _pdh_mem, _pdh_eng
    if _pdh:
        try:
            _pdh.PdhCloseQuery(_pdh_query)
        except Exception:
            pass
    _pdh = _pdh_query = _pdh_mem = _pdh_eng = None


def _pdh_values(counter):
    """Valid values of every instance of a wildcard counter."""
    global _pdh_buf
    size, count = wintypes.DWORD(0), wintypes.DWORD(0)
    for _ in range(3):
        if _pdh_buf is not None:
            size.value = len(_pdh_buf)
        r = _pdh.PdhGetFormattedCounterArrayW(
            counter, _PDH_FMT_DOUBLE_NOCAP, _ct.byref(size), _ct.byref(count), _pdh_buf)
        r &= 0xFFFFFFFF
        if r == 0:
            items = _ct.cast(_pdh_buf, _ct.POINTER(_PdhItem))
            return [items[i].FmtValue.doubleValue for i in range(count.value)
                    if items[i].FmtValue.CStatus in (0, 1)]
        if r != _PDH_MORE_DATA:
            return []
        _pdh_buf = _ct.create_string_buffer(size.value + 1024)
    return []


def _proc_gpu(want_util, want_mem):
    """(blender_gpu_util, blender_vram_bytes), either may be None."""
    if not _pdh_open() or _pdh.PdhCollectQueryData(_pdh_query) != 0:
        return None, None
    util = mem = None
    if want_util:
        vals = _pdh_values(_pdh_eng)
        if vals:
            util = max(vals) / 100.0  # busiest engine, like Task Manager's GPU column
    if want_mem:
        vals = _pdh_values(_pdh_mem)
        if vals:
            mem = sum(vals)
    return util, mem


# ---------------------------------------------------------------------------
# Blender's own figures: the exact "Memory:" and "VRAM:" numbers its status bar shows
# ---------------------------------------------------------------------------

_UNITS = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3, "TiB": 1024 ** 4}
_RE_MEM = re.compile(r"Memory:\s*([\d.,]+)\s*([KMGT]?i?B)")
_RE_VRAM = re.compile(r"VRAM:\s*([\d.,]+)\s*/\s*([\d.,]+)\s*([KMGT]?i?B)")


def _num(s):
    """Parse a number that may use a decimal comma."""
    return float(s.replace(",", "."))


def _blender_reported():
    """(memory_bytes, vram_used_bytes, vram_total_bytes) as Blender reports them; None if not shown.

    Blender only includes these when "Scene Memory" / "Video Memory" are enabled for the status bar.
    """
    wm = bpy.context.window_manager
    if not wm or not wm.windows:
        return None, None, None
    screen = wm.windows[0].screen
    if screen is None:
        return None, None, None
    info = screen.statusbar_info()
    mem = vram = vram_total = None
    m = _RE_MEM.search(info)
    if m and m.group(2) in _UNITS:
        mem = _num(m.group(1)) * _UNITS[m.group(2)]
    m = _RE_VRAM.search(info)
    if m and m.group(3) in _UNITS:
        unit = _UNITS[m.group(3)]
        vram, vram_total = _num(m.group(1)) * unit, _num(m.group(2)) * unit
    return mem, vram, vram_total


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------

def _prefs():
    """This add-on's preferences, or None while it is not enabled."""
    addon = bpy.context.preferences.addons.get(__name__)
    return addon.preferences if addon else None


def _theme_progress():
    """The theme's progress bar colors, whose fill color the bars use."""
    return bpy.context.preferences.themes[0].user_interface.wcol_progress


def _same_color(a, b):
    """Theme colors are stored with 8 bits per channel, so compare at that precision."""
    return all(abs(x - y) <= 0.5 / 255 for x, y in zip(a, b))


def _capture_theme_color(p):
    """On first run, take the theme's own progress color as the Whole PC color.

    Only in Whole PC mode: in Blender Only mode the theme may already hold the
    Blender Only color (an install from before this setting existed), so the default stays.
    """
    if p.pc_color_captured:
        return
    if p.source == 'SYSTEM':
        # The update callback re-applies this same color, which _apply_color skips.
        p.color_pc = tuple(_theme_progress().item)
    p.pc_color_captured = True


def _apply_color(p=None):
    """Blender has no per-widget color, so the bar color is the theme's progress color."""
    p = p or _prefs()
    if p is None or not p.color_bars:
        return
    col = p.color_blender if p.source == 'BLENDER' else p.color_pc
    wcol = _theme_progress()
    if not _same_color(wcol.item, col):  # writing the theme marks the preferences as changed
        wcol.item = col


def _restore_color(p=None):
    """Put the Whole PC color back into the theme (used when coloring is turned off or on disable)."""
    p = p or _prefs()
    if p is not None:
        _theme_progress().item = p.color_pc


def _on_source_change(self, context):
    """Measure changed: restart the CPU deltas, close PDH when leaving Blender Only, recolor, resample."""
    global _prev_proc_cpu, _last_texts
    _reset_sys_cpu()
    _prev_proc_cpu = None
    _last_texts = None
    if self.source == 'SYSTEM':
        _pdh_close()
    _apply_color(self)
    _tick()


def _on_color_change(self, context):
    """A color setting changed: recolor (or restore the theme color) and redraw every area."""
    if self.color_bars:
        _apply_color(self)
    else:
        _restore_color(self)
    for win in context.window_manager.windows:
        if win.screen:
            for area in win.screen.areas:
                area.tag_redraw()


# All settings, in Edit > Preferences > Add-ons > Live Stats. No docstring: it would become a tooltip.
class LIVESTATS_Preferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    source: bpy.props.EnumProperty(
        name="Measure",
        items=[
            ('SYSTEM', "Whole PC", "Usage of the whole computer, like Task Manager's Performance tab"),
            ('BLENDER', "Blender Only", "Usage of this Blender process only, like Task Manager's Processes tab"),
        ],
        default='SYSTEM',
        update=_on_source_change,
    )
    show_cpu: bpy.props.BoolProperty(name="CPU", default=True)
    show_ram: bpy.props.BoolProperty(name="RAM", default=True)
    show_gpu: bpy.props.BoolProperty(name="GPU", default=True)
    show_vram: bpy.props.BoolProperty(name="VRAM", default=True)
    show_temp: bpy.props.BoolProperty(name="GPU Temp", default=True)
    bar_width: bpy.props.FloatProperty(
        name="Bar Width", description="Width of each bar in UI units",
        default=4.0, min=2.0, max=12.0,
    )
    interval: bpy.props.FloatProperty(
        name="Update Interval (s)", default=1.0, min=0.25, max=10.0,
    )
    show_toggle: bpy.props.BoolProperty(
        name="Toggle Button", default=True,
        description="Show a button before the bars to switch between Whole PC and Blender Only",
    )
    color_bars: bpy.props.BoolProperty(
        name="Color by Mode", default=True, update=_on_color_change,
        description="Tint the bars by mode. This sets the theme's progress bar color, "
                    "so other progress bars (e.g. render progress) change too",
    )
    color_pc: bpy.props.FloatVectorProperty(
        name="Whole PC", subtype='COLOR', size=4, min=0.0, max=1.0,
        default=(0.278, 0.447, 0.702, 1.0), update=_on_color_change,
    )
    color_blender: bpy.props.FloatVectorProperty(
        name="Blender Only", subtype='COLOR', size=4, min=0.0, max=1.0,
        default=(0.910, 0.490, 0.050, 1.0), update=_on_color_change,
    )
    # Set once the theme's own progress color has been copied into color_pc.
    pc_color_captured: bpy.props.BoolProperty(default=False, options={'HIDDEN'})

    def draw(self, context):
        col = self.layout.column()
        col.row().prop(self, "source", expand=True)
        if self.source == 'BLENDER':
            col.label(text="RAM and VRAM use Blender's own Memory / VRAM figures; "
                           "the bar fills by share of the total.", icon='INFO')
            col.label(text="GPU Temp is always the whole GPU.", icon='BLANK1')
        row = col.row()
        for name in ("show_cpu", "show_ram", "show_gpu", "show_vram", "show_temp"):
            row.prop(self, name)
        col.prop(self, "show_toggle")
        col.prop(self, "bar_width")
        col.prop(self, "interval")
        col.separator()
        col.prop(self, "color_bars")
        row = col.row()
        row.active = self.color_bars
        row.prop(self, "color_pc")
        row.prop(self, "color_blender")


# The button before the bars: flips Measure between Whole PC and Blender Only.
class LIVESTATS_OT_toggle_source(bpy.types.Operator):
    bl_idname = "livestats.toggle_source"
    bl_label = "Toggle Live Stats Source"
    bl_description = "Switch the bars between Whole PC and Blender Only"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        p = _prefs()
        if p:
            p.source = 'BLENDER' if p.source == 'SYSTEM' else 'SYSTEM'
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Sampling
# ---------------------------------------------------------------------------

def _pct(label, f):
    """("LABEL 27%", fill) for a 0..1 value."""
    return f"{label} {round(f * 100)}%", f


def _size(label, used, total, always_gb=False):
    """("LABEL 120 MB" or "LABEL 1.4 GB", share of total) for a size in bytes."""
    if used < GIB and not always_gb:
        text = f"{label} {used / 1024 ** 2:.0f} MB"
    else:
        text = f"{label} {used / GIB:.1f} GB"
    return text, (used / total if total else 0.0)


def _sample(p):
    """Read what the visible bars need and return them as [(text, fill 0..1), ...]."""
    blender = p.source == 'BLENDER'
    want_ram, want_gpu, want_vram = p.show_ram, p.show_gpu, p.show_vram

    # CPU is always sampled, in both modes, so each delta stays fresh for a bar
    # that is re-enabled or a mode that is switched to.
    if blender:
        cpu = _proc_cpu()
        _sys_cpu()
    else:
        cpu = _sys_cpu()
        _proc_cpu()

    out = []
    if p.show_cpu:  # first sample has no delta yet; show 0 so the bars don't shift
        out.append(_pct("CPU", cpu or 0.0))

    if blender:
        # Prefer Blender's own figures so the bars match its status bar text exactly
        b_mem = b_vram = b_vram_total = None
        if want_ram or want_vram:
            try:
                b_mem, b_vram, b_vram_total = _blender_reported()
            except Exception:
                b_mem = b_vram = b_vram_total = None
        ram_bytes = (b_mem if b_mem is not None else _proc_ram_bytes()) if want_ram else None
        gpu = vram_bytes = None
        if want_gpu or want_vram:
            need_pdh_vram = want_vram and b_vram is None
            if want_gpu or need_pdh_vram:
                gpu, vram_bytes = _proc_gpu(want_gpu, need_pdh_vram)
            if b_vram is not None:
                vram_bytes = b_vram
        temp = _gpu_temp() if p.show_temp else None

        if ram_bytes is not None:
            out.append(_size("RAM", ram_bytes, _total_ram()))
        if want_gpu and gpu is not None:
            out.append(_pct("GPU", gpu))
        if want_vram and vram_bytes is not None:
            total = b_vram_total if b_vram is not None else None
            out.append(_size("VRAM", vram_bytes, total or _gpu_mem()[1], always_gb=True))
    else:
        ram = _sys_ram() if want_ram else None
        gpu = _gpu_util() if want_gpu else None
        used, total = _gpu_mem() if want_vram else (None, None)
        vram = used / total if used is not None else None
        temp = _gpu_temp() if p.show_temp else None

        if ram is not None:
            out.append(_pct("RAM", ram))
        if gpu is not None:
            out.append(_pct("GPU", gpu))
        if vram is not None:
            out.append(_pct("VRAM", vram))

    if temp is not None:
        out.append((f"TEMP {round(temp)}°", temp / 100.0))
    return [(text, max(0.0, min(1.0, f))) for text, f in out]


def _tick():
    """Timer callback: resample, redraw the status bar if a shown text changed, return the next interval."""
    global _display, _last_texts
    p = _prefs()
    if p is None:
        return 1.0
    try:
        _display = _sample(p)
    except Exception:
        _display = []

    # Only redraw the status bar when a displayed number actually changed
    texts = tuple(t for t, _ in _display)
    if texts != _last_texts:
        _last_texts = texts
        wm = bpy.context.window_manager
        if wm:
            for win in wm.windows:
                screen = win.screen
                if screen is None:
                    continue
                for area in screen.areas:
                    if area.type == 'STATUSBAR':
                        area.tag_redraw()
    return p.interval


# ---------------------------------------------------------------------------
# Status bar drawing
# ---------------------------------------------------------------------------

def draw_status(self, context):
    """Status bar draw callback: the toggle button and one bar per entry in _display."""
    if not _display:
        return
    p = _prefs()
    width = p.bar_width if p else 4.0
    layout = self.layout
    layout.separator()
    row = layout.row()
    if p is None or p.show_toggle:
        blender = p is not None and p.source == 'BLENDER'
        row.operator("livestats.toggle_source", text="", emboss=False,
                     icon='BLENDER' if blender else 'DESKTOP')
    for text, factor in _display:
        sub = row.row(align=True)
        sub.ui_units_x = width
        sub.progress(factor=factor, type='BAR', text=text)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def _apply_color_deferred():
    """One-shot timer after register: take the theme's own color on first run, then apply the mode color."""
    # Deferred because preferences and theme aren't fully available while add-ons register at startup.
    try:
        p = _prefs()
        if p is not None:
            _capture_theme_color(p)
            _apply_color(p)
    except Exception:
        traceback.print_exc()
    return None


def register():
    """Register the classes, append the status bar draw callback, start the timers."""
    bpy.utils.register_class(LIVESTATS_Preferences)
    bpy.utils.register_class(LIVESTATS_OT_toggle_source)
    bpy.types.STATUSBAR_HT_header.append(draw_status)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=0.1, persistent=True)
    bpy.app.timers.register(_apply_color_deferred, first_interval=0.1)


def unregister():
    """Stop the timers, restore the theme color, remove the draw callback and classes, release NVML/PDH."""
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if bpy.app.timers.is_registered(_apply_color_deferred):
        bpy.app.timers.unregister(_apply_color_deferred)
    try:
        p = _prefs()
        if p and p.color_bars:
            _restore_color(p)
    except Exception:
        traceback.print_exc()
    bpy.types.STATUSBAR_HT_header.remove(draw_status)
    bpy.utils.unregister_class(LIVESTATS_OT_toggle_source)
    bpy.utils.unregister_class(LIVESTATS_Preferences)
    _pdh_close()
    _nvml_shutdown()
