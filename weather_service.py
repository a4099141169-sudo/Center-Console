import json
import os
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import requests

from config_store import CACHE_DIR

WEATHER_CACHE_PATH = os.path.join(CACHE_DIR, "weather_cache.json")

WMO_CONDITIONS: Dict[int, tuple[str, str]] = {
    0: ("晴朗", "clear"),
    1: ("大致晴朗", "partly_cloudy"),
    2: ("多雲時晴", "partly_cloudy"),
    3: ("陰天", "cloudy"),
    45: ("霧", "fog"),
    48: ("濃霧", "fog"),
    51: ("微毛雨", "drizzle"),
    53: ("毛雨", "drizzle"),
    55: ("較強毛雨", "drizzle"),
    56: ("凍毛雨", "drizzle"),
    57: ("強凍毛雨", "drizzle"),
    61: ("小雨", "rain"),
    63: ("中雨", "rain"),
    65: ("大雨", "heavy_rain"),
    66: ("凍雨", "rain"),
    67: ("強凍雨", "heavy_rain"),
    71: ("小雪", "snow"),
    73: ("中雪", "snow"),
    75: ("大雪", "snow"),
    77: ("雪粒", "snow"),
    80: ("陣雨", "rain"),
    81: ("較強陣雨", "heavy_rain"),
    82: ("強陣雨", "heavy_rain"),
    85: ("陣雪", "snow"),
    86: ("強陣雪", "snow"),
    95: ("雷雨", "thunderstorm"),
    96: ("雷雨伴冰雹", "thunderstorm"),
    99: ("強雷雨伴冰雹", "thunderstorm"),
}

RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
WEEKDAY_ZH = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]


def _parse_wmo(code: Any) -> tuple[str, str]:
    try:
        c = int(code)
    except Exception:
        return ("未知", "cloudy")
    return WMO_CONDITIONS.get(c, ("多雲", "cloudy"))


