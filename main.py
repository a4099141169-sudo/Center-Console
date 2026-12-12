import ctypes
import ctypes.wintypes as wt
import json
import logging
import os
import sys
import threading
import uuid
import webbrowser
from typing import Any, Dict, List, Optional, Tuple

import webview
from webview.dom import DOMEventHandler

from clipboard_service import ClipboardService
from config_store import BASE_DIR, CACHE_DIR, ConfigStore
from icon_extractor import IconExtractor
from setup_autostart import is_autostart_enabled, set_autostart
from system_monitor import SystemMonitor
from weather_service import WeatherService
from win32_desktop import (
    DesktopWindowController,
    compute_default_position,
    get_current_desktop_name,
    get_primary_work_area,
)

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wt.DWORD
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL

shell32.ShellExecuteW.argtypes = [
    wt.HWND,
    wt.LPCWSTR,
    wt.LPCWSTR,
    wt.LPCWSTR,
    wt.LPCWSTR,
    ctypes.c_int,
]
shell32.ShellExecuteW.restype = wt.HINSTANCE

ERROR_ALREADY_EXISTS = 183
SW_SHOWNORMAL = 1

MODULE_ORDER = ("clock", "weather", "launcher", "monitor", "drawer")
MODULE_MIN_SIZES: Dict[str, Tuple[int, int]] = {
    "clock": (250, 138),
    "weather": (280, 200),
    "launcher": (220, 150),
    "monitor": (240, 84),
    "drawer": (250, 140),
}
SHADED_HEIGHT = 38
THEME_GUIDE_RGB: Dict[str, Tuple[int, int, int]] = {
    "ice-blue": (126, 214, 255),
    "warm-white": (255, 224, 178),
    "neon-pink": (255, 138, 226),
}


def is_extra_launcher(module_id: Optional[str]) -> bool:
    return isinstance(module_id, str) and module_id.startswith("launcher_")


def _setup_logger() -> logging.Logger:
    os.makedirs(CACHE_DIR, exist_ok=True)
    log_path = os.path.join(CACHE_DIR, "desk_widget.log")
    logger = logging.getLogger("desk_widget")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fh = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(fh)
    return logger


def _load_bundled_html(mode: str = "main", module_id: Optional[str] = None) -> str:
    web_dir = os.path.join(BASE_DIR, "web")
    with open(os.path.join(web_dir, "index.html"), "r", encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(web_dir, "styles.css"), "r", encoding="utf-8") as f:
        css = f.read()
    with open(os.path.join(web_dir, "app.js"), "r", encoding="utf-8") as f:
        js = f.read()
    mode_payload = json.dumps({"mode": mode, "moduleId": module_id}, ensure_ascii=False)
    html = html.replace('<link rel="stylesheet" href="styles.css" />', f"<style>\n{css}\n</style>")
    html = html.replace(
        '<script src="app.js"></script>',
        f"<script>window.__DESK_WIDGET_MODE__ = {mode_payload};</script>\n<script>\n{js}\n</script>",
    )
    return html


def _acquire_single_instance_mutex() -> Optional[int]:
    desktop = get_current_desktop_name()
    safe_desktop = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in desktop)
    mutex_name = f"Local\\DeskWidget_v1_{safe_desktop}"
    handle = kernel32.CreateMutexW(None, False, mutex_name)
    if handle and kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return int(handle) if handle else 0


def _collect_icons_map(launcher: List[Dict[str, Any]], extractor: IconExtractor) -> Dict[str, str]:
    icons: Dict[str, str] = {}

    def _visit(items: List[Dict[str, Any]]) -> None:
        for item in items:
            if item.get("type") == "folder":
                _visit(item.get("items") or [])
            else:
                icon_file = item.get("icon") or ""
                if icon_file and icon_file not in icons:
                    data_url = extractor.get_icon_data_url(icon_file)
                    if data_url:
                        icons[icon_file] = data_url

    _visit(launcher)
    return icons


def _collect_all_launcher_icons(cfg: Dict[str, Any], extractor: IconExtractor) -> Dict[str, str]:
    icons = _collect_icons_map(cfg.get("launcher", []), extractor)
    for win in cfg.get("launcher_windows", []):
        if isinstance(win, dict):
            extra = _collect_icons_map(win.get("items", []), extractor)
            icons.update(extra)
    return icons


def _ensure_launcher_icons(config_store: ConfigStore, extractor: IconExtractor) -> bool:
    """Populate missing icons on launcher items; returns True if config changed."""
    changed = False

    def _process(items: List[Dict[str, Any]]) -> None:
        nonlocal changed
        for item in items:
            itype = item.get("type")
            if itype == "folder":
                _process(item.get("items") or [])
            elif itype == "local":
                icon_file = item.get("icon") or ""
                if not icon_file or not extractor.get_icon_data_url(icon_file):
                    new_icon = extractor.extract_local_icon(item.get("path", ""))
                    if new_icon != icon_file:
                        item["icon"] = new_icon
                        changed = True
            elif itype == "web":
                icon_file = item.get("icon") or ""
                if not icon_file or not extractor.get_icon_data_url(icon_file):
                    new_icon = extractor.fetch_web_favicon(item.get("url", ""), item.get("name", ""))
                    if new_icon != icon_file:
                        item["icon"] = new_icon
                        changed = True

    def _process_cfg(cfg_obj: Dict[str, Any]) -> None:
        _process(cfg_obj.get("launcher") or [])
        for win in cfg_obj.get("launcher_windows") or []:
            if isinstance(win, dict):
                _process(win.get("items") or [])

    cfg = config_store.get()
    _process_cfg(cfg)
    if changed:
        config_store.update(_process_cfg)
    return changed


