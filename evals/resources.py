"""Peak memory during a run, with the standard library only (M5 plan, Step 3).

Two readings, sampled once a second on a background thread:

- how far the PC's available physical memory fell below where it started,
  which catches the model runner whatever its process is called; and
- on Windows, the largest processes at that moment, by working set, so the
  report can say which process the memory went to. Session 10 found that a
  sampler matching process names missed Ollama's runner, which is why the
  system-wide figure is the headline and the process list is the explanation.

On Linux only the first reading is taken, from /proc/meminfo.
"""

from __future__ import annotations

import sys
import threading

GB = 2**30


def _avail_windows():
    import ctypes
    import ctypes.wintypes as wt

    class MEMSTAT(ctypes.Structure):
        _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD)] + [
            (n, ctypes.c_ulonglong) for n in (
                "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")
        ]

    m = MEMSTAT()
    m.dwLength = ctypes.sizeof(MEMSTAT)
    ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys


def _avail_linux():
    with open("/proc/meminfo", encoding="ascii") as handle:
        for line in handle:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    return 0


def available_bytes():
    return _avail_windows() if sys.platform == "win32" else _avail_linux()


def top_processes(n=4):
    """[(name, pid, working set GB, peak working set GB)], Windows only."""
    if sys.platform != "win32":
        return []
    import ctypes
    import ctypes.wintypes as wt

    psapi, k32 = ctypes.WinDLL("psapi"), ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = wt.HANDLE
    k32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
    k32.CloseHandle.argtypes = (wt.HANDLE,)
    k32.QueryFullProcessImageNameW.argtypes = (
        wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
    psapi.GetProcessMemoryInfo.argtypes = (wt.HANDLE, ctypes.c_void_p, wt.DWORD)

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD)] + [
            (n, ctypes.c_size_t) for n in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")
        ]

    pids, needed = (wt.DWORD * 8192)(), wt.DWORD()
    psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(needed))
    found = []
    for pid in pids[: needed.value // 4]:
        handle = k32.OpenProcess(0x1000 | 0x0010, False, pid)
        if not handle:
            continue
        try:
            buf, size = ctypes.create_unicode_buffer(520), wt.DWORD(520)
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            if (k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
                    and psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb)):
                found.append((pmc.WorkingSetSize, pmc.PeakWorkingSetSize,
                              buf.value.split("\\")[-1], pid))
        finally:
            k32.CloseHandle(handle)
    return [(name, pid, round(ws / GB, 2), round(peak / GB, 2))
            for ws, peak, name, pid in sorted(found, reverse=True)[:n]]


class PeakMemory(threading.Thread):
    """Use as a context manager around the work being measured."""

    def __init__(self, interval=1.0):
        super().__init__(daemon=True)
        self.interval = interval
        self.halt = threading.Event()
        self.start_avail = available_bytes()
        self.min_avail = self.start_avail
        self.top = []

    def run(self):
        while not self.halt.is_set():
            avail = available_bytes()
            if avail < self.min_avail:
                self.min_avail = avail
                self.top = top_processes()
            self.halt.wait(self.interval)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.halt.set()
        self.join()

    @property
    def drop_gb(self):
        return round((self.start_avail - self.min_avail) / GB, 2)