class WeatherService:
    """Open-Meteo weather fetcher with 30-minute auto-refresh and offline cache."""

    def __init__(
        self,
        location_name: str,
        lat: float,
        lon: float,
        timezone: str = "Asia/Taipei",
        on_update: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.location_name = location_name
        self.lat = lat
        self.lon = lon
        self.timezone = timezone
        self.on_update = on_update

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._data: Dict[str, Any] = self._load_cache() or {
            "location_name": location_name,
            "temp": None,
            "apparent_temp": None,
            "humidity": None,
            "precipitation_mm": 0.0,
            "is_raining": False,
            "precip_prob": 0,
            "weather_code": 0,
            "condition_zh": "載入中",
            "icon_key": "partly_cloudy",
            "daily": [],
            "updated_at": "--:--",
            "stale": True,
        }

    def update_location(self, location_name: str, lat: float, lon: float) -> Dict[str, Any]:
        with self._lock:
            self.location_name = location_name
            self.lat = lat
            self.lon = lon
        return self.refresh()

    def get_cached(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def start_auto_refresh(self, interval_seconds: int = 1800) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop():
            self.refresh()
            while not self._stop_event.wait(interval_seconds):
                self.refresh()

        self._thread = threading.Thread(target=_loop, name="WeatherAutoRefresh", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def refresh(self) -> Dict[str, Any]:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": self.lat,
            "longitude": self.lon,
            "current": "temperature_2m,apparent_temperature,precipitation,rain,showers,weather_code,relative_humidity_2m",
            "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": self.timezone,
            "forecast_days": 7,
        }
        try:
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            payload = resp.json()
            parsed = self._parse_response(payload)
            with self._lock:
                self._data = parsed
            self._save_cache(parsed)
            if self.on_update:
                self.on_update(parsed)
            return parsed
        except Exception as exc:
            with self._lock:
                fallback = dict(self._data)
                fallback["stale"] = True
                fallback["error"] = str(exc)
            return fallback

    def _parse_response(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        current = payload.get("current") or {}
        hourly = payload.get("hourly") or {}
        daily = payload.get("daily") or {}

        temp = current.get("temperature_2m")
        apparent_temp = current.get("apparent_temperature")
        humidity = current.get("relative_humidity_2m")
        precip = float(current.get("precipitation") or 0.0)
        rain = float(current.get("rain") or 0.0)
        showers = float(current.get("showers") or 0.0)
        total_precip = max(precip, rain + showers)
        wmo_code = int(current.get("weather_code") or 0)
        condition_zh, icon_key = _parse_wmo(wmo_code)
        is_raining = (total_precip > 0.0) or (wmo_code in RAIN_CODES)

        # Match current hour precipitation probability & group hourly forecast by date
        precip_prob = 0
        current_time_str = str(current.get("time") or "")
        hour_prefix = current_time_str[:13]  # YYYY-MM-DDTHH
        hourly_times = hourly.get("time") or []
        hourly_probs = hourly.get("precipitation_probability") or []
        hourly_precips = hourly.get("precipitation") or []
        hourly_temps = hourly.get("temperature_2m") or []
        hourly_codes = hourly.get("weather_code") or []

        matched_idx = None
        hourly_by_date: Dict[str, List[Dict[str, Any]]] = {}
        for idx, t in enumerate(hourly_times):
            t_str = str(t)
            if hour_prefix and matched_idx is None and t_str.startswith(hour_prefix):
                matched_idx = idx
            date_part = t_str[:10]
            hhmm = t_str[11:16] if len(t_str) >= 16 else "00:00"
            try:
                hour_num = int(hhmm[:2])
            except Exception:
                hour_num = 0
            h_temp = (
                round(float(hourly_temps[idx]))
                if idx < len(hourly_temps) and hourly_temps[idx] is not None
                else None
            )
            h_prob = (
                int(hourly_probs[idx])
                if idx < len(hourly_probs) and hourly_probs[idx] is not None
                else 0
            )
            h_mm = (
                round(float(hourly_precips[idx]), 1)
                if idx < len(hourly_precips) and hourly_precips[idx] is not None
                else 0.0
            )
            h_code = (
                int(hourly_codes[idx])
                if idx < len(hourly_codes) and hourly_codes[idx] is not None
                else 0
            )
            h_cond, h_icon = _parse_wmo(h_code)
            hourly_by_date.setdefault(date_part, []).append(
                {
                    "time": hhmm,
                    "hour": hour_num,
                    "temp": h_temp,
                    "precip_prob": h_prob,
                    "precip_mm": h_mm,
                    "icon_key": h_icon,
                    "condition_zh": h_cond,
                }
            )

        if matched_idx is not None and matched_idx < len(hourly_probs):
            val = hourly_probs[matched_idx]
            precip_prob = int(val) if val is not None else 0
        elif hourly_probs:
            precip_prob = int(hourly_probs[0] or 0)

        daily_list: List[Dict[str, Any]] = []
        d_times = daily.get("time") or []
        d_codes = daily.get("weather_code") or []
        d_tmax = daily.get("temperature_2m_max") or []
        d_tmin = daily.get("temperature_2m_min") or []
        d_probs = daily.get("precipitation_probability_max") or []

        for idx, d_str in enumerate(d_times[:7]):
            try:
                dt = datetime.strptime(d_str, "%Y-%m-%d")
                if idx == 0:
                    day_label = "今天"
                elif idx == 1:
                    day_label = "明天"
                else:
                    day_label = WEEKDAY_ZH[dt.weekday()]
            except Exception:
                day_label = str(d_str)
            d_code = int(d_codes[idx]) if idx < len(d_codes) and d_codes[idx] is not None else 0
            d_cond_zh, d_icon = _parse_wmo(d_code)
            t_max = round(float(d_tmax[idx])) if idx < len(d_tmax) and d_tmax[idx] is not None else None
            t_min = round(float(d_tmin[idx])) if idx < len(d_tmin) and d_tmin[idx] is not None else None
            p_max = int(d_probs[idx]) if idx < len(d_probs) and d_probs[idx] is not None else 0
            day_hourly = hourly_by_date.get(str(d_str), [])
            total_day_mm = round(sum(float(h.get("precip_mm") or 0.0) for h in day_hourly), 1)
            daily_list.append(
                {
                    "date": d_str,
                    "day_label": day_label,
                    "temp_min": t_min,
                    "temp_max": t_max,
                    "precip_prob_max": p_max,
                    "total_precip_mm": total_day_mm,
                    "condition_zh": d_cond_zh,
                    "icon_key": d_icon,
                    "hourly": day_hourly,
                }
            )

        return {
            "location_name": self.location_name,
            "temp": round(float(temp), 1) if temp is not None else None,
            "apparent_temp": round(float(apparent_temp), 1) if apparent_temp is not None else None,
            "humidity": int(humidity) if humidity is not None else None,
            "precipitation_mm": round(total_precip, 1),
            "is_raining": bool(is_raining),
            "precip_prob": precip_prob,
            "weather_code": wmo_code,
            "condition_zh": condition_zh,
            "icon_key": icon_key,
            "daily": daily_list,
            "updated_at": datetime.now().strftime("%H:%M"),
            "stale": False,
        }

    def _save_cache(self, data: Dict[str, Any]) -> None:
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            tmp = f"{WEATHER_CACHE_PATH}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, WEATHER_CACHE_PATH)
        except Exception:
            pass

    def _load_cache(self) -> Optional[Dict[str, Any]]:
        try:
            if os.path.exists(WEATHER_CACHE_PATH):
                with open(WEATHER_CACHE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("location_name") == self.location_name:
                    data["stale"] = True
                    return data
        except Exception:
            pass
        return None
