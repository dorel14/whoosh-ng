"""Memory profiling for index operations."""

from __future__ import annotations

import os
import sys


def _get_process_memory_mb() -> float:
    """Return current process RSS memory in MB.

    Uses psutil when installed, otherwise the process working set on
    Windows, ``/proc/self/status`` on Linux, or the peak RSS from
    ``resource.getrusage`` elsewhere. Returns 0.0 if nothing is available.
    """
    try:
        import psutil  # pyright: ignore[reportMissingImports]

        return float(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024))
    except ImportError:
        pass

    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class ProcessMemoryCounters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            kernel32 = ctypes.windll.kernel32  # pyright: ignore[reportAttributeAccessIssue]
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            kernel32.K32GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(ProcessMemoryCounters),
                wintypes.DWORD,
            ]
            kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
            counters = ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            # Working set of this process (its RSS), not the whole system's memory
            if kernel32.K32GetProcessMemoryInfo(
                kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
            ):
                return float(counters.WorkingSetSize / (1024 * 1024))
        except Exception:
            pass

    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except Exception:
        pass

    try:
        # No /proc (macOS, BSD): fall back to the peak RSS of the process.
        import resource

        maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # pyright: ignore[reportAttributeAccessIssue]  # POSIX only
        # ru_maxrss is in bytes on macOS and in kilobytes elsewhere
        return float(maxrss / (1024 * 1024) if sys.platform == "darwin" else maxrss / 1024)
    except Exception:
        pass

    return 0.0


class MemoryProfiler:
    """Measures memory usage during indexing."""

    def __init__(self) -> None:
        self.start_mb: float = 0.0
        self.peak_mb: float = 0.0
        self.end_mb: float = 0.0
        self._samples: list[float] = []
        self._enabled: bool = True

    def start(self) -> None:
        self.start_mb = _get_process_memory_mb()
        self.peak_mb = self.start_mb
        self._samples = [self.start_mb]

    def sample(self) -> None:
        mb = _get_process_memory_mb()
        self._samples.append(mb)
        if mb > self.peak_mb:
            self.peak_mb = mb

    def stop(self) -> None:
        self.end_mb = _get_process_memory_mb()
        self._samples.append(self.end_mb)

    @property
    def delta_mb(self) -> float:
        return self.end_mb - self.start_mb

    @property
    def peak_delta_mb(self) -> float:
        return self.peak_mb - self.start_mb

    def report(self) -> str:
        return (
            f"Memory Start : {self.start_mb:.1f} MB\n"
            f"Memory Peak  : {self.peak_mb:.1f} MB\n"
            f"Memory End   : {self.end_mb:.1f} MB\n"
            f"Delta        : {self.delta_mb:+.1f} MB\n"
            f"Peak Delta   : {self.peak_delta_mb:+.1f} MB"
        )

    def to_dict(self) -> dict[str, float]:
        return {
            "start_mb": round(self.start_mb, 1),
            "peak_mb": round(self.peak_mb, 1),
            "end_mb": round(self.end_mb, 1),
            "delta_mb": round(self.delta_mb, 1),
            "peak_delta_mb": round(self.peak_delta_mb, 1),
        }