class WidgetManager:
    """Coordinates shared services, the main widget window, and detached bubble windows."""

    def __init__(
        self,
        config_store: ConfigStore,
        extractor: IconExtractor,
        weather: WeatherService,
        monitor: SystemMonitor,
        clipboard: ClipboardService,
    ) -> None:
        self.config_store = config_store
        self.extractor = extractor
        self.weather = weather
        self.monitor = monitor
        self.clipboard = clipboard
        self.logger = logging.getLogger("desk_widget")

        self._lock = threading.RLock()
        self._ver_lock = threading.Lock()
        self._versions: Dict[str, int] = {
            "weather": 1,
            "clipboard": 1,
            "launcher": 1,
            "ui": 1,
            "bubbles": 1,
        }
        self._shutting_down = False
        self.main_window: Optional[webview.Window] = None
        self.main_controller: Optional[DesktopWindowController] = None
        self.bubbles: Dict[str, Tuple[webview.Window, DesktopWindowController, "WindowAPI"]] = {}

    def bump_version(self, key: str) -> None:
        with self._ver_lock:
            self._versions[key] = self._versions.get(key, 0) + 1

    def get_versions(self) -> Dict[str, int]:
        with self._ver_lock:
            return dict(self._versions)

    def apply_glass_blur_all(self, enabled: bool) -> bool:
        flag = bool(enabled)
        self.config_store.update(lambda d: d["ui"].update({"glass_blur": flag}))
        if self.main_controller is not None:
            self.main_controller.set_glass_blur(flag)
        with self._lock:
            for _, b_ctrl, _ in self.bubbles.values():
                b_ctrl.set_glass_blur(flag)
        self.bump_version("ui")
        return flag

    def set_theme_all(self, theme: str) -> str:
        clean = theme if theme in ("ice-blue", "warm-white", "neon-pink") else "ice-blue"
        self.config_store.update(lambda d: d["ui"].update({"theme": clean}))
        self.bump_version("ui")
        return clean

    def set_locked_all(self, locked: bool) -> bool:
        flag = bool(locked)
        self.config_store.update(lambda d: d["ui"].update({"locked": flag}))
        self.bump_version("ui")
        return flag

    def get_peer_physical_rects(self, exclude_module: Optional[str] = None) -> List[Tuple[int, int, int, int]]:
        rects: List[Tuple[int, int, int, int]] = []
        if exclude_module is not None and self.main_controller is not None:
            rc = self.main_controller.get_physical_rect()
            if rc is not None:
                rects.append(rc)
        with self._lock:
            for mod_id, (_, ctrl, _) in self.bubbles.items():
                if mod_id == exclude_module:
                    continue
                rc = ctrl.get_physical_rect()
                if rc is not None:
                    rects.append(rc)
        return rects

    def toggle_shade(self, module_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            cfg = self.config_store.get()
            if module_id is None:
                w_cfg = cfg.get("window", {})
                cur_w = max(200, int(w_cfg.get("width") or 356))
                cur_h = int(w_cfg.get("height") or 860)
                cur_shaded = bool(w_cfg.get("shaded", False))
                if not cur_shaded:
                    exp_h = max(120, cur_h)
                    new_h = SHADED_HEIGHT
                    new_shaded = True
                else:
                    exp_h = max(120, int(w_cfg.get("expanded_height") or w_cfg.get("docked_height") or 860))
                    new_h = exp_h
                    new_shaded = False
                self.config_store.update(
                    lambda d: d["window"].update(
                        {"shaded": new_shaded, "expanded_height": exp_h, "height": new_h}
                    )
                )
                if self.main_controller is not None:
                    self.main_controller.set_size(cur_w, new_h, allow_shade=new_shaded)
                self.bump_version("ui")
                self.bump_version("bubbles")
                return {"ok": True, "shaded": new_shaded, "height": new_h}

            if is_extra_launcher(module_id):
                lw_list = cfg.get("launcher_windows", [])
                lw = next((w for w in lw_list if w.get("id") == module_id), None)
                if lw is None:
                    return {"ok": False, "error": "找不到指定視窗"}
                min_w, min_h = MODULE_MIN_SIZES["launcher"]
                cur_w = max(min_w, int(lw.get("width") or 330))
                cur_h = int(lw.get("height") or min_h)
                cur_shaded = bool(lw.get("shaded", False))
                if not cur_shaded:
                    exp_h = max(min_h, cur_h)
                    new_h = SHADED_HEIGHT
                    new_shaded = True
                else:
                    exp_h = max(min_h, int(lw.get("expanded_height") or min_h))
                    new_h = exp_h
                    new_shaded = False

                def _upd_extra_shade(d: Dict[str, Any]) -> None:
                    for item in d.get("launcher_windows", []):
                        if item.get("id") == module_id:
                            item.update({"shaded": new_shaded, "expanded_height": exp_h, "height": new_h})
                            return

                self.config_store.update(_upd_extra_shade)
                entry = self.bubbles.get(module_id)
                if entry is not None:
                    entry[1].set_size(cur_w, new_h, allow_shade=new_shaded)
                self.bump_version("ui")
                self.bump_version("bubbles")
                return {"ok": True, "shaded": new_shaded, "height": new_h}

            if module_id not in MODULE_MIN_SIZES:
                return {"ok": False, "error": "未知模組"}
            b_cfg = cfg.get("bubbles", {}).get(module_id, {})
            min_w, min_h = MODULE_MIN_SIZES[module_id]
            cur_w = max(min_w, int(b_cfg.get("width") or 330))
            cur_h = int(b_cfg.get("height") or min_h)
            cur_shaded = bool(b_cfg.get("shaded", False))
            if not cur_shaded:
                exp_h = max(min_h, cur_h)
                new_h = SHADED_HEIGHT
                new_shaded = True
            else:
                exp_h = max(min_h, int(b_cfg.get("expanded_height") or min_h))
                new_h = exp_h
                new_shaded = False
            self.config_store.update(
                lambda d: d["bubbles"][module_id].update(
                    {"shaded": new_shaded, "expanded_height": exp_h, "height": new_h}
                )
            )
            entry = self.bubbles.get(module_id)
            if entry is not None:
                entry[1].set_size(cur_w, new_h, allow_shade=new_shaded)
            self.bump_version("ui")
            self.bump_version("bubbles")
            return {"ok": True, "shaded": new_shaded, "height": new_h}

    def apply_layout_preset(self, preset: str) -> Dict[str, Any]:
        clean = str(preset or "").strip().lower()
        if clean not in ("left", "right", "corners"):
            return {"ok": False, "error": "不支援的版面配置"}

        wa_left, wa_top, wa_width, wa_height = get_primary_work_area()
        margin = 16

        with self._lock:
            if clean in ("left", "right"):
                for mod_id in [m for m in list(self.bubbles.keys()) if m in MODULE_ORDER]:
                    self.dock_module(mod_id)

                target_w = 356
                target_h = min(860, max(540, wa_height - margin * 2))
                target_x = (wa_left + margin) if clean == "left" else (wa_left + wa_width - target_w - margin)
                target_y = wa_top + max(margin, (wa_height - target_h) // 2)

                def _apply_side(d: Dict[str, Any]) -> None:
                    for mod_id in MODULE_ORDER:
                        d["bubbles"][mod_id]["detached"] = False
                        d["bubbles"][mod_id]["shaded"] = False
                    d["window"].update(
                        {
                            "x": target_x,
                            "y": target_y,
                            "width": target_w,
                            "height": target_h,
                            "docked_height": target_h,
                            "expanded_height": target_h,
                            "shaded": False,
                        }
                    )

                updated = self.config_store.update(_apply_side)
                if self.main_controller is not None:
                    self.main_controller.set_bounds(target_x, target_y, target_w, target_h, allow_shade=False)
                self.bump_version("bubbles")
                self.bump_version("ui")
                return {"ok": True, "preset": clean, "window": updated["window"], "bubbles": updated["bubbles"]}

            # Preset: "corners" — split into 5 independent corner bubbles
            cfg = self.config_store.get()
            cur_main_h = int(cfg.get("window", {}).get("height") or 860)
            if cur_main_h >= 400:
                self.config_store.update(lambda d: d["window"].update({"docked_height": cur_main_h}))

            main_w, main_h = 320, 182
            main_x, main_y = wa_left + margin, wa_top + margin

            bubble_targets = {
                "weather": (wa_left + wa_width - 340 - margin, wa_top + margin, 340, 268),
                "launcher": (wa_left + margin, wa_top + wa_height - 288 - margin, 330, 288),
                "drawer": (wa_left + wa_width - 330 - margin, wa_top + wa_height - 292 - margin, 330, 292),
                "monitor": (wa_left + max(margin, (wa_width - 330) // 2), wa_top + wa_height - 106 - margin, 330, 106),
            }

            def _prep_corners(d: Dict[str, Any]) -> None:
                d["bubbles"]["clock"]["detached"] = False
                d["bubbles"]["clock"]["shaded"] = False
                d["window"].update(
                    {
                        "x": main_x,
                        "y": main_y,
                        "width": main_w,
                        "height": main_h,
                        "expanded_height": main_h,
                        "shaded": False,
                    }
                )
                for mid, (bx, by, bw, bh) in bubble_targets.items():
                    d["bubbles"][mid].update(
                        {
                            "x": bx,
                            "y": by,
                            "width": bw,
                            "height": bh,
                            "expanded_height": bh,
                            "shaded": False,
                        }
                    )

            self.config_store.update(_prep_corners)
            if self.main_controller is not None:
                self.main_controller.set_bounds(main_x, main_y, main_w, main_h, allow_shade=False)

            for mid, (bx, by, bw, bh) in bubble_targets.items():
                if mid in self.bubbles:
                    self.bubbles[mid][1].set_bounds(bx, by, bw, bh, allow_shade=False)
                else:
                    self.detach_module(mid)

            updated = self.config_store.get()
            self.bump_version("bubbles")
            self.bump_version("ui")
            return {"ok": True, "preset": clean, "window": updated["window"], "bubbles": updated["bubbles"]}

    def _compute_bubble_pos(self, module_id: str, bw: int, bh: int, cfg: Dict[str, Any]) -> Tuple[int, int]:
        wa_left, wa_top, wa_width, wa_height = get_primary_work_area()
        b_cfg = cfg.get("bubbles", {}).get(module_id, {})
        saved_x = b_cfg.get("x")
        saved_y = b_cfg.get("y")
        if saved_x is not None and saved_y is not None:
            cx = max(wa_left, min(int(saved_x), wa_left + wa_width - min(bw, 120)))
            cy = max(wa_top, min(int(saved_y), wa_top + wa_height - min(bh, 80)))
            return (cx, cy)

        win_cfg = cfg.get("window", {})
        main_x = int(win_cfg.get("x") or wa_left + 20)
        main_y = int(win_cfg.get("y") or wa_top + 20)
        main_w = int(win_cfg.get("width") or 356)

        offsets = {
            "clock": (main_w + 18, 0),
            "weather": (main_w + 18, 0),
            "launcher": (main_w + 18, 286),
            "monitor": (main_w + 18, 590),
            "drawer": (main_w + 374, 0),
        }
        dx, dy = offsets.get(module_id, (main_w + 18, 0))
        x = main_x + dx
        y = main_y + dy
        if x + bw > wa_left + wa_width:
            x = max(wa_left + 16, main_x - bw - 18)
        if y + bh > wa_top + wa_height:
            y = max(wa_top + 16, wa_top + wa_height - bh - 16)
        return (x, y)

    def detach_module(self, module_id: str) -> Dict[str, Any]:
        if module_id not in MODULE_MIN_SIZES:
            return {"ok": False, "error": "未知模組"}

        with self._lock:
            cfg = self.config_store.get()
            docked = [m for m in MODULE_ORDER if not cfg.get("bubbles", {}).get(m, {}).get("detached", False)]
            if module_id in docked and len(docked) <= 1:
                return {"ok": False, "error": "主視窗至少需保留一個模組"}

            if module_id in self.bubbles:
                return {"ok": True, "bubbles": cfg["bubbles"]}

            b_cfg = cfg.get("bubbles", {}).get(module_id, {})
            min_w, min_h = MODULE_MIN_SIZES[module_id]
            bw = max(min_w, int(b_cfg.get("width") or 330))
            b_shaded = bool(b_cfg.get("shaded", False))
            exp_bh = max(min_h, int(b_cfg.get("expanded_height") or b_cfg.get("height") or 240))
            bh = SHADED_HEIGHT if b_shaded else exp_bh
            bx, by = self._compute_bubble_pos(module_id, bw, bh, cfg)
            blur_flag = bool(cfg.get("ui", {}).get("glass_blur", False))

            def _mark_detached(d: Dict[str, Any]) -> None:
                d["bubbles"][module_id].update(
                    {
                        "detached": True,
                        "x": bx,
                        "y": by,
                        "width": bw,
                        "height": bh,
                        "expanded_height": exp_bh,
                        "shaded": b_shaded,
                    }
                )

            updated = self.config_store.update(_mark_detached)

            b_ctrl = DesktopWindowController(min_width=min_w, min_height=min_h)
            b_api = WindowAPI(self, mode="bubble", module_id=module_id, controller=b_ctrl)
            b_win = webview.create_window(
                f"Center Console - {module_id}",
                html=_load_bundled_html("bubble", module_id),
                js_api=b_api,
                width=bw,
                height=bh,
                x=bx,
                y=by,
                min_size=(min_w, 36),
                frameless=True,
                easy_drag=False,
                resizable=True,
                transparent=True,
                on_top=False,
            )
            b_api.attach_window(b_win)

            def _on_b_before_show() -> None:
                if b_win.native is not None:
                    b_ctrl.prepare_before_show(b_win.native)

            def _on_b_bounds(nx: int, ny: int, nw: int, nh: int) -> None:
                def _save_b(d: Dict[str, Any]) -> None:
                    cur_b = d["bubbles"][module_id]
                    cur_b.update({"x": nx, "y": ny, "width": nw, "height": nh})
                    if not cur_b.get("shaded", False) and nh >= min_h:
                        cur_b["expanded_height"] = nh

                self.config_store.update(_save_b)

            b_attached = False

            def _attach_bubble() -> None:
                nonlocal b_attached
                if b_win.native is not None and not b_attached:
                    b_attached = True
                    b_ctrl.attach(b_win.native, on_bounds_callback=_on_b_bounds, glass_blur=blur_flag)

            def _on_b_dropped(e: Dict[str, Any]) -> None:
                files = ((e or {}).get("dataTransfer") or {}).get("files") or []
                paths = [
                    f.get("pywebviewFullPath")
                    for f in files
                    if isinstance(f, dict) and f.get("pywebviewFullPath")
                ]
                if paths:
                    threading.Thread(
                        target=b_api.handle_dropped_paths, args=(paths,), daemon=True
                    ).start()

            b_api.set_drop_callback(_on_b_dropped)

            def _on_b_closed() -> None:
                b_ctrl.detach()
                with self._lock:
                    if not self._shutting_down:
                        self.bubbles.pop(module_id, None)

            b_win.events.before_show += _on_b_before_show
            b_win.events.shown += _attach_bubble
            b_win.events.loaded += _attach_bubble
            b_win.events.closed += _on_b_closed

            self.bubbles[module_id] = (b_win, b_ctrl, b_api)
            self.bump_version("bubbles")
            self.logger.info("Detached bubble module=%s pos=(%s,%s) size=(%s,%s)", module_id, bx, by, bw, bh)
            return {"ok": True, "bubbles": updated["bubbles"]}

    def dock_module(self, module_id: str) -> Dict[str, Any]:
        if module_id not in MODULE_MIN_SIZES:
            return {"ok": False, "error": "未知模組"}

        with self._lock:
            updated = self.config_store.update(
                lambda d: d["bubbles"][module_id].update({"detached": False})
            )
            entry = self.bubbles.pop(module_id, None)
            self.bump_version("bubbles")

        if entry is not None:
            b_win, b_ctrl, _ = entry

            def _close_later() -> None:
                try:
                    b_ctrl.detach()
                    b_win.destroy()
                except Exception:
                    pass

            threading.Timer(0.06, _close_later).start()
            self.logger.info("Docked bubble module=%s", module_id)

        return {"ok": True, "bubbles": updated["bubbles"]}

    def detach_all(self) -> Dict[str, Any]:
        with self._lock:
            cfg = self.config_store.get()
            cur_h = int(cfg.get("window", {}).get("height") or 860)
            if cur_h >= 400:
                self.config_store.update(lambda d: d["window"].update({"docked_height": cur_h}))

            for mod_id in ("weather", "launcher", "monitor", "drawer"):
                self.detach_module(mod_id)

            if self.main_controller is not None:
                self.main_controller.set_size(320, 184)
            updated = self.config_store.update(
                lambda d: d["window"].update(
                    {"width": 320, "height": 184, "expanded_height": 184, "shaded": False}
                )
            )
            self.bump_version("bubbles")
            self.bump_version("ui")
            return {"ok": True, "bubbles": updated["bubbles"]}

    def dock_all(self) -> Dict[str, Any]:
        with self._lock:
            for mod_id in [m for m in list(self.bubbles.keys()) if m in MODULE_ORDER]:
                self.dock_module(mod_id)

            def _reset_all(d: Dict[str, Any]) -> None:
                for mod_id in MODULE_ORDER:
                    d["bubbles"][mod_id]["detached"] = False
                    d["bubbles"][mod_id]["shaded"] = False
                restore_h = int(d["window"].get("docked_height") or 860)
                restore_w = max(356, int(d["window"].get("width") or 356))
                d["window"]["width"] = restore_w
                d["window"]["height"] = restore_h
                d["window"]["expanded_height"] = restore_h
                d["window"]["shaded"] = False

            updated = self.config_store.update(_reset_all)
            if self.main_controller is not None:
                self.main_controller.set_size(
                    updated["window"]["width"], updated["window"]["height"], allow_shade=False
                )
            self.bump_version("bubbles")
            self.bump_version("ui")
            return {"ok": True, "bubbles": updated["bubbles"], "window": updated["window"]}

    def _compute_extra_launcher_pos(
        self,
        bw: int,
        bh: int,
        cfg: Dict[str, Any],
        source_module_id: Optional[str] = None,
    ) -> Tuple[int, int]:
        wa_left, wa_top, wa_width, wa_height = get_primary_work_area()
        existing = cfg.get("launcher_windows", [])
        occupied = {(w.get("x"), w.get("y")) for w in existing if w.get("x") is not None and w.get("y") is not None}

        ref_x: Optional[int] = None
        ref_y: Optional[int] = None
        ref_w: int = 330

        if is_extra_launcher(source_module_id):
            src = next((w for w in existing if w.get("id") == source_module_id), None)
            if src and src.get("x") is not None and src.get("y") is not None:
                ref_x = int(src["x"])
                ref_y = int(src["y"])
                ref_w = int(src.get("width") or 330)
        elif source_module_id == "launcher" or cfg.get("bubbles", {}).get("launcher", {}).get("detached"):
            lb = cfg.get("bubbles", {}).get("launcher", {})
            if lb.get("x") is not None and lb.get("y") is not None:
                ref_x = int(lb["x"])
                ref_y = int(lb["y"])
                ref_w = int(lb.get("width") or 330)

        if ref_x is None or ref_y is None:
            win_cfg = cfg.get("window", {})
            ref_x = int(win_cfg.get("x") or wa_left + 20)
            ref_y = int(win_cfg.get("y") or wa_top + 20)
            ref_w = int(win_cfg.get("width") or 356)

        cand_x = ref_x + ref_w + 14
        cand_y = ref_y
        if cand_x + bw > wa_left + wa_width:
            cand_x = ref_x - bw - 14
        if cand_x < wa_left:
            cand_x = wa_left + 24 + (len(existing) % 6) * 28
            cand_y = wa_top + 24 + (len(existing) % 6) * 28

        for _ in range(12):
            cx = max(wa_left + 8, min(int(cand_x), wa_left + wa_width - bw - 8))
            cy = max(wa_top + 8, min(int(cand_y), wa_top + wa_height - bh - 8))
            if (cx, cy) not in occupied:
                return (cx, cy)
            cand_x += 28
            cand_y += 28

        return (
            max(wa_left + 8, min(int(cand_x), wa_left + wa_width - bw - 8)),
            max(wa_top + 8, min(int(cand_y), wa_top + wa_height - bh - 8)),
        )

    def _open_extra_launcher_window(self, win_id: str) -> bool:
        with self._lock:
            if win_id in self.bubbles:
                return True
            cfg = self.config_store.get()
            entry_cfg = next(
                (w for w in cfg.get("launcher_windows", []) if w.get("id") == win_id),
                None,
            )
            if entry_cfg is None:
                return False

            min_w, min_h = MODULE_MIN_SIZES["launcher"]
            bw = max(min_w, int(entry_cfg.get("width") or 330))
            b_shaded = bool(entry_cfg.get("shaded", False))
            exp_bh = max(min_h, int(entry_cfg.get("expanded_height") or entry_cfg.get("height") or 288))
            bh = SHADED_HEIGHT if b_shaded else exp_bh

            wa_left, wa_top, wa_width, wa_height = get_primary_work_area()
            if entry_cfg.get("x") is not None and entry_cfg.get("y") is not None:
                bx = max(wa_left, min(int(entry_cfg["x"]), wa_left + wa_width - min(bw, 120)))
                by = max(wa_top, min(int(entry_cfg["y"]), wa_top + wa_height - min(bh, 80)))
            else:
                bx, by = self._compute_extra_launcher_pos(bw, bh, cfg, None)

            def _sync_pos(d: Dict[str, Any]) -> None:
                for w in d.get("launcher_windows", []):
                    if w.get("id") == win_id:
                        w.update(
                            {
                                "x": bx,
                                "y": by,
                                "width": bw,
                                "height": bh,
                                "expanded_height": exp_bh,
                                "shaded": b_shaded,
                            }
                        )
                        return

            self.config_store.update(_sync_pos)
            blur_flag = bool(cfg.get("ui", {}).get("glass_blur", False))
            title = str(entry_cfg.get("title") or "應用程式")

            b_ctrl = DesktopWindowController(min_width=min_w, min_height=min_h)
            b_api = WindowAPI(self, mode="bubble", module_id=win_id, controller=b_ctrl)
            b_win = webview.create_window(
                f"Center Console - {title}",
                html=_load_bundled_html("bubble", win_id),
                js_api=b_api,
                width=bw,
                height=bh,
                x=bx,
                y=by,
                min_size=(min_w, 36),
                frameless=True,
                easy_drag=False,
                resizable=True,
                transparent=True,
                on_top=False,
            )
            b_api.attach_window(b_win)

            def _on_b_before_show() -> None:
                if b_win.native is not None:
                    b_ctrl.prepare_before_show(b_win.native)

            def _on_b_bounds(nx: int, ny: int, nw: int, nh: int) -> None:
                def _save_lw(d: Dict[str, Any]) -> None:
                    for w in d.get("launcher_windows", []):
                        if w.get("id") == win_id:
                            w.update({"x": nx, "y": ny, "width": nw, "height": nh})
                            if not w.get("shaded", False) and nh >= min_h:
                                w["expanded_height"] = nh
                            return

                self.config_store.update(_save_lw)

            b_attached = False

            def _attach_bubble() -> None:
                nonlocal b_attached
                if b_win.native is not None and not b_attached:
                    b_attached = True
                    b_ctrl.attach(b_win.native, on_bounds_callback=_on_b_bounds, glass_blur=blur_flag)

            def _on_b_dropped(e: Dict[str, Any]) -> None:
                files = ((e or {}).get("dataTransfer") or {}).get("files") or []
                paths = [
                    f.get("pywebviewFullPath")
                    for f in files
                    if isinstance(f, dict) and f.get("pywebviewFullPath")
                ]
                if paths:
                    threading.Thread(
                        target=b_api.handle_dropped_paths, args=(paths,), daemon=True
                    ).start()

            b_api.set_drop_callback(_on_b_dropped)

            def _on_b_closed() -> None:
                b_ctrl.detach()
                with self._lock:
                    if not self._shutting_down:
                        self.bubbles.pop(win_id, None)

            b_win.events.before_show += _on_b_before_show
            b_win.events.shown += _attach_bubble
            b_win.events.loaded += _attach_bubble
            b_win.events.closed += _on_b_closed

            self.bubbles[win_id] = (b_win, b_ctrl, b_api)
            self.logger.info(
                "Opened extra launcher window id=%s title=%s pos=(%s,%s) size=(%s,%s)",
                win_id,
                title,
                bx,
                by,
                bw,
                bh,
            )
            return True

    def create_launcher_window(
        self, title: Optional[str] = None, source_module_id: Optional[str] = None
    ) -> Dict[str, Any]:
        with self._lock:
            cfg = self.config_store.get()
            existing = cfg.get("launcher_windows", [])
            used_titles = {str(cfg.get("launcher_title") or "應用程式")}
            used_titles.update(str(w.get("title") or "") for w in existing)

            clean_title = str(title or "").strip()[:24]
            if not clean_title:
                idx = len(existing) + 2
                while f"應用程式 {idx}" in used_titles:
                    idx += 1
                clean_title = f"應用程式 {idx}"

            win_id = f"launcher_{uuid.uuid4().hex[:8]}"
            bw, bh = 330, 288
            bx, by = self._compute_extra_launcher_pos(bw, bh, cfg, source_module_id)

            new_entry: Dict[str, Any] = {
                "id": win_id,
                "title": clean_title,
                "items": [],
                "x": bx,
                "y": by,
                "width": bw,
                "height": bh,
                "shaded": False,
                "expanded_height": bh,
            }

            updated = self.config_store.update(
                lambda d: d.setdefault("launcher_windows", []).append(new_entry)
            )
            self._open_extra_launcher_window(win_id)
            self.bump_version("launcher")
            self.bump_version("bubbles")
            return {
                "ok": True,
                "window": new_entry,
                "launcher_windows": updated.get("launcher_windows", []),
            }

    def delete_launcher_window(self, win_id: str) -> Dict[str, Any]:
        if not is_extra_launcher(win_id):
            return {"ok": False, "error": "無法刪除主應用程式模組"}

        with self._lock:
            updated = self.config_store.update(
                lambda d: d.update(
                    {
                        "launcher_windows": [
                            w for w in d.get("launcher_windows", []) if w.get("id") != win_id
                        ]
                    }
                )
            )
            entry = self.bubbles.pop(win_id, None)
            self.bump_version("launcher")
            self.bump_version("bubbles")

        if entry is not None:
            b_win, b_ctrl, _ = entry

            def _close_later() -> None:
                try:
                    b_ctrl.detach()
                    b_win.destroy()
                except Exception:
                    pass

            threading.Timer(0.06, _close_later).start()
            self.logger.info("Deleted extra launcher window id=%s", win_id)

        return {"ok": True, "launcher_windows": updated.get("launcher_windows", [])}

    def rename_launcher_window(self, board_id: Optional[str], title: str) -> Dict[str, Any]:
        clean = str(title or "").strip()[:24] or "應用程式"
        with self._lock:
            if is_extra_launcher(board_id):
                found = False

                def _ren_extra(d: Dict[str, Any]) -> None:
                    nonlocal found
                    for w in d.get("launcher_windows", []):
                        if w.get("id") == board_id:
                            w["title"] = clean
                            found = True
                            return

                updated = self.config_store.update(_ren_extra)
                if not found:
                    return {"ok": False, "error": "找不到指定視窗"}
            else:
                updated = self.config_store.update(lambda d: d.update({"launcher_title": clean}))

            self.bump_version("launcher")
            self.bump_version("bubbles")
            return {
                "ok": True,
                "title": clean,
                "launcher_title": updated.get("launcher_title", "應用程式"),
                "launcher_windows": updated.get("launcher_windows", []),
            }

    def reconcile_extra_launcher_windows(self) -> None:
        with self._lock:
            cfg = self.config_store.get()
            desired_ids = {w["id"] for w in cfg.get("launcher_windows", []) if isinstance(w, dict) and w.get("id")}
            open_extra_ids = [mid for mid in list(self.bubbles.keys()) if is_extra_launcher(mid)]

            for mid in open_extra_ids:
                if mid not in desired_ids:
                    entry = self.bubbles.pop(mid, None)
                    if entry is not None:
                        b_win, b_ctrl, _ = entry
                        try:
                            b_ctrl.detach()
                            b_win.destroy()
                        except Exception:
                            pass

            for win in cfg.get("launcher_windows", []):
                wid = win.get("id")
                if wid and wid not in self.bubbles:
                    self._open_extra_launcher_window(wid)

    def restore_detached_bubbles(self) -> None:
        cfg = self.config_store.get()
        bubbles_cfg = cfg.get("bubbles", {})
        docked = [m for m in MODULE_ORDER if not bubbles_cfg.get(m, {}).get("detached", False)]
        for mod_id in MODULE_ORDER:
            if bubbles_cfg.get(mod_id, {}).get("detached", False):
                if len(docked) == 0 and mod_id == "clock":
                    self.config_store.update(lambda d: d["bubbles"]["clock"].update({"detached": False}))
                    continue
                self.detach_module(mod_id)

        for win in cfg.get("launcher_windows", []):
            wid = win.get("id") if isinstance(win, dict) else None
            if wid:
                self._open_extra_launcher_window(wid)

    def repin_all(self) -> None:
        if self.main_controller is not None:
            self.main_controller.repin()
        with self._lock:
            for _, b_ctrl, _ in self.bubbles.values():
                b_ctrl.repin()

    def quit_all(self) -> None:
        with self._lock:
            if self._shutting_down:
                return
            self._shutting_down = True
            bubble_entries = list(self.bubbles.values())
            self.bubbles.clear()

        self.monitor.stop()
        self.weather.stop()
        self.clipboard.stop()

        for b_win, b_ctrl, _ in bubble_entries:
            try:
                b_ctrl.detach()
                b_win.destroy()
            except Exception:
                pass

        if self.main_controller is not None:
            self.main_controller.detach()
        if self.main_window is not None:
            try:
                self.main_window.destroy()
            except Exception:
                pass


class WindowAPI:
    """JS-Python bridge exposed via pywebview (all internal attrs prefixed with '_')."""

    def __init__(
        self,
        manager: WidgetManager,
        mode: str = "main",
        module_id: Optional[str] = None,
        controller: Optional[DesktopWindowController] = None,
    ) -> None:
        self._mgr = manager
        self._mode = mode
        self._module_id = module_id
        self._controller = controller
        self._window: Optional[webview.Window] = None
        self._active_folder_id: Optional[str] = None
        self._drop_registered = False
        self._drop_callback = None

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def set_drop_callback(self, callback) -> None:
        self._drop_callback = callback

    def get_initial_state(self) -> Dict[str, Any]:
        logging.getLogger("desk_widget").info(
            "get_initial_state() called mode=%s module=%s", self._mode, self._module_id
        )
        cfg = self._mgr.config_store.get()
        return {
            "config": cfg,
            "weather": self._mgr.weather.get_cached(),
            "stats": self._mgr.monitor.get_stats(),
            "autostart": is_autostart_enabled(),
            "icons": _collect_all_launcher_icons(cfg, self._mgr.extractor),
            "versions": self._mgr.get_versions(),
        }

    def poll_updates(self, client_versions: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cv = client_versions if isinstance(client_versions, dict) else {}
        cur = self._mgr.get_versions()
        out: Dict[str, Any] = {
            "stats": self._mgr.monitor.get_stats(),
            "versions": cur,
        }
        cfg = None
        if cv.get("weather") != cur["weather"]:
            out["weather"] = self._mgr.weather.get_cached()
        if cv.get("clipboard") != cur["clipboard"]:
            out["clipboard_history"] = self._mgr.clipboard.get_history()
        if cv.get("launcher") != cur["launcher"]:
            cfg = self._mgr.config_store.get()
            out["launcher"] = cfg.get("launcher", [])
            out["launcher_title"] = cfg.get("launcher_title", "應用程式")
            out["launcher_windows"] = cfg.get("launcher_windows", [])
            out["icons"] = _collect_all_launcher_icons(cfg, self._mgr.extractor)
        if cv.get("ui") != cur["ui"]:
            if cfg is None:
                cfg = self._mgr.config_store.get()
            out["ui"] = cfg.get("ui", {})
            out["notes"] = cfg.get("notes", [])
            out["window"] = cfg.get("window", {})
        if cv.get("bubbles") != cur["bubbles"]:
            if cfg is None:
                cfg = self._mgr.config_store.get()
            out["bubbles"] = cfg.get("bubbles", {})
            out["launcher_title"] = cfg.get("launcher_title", "應用程式")
            out["launcher_windows"] = cfg.get("launcher_windows", [])
            if "window" not in out:
                out["window"] = cfg.get("window", {})
        return out

    def enable_file_drop(self) -> Dict[str, Any]:
        if self._drop_registered or self._window is None or self._drop_callback is None:
            return {"ok": self._drop_registered}
        try:
            self._window.dom.document.events.drop += DOMEventHandler(
                self._drop_callback, prevent_default=True, stop_propagation=False
            )
            self._drop_registered = True
        except Exception:
            self._drop_registered = False
        return {"ok": self._drop_registered}

    def begin_drag(self) -> Dict[str, Any]:
        if self._controller is None:
            return {"ok": False}
        cfg = self._mgr.config_store.get()
        ui = cfg.get("ui", {})
        if ui.get("locked", False):
            return {"ok": False, "locked": True}
        exclude = self._module_id if self._mode == "bubble" else None
        peers = self._mgr.get_peer_physical_rects(exclude_module=exclude)
        guide_rgb = THEME_GUIDE_RGB.get(ui.get("theme", "ice-blue"), (126, 214, 255))
        pos = self._controller.begin_drag(peer_rects=peers, guide_rgb=guide_rgb)
        if pos is not None:
            return {"ok": True, "x": pos[0], "y": pos[1]}
        return {"ok": False}

    def begin_resize(self, edge: str) -> Dict[str, Any]:
        if self._controller is None:
            return {"ok": False}
        cfg = self._mgr.config_store.get()
        if cfg.get("ui", {}).get("locked", False):
            return {"ok": False, "locked": True}
        if self._mode == "bubble" and self._module_id:
            if is_extra_launcher(self._module_id):
                lw = next(
                    (w for w in cfg.get("launcher_windows", []) if w.get("id") == self._module_id),
                    None,
                )
                if lw and lw.get("shaded", False):
                    return {"ok": False, "shaded": True}
            elif cfg.get("bubbles", {}).get(self._module_id, {}).get("shaded", False):
                return {"ok": False, "shaded": True}
        else:
            if cfg.get("window", {}).get("shaded", False):
                return {"ok": False, "shaded": True}
        return self._controller.begin_resize(str(edge or ""))

    def toggle_shade(self) -> Dict[str, Any]:
        target = self._module_id if self._mode == "bubble" else None
        return self._mgr.toggle_shade(target)

    def set_locked(self, locked: bool) -> Dict[str, Any]:
        flag = self._mgr.set_locked_all(locked)
        return {"ok": True, "locked": flag}

    def apply_layout_preset(self, preset: str) -> Dict[str, Any]:
        return self._mgr.apply_layout_preset(preset)

    def set_theme(self, theme: str) -> Dict[str, Any]:
        clean = self._mgr.set_theme_all(theme)
        return {"ok": True, "theme": clean}

    def set_glass_blur(self, enabled: bool) -> Dict[str, Any]:
        flag = self._mgr.apply_glass_blur_all(enabled)
        return {"ok": True, "glass_blur": flag}

    def repin_desktop(self) -> Dict[str, Any]:
        self._mgr.repin_all()
        return {"ok": True}

    def quit_app(self) -> None:
        self._mgr.quit_all()

    def detach_module(self, module_id: str) -> Dict[str, Any]:
        return self._mgr.detach_module(str(module_id or ""))

    def dock_module(self, module_id: str) -> Dict[str, Any]:
        return self._mgr.dock_module(str(module_id or ""))

    def detach_all(self) -> Dict[str, Any]:
        return self._mgr.detach_all()

    def dock_all(self) -> Dict[str, Any]:
        return self._mgr.dock_all()

    def create_launcher_window(self, title: Optional[str] = None) -> Dict[str, Any]:
        return self._mgr.create_launcher_window(title=title, source_module_id=self._module_id)

    def delete_launcher_window(self, win_id: Optional[str] = None) -> Dict[str, Any]:
        target = str(win_id or self._module_id or "")
        return self._mgr.delete_launcher_window(target)

    def rename_launcher_window(self, title: str, board_id: Optional[str] = None) -> Dict[str, Any]:
        target = board_id if board_id is not None else self._board_id()
        return self._mgr.rename_launcher_window(target, title)

    def refresh_weather(self) -> Dict[str, Any]:
        return self._mgr.weather.refresh()

    def set_location(self, name: str, lat: float, lon: float) -> Dict[str, Any]:
        name_clean = str(name).strip() or "自訂地點"
        lat_f = float(lat)
        lon_f = float(lon)
        self._mgr.config_store.update(
            lambda d: d["weather"].update(
                {"location_name": name_clean, "lat": lat_f, "lon": lon_f}
            )
        )
        return self._mgr.weather.update_location(name_clean, lat_f, lon_f)

    def get_system_stats(self) -> Dict[str, Any]:
        return self._mgr.monitor.get_stats()

    def set_active_folder(self, folder_id: Optional[str]) -> None:
        self._active_folder_id = folder_id or None

    def _board_id(self) -> str:
        return self._module_id if is_extra_launcher(self._module_id) else "launcher"

    def _get_board_list(
        self, cfg: Dict[str, Any], board_id: Optional[str] = None
    ) -> Optional[List[Dict[str, Any]]]:
        bid = board_id if board_id is not None else self._board_id()
        if is_extra_launcher(bid):
            for w in cfg.get("launcher_windows", []):
                if w.get("id") == bid:
                    return w.setdefault("items", [])
            return None
        return cfg.setdefault("launcher", [])

    def _set_board_list(
        self, cfg: Dict[str, Any], items: List[Dict[str, Any]], board_id: Optional[str] = None
    ) -> bool:
        bid = board_id if board_id is not None else self._board_id()
        if is_extra_launcher(bid):
            for w in cfg.get("launcher_windows", []):
                if w.get("id") == bid:
                    w["items"] = items
                    return True
            return False
        cfg["launcher"] = items
        return True

    def _find_item_in_list(
        self, launcher: List[Dict[str, Any]], item_id: str, folder_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        if folder_id:
            for entry in launcher:
                if entry.get("id") == folder_id and entry.get("type") == "folder":
                    for child in entry.get("items", []):
                        if child.get("id") == item_id:
                            return child
            return None
        for entry in launcher:
            if entry.get("id") == item_id:
                return entry
            if entry.get("type") == "folder":
                for child in entry.get("items", []):
                    if child.get("id") == item_id:
                        return child
        return None

    def _find_item(
        self, cfg: Dict[str, Any], item_id: str, folder_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        board = self._get_board_list(cfg)
        if board is not None:
            found = self._find_item_in_list(board, item_id, folder_id)
            if found is not None:
                return found
        # Fallback search across all boards
        found = self._find_item_in_list(cfg.get("launcher", []), item_id, folder_id)
        if found is not None:
            return found
        for w in cfg.get("launcher_windows", []):
            found = self._find_item_in_list(w.get("items", []), item_id, folder_id)
            if found is not None:
                return found
        return None

    def launch_item(self, item_id: str, folder_id: Optional[str] = None) -> Dict[str, Any]:
        cfg = self._mgr.config_store.get()
        item = self._find_item(cfg, item_id, folder_id)
        if not item:
            return {"ok": False, "error": "找不到指定項目"}
        itype = item.get("type")
        if itype == "web":
            url = str(item.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            webbrowser.open(url)
            return {"ok": True}
        if itype == "local":
            target = os.path.normpath(str(item.get("path") or "").strip())
            if not os.path.exists(target):
                return {"ok": False, "error": f"路徑不存在：{target}"}
            cwd = target if os.path.isdir(target) else os.path.dirname(target)
            res = shell32.ShellExecuteW(None, "open", target, None, cwd or None, SW_SHOWNORMAL)
            ok = int(res) > 32
            return {"ok": ok, "error": "" if ok else f"啟動失敗（代碼 {int(res)}）"}
        return {"ok": False, "error": "不支援的項目類型"}

    def pick_local_file(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("可執行檔與腳本 (*.exe;*.bat;*.cmd;*.ahk;*.lnk)", "所有檔案 (*.*)"),
        )
        if result and len(result) > 0:
            path = str(result[0])
            name = os.path.splitext(os.path.basename(path))[0]
            return {"ok": True, "path": path, "name": name}
        return {"ok": False}

    def pick_local_folder(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=False)
        if result and len(result) > 0:
            path = str(result[0])
            name = os.path.basename(os.path.normpath(path)) or path
            return {"ok": True, "path": path, "name": name}
        return {"ok": False}

    def _build_launcher_payload(self, payload: Dict[str, Any], force_icon: bool = False) -> Dict[str, Any]:
        itype = payload.get("type")
        item_id = str(payload.get("id") or f"item_{uuid.uuid4().hex[:8]}")
        name = str(payload.get("name") or "").strip()

        if itype == "folder":
            return {
                "id": item_id,
                "type": "folder",
                "name": name or "新資料夾",
                "items": payload.get("items") if isinstance(payload.get("items"), list) else [],
            }
        if itype == "web":
            url = str(payload.get("url") or "").strip()
            if url and not url.startswith(("http://", "https://")):
                url = "https://" + url
            final_name = name or url
            icon = self._mgr.extractor.fetch_web_favicon(url, final_name, force=force_icon)
            return {
                "id": item_id,
                "type": "web",
                "name": final_name,
                "url": url,
                "icon": icon,
            }
        if itype == "local":
            path = os.path.normpath(str(payload.get("path") or "").strip())
            final_name = name or os.path.splitext(os.path.basename(path))[0] or path
            icon = self._mgr.extractor.extract_local_icon(path, force=force_icon)
            return {
                "id": item_id,
                "type": "local",
                "name": final_name,
                "path": path,
                "icon": icon,
            }
        raise ValueError("未知項目類型")

    def _launcher_response(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "ok": True,
            "launcher": cfg.get("launcher", []),
            "launcher_title": cfg.get("launcher_title", "應用程式"),
            "launcher_windows": cfg.get("launcher_windows", []),
            "icons": _collect_all_launcher_icons(cfg, self._mgr.extractor),
        }

    def add_launcher_item(self, payload: Dict[str, Any], folder_id: Optional[str] = None) -> Dict[str, Any]:
        new_item = self._build_launcher_payload(payload)

        def _mutate(cfg: Dict[str, Any]) -> None:
            board = self._get_board_list(cfg)
            if board is None:
                return
            if folder_id and new_item["type"] != "folder":
                for entry in board:
                    if entry.get("id") == folder_id and entry.get("type") == "folder":
                        entry.setdefault("items", []).append(new_item)
                        return
            board.append(new_item)

        updated = self._mgr.config_store.update(_mutate)
        self._mgr.bump_version("launcher")
        return self._launcher_response(updated)

    def update_launcher_item(self, payload: Dict[str, Any], folder_id: Optional[str] = None) -> Dict[str, Any]:
        item_id = str(payload.get("id") or "")
        if not item_id:
            return {"ok": False, "error": "缺少項目 ID"}

        def _mutate(cfg: Dict[str, Any]) -> None:
            board = self._get_board_list(cfg)
            if board is None:
                return
            target_list = board
            if folder_id:
                for entry in board:
                    if entry.get("id") == folder_id and entry.get("type") == "folder":
                        target_list = entry.setdefault("items", [])
                        break
            for idx, existing in enumerate(target_list):
                if existing.get("id") == item_id:
                    if existing.get("type") == "folder":
                        existing["name"] = str(payload.get("name") or existing["name"]).strip() or "資料夾"
                    else:
                        rebuilt = self._build_launcher_payload(payload)
                        rebuilt["id"] = item_id
                        target_list[idx] = rebuilt
                    return

        updated = self._mgr.config_store.update(_mutate)
        self._mgr.bump_version("launcher")
        return self._launcher_response(updated)

    def delete_launcher_item(self, item_id: str, folder_id: Optional[str] = None) -> Dict[str, Any]:
        def _mutate(cfg: Dict[str, Any]) -> None:
            board = self._get_board_list(cfg)
            if board is None:
                return
            if folder_id:
                for entry in board:
                    if entry.get("id") == folder_id and entry.get("type") == "folder":
                        entry["items"] = [c for c in entry.get("items", []) if c.get("id") != item_id]
                        return
            self._set_board_list(cfg, [c for c in board if c.get("id") != item_id])

        updated = self._mgr.config_store.update(_mutate)
        self._mgr.bump_version("launcher")
        return self._launcher_response(updated)

    def refresh_item_icon(self, item_id: str, folder_id: Optional[str] = None) -> Dict[str, Any]:
        def _mutate(cfg: Dict[str, Any]) -> None:
            item = self._find_item(cfg, item_id, folder_id)
            if not item:
                return
            if item.get("type") == "local":
                item["icon"] = self._mgr.extractor.extract_local_icon(item.get("path", ""), force=True)
            elif item.get("type") == "web":
                item["icon"] = self._mgr.extractor.fetch_web_favicon(
                    item.get("url", ""), item.get("name", ""), force=True
                )

        updated = self._mgr.config_store.update(_mutate)
        self._mgr.bump_version("launcher")
        return self._launcher_response(updated)

    def reorder_launcher(self, launcher_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        updated = self._mgr.config_store.update(lambda cfg: self._set_board_list(cfg, launcher_list))
        self._mgr.bump_version("launcher")
        return self._launcher_response(updated)

    def move_launcher_item_to_board(
        self,
        item_id: str,
        source_folder_id: Optional[str],
        target_board_id: str,
    ) -> Dict[str, Any]:
        src_board_id = self._board_id()
        tgt_board_id = str(target_board_id or "launcher")
        if src_board_id == tgt_board_id:
            return self._launcher_response(self._mgr.config_store.get())

        moved_ok = False

        def _mutate(cfg: Dict[str, Any]) -> None:
            nonlocal moved_ok
            src_board = self._get_board_list(cfg, src_board_id)
            tgt_board = self._get_board_list(cfg, tgt_board_id)
            if src_board is None or tgt_board is None:
                return

            moved_item = None
            if source_folder_id:
                for entry in src_board:
                    if entry.get("id") == source_folder_id and entry.get("type") == "folder":
                        children = entry.get("items", [])
                        for idx, c in enumerate(children):
                            if c.get("id") == item_id:
                                moved_item = children.pop(idx)
                                break
                        break
            else:
                for idx, entry in enumerate(src_board):
                    if entry.get("id") == item_id:
                        moved_item = src_board.pop(idx)
                        break

            if moved_item is not None:
                tgt_board.append(moved_item)
                moved_ok = True

        updated = self._mgr.config_store.update(_mutate)
        if not moved_ok:
            return {"ok": False, "error": "移動項目失敗"}
        self._mgr.bump_version("launcher")
        return self._launcher_response(updated)

    def update_note(self, note_id: str, title: str, content: str) -> Dict[str, Any]:
        def _mutate(cfg: Dict[str, Any]) -> None:
            for n in cfg.get("notes", []):
                if n.get("id") == note_id:
                    n["title"] = str(title)
                    n["content"] = str(content)
                    return

        updated = self._mgr.config_store.update(_mutate)
        self._mgr.bump_version("ui")
        return {"ok": True, "notes": updated["notes"]}

    def copy_text(self, text: str) -> Dict[str, Any]:
        ok = self._mgr.clipboard.copy_text(str(text), record_in_history=False)
        return {"ok": ok}

    def clear_clipboard_history(self) -> Dict[str, Any]:
        history = self._mgr.clipboard.clear_history()
        return {"ok": True, "clipboard_history": history}

    def set_drawer_state(self, is_open: bool, tab: str) -> Dict[str, Any]:
        clean_tab = tab if tab in ("notes", "clipboard") else "notes"

        def _mutate(cfg: Dict[str, Any]) -> None:
            cfg["ui"]["drawer_open"] = bool(is_open)
            cfg["ui"]["drawer_tab"] = clean_tab

        self._mgr.config_store.update(_mutate)
        self._mgr.bump_version("ui")
        return {"ok": True}

    def toggle_autostart(self, enabled: bool) -> Dict[str, Any]:
        state = set_autostart(bool(enabled))
        return {"ok": True, "autostart": state}

    def export_config(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        result = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename="center_console_backup.json",
            file_types=("JSON 設定檔 (*.json)", "所有檔案 (*.*)"),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        dest = str(result[0] if isinstance(result, (list, tuple)) else result)
        self._mgr.config_store.export_to(dest)
        return {"ok": True, "path": dest}

    def import_config(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("JSON 設定檔 (*.json)", "所有檔案 (*.*)"),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        src = str(result[0])
        cfg = self._mgr.config_store.import_from(src)
        _ensure_launcher_icons(self._mgr.config_store, self._mgr.extractor)
        cfg = self._mgr.config_store.get()
        w_cfg = cfg["weather"]
        weather_data = self._mgr.weather.update_location(
            w_cfg["location_name"], w_cfg["lat"], w_cfg["lon"]
        )
        self._mgr.reconcile_extra_launcher_windows()
        self._mgr.bump_version("launcher")
        self._mgr.bump_version("ui")
        self._mgr.bump_version("bubbles")
        return {
            "ok": True,
            "config": cfg,
            "weather": weather_data,
            "icons": _collect_all_launcher_icons(cfg, self._mgr.extractor),
        }

    def handle_dropped_paths(self, paths: List[str]) -> None:
        valid = [p for p in paths if p and os.path.exists(p)]
        if not valid:
            return

        new_items: List[Dict[str, Any]] = []
        for p in valid:
            norm = os.path.normpath(p)
            base_name = os.path.basename(norm) or norm
            display_name = base_name if os.path.isdir(norm) else os.path.splitext(base_name)[0]
            new_items.append(
                self._build_launcher_payload(
                    {"type": "local", "name": display_name, "path": norm}
                )
            )

        target_folder = self._active_folder_id

        def _mutate(cfg: Dict[str, Any]) -> None:
            board = self._get_board_list(cfg)
            if board is None:
                return
            if target_folder:
                for entry in board:
                    if entry.get("id") == target_folder and entry.get("type") == "folder":
                        entry.setdefault("items", []).extend(new_items)
                        return
            board.extend(new_items)

        self._mgr.config_store.update(_mutate)
        self._mgr.bump_version("launcher")


def main() -> int:
    logger = _setup_logger()
    mutex_handle = _acquire_single_instance_mutex()
    if mutex_handle is None:
        logger.info("Another instance already running; exiting.")
        return 0

    config_store = ConfigStore()
    extractor = IconExtractor()
    monitor = SystemMonitor()
    main_controller = DesktopWindowController(min_width=240, min_height=120)

    cfg = config_store.get()
    win_cfg = cfg["window"]
    width = int(win_cfg.get("width") or 356)
    height = int(win_cfg.get("height") or 860)

    if win_cfg.get("x") is not None and win_cfg.get("y") is not None:
        x = int(win_cfg["x"])
        y = int(win_cfg["y"])
    else:
        x, y = compute_default_position(width, height)
        config_store.update(lambda d: d["window"].update({"x": x, "y": y}))

    logger.info(
        "Starting Center Console on desktop=%s pos=(%s,%s) size=(%s,%s)",
        get_current_desktop_name(),
        x,
        y,
        width,
        height,
    )

    mgr_holder: Dict[str, WidgetManager] = {}

    def _on_weather_update(data: Dict[str, Any]) -> None:
        if "mgr" in mgr_holder:
            mgr_holder["mgr"].bump_version("weather")

    def _on_clipboard_change(history: List[Dict[str, str]]) -> None:
        if "mgr" in mgr_holder:
            mgr_holder["mgr"].bump_version("clipboard")

    w_cfg = cfg["weather"]
    weather = WeatherService(
        location_name=w_cfg["location_name"],
        lat=float(w_cfg["lat"]),
        lon=float(w_cfg["lon"]),
        timezone=w_cfg.get("timezone", "Asia/Taipei"),
        on_update=_on_weather_update,
    )
    clipboard = ClipboardService(config_store=config_store, on_change=_on_clipboard_change)
    manager = WidgetManager(
        config_store=config_store,
        extractor=extractor,
        weather=weather,
        monitor=monitor,
        clipboard=clipboard,
    )
    mgr_holder["mgr"] = manager

    api = WindowAPI(manager, mode="main", module_id=None, controller=main_controller)
    window = webview.create_window(
        "Center Console",
        html=_load_bundled_html("main", None),
        js_api=api,
        width=width,
        height=height,
        x=x,
        y=y,
        min_size=(200, 36),
        frameless=True,
        easy_drag=False,
        resizable=True,
        transparent=True,
        on_top=False,
    )
    api.attach_window(window)
    manager.main_window = window
    manager.main_controller = main_controller

    def _on_before_show() -> None:
        logger.info("event: before_show")
        if window.native is not None:
            main_controller.prepare_before_show(window.native)

    def _on_bounds(new_x: int, new_y: int, new_w: int, new_h: int) -> None:
        def _save_main(d: Dict[str, Any]) -> None:
            win_d = d["window"]
            win_d.update({"x": new_x, "y": new_y, "width": new_w, "height": new_h})
            if not win_d.get("shaded", False):
                if new_h >= 120:
                    win_d["expanded_height"] = new_h
                if new_h >= 400:
                    win_d["docked_height"] = new_h

        config_store.update(_save_main)

    attached_once = False
    initial_blur = bool(cfg.get("ui", {}).get("glass_blur", False))

    def _on_shown() -> None:
        nonlocal attached_once
        logger.info("event: shown")
        if window.native is not None and not attached_once:
            attached_once = True
            main_controller.attach(
                window.native, on_bounds_callback=_on_bounds, glass_blur=initial_blur
            )

    def _on_files_dropped(e: Dict[str, Any]) -> None:
        files = ((e or {}).get("dataTransfer") or {}).get("files") or []
        paths = [
            f.get("pywebviewFullPath")
            for f in files
            if isinstance(f, dict) and f.get("pywebviewFullPath")
        ]
        if paths:
            threading.Thread(
                target=api.handle_dropped_paths, args=(paths,), daemon=True
            ).start()

    api.set_drop_callback(_on_files_dropped)

    def _on_loaded() -> None:
        nonlocal attached_once
        logger.info("event: loaded")
        if window.native is not None and not attached_once:
            attached_once = True
            main_controller.attach(
                window.native, on_bounds_callback=_on_bounds, glass_blur=initial_blur
            )

        def _warmup():
            if _ensure_launcher_icons(config_store, extractor):
                manager.bump_version("launcher")

        threading.Thread(target=_warmup, daemon=True).start()
        monitor.start(2.0)
        weather.start_auto_refresh(1800)
        clipboard.start()
        threading.Thread(target=manager.restore_detached_bubbles, daemon=True).start()

    def _on_closed() -> None:
        logger.info("event: closed")
        manager.quit_all()

    window.events.before_show += _on_before_show
    window.events.shown += _on_shown
    window.events.loaded += _on_loaded
    window.events.closed += _on_closed

    desktop_name = get_current_desktop_name()
    wv2_sub = "webview2" if desktop_name.lower() == "default" else "webview2_sandbox"
    wv2_dir = os.path.join(CACHE_DIR, wv2_sub)
    os.makedirs(wv2_dir, exist_ok=True)
    try:
        webview.start(
            gui="edgechromium",
            http_server=False,
            storage_path=wv2_dir,
            private_mode=False,
            debug=False,
        )
    except Exception:
        logger.exception("Unhandled exception in webview.start")
        raise
    finally:
        manager.quit_all()
        if mutex_handle:
            kernel32.CloseHandle(wt.HANDLE(mutex_handle))
    return 0


if __name__ == "__main__":
    sys.exit(main())
