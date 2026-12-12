import copy
import json
import os
import threading
import uuid
from typing import Any, Dict, List

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
CACHE_DIR = os.path.join(BASE_DIR, "cache")
ICON_CACHE_DIR = os.path.join(CACHE_DIR, "icons")


def _build_default_launcher() -> List[Dict[str, Any]]:
    """Build a clean starter launcher set using valid system tools and bookmarks."""
    items: List[Dict[str, Any]] = [
        {
            "id": "app_google",
            "type": "web",
            "name": "Google",
            "url": "https://www.google.com",
            "icon": "",
        },
        {
            "id": "app_youtube",
            "type": "web",
            "name": "YouTube",
            "url": "https://www.youtube.com",
            "icon": "",
        },
        {
            "id": "app_github",
            "type": "web",
            "name": "GitHub",
            "url": "https://github.com",
            "icon": "",
        },
    ]

    sys_children: List[Dict[str, Any]] = []
    win_dir = os.environ.get("WINDIR", r"C:\Windows")
    notepad_path = os.path.join(win_dir, "notepad.exe")
    if os.path.exists(notepad_path):
        sys_children.append(
            {
                "id": "app_notepad",
                "type": "local",
                "name": "記事本",
                "path": notepad_path,
                "icon": "",
            }
        )
    explorer_path = os.path.join(win_dir, "explorer.exe")
    if os.path.exists(explorer_path):
        sys_children.append(
            {
                "id": "app_explorer",
                "type": "local",
                "name": "檔案總管",
                "path": explorer_path,
                "icon": "",
            }
        )
    cmd_path = os.path.join(win_dir, "System32", "cmd.exe")
    if os.path.exists(cmd_path):
        sys_children.append(
            {
                "id": "app_cmd",
                "type": "local",
                "name": "終端機",
                "path": cmd_path,
                "icon": "",
            }
        )

    if sys_children:
        items.append(
            {
                "id": "folder_system",
                "type": "folder",
                "name": "系統工具",
                "items": sys_children,
            }
        )
    return items


DEFAULT_BUBBLES: Dict[str, Dict[str, Any]] = {
    "clock": {"detached": False, "x": None, "y": None, "width": 320, "height": 182, "shaded": False, "expanded_height": 182},
    "weather": {"detached": False, "x": None, "y": None, "width": 340, "height": 268, "shaded": False, "expanded_height": 268},
    "launcher": {"detached": False, "x": None, "y": None, "width": 330, "height": 288, "shaded": False, "expanded_height": 288},
    "monitor": {"detached": False, "x": None, "y": None, "width": 330, "height": 106, "shaded": False, "expanded_height": 106},
    "drawer": {"detached": False, "x": None, "y": None, "width": 330, "height": 292, "shaded": False, "expanded_height": 292},
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "window": {
        "x": None,
        "y": None,
        "width": 356,
        "height": 860,
        "docked_height": 860,
        "shaded": False,
        "expanded_height": 860,
    },
    "weather": {
        "location_name": "台中市豐原區",
        "lat": 24.2522,
        "lon": 120.7220,
        "timezone": "Asia/Taipei",
    },
    "schedule": [
        {"time": "01:00", "label": "下班"},
        {"time": "02:30", "label": "主睡眠"},
        {"time": "09:00", "label": "起床"},
        {"time": "12:30", "label": "午休"},
        {"time": "15:00", "label": "醒來"},
        {"time": "16:00", "label": "上班"},
    ],
    "launcher": [],
    "launcher_title": "應用程式",
    "launcher_windows": [],
    "notes": [
        {
            "id": "n1",
            "title": "常用備忘 1",
            "content": "點擊右上角編輯按鈕自訂內容，點擊卡片即可一鍵複製。",
        },
        {
            "id": "n2",
            "title": "常用備忘 2",
            "content": "可存放常用指令、信箱或地址，隨時點擊複製。",
        },
        {
            "id": "n3",
            "title": "常用備忘 3",
            "content": "支援自由編輯標題與內文，自動儲存於本地設定。",
        },
    ],
    "clipboard_history": [],
    "ui": {
        "drawer_open": False,
        "drawer_tab": "notes",
        "theme": "ice-blue",
        "glass_blur": False,
        "locked": False,
    },
    "bubbles": copy.deepcopy(DEFAULT_BUBBLES),
}


