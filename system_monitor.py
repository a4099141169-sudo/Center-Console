import ctypes
import os
import subprocess
import threading
from typing import Any, Dict, Optional

import psutil


class _NvmlUtilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlHelper:
    """Lightweight NVML wrapper via ctypes for zero-subprocess GPU polling."""

    def __init__(self) -> None:
        self._lib = None
        self._handle = ctypes.c_void_p()
        self._name = ""
        self._ready = False
        self._init_nvml()

    def _init_nvml(self) -> None:
        candidates = [
            "nvml.dll",
            os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "nvml.dll"),
            r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll",
        ]
        lib = None
        for path in candidates:
            try:
                lib = ctypes.WinDLL(path)
                break
            except OSError:
                continue
        if lib is None:
            return

        try:
            lib.nvmlInit_v2.restype = ctypes.c_int
            lib.nvmlDeviceGetHandleByIndex_v2.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
            lib.nvmlDeviceGetHandleByIndex_v2.restype = ctypes.c_int
            lib.nvmlDeviceGetUtilizationRates.argtypes = [ctypes.c_void_p, ctypes.POINTER(_NvmlUtilization)]
            lib.nvmlDeviceGetUtilizationRates.restype = ctypes.c_int
            lib.nvmlDeviceGetTemperature.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint)]
            lib.nvmlDeviceGetTemperature.restype = ctypes.c_int
            lib.nvmlDeviceGetName.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint]
            lib.nvmlDeviceGetName.restype = ctypes.c_int

            if lib.nvmlInit_v2() != 0:
                return
            if lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._handle)) != 0:
                return
            buf = ctypes.create_string_buffer(96)
            if lib.nvmlDeviceGetName(self._handle, buf, 96) == 0:
                self._name = buf.value.decode("utf-8", errors="ignore").strip()
            self._lib = lib
            self._ready = True
        except Exception:
            self._ready = False

    def query(self) -> Optional[Dict[str, Any]]:
        if not self._ready or self._lib is None:
            return None
        try:
            util = _NvmlUtilization()
            temp = ctypes.c_uint()
            rc_u = self._lib.nvmlDeviceGetUtilizationRates(self._handle, ctypes.byref(util))
            rc_t = self._lib.nvmlDeviceGetTemperature(self._handle, 0, ctypes.byref(temp))
            if rc_u != 0 and rc_t != 0:
                return None
            return {
                "available": True,
                "name": self._name,
                "load": int(util.gpu) if rc_u == 0 else None,
                "temp": int(temp.value) if rc_t == 0 else None,
            }
        except Exception:
            return None


class SystemMonitor:
    """Monitors CPU, RAM, and NVIDIA GPU metrics via psutil and NVML with background caching."""

    def __init__(self) -> None:
        psutil.cpu_percent(interval=None)
        self._nvml = _NvmlHelper()
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cached_stats: Dict[str, Any] = self._sample()

    def start(self, interval_seconds: float = 2.0) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.wait(interval_seconds):
                stats = self._sample()
                with self._lock:
                    self._cached_stats = stats

        self._thread = threading.Thread(
            target=_loop, name="SystemMonitorSampler", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._cached_stats)

    def refresh_now(self) -> Dict[str, Any]:
        stats = self._sample()
        with self._lock:
            self._cached_stats = stats
        return dict(stats)

    def _sample(self) -> Dict[str, Any]:
        cpu = round(float(psutil.cpu_percent(interval=None)), 1)
        vm = psutil.virtual_memory()
        used_gb = round(vm.used / (1024 ** 3), 1)
        total_gb = int(round(vm.total / (1024 ** 3)))
        ram_percent = round(float(vm.percent), 1)

        gpu = self._nvml.query()
        if gpu is None:
            gpu = self._query_nvidia_smi()

        return {
            "cpu_percent": cpu,
            "ram_used_gb": used_gb,
            "ram_total_gb": total_gb,
            "ram_percent": ram_percent,
            "gpu": gpu,
        }

    def _query_nvidia_smi(self) -> Dict[str, Any]:
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=utilization.gpu,temperature.gpu,name",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=1.5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                if len(parts) >= 2:
                    return {
                        "available": True,
                        "load": int(float(parts[0])),
                        "temp": int(float(parts[1])),
                        "name": parts[2] if len(parts) > 2 else "GPU",
                    }
        except Exception:
            pass
        return {"available": False, "load": None, "temp": None, "name": ""}
