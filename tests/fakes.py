"""
Deterministic fake readings for the Live Stats tests and behaviour snapshot.

The add-on reads the system through a few small reader functions (CPU, RAM,
NVML, Windows performance counters, Blender's status bar text). `install()`
replaces them with fakes that return fixed values and count their calls, so
the output of `_sample()` depends only on the preferences and these values.
"""

GIB = 1024 ** 3
MIB = 1024 ** 2

# Names of the reader functions in the add-on module that the fakes replace.
READERS = ("_sys_cpu", "_proc_cpu", "_sys_ram", "_total_ram", "_proc_ram_bytes",
           "_gpu_util", "_gpu_mem", "_gpu_temp", "_proc_gpu", "_blender_reported")

# A few value sets: typical, idle/zero, over-range (to check clamping), and
# "nothing available" (no NVIDIA GPU, no counters, Blender text missing).
SCENARIOS = {
    "typical": dict(
        sys_cpu=0.27, proc_cpu=0.031, sys_ram=0.37, total_ram=64 * GIB,
        proc_ram=1.4 * GIB, gpu_util=0.04, gpu_mem=(3.3 * GIB, 31.84 * GIB),
        gpu_temp=43.0, proc_gpu=(0.02, 1.02 * GIB),
        blender=(119.7 * MIB, 0.7 * GIB, 31.4 * GIB)),
    "zero": dict(
        sys_cpu=0.0, proc_cpu=0.0, sys_ram=0.0, total_ram=16 * GIB,
        proc_ram=0.0, gpu_util=0.0, gpu_mem=(0.0, 8 * GIB),
        gpu_temp=0.0, proc_gpu=(0.0, 0.0), blender=(0.0, 0.0, 8 * GIB)),
    "over": dict(
        sys_cpu=1.2, proc_cpu=1.05, sys_ram=1.0, total_ram=8 * GIB,
        proc_ram=9 * GIB, gpu_util=1.0, gpu_mem=(9 * GIB, 8 * GIB),
        gpu_temp=104.0, proc_gpu=(1.3, 10 * GIB), blender=(12 * GIB, 9.5 * GIB, 8 * GIB)),
    "first_sample": dict(  # CPU deltas not ready yet
        sys_cpu=None, proc_cpu=None, sys_ram=0.5, total_ram=32 * GIB,
        proc_ram=900 * MIB, gpu_util=0.5, gpu_mem=(4 * GIB, 24 * GIB),
        gpu_temp=55.0, proc_gpu=(0.1, 2 * GIB), blender=(512 * MIB, 1.5 * GIB, 24 * GIB)),
    "no_gpu_no_blender_text": dict(
        sys_cpu=0.5, proc_cpu=0.25, sys_ram=0.6, total_ram=32 * GIB,
        proc_ram=2.5 * GIB, gpu_util=None, gpu_mem=(None, None),
        gpu_temp=None, proc_gpu=(None, None), blender=(None, None, None)),
}


class Fakes:
    def __init__(self, values):
        self.v = values
        self.calls = {name: 0 for name in READERS}

    def _count(self, name):
        self.calls[name] += 1

    def make(self):
        v = self.v

        def f(name, result):
            def reader(*args, **kwargs):
                self._count(name)
                return result(*args, **kwargs) if callable(result) else result
            reader.__name__ = name
            return reader

        def proc_gpu(want_util=True, want_mem=True):
            u, m = v["proc_gpu"]
            return (u if want_util else None), (m if want_mem else None)

        return {
            "_sys_cpu": f("_sys_cpu", v["sys_cpu"]),
            "_proc_cpu": f("_proc_cpu", v["proc_cpu"]),
            "_sys_ram": f("_sys_ram", v["sys_ram"]),
            "_total_ram": f("_total_ram", v["total_ram"]),
            "_proc_ram_bytes": f("_proc_ram_bytes", v["proc_ram"]),
            "_gpu_util": f("_gpu_util", v["gpu_util"]),
            "_gpu_mem": f("_gpu_mem", v["gpu_mem"]),
            "_gpu_temp": f("_gpu_temp", v["gpu_temp"]),
            "_proc_gpu": f("_proc_gpu", proc_gpu),
            "_blender_reported": f("_blender_reported", v["blender"]),
        }


def install(module, values):
    """Replace the module's readers with fakes. Returns (Fakes, restore_fn)."""
    fakes = Fakes(values)
    saved = {name: getattr(module, name) for name in READERS}
    for name, fn in fakes.make().items():
        setattr(module, name, fn)

    def restore():
        for name, fn in saved.items():
            setattr(module, name, fn)

    return fakes, restore