def get_default_config() -> Dict[str, Any]:
    """Return a fresh deep copy of the default configuration."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["launcher"] = _build_default_launcher()
    return cfg


def _sanitize_launcher_item(raw: Any) -> Dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    item_type = raw.get("type")
    item_id = str(raw.get("id") or f"item_{uuid.uuid4().hex[:8]}")
    name = str(raw.get("name") or "").strip() or "未命名"

    if item_type == "folder":
        raw_children = raw.get("items")
        children: List[Dict[str, Any]] = []
        if isinstance(raw_children, list):
            for child in raw_children:
                sanitized = _sanitize_launcher_item(child)
                if sanitized and sanitized["type"] != "folder":
                    children.append(sanitized)
        return {
            "id": item_id,
            "type": "folder",
            "name": name,
            "items": children,
        }
    if item_type == "web":
        url = str(raw.get("url") or "").strip()
        if not url:
            return None
        return {
            "id": item_id,
            "type": "web",
            "name": name,
            "url": url,
            "icon": str(raw.get("icon") or ""),
        }
    if item_type == "local":
        path = str(raw.get("path") or "").strip()
        if not path:
            return None
        return {
            "id": item_id,
            "type": "local",
            "name": name,
            "path": path,
            "icon": str(raw.get("icon") or ""),
        }
    return None


def _sanitize_launcher_window(raw: Any) -> Dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    raw_id = str(raw.get("id") or "").strip()
    if not raw_id or not raw_id.startswith("launcher_"):
        win_id = f"launcher_{uuid.uuid4().hex[:8]}"
    else:
        win_id = raw_id
    title = str(raw.get("title") or "").strip()[:24] or "應用程式"

    raw_items = raw.get("items")
    items: List[Dict[str, Any]] = []
    if isinstance(raw_items, list):
        for item in raw_items:
            s = _sanitize_launcher_item(item)
            if s:
                items.append(s)

    entry: Dict[str, Any] = {
        "id": win_id,
        "title": title,
        "items": items,
        "x": None,
        "y": None,
        "width": 330,
        "height": 288,
        "shaded": False,
        "expanded_height": 288,
    }
    for coord in ("x", "y"):
        cv = raw.get(coord)
        if isinstance(cv, (int, float)) and not isinstance(cv, bool):
            entry[coord] = int(cv)
        elif cv is None:
            entry[coord] = None
    bw = raw.get("width")
    if isinstance(bw, (int, float)) and not isinstance(bw, bool) and bw >= 200:
        entry["width"] = int(bw)
    bh = raw.get("height")
    if isinstance(bh, (int, float)) and not isinstance(bh, bool) and bh >= 34:
        entry["height"] = int(bh)
    if isinstance(raw.get("shaded"), bool):
        entry["shaded"] = raw["shaded"]
    beh = raw.get("expanded_height")
    if isinstance(beh, (int, float)) and not isinstance(beh, bool) and beh >= 80:
        entry["expanded_height"] = int(beh)
    elif not entry["shaded"] and entry["height"] >= 80:
        entry["expanded_height"] = entry["height"]
    return entry


def merge_and_validate_config(raw: Any) -> Dict[str, Any]:
    """Safely merge raw loaded JSON into the validated schema."""
    base = get_default_config()
    if not isinstance(raw, dict):
        return base

    # Window
    win = raw.get("window")
    if isinstance(win, dict):
        for k in ("x", "y"):
            val = win.get(k)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                base["window"][k] = int(val)
            elif val is None:
                base["window"][k] = None
        for k, default_v, min_v in (("width", 356, 200), ("height", 860, 34)):
            val = win.get(k)
            if isinstance(val, (int, float)) and not isinstance(val, bool) and val >= min_v:
                base["window"][k] = int(val)
            else:
                base["window"][k] = default_v
        if isinstance(win.get("shaded"), bool):
            base["window"]["shaded"] = win["shaded"]
        eh = win.get("expanded_height")
        if isinstance(eh, (int, float)) and not isinstance(eh, bool) and eh >= 84:
            base["window"]["expanded_height"] = int(eh)
        elif not base["window"]["shaded"] and base["window"]["height"] >= 84:
            base["window"]["expanded_height"] = base["window"]["height"]
        dh = win.get("docked_height")
        if isinstance(dh, (int, float)) and not isinstance(dh, bool) and dh >= 400:
            base["window"]["docked_height"] = int(dh)
        elif base["window"]["height"] >= 400:
            base["window"]["docked_height"] = base["window"]["height"]
        elif base["window"]["expanded_height"] >= 400:
            base["window"]["docked_height"] = base["window"]["expanded_height"]

    # Weather
    w = raw.get("weather")
    if isinstance(w, dict):
        if isinstance(w.get("location_name"), str) and w["location_name"].strip():
            base["weather"]["location_name"] = w["location_name"].strip()
        if isinstance(w.get("lat"), (int, float)) and -90 <= float(w["lat"]) <= 90:
            base["weather"]["lat"] = float(w["lat"])
        if isinstance(w.get("lon"), (int, float)) and -180 <= float(w["lon"]) <= 180:
            base["weather"]["lon"] = float(w["lon"])
        if isinstance(w.get("timezone"), str) and w["timezone"].strip():
            base["weather"]["timezone"] = w["timezone"].strip()

    # Schedule
    sched = raw.get("schedule")
    if isinstance(sched, list) and len(sched) > 0:
        valid_sched = []
        for entry in sched:
            if isinstance(entry, dict) and isinstance(entry.get("time"), str) and isinstance(entry.get("label"), str):
                valid_sched.append({"time": entry["time"].strip(), "label": entry["label"].strip()})
        if valid_sched:
            base["schedule"] = valid_sched

    # Launcher
    if isinstance(raw.get("launcher"), list):
        sanitized_list = []
        for item in raw["launcher"]:
            s = _sanitize_launcher_item(item)
            if s:
                sanitized_list.append(s)
        base["launcher"] = sanitized_list

    if isinstance(raw.get("launcher_title"), str) and raw["launcher_title"].strip():
        base["launcher_title"] = raw["launcher_title"].strip()[:24]

    if isinstance(raw.get("launcher_windows"), list):
        sanitized_wins = []
        seen_ids = set()
        for w_raw in raw["launcher_windows"]:
            sw = _sanitize_launcher_window(w_raw)
            if sw and sw["id"] not in seen_ids:
                seen_ids.add(sw["id"])
                sanitized_wins.append(sw)
        base["launcher_windows"] = sanitized_wins

    # Notes (always preserve 3 slots)
    notes = raw.get("notes")
    if isinstance(notes, list):
        merged_notes = []
        for idx in range(3):
            default_note = base["notes"][idx]
            if idx < len(notes) and isinstance(notes[idx], dict):
                n = notes[idx]
                merged_notes.append(
                    {
                        "id": str(n.get("id") or default_note["id"]),
                        "title": str(n.get("title") if n.get("title") is not None else default_note["title"]),
                        "content": str(n.get("content") if n.get("content") is not None else default_note["content"]),
                    }
                )
            else:
                merged_notes.append(default_note)
        base["notes"] = merged_notes

    # Clipboard history (max 5)
    clip = raw.get("clipboard_history")
    if isinstance(clip, list):
        valid_clip = []
        for c in clip[:5]:
            if isinstance(c, dict) and isinstance(c.get("text"), str) and c["text"].strip():
                valid_clip.append(
                    {
                        "text": c["text"],
                        "time": str(c.get("time") or ""),
                    }
                )
        base["clipboard_history"] = valid_clip

    # UI state
    ui = raw.get("ui")
    if isinstance(ui, dict):
        if isinstance(ui.get("drawer_open"), bool):
            base["ui"]["drawer_open"] = ui["drawer_open"]
        if ui.get("drawer_tab") in ("notes", "clipboard"):
            base["ui"]["drawer_tab"] = ui["drawer_tab"]
        if ui.get("theme") in ("ice-blue", "warm-white", "neon-pink"):
            base["ui"]["theme"] = ui["theme"]
        if isinstance(ui.get("glass_blur"), bool):
            base["ui"]["glass_blur"] = ui["glass_blur"]
        if isinstance(ui.get("locked"), bool):
            base["ui"]["locked"] = ui["locked"]

    # Bubbles state
    bubbles = raw.get("bubbles")
    if isinstance(bubbles, dict):
        for mod_id, def_b in DEFAULT_BUBBLES.items():
            b = bubbles.get(mod_id)
            if not isinstance(b, dict):
                continue
            if isinstance(b.get("detached"), bool):
                base["bubbles"][mod_id]["detached"] = b["detached"]
            for coord in ("x", "y"):
                cv = b.get(coord)
                if isinstance(cv, (int, float)) and not isinstance(cv, bool):
                    base["bubbles"][mod_id][coord] = int(cv)
                elif cv is None:
                    base["bubbles"][mod_id][coord] = None
            bw = b.get("width")
            if isinstance(bw, (int, float)) and not isinstance(bw, bool) and bw >= 200:
                base["bubbles"][mod_id]["width"] = int(bw)
            bh = b.get("height")
            if isinstance(bh, (int, float)) and not isinstance(bh, bool) and bh >= 34:
                base["bubbles"][mod_id]["height"] = int(bh)
            if isinstance(b.get("shaded"), bool):
                base["bubbles"][mod_id]["shaded"] = b["shaded"]
            beh = b.get("expanded_height")
            if isinstance(beh, (int, float)) and not isinstance(beh, bool) and beh >= 80:
                base["bubbles"][mod_id]["expanded_height"] = int(beh)
            elif not base["bubbles"][mod_id]["shaded"] and base["bubbles"][mod_id]["height"] >= 80:
                base["bubbles"][mod_id]["expanded_height"] = base["bubbles"][mod_id]["height"]

    return base


class ConfigStore:
    """Thread-safe atomic JSON configuration manager."""

    def __init__(self, path: str = CONFIG_PATH) -> None:
        self.path = path
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        os.makedirs(CACHE_DIR, exist_ok=True)
        os.makedirs(ICON_CACHE_DIR, exist_ok=True)
        self._data: Dict[str, Any] = self.load()

    def load(self) -> Dict[str, Any]:
        with self._lock:
            if not os.path.exists(self.path):
                cfg = get_default_config()
                self._write_atomic(cfg)
                self._data = cfg
                return copy.deepcopy(self._data)
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                cfg = merge_and_validate_config(raw)
                self._data = cfg
            except Exception:
                cfg = get_default_config()
                self._data = cfg
                self._write_atomic(cfg)
            return copy.deepcopy(self._data)

    def get(self) -> Dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def save(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            validated = merge_and_validate_config(data)
            self._data = validated
            self._write_atomic(validated)
            return copy.deepcopy(self._data)

    def update(self, mutator) -> Dict[str, Any]:
        with self._lock:
            draft = copy.deepcopy(self._data)
            mutator(draft)
            return self.save(draft)

    def export_to(self, dest_path: str) -> None:
        with self._lock:
            data = copy.deepcopy(self._data)
            tmp_path = f"{dest_path}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, dest_path)

    def import_from(self, src_path: str) -> Dict[str, Any]:
        with self._lock:
            with open(src_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            return self.save(raw)

    def _write_atomic(self, data: Dict[str, Any]) -> None:
        tmp_path = f"{self.path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, self.path)
