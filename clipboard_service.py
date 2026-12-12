import ctypes
import ctypes.wintypes as wt
import threading
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional

from config_store import ConfigStore

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
MAX_CLIPBOARD_CHARS = 100_000
MAX_HISTORY_ITEMS = 5

user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wt.DWORD

user32.OpenClipboard.argtypes = [wt.HWND]
user32.OpenClipboard.restype = wt.BOOL

user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wt.BOOL

user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wt.BOOL

user32.IsClipboardFormatAvailable.argtypes = [wt.UINT]
user32.IsClipboardFormatAvailable.restype = wt.BOOL

user32.GetClipboardData.argtypes = [wt.UINT]
user32.GetClipboardData.restype = wt.HANDLE

user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
user32.SetClipboardData.restype = wt.HANDLE

kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p

kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
kernel32.GlobalUnlock.restype = wt.BOOL

kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wt.HGLOBAL


def read_clipboard_text() -> Optional[str]:
    """Safely read Unicode text from the Windows clipboard."""
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    opened = False
    for _ in range(5):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.02)
    if not opened:
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            text = ctypes.wstring_at(ptr)
            if len(text) > MAX_CLIPBOARD_CHARS:
                return None
            return text
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def write_clipboard_text(text: str) -> bool:
    """Safely write Unicode text to the Windows clipboard."""
    data = (text + "\0").encode("utf-16-le")
    opened = False
    for _ in range(5):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.02)
    if not opened:
        return False
    try:
        if not user32.EmptyClipboard():
            return False
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h_mem)
        if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
            return False
        return True
    finally:
        user32.CloseClipboard()


class ClipboardService:
    """Monitors clipboard changes and keeps the last 5 text entries persisted."""

    def __init__(
        self,
        config_store: ConfigStore,
        on_change: Optional[Callable[[List[Dict[str, str]]], None]] = None,
    ) -> None:
        self.config_store = config_store
        self.on_change = on_change
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_seq = user32.GetClipboardSequenceNumber()
        self._ignore_next_text: Optional[str] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop, name="ClipboardWatcher", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def get_history(self) -> List[Dict[str, str]]:
        return self.config_store.get().get("clipboard_history", [])

    def clear_history(self) -> List[Dict[str, str]]:
        updated = self.config_store.update(lambda d: d.update({"clipboard_history": []}))
        history = updated["clipboard_history"]
        if self.on_change:
            self.on_change(history)
        return history

    def copy_text(self, text: str, record_in_history: bool = False) -> bool:
        if not text:
            return False
        with self._lock:
            self._ignore_next_text = None if record_in_history else text
            ok = write_clipboard_text(text)
            if ok:
                self._last_seq = user32.GetClipboardSequenceNumber()
                if record_in_history:
                    self._record_text(text)
            return ok

    def _poll_loop(self) -> None:
        while not self._stop_event.wait(0.4):
            seq = user32.GetClipboardSequenceNumber()
            if seq == self._last_seq:
                continue
            self._last_seq = seq
            text = read_clipboard_text()
            if not text or not text.strip():
                continue
            with self._lock:
                if self._ignore_next_text is not None and text == self._ignore_next_text:
                    self._ignore_next_text = None
                    continue
                self._ignore_next_text = None
                self._record_text(text)

    def _record_text(self, text: str) -> None:
        now_str = datetime.now().strftime("%H:%M")

        def _mutate(cfg: dict) -> None:
            hist = [item for item in cfg.get("clipboard_history", []) if item.get("text") != text]
            hist.insert(0, {"text": text, "time": now_str})
            cfg["clipboard_history"] = hist[:MAX_HISTORY_ITEMS]

        updated = self.config_store.update(_mutate)
        if self.on_change:
            self.on_change(updated["clipboard_history"])
