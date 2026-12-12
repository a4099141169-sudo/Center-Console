(() => {
  "use strict";

  const WINDOW_MODE = window.__DESK_WIDGET_MODE__ || { mode: "main", moduleId: null };
  const IS_EXTRA_LAUNCHER =
    WINDOW_MODE.mode === "bubble" &&
    typeof WINDOW_MODE.moduleId === "string" &&
    WINDOW_MODE.moduleId.startsWith("launcher_");
  const EFFECTIVE_MODULE = IS_EXTRA_LAUNCHER ? "launcher" : WINDOW_MODE.moduleId;
  const CURRENT_BOARD_ID = IS_EXTRA_LAUNCHER ? WINDOW_MODE.moduleId : "launcher";
  const MODULE_TITLES = {
    clock: "時鐘",
    weather: "天氣",
    launcher: "應用程式",
    monitor: "系統監控",
    drawer: "便籤與剪貼簿",
  };

  const state = {
    config: null,
    weather: null,
    stats: null,
    autostart: false,
    icons: {},
    versions: { weather: 0, clipboard: 0, launcher: 0, ui: 0, bubbles: 0 },
    polling: false,
    pollTimerId: null,
    activeFolderId: null,
    hourlyDayIdx: null,
    editingNoteId: null,
    editingItem: null,
    itemModalTargetFolder: null,
    itemModalType: "web",
    dragTileId: null,
    dragTileFolderId: null,
    timer: {
      totalSec: 15 * 60,
      remainingSec: 15 * 60,
      running: false,
      done: false,
      intervalId: null,
      panelOpen: false,
    },
  };

  const WEEKDAYS_ZH = ["週日", "週一", "週二", "週三", "週四", "週五", "週六"];

  const WEATHER_SVGS = {
    clear: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>`,
    partly_cloudy: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v2M4.93 4.93l1.41 1.41M20 12h2M19.07 4.93l-1.41 1.41M15.947 12.65a4 4 0 0 0-5.925-4.128"/><path d="M13 22H7a5 5 0 1 1 4.9-6H13a3 3 0 0 1 0 6z"/></svg>`,
    cloudy: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9z"/></svg>`,
    fog: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M16 17H7M17 21H9"/></svg>`,
    drizzle: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M8 19v1M12 19v1M16 19v1"/></svg>`,
    rain: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M8 19v2M12 18v3M16 19v2"/></svg>`,
    heavy_rain: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M8 18l-1 4M12 18l-1 4M16 18l-1 4"/></svg>`,
    thunderstorm: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M6 16.326A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 .5 8.973"/><polyline points="13 12 10 17 14 17 11 22"/></svg>`,
    snow: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M8 19h.01M12 20h.01M16 19h.01"/></svg>`,
  };

  const DROPLET_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.69l5.66 5.66a8 8 0 1 1-11.31 0z"/></svg>`;
  const COPY_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
  const CHECK_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="#88e0aa" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
  const EDIT_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z"/></svg>`;

  function api() {
    return window.pywebview && window.pywebview.api;
  }

  function showToast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(el._tid);
    el._tid = setTimeout(() => el.classList.add("hidden"), 1800);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function pad2(n) {
    return String(Math.floor(n)).padStart(2, "0");
  }

  function formatDuration(totalSec) {
    const s = Math.max(0, Math.floor(totalSec));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    return `${pad2(h)}:${pad2(m)}:${pad2(sec)}`;
  }

  function formatMMSS(totalSec) {
    const s = Math.max(0, Math.floor(totalSec));
    const m = Math.floor(s / 60);
    const sec = s % 60;
    return `${pad2(m)}:${pad2(sec)}`;
  }

  /* ================= Theme ================= */
  function applyTheme(theme) {
    const clean = ["ice-blue", "warm-white", "neon-pink"].includes(theme) ? theme : "ice-blue";
    document.getElementById("app-shell").setAttribute("data-theme", clean);
    document.querySelectorAll(".theme-dot").forEach((dot) => {
      dot.classList.toggle("active", dot.dataset.themeVal === clean);
    });
  }

  /* ================= Clock & Schedule ================= */
  function updateClockAndSchedule() {
    const now = new Date();
    document.getElementById("clock-hm").textContent = `${pad2(now.getHours())}:${pad2(now.getMinutes())}`;
    document.getElementById("clock-sec").textContent = `:${pad2(now.getSeconds())}`;
    document.getElementById("clock-date").textContent = `${now.getMonth() + 1} 月 ${now.getDate()} 日 ${WEEKDAYS_ZH[now.getDay()]}`;

    const nodes = (state.config && state.config.schedule) || [];
    if (!nodes.length) return;

    const parsed = nodes
      .map((n) => {
        const [hh, mm] = String(n.time || "00:00").split(":").map(Number);
        return { time: n.time, label: n.label, minutes: (hh || 0) * 60 + (mm || 0) };
      })
      .sort((a, b) => a.minutes - b.minutes);

    const nowSec = now.getHours() * 3600 + now.getMinutes() * 60 + now.getSeconds();
    let nextNode = null;
    let prevNode = null;
    let nextSec = 0;
    let prevSec = 0;

    for (let i = 0; i < parsed.length; i++) {
      const targetSec = parsed[i].minutes * 60;
      if (targetSec > nowSec) {
        nextNode = parsed[i];
        nextSec = targetSec;
        prevNode = i > 0 ? parsed[i - 1] : parsed[parsed.length - 1];
        prevSec = i > 0 ? prevNode.minutes * 60 : prevNode.minutes * 60 - 86400;
        break;
      }
    }

    if (!nextNode) {
      nextNode = parsed[0];
      nextSec = nextNode.minutes * 60 + 86400;
      prevNode = parsed[parsed.length - 1];
      prevSec = prevNode.minutes * 60;
    }

    const remaining = Math.max(0, nextSec - nowSec);
    const span = Math.max(1, nextSec - prevSec);
    const pct = Math.min(100, Math.max(0, ((nowSec - prevSec) / span) * 100));

    document.getElementById("schedule-label").textContent = `距離 ${nextNode.time} ${nextNode.label}`;
    document.getElementById("schedule-countdown").textContent = formatDuration(remaining);
    document.getElementById("schedule-progress").style.width = `${pct.toFixed(1)}%`;
  }

  /* ================= Quick Timer & Web Audio Chime ================= */
  function playGentleChime() {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const notes = [523.25, 659.25, 783.99, 1046.5];
      notes.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = idx % 2 === 0 ? "sine" : "triangle";
        osc.frequency.setValueAtTime(freq, ctx.currentTime + idx * 0.16);
        gain.gain.setValueAtTime(0.0001, ctx.currentTime + idx * 0.16);
        gain.gain.exponentialRampToValueAtTime(0.11, ctx.currentTime + idx * 0.16 + 0.04);
        gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + idx * 0.16 + 0.75);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + idx * 0.16);
        osc.stop(ctx.currentTime + idx * 0.16 + 0.8);
      });
      setTimeout(() => ctx.close(), 2200);
    } catch (_) {}
  }

  function renderTimer() {
    const t = state.timer;
    document.getElementById("timer-display").textContent = formatMMSS(t.remainingSec);
    document.getElementById("timer-toggle-btn").textContent = t.running ? "暫停" : "開始";
    const badge = document.getElementById("timer-badge");
    if (t.done) {
      badge.textContent = "計時完成";
      badge.className = "timer-badge done tabular";
    } else if (t.running || t.remainingSec !== t.totalSec) {
      badge.textContent = formatMMSS(t.remainingSec);
      badge.className = "timer-badge tabular";
    } else {
      badge.className = "timer-badge hidden";
    }
  }

  function startTimer() {
    const t = state.timer;
    if (t.remainingSec <= 0) t.remainingSec = t.totalSec;
    t.done = false;
    t.running = true;
    clearInterval(t.intervalId);
    t.intervalId = setInterval(() => {
      if (t.remainingSec > 0) {
        t.remainingSec -= 1;
        if (t.remainingSec === 0) {
          t.running = false;
          t.done = true;
          clearInterval(t.intervalId);
          playGentleChime();
        }
        renderTimer();
      }
    }, 1000);
    renderTimer();
  }

  function pauseTimer() {
    state.timer.running = false;
    clearInterval(state.timer.intervalId);
    renderTimer();
  }

  function setTimerMinutes(mins) {
    const clean = Math.max(1, Math.min(360, Number(mins) || 15));
    pauseTimer();
    state.timer.totalSec = clean * 60;
    state.timer.remainingSec = clean * 60;
    state.timer.done = false;
    renderTimer();
  }

  /* ================= Weather & Hourly Modal ================= */
  function renderWeather(data) {
    if (!data) return;
    state.weather = data;
    document.getElementById("weather-location").textContent = data.location_name || "台中市豐原區";
    document.getElementById("weather-updated").textContent = data.updated_at || "--:--";
    document.getElementById("weather-hero-icon").innerHTML =
      WEATHER_SVGS[data.icon_key] || WEATHER_SVGS.partly_cloudy;
    document.getElementById("weather-temp").textContent =
      data.temp !== null && data.temp !== undefined ? `${Math.round(data.temp)}°` : "--°";
    document.getElementById("weather-condition").textContent = data.condition_zh || "載入中";
    const appText = data.apparent_temp !== null && data.apparent_temp !== undefined ? `${Math.round(data.apparent_temp)}°C` : "--°C";
    const humText = data.humidity !== null && data.humidity !== undefined ? `${data.humidity}%` : "--%";
    document.getElementById("weather-apparent").textContent = `體感 ${appText} · 濕度 ${humText}`;

    const rainBadge = document.getElementById("weather-rain-badge");
    const rainText = document.getElementById("weather-rain-text");
    document.getElementById("weather-rain-icon").innerHTML = DROPLET_SVG;
    if (data.is_raining) {
      rainBadge.classList.add("raining");
      rainText.textContent = `正在下雨 · ${Number(data.precipitation_mm || 0).toFixed(1)} mm`;
    } else {
      rainBadge.classList.remove("raining");
      rainText.textContent = `目前無雨 · 機率 ${data.precip_prob ?? 0}%`;
    }

    const dailyWrap = document.getElementById("weather-daily");
    const daily = Array.isArray(data.daily) ? data.daily : [];
    dailyWrap.innerHTML = daily
      .slice(0, 7)
      .map((d, idx) => {
        const iconSvg = WEATHER_SVGS[d.icon_key] || WEATHER_SVGS.cloudy;
        const tmax = d.temp_max !== null && d.temp_max !== undefined ? `${d.temp_max}°` : "--";
        const tmin = d.temp_min !== null && d.temp_min !== undefined ? `${d.temp_min}°` : "--";
        const p = d.precip_prob_max >= 20 ? `${d.precip_prob_max}%` : "";
        return `
          <button class="daily-col ${idx === 0 ? "today" : ""}" type="button" data-day-idx="${idx}" title="點擊查看每小時降雨預報">
            <span class="daily-day">${escapeHtml(d.day_label)}</span>
            <span class="daily-icon">${iconSvg}</span>
            <div class="daily-temps tabular">
              <span class="daily-high">${tmax}</span>
              <span class="daily-low">${tmin}</span>
            </div>
            <span class="daily-rain tabular">${p}</span>
          </button>
        `;
      })
      .join("");

    dailyWrap.querySelectorAll(".daily-col").forEach((btn) => {
      btn.addEventListener("click", () => {
        openHourlyModal(Number(btn.dataset.dayIdx));
      });
    });

    if (state.hourlyDayIdx !== null && !document.getElementById("hourly-modal").classList.contains("hidden")) {
      renderHourlyModal(state.hourlyDayIdx);
    }
  }

  function openHourlyModal(dayIdx) {
    const daily = (state.weather && state.weather.daily) || [];
    if (!daily.length) {
      showToast("尚未取得預報資料");
      return;
    }
    const idx = Math.max(0, Math.min(daily.length - 1, dayIdx || 0));
    state.hourlyDayIdx = idx;
    renderHourlyModal(idx);
    const modalEl = document.getElementById("hourly-modal");
    modalEl.classList.remove("hidden");
    modalEl.focus();
  }

  function closeHourlyModal() {
    state.hourlyDayIdx = null;
    document.getElementById("hourly-modal").classList.add("hidden");
  }

  function renderHourlyModal(dayIdx) {
    const daily = (state.weather && state.weather.daily) || [];
    const day = daily[dayIdx];
    if (!day) return;

    document.getElementById("hourly-modal-title").textContent = `${day.day_label} (${day.date || ""}) · 逐時降雨預報`;

    const tabsEl = document.getElementById("hourly-day-tabs");
    tabsEl.innerHTML = daily
      .map(
        (d, idx) =>
          `<button class="hourly-day-tab ${idx === dayIdx ? "active" : ""}" type="button" data-idx="${idx}">${escapeHtml(d.day_label)}</button>`
      )
      .join("");

    tabsEl.querySelectorAll(".hourly-day-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.hourlyDayIdx = Number(btn.dataset.idx);
        renderHourlyModal(state.hourlyDayIdx);
      });
    });

    const tmax = day.temp_max !== null && day.temp_max !== undefined ? `${day.temp_max}°` : "--";
    const tmin = day.temp_min !== null && day.temp_min !== undefined ? `${day.temp_min}°` : "--";
    const totalMm = Number(day.total_precip_mm || 0).toFixed(1);
    document.getElementById("hourly-summary").innerHTML = `
      <span>溫度 ${tmin} ~ ${tmax}</span>
      <span>最高機率 ${day.precip_prob_max ?? 0}%</span>
      <span>預估總雨量 ${totalMm} mm</span>
    `;

    const listEl = document.getElementById("hourly-list");
    const hourly = Array.isArray(day.hourly) ? day.hourly : [];
    const curHour = new Date().getHours();

    if (!hourly.length) {
      listEl.innerHTML = `<div class="empty-state">請點擊天氣重新整理鈕以取得逐時資料</div>`;
      return;
    }

    listEl.innerHTML = hourly
      .map((h) => {
        const isNow = dayIdx === 0 && Number(h.hour) === curHour;
        const prob = Math.min(100, Math.max(0, Number(h.precip_prob || 0)));
        const mm = Number(h.precip_mm || 0);
        const iconSvg = WEATHER_SVGS[h.icon_key] || WEATHER_SVGS.cloudy;
        const tempTxt = h.temp !== null && h.temp !== undefined ? `${h.temp}°` : "--°";
        return `
          <div class="hourly-row ${isNow ? "current-hour" : ""}">
            <div class="hourly-time-wrap tabular">
              <span>${escapeHtml(h.time)}</span>
              ${isNow ? '<span class="hourly-now-tag">現在</span>' : ""}
            </div>
            <span class="hourly-icon" title="${escapeHtml(h.condition_zh || "")}">${iconSvg}</span>
            <span class="hourly-temp tabular">${tempTxt}</span>
            <div class="hourly-prob-wrap">
              <div class="hourly-prob-bar"><div class="hourly-prob-fill" style="width: ${prob}%"></div></div>
              <span class="hourly-prob-txt tabular">${prob}%</span>
            </div>
            <span class="hourly-mm tabular ${mm > 0 ? "wet" : ""}">${mm.toFixed(1)} mm</span>
          </div>
        `;
      })
      .join("");

    if (dayIdx === 0) {
      const currentRow = listEl.querySelector(".current-hour");
      if (currentRow) {
        currentRow.scrollIntoView({ block: "center" });
      }
    } else {
      listEl.scrollTop = 0;
    }
  }

  /* ================= Hardware Monitor ================= */
  function renderStats(stats) {
    if (!stats) return;
    state.stats = stats;
    const cpu = Math.min(100, Math.max(0, Number(stats.cpu_percent || 0)));
    document.getElementById("stat-cpu-val").textContent = `${Math.round(cpu)}%`;
    document.getElementById("stat-cpu-bar").style.width = `${cpu}%`;

    const ramPct = Math.min(100, Math.max(0, Number(stats.ram_percent || 0)));
    document.getElementById("stat-ram-val").textContent = `${Number(stats.ram_used_gb || 0).toFixed(1)}/${stats.ram_total_gb || 32}G`;
    document.getElementById("stat-ram-bar").style.width = `${ramPct}%`;

    const gpu = stats.gpu || {};
    if (gpu.available) {
      const gload = gpu.load !== null && gpu.load !== undefined ? gpu.load : 0;
      const gtemp = gpu.temp !== null && gpu.temp !== undefined ? `${gpu.temp}°` : "--°";
      document.getElementById("stat-gpu-val").textContent = `${gload}% · ${gtemp}`;
      document.getElementById("stat-gpu-bar").style.width = `${Math.min(100, Math.max(0, gload))}%`;
    } else {
      document.getElementById("stat-gpu-val").textContent = "N/A";
      document.getElementById("stat-gpu-bar").style.width = "0%";
    }
  }

  /* ================= App Launcher ================= */
  function getCurrentLauncherWindowObj() {
    if (!IS_EXTRA_LAUNCHER || !state.config) return null;
    const wins = state.config.launcher_windows || [];
    return wins.find((w) => w.id === WINDOW_MODE.moduleId) || null;
  }

  function getCurrentLauncherTitle() {
    if (IS_EXTRA_LAUNCHER) {
      const obj = getCurrentLauncherWindowObj();
      return (obj && obj.title) || "應用程式";
    }
    return (state.config && state.config.launcher_title) || "應用程式";
  }

  function getCurrentLauncherItems() {
    if (IS_EXTRA_LAUNCHER) {
      const obj = getCurrentLauncherWindowObj();
      return (obj && Array.isArray(obj.items)) ? obj.items : [];
    }
    return (state.config && state.config.launcher) || [];
  }

  function getAllLauncherBoards() {
    const boards = [
      {
        id: "launcher",
        title: (state.config && state.config.launcher_title) || "應用程式",
      },
    ];
    const extras = (state.config && state.config.launcher_windows) || [];
    extras.forEach((w) => {
      if (w && w.id) {
        boards.push({ id: w.id, title: w.title || "應用程式" });
      }
    });
    return boards;
  }

  function applyLauncherResponse(res) {
    if (!res || !state.config) return;
    if (Array.isArray(res.launcher)) state.config.launcher = res.launcher;
    if (typeof res.launcher_title === "string") state.config.launcher_title = res.launcher_title;
    if (Array.isArray(res.launcher_windows)) state.config.launcher_windows = res.launcher_windows;
    if (res.icons) state.icons = Object.assign({}, state.icons, res.icons);
    renderLauncher();
  }

  function buildTileHtml(item, folderId = null) {
    const fidAttr = folderId ? `data-folder-id="${escapeHtml(folderId)}"` : "";
    if (item.type === "folder") {
      const previews = (item.items || [])
        .slice(0, 4)
        .map((child) => {
          const url = state.icons[child.icon] || "";
          return `<div class="folder-mini-cell">${url ? `<img src="${url}" alt="">` : ""}</div>`;
        })
        .join("");
      return `
        <div class="app-tile" draggable="true" data-id="${escapeHtml(item.id)}" data-type="folder" ${fidAttr}>
          <div class="app-squircle">
            <div class="folder-mini-grid">${previews}</div>
          </div>
          <span class="app-label">${escapeHtml(item.name)}</span>
        </div>
      `;
    }
    const url = state.icons[item.icon] || "";
    const isLocal = item.type === "local";
    const fallbackGlyph = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" style="width:20px;height:20px;color:rgba(255,255,255,0.55)"><rect x="4" y="4" width="16" height="16" rx="4"/></svg>`;
    return `
      <div class="app-tile" draggable="true" data-id="${escapeHtml(item.id)}" data-type="${escapeHtml(item.type)}" ${fidAttr}>
        <div class="app-squircle ${isLocal ? "local-icon" : ""}">
          ${url ? `<img src="${url}" alt="">` : fallbackGlyph}
        </div>
        <span class="app-label">${escapeHtml(item.name)}</span>
      </div>
    `;
  }

  function renderLauncher() {
    const title = getCurrentLauncherTitle();
    const titleEl = document.getElementById("launcher-section-title");
    if (titleEl) titleEl.textContent = title;
    if (WINDOW_MODE.mode === "bubble" && EFFECTIVE_MODULE === "launcher") {
      const bubbleTitleEl = document.getElementById("bubble-title");
      if (bubbleTitleEl) bubbleTitleEl.textContent = title;
    }

    const grid = document.getElementById("app-grid");
    const items = getCurrentLauncherItems();
    if (items.length > 0) {
      grid.innerHTML = items.map((item) => buildTileHtml(item, null)).join("");
      bindGridTiles(grid, null);
    } else if (IS_EXTRA_LAUNCHER) {
      grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1">拖放檔案至此或點擊右上角 + 新增項目</div>`;
    } else {
      grid.innerHTML = "";
    }

    if (state.activeFolderId) {
      const folder = items.find((i) => i.id === state.activeFolderId && i.type === "folder");
      if (folder) {
        renderFolderModal(folder);
      } else {
        closeFolderModal();
      }
    }
  }

  function startLauncherTitleEdit() {
    const titleEl = document.getElementById("launcher-section-title");
    const inputEl = document.getElementById("launcher-title-input");
    const btnEl = document.getElementById("launcher-rename-btn");
    if (!titleEl || !inputEl) return;
    inputEl.value = getCurrentLauncherTitle();
    titleEl.classList.add("hidden");
    if (btnEl) btnEl.classList.add("hidden");
    inputEl.classList.remove("hidden");
    inputEl.focus();
    inputEl.select();
  }

  async function finishLauncherTitleEdit(save) {
    const titleEl = document.getElementById("launcher-section-title");
    const inputEl = document.getElementById("launcher-title-input");
    const btnEl = document.getElementById("launcher-rename-btn");
    if (!inputEl || inputEl.classList.contains("hidden")) return;
    const rawVal = inputEl.value.trim();
    inputEl.classList.add("hidden");
    if (titleEl) titleEl.classList.remove("hidden");
    if (btnEl) btnEl.classList.remove("hidden");
    if (!save || !rawVal || rawVal === getCurrentLauncherTitle()) return;
    const res = await api()?.rename_launcher_window(rawVal);
    if (res && res.ok) {
      applyLauncherResponse(res);
      showToast(`已重新命名為「${res.title}」`);
    }
  }

  function renderFolderModal(folder) {
    document.getElementById("folder-title-input").value = folder.name || "資料夾";
    const fGrid = document.getElementById("folder-grid");
    const children = folder.items || [];
    fGrid.innerHTML = children.length
      ? children.map((c) => buildTileHtml(c, folder.id)).join("")
      : `<div class="empty-state" style="grid-column: 1 / -1">拖放檔案至此或點擊右上角 + 新增</div>`;
    bindGridTiles(fGrid, folder.id);
  }

  function openFolderModal(folderId) {
    const items = getCurrentLauncherItems();
    const folder = items.find((i) => i.id === folderId && i.type === "folder");
    if (!folder) return;
    state.activeFolderId = folderId;
    api()?.set_active_folder(folderId);
    renderFolderModal(folder);
    document.getElementById("folder-modal").classList.remove("hidden");
  }

  function closeFolderModal() {
    state.activeFolderId = null;
    api()?.set_active_folder(null);
    document.getElementById("folder-modal").classList.add("hidden");
  }

  function bindGridTiles(container, folderId) {
    container.querySelectorAll(".app-tile").forEach((tile) => {
      const id = tile.dataset.id;
      const type = tile.dataset.type;

      tile.addEventListener("click", async () => {
        if (type === "folder") {
          openFolderModal(id);
          return;
        }
        const res = await api()?.launch_item(id, folderId);
        if (res && !res.ok && res.error) showToast(res.error);
      });

      tile.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        e.stopPropagation();
        openTileContextMenu(e.clientX, e.clientY, id, type, folderId);
      });

      tile.addEventListener("dragstart", (e) => {
        state.dragTileId = id;
        state.dragTileFolderId = folderId;
        tile.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/x-deskwidget-tile", id);
      });

      tile.addEventListener("dragend", () => {
        tile.classList.remove("dragging");
        container.querySelectorAll(".drop-target").forEach((el) => el.classList.remove("drop-target"));
        state.dragTileId = null;
        state.dragTileFolderId = null;
      });

      tile.addEventListener("dragover", (e) => {
        if (!state.dragTileId || state.dragTileId === id) return;
        e.preventDefault();
        tile.classList.add("drop-target");
      });

      tile.addEventListener("dragleave", () => {
        tile.classList.remove("drop-target");
      });

      tile.addEventListener("drop", async (e) => {
        if (!state.dragTileId || state.dragTileId === id) return;
        e.preventDefault();
        e.stopPropagation();
        tile.classList.remove("drop-target");
        await handleTileDrop(state.dragTileId, state.dragTileFolderId, id, folderId);
      });
    });
  }

  async function handleTileDrop(srcId, srcFolderId, targetId, targetFolderId) {
    const launcher = structuredClone(getCurrentLauncherItems());
    if (!srcFolderId && !targetFolderId) {
      const srcIdx = launcher.findIndex((x) => x.id === srcId);
      const tgtIdx = launcher.findIndex((x) => x.id === targetId);
      if (srcIdx < 0 || tgtIdx < 0) return;
      const srcItem = launcher[srcIdx];
      const tgtItem = launcher[tgtIdx];

      if (tgtItem.type === "folder" && srcItem.type !== "folder") {
        launcher.splice(srcIdx, 1);
        tgtItem.items = tgtItem.items || [];
        tgtItem.items.push(srcItem);
      } else {
        launcher.splice(srcIdx, 1);
        const newTgtIdx = launcher.findIndex((x) => x.id === targetId);
        launcher.splice(newTgtIdx, 0, srcItem);
      }
    } else if (srcFolderId && srcFolderId === targetFolderId) {
      const folder = launcher.find((x) => x.id === srcFolderId && x.type === "folder");
      if (!folder || !Array.isArray(folder.items)) return;
      const srcIdx = folder.items.findIndex((x) => x.id === srcId);
      const tgtIdx = folder.items.findIndex((x) => x.id === targetId);
      if (srcIdx < 0 || tgtIdx < 0) return;
      const [moved] = folder.items.splice(srcIdx, 1);
      folder.items.splice(tgtIdx, 0, moved);
    } else {
      return;
    }

    const res = await api()?.reorder_launcher(launcher);
    if (res && res.ok) {
      applyLauncherResponse(res);
    }
  }

  function findLauncherItem(id, folderId) {
    const launcher = getCurrentLauncherItems();
    if (folderId) {
      const f = launcher.find((x) => x.id === folderId);
      return f && (f.items || []).find((c) => c.id === id);
    }
    return launcher.find((x) => x.id === id);
  }

  function openTileContextMenu(x, y, id, type, folderId) {
    const menu = document.getElementById("context-menu");
    const launcher = getCurrentLauncherItems();
    const folders = launcher.filter((x) => x.type === "folder");
    const otherBoards = getAllLauncherBoards().filter((b) => b.id !== CURRENT_BOARD_ID);

    const rows = [
      `<button class="menu-item" data-ctx="edit"><span>編輯項目</span></button>`,
    ];
    if (type !== "folder") {
      rows.push(`<button class="menu-item" data-ctx="refresh-icon"><span>重新抓取圖示</span></button>`);
      if (folderId) {
        rows.push(`<button class="menu-item" data-ctx="move-root"><span>移出資料夾</span></button>`);
      } else if (folders.length > 0) {
        folders.forEach((f) => {
          rows.push(`<button class="menu-item" data-ctx="move-folder" data-target-folder="${escapeHtml(f.id)}"><span>移至「${escapeHtml(f.name)}」</span></button>`);
        });
      }
    }
    if (otherBoards.length > 0) {
      rows.push(`<div class="menu-divider"></div>`);
      otherBoards.forEach((b) => {
        rows.push(`<button class="menu-item" data-ctx="move-board" data-target-board="${escapeHtml(b.id)}"><span>移至視窗「${escapeHtml(b.title)}」</span></button>`);
      });
    }
    rows.push(`<div class="menu-divider"></div>`);
    rows.push(`<button class="menu-item danger" data-ctx="delete"><span>刪除</span></button>`);

    menu.innerHTML = rows.join("");
    menu.classList.remove("hidden");
    menu.scrollTop = 0;

    const rect = menu.getBoundingClientRect();
    const clampedX = Math.min(x, window.innerWidth - rect.width - 8);
    const clampedY = Math.min(y, window.innerHeight - rect.height - 8);
    menu.style.left = `${Math.max(8, clampedX)}px`;
    menu.style.top = `${Math.max(8, clampedY)}px`;

    menu.querySelectorAll(".menu-item").forEach((btn) => {
      btn.addEventListener("click", async () => {
        menu.classList.add("hidden");
        const act = btn.dataset.ctx;
        if (act === "edit") {
          const item = findLauncherItem(id, folderId);
          if (item) openItemModal(item, folderId);
        } else if (act === "refresh-icon") {
          showToast("正在更新圖示...");
          const res = await api()?.refresh_item_icon(id, folderId);
          if (res && res.ok) {
            applyLauncherResponse(res);
            showToast("圖示已更新");
          }
        } else if (act === "move-root") {
          const next = structuredClone(getCurrentLauncherItems());
          const f = next.find((k) => k.id === folderId);
          if (!f) return;
          const idx = (f.items || []).findIndex((c) => c.id === id);
          if (idx < 0) return;
          const [moved] = f.items.splice(idx, 1);
          next.push(moved);
          const res = await api()?.reorder_launcher(next);
          if (res && res.ok) {
            applyLauncherResponse(res);
          }
        } else if (act === "move-folder") {
          const tgtFid = btn.dataset.targetFolder;
          const next = structuredClone(getCurrentLauncherItems());
          const srcIdx = next.findIndex((k) => k.id === id);
          const tgtFolder = next.find((k) => k.id === tgtFid);
          if (srcIdx < 0 || !tgtFolder) return;
          const [moved] = next.splice(srcIdx, 1);
          tgtFolder.items = tgtFolder.items || [];
          tgtFolder.items.push(moved);
          const res = await api()?.reorder_launcher(next);
          if (res && res.ok) {
            applyLauncherResponse(res);
          }
        } else if (act === "move-board") {
          const tgtBid = btn.dataset.targetBoard;
          const res = await api()?.move_launcher_item_to_board(id, folderId, tgtBid);
          if (res && res.ok) {
            applyLauncherResponse(res);
            const targetObj = getAllLauncherBoards().find((b) => b.id === tgtBid);
            showToast(`已移至「${(targetObj && targetObj.title) || "目標視窗"}」`);
          }
        } else if (act === "delete") {
          const res = await api()?.delete_launcher_item(id, folderId);
          if (res && res.ok) {
            applyLauncherResponse(res);
          }
        }
      });
    });
  }

  /* ================= Item Add / Edit Modal ================= */
  function setItemModalType(type) {
    state.itemModalType = type;
    document.querySelectorAll("#item-type-tabs .tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.itemType === type);
    });
    document.getElementById("field-url-wrap").classList.toggle("hidden", type !== "web");
    document.getElementById("field-path-wrap").classList.toggle("hidden", type !== "local");
  }

  function openItemModal(editingItem = null, targetFolderId = null) {
    state.editingItem = editingItem;
    state.itemModalTargetFolder = targetFolderId;

    const tabs = document.getElementById("item-type-tabs");
    const folderTab = tabs.querySelector('[data-item-type="folder"]');
    folderTab.classList.toggle("hidden", Boolean(targetFolderId) || Boolean(editingItem));

    if (editingItem) {
      document.getElementById("item-modal-title").textContent = "編輯項目";
      tabs.classList.add("hidden");
      setItemModalType(editingItem.type);
      document.getElementById("item-name-input").value = editingItem.name || "";
      document.getElementById("item-url-input").value = editingItem.url || "";
      document.getElementById("item-path-input").value = editingItem.path || "";
    } else {
      document.getElementById("item-modal-title").textContent = targetFolderId ? "新增至資料夾" : "新增項目";
      tabs.classList.remove("hidden");
      setItemModalType("web");
      document.getElementById("item-name-input").value = "";
      document.getElementById("item-url-input").value = "";
      document.getElementById("item-path-input").value = "";
    }
    document.getElementById("item-modal").classList.remove("hidden");
  }

  function closeItemModal() {
    document.getElementById("item-modal").classList.add("hidden");
    state.editingItem = null;
  }

  async function saveItemModal() {
    const type = state.itemModalType;
    const name = document.getElementById("item-name-input").value.trim();
    const url = document.getElementById("item-url-input").value.trim();
    const path = document.getElementById("item-path-input").value.trim();

    if (type === "web" && !url) {
      showToast("請輸入網址");
      return;
    }
    if (type === "local" && !path) {
      showToast("請輸入或選擇本機路徑");
      return;
    }

    const payload = {
      id: state.editingItem ? state.editingItem.id : undefined,
      type,
      name,
      url,
      path,
    };

    const saveBtn = document.getElementById("item-save-btn");
    saveBtn.disabled = true;
    saveBtn.textContent = "處理中...";
    try {
      const res = state.editingItem
        ? await api()?.update_launcher_item(payload, state.itemModalTargetFolder)
        : await api()?.add_launcher_item(payload, state.itemModalTargetFolder);
      if (res && res.ok) {
        applyLauncherResponse(res);
        closeItemModal();
      }
    } finally {
      saveBtn.disabled = false;
      saveBtn.textContent = "儲存";
    }
  }

  /* ================= Notes & Clipboard Drawer ================= */
  function renderDrawer() {
    const ui = (state.config && state.config.ui) || { drawer_open: false, drawer_tab: "notes" };
    const isOpen =
      WINDOW_MODE.mode === "bubble" && WINDOW_MODE.moduleId === "drawer"
        ? true
        : Boolean(ui.drawer_open);
    const tab = ui.drawer_tab === "clipboard" ? "clipboard" : "notes";

    document.getElementById("drawer-body").classList.toggle("hidden", !isOpen);
    document.getElementById("drawer-chevron").classList.toggle("rotated", isOpen);
    document.querySelectorAll(".drawer-header .tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    document.getElementById("notes-pane").classList.toggle("hidden", tab !== "notes");
    document.getElementById("clipboard-pane").classList.toggle("hidden", tab !== "clipboard");

    const clipHist = (state.config && state.config.clipboard_history) || [];
    document.getElementById("clear-clip-btn").classList.toggle(
      "hidden",
      !(isOpen && tab === "clipboard" && clipHist.length > 0)
    );

    renderNotes();
    renderClipboard();
  }

  function renderNotes() {
    const pane = document.getElementById("notes-pane");
    const notes = (state.config && state.config.notes) || [];
    pane.innerHTML = notes
      .map((n) => {
        if (state.editingNoteId === n.id) {
          return `
            <div class="note-item note-edit-box" data-note-id="${escapeHtml(n.id)}">
              <input class="field-input note-title-edit" type="text" value="${escapeHtml(n.title)}" />
              <textarea class="field-textarea note-content-edit">${escapeHtml(n.content)}</textarea>
              <div class="note-edit-actions">
                <button class="mini-btn note-cancel-btn" type="button">取消</button>
                <button class="mini-btn primary note-save-btn" type="button">儲存</button>
              </div>
            </div>
          `;
        }
        return `
          <div class="note-item" data-note-id="${escapeHtml(n.id)}">
            <div class="note-top">
              <span class="note-title">${escapeHtml(n.title)}</span>
              <div class="note-tools">
                <span class="note-copy-indicator">${COPY_SVG}</span>
                <button class="icon-btn note-edit-btn" type="button" title="編輯便籤">${EDIT_SVG}</button>
              </div>
            </div>
            <div class="note-preview">${escapeHtml(n.content)}</div>
          </div>
        `;
      })
      .join("");

    pane.querySelectorAll(".note-item").forEach((el) => {
      const id = el.dataset.noteId;
      if (state.editingNoteId === id) {
        el.querySelector(".note-cancel-btn").addEventListener("click", (e) => {
          e.stopPropagation();
          state.editingNoteId = null;
          renderNotes();
        });
        el.querySelector(".note-save-btn").addEventListener("click", async (e) => {
          e.stopPropagation();
          const title = el.querySelector(".note-title-edit").value;
          const content = el.querySelector(".note-content-edit").value;
          const res = await api()?.update_note(id, title, content);
          if (res && res.ok) {
            state.config.notes = res.notes;
            state.editingNoteId = null;
            renderNotes();
            showToast("便籤已儲存");
          }
        });
        return;
      }

      el.querySelector(".note-edit-btn").addEventListener("click", (e) => {
        e.stopPropagation();
        state.editingNoteId = id;
        renderNotes();
      });

      el.addEventListener("click", async () => {
        const note = notes.find((x) => x.id === id);
        if (!note) return;
        await api()?.copy_text(note.content);
        const ind = el.querySelector(".note-copy-indicator");
        ind.innerHTML = CHECK_SVG;
        showToast("已複製便籤內容");
        setTimeout(() => {
          ind.innerHTML = COPY_SVG;
        }, 1200);
      });
    });
  }

  function renderClipboard() {
    const pane = document.getElementById("clipboard-pane");
    const history = (state.config && state.config.clipboard_history) || [];
    if (!history.length) {
      pane.innerHTML = `<div class="empty-state">尚無最近複製紀錄</div>`;
      return;
    }
    pane.innerHTML = history
      .map(
        (item, idx) => `
        <div class="clip-item" data-idx="${idx}">
          <span class="clip-text">${escapeHtml(item.text)}</span>
          <span class="clip-time tabular">${escapeHtml(item.time || "")}</span>
          <span class="clip-copy-indicator">${COPY_SVG}</span>
        </div>
      `
      )
      .join("");

    pane.querySelectorAll(".clip-item").forEach((el) => {
      el.addEventListener("click", async () => {
        const item = history[Number(el.dataset.idx)];
        if (!item) return;
        await api()?.copy_text(item.text);
        const ind = el.querySelector(".clip-copy-indicator");
        ind.innerHTML = CHECK_SVG;
        showToast("已重新複製");
        setTimeout(() => {
          ind.innerHTML = COPY_SVG;
        }, 1200);
      });
    });
  }

  function updateAutostartBadge() {
    const badge = document.getElementById("autostart-badge");
    badge.textContent = state.autostart ? "開" : "關";
    badge.classList.toggle("on", Boolean(state.autostart));
  }

  const LOCKED_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>';
  const UNLOCKED_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.46-2"/></svg>';

  function updateBlurBadge() {
    const enabled = Boolean(state.config && state.config.ui && state.config.ui.glass_blur);
    const badge = document.getElementById("blur-badge");
    if (badge) {
      badge.textContent = enabled ? "開" : "關";
      badge.classList.toggle("on", enabled);
    }
  }

  function applyLockedState() {
    const locked = Boolean(state.config && state.config.ui && state.config.ui.locked);
    const shell = document.getElementById("app-shell");
    if (shell) shell.classList.toggle("layout-locked", locked);
    const lockBtn = document.getElementById("lock-btn");
    if (lockBtn) {
      lockBtn.classList.toggle("lock-active", locked);
      lockBtn.innerHTML = locked ? LOCKED_SVG : UNLOCKED_SVG;
      lockBtn.title = locked ? "已鎖定位置與尺寸（點擊解鎖）" : "鎖定位置與尺寸（防誤觸）";
    }
    const lockBadge = document.getElementById("lock-badge");
    if (lockBadge) {
      lockBadge.textContent = locked ? "開" : "關";
      lockBadge.classList.toggle("on", locked);
    }
  }

  function applyShadedState() {
    const shell = document.getElementById("app-shell");
    if (!shell || !state.config) return;
    let isShaded = false;
    if (IS_EXTRA_LAUNCHER) {
      const obj = getCurrentLauncherWindowObj();
      isShaded = Boolean(obj && obj.shaded);
    } else if (WINDOW_MODE.mode === "bubble") {
      isShaded = Boolean(
        state.config.bubbles &&
          state.config.bubbles[WINDOW_MODE.moduleId] &&
          state.config.bubbles[WINDOW_MODE.moduleId].shaded
      );
    } else {
      isShaded = Boolean(state.config.window && state.config.window.shaded);
    }
    shell.classList.toggle("shaded", isShaded);
  }

  function applyBubblesLayout() {
    const sections = document.querySelectorAll("[data-module]");
    if (WINDOW_MODE.mode === "bubble") {
      sections.forEach((sec) => {
        sec.classList.toggle("hidden", sec.dataset.module !== EFFECTIVE_MODULE);
      });
      return;
    }
    const bubbles = (state.config && state.config.bubbles) || {};
    let dockedCount = 0;
    sections.forEach((sec) => {
      const mod = sec.dataset.module;
      const isDetached = Boolean(bubbles[mod] && bubbles[mod].detached);
      sec.classList.toggle("hidden", isDetached);
      if (!isDetached) dockedCount += 1;
    });
    document.querySelectorAll(".detach-btn").forEach((btn) => {
      btn.classList.toggle("hidden", dockedCount <= 1);
    });
  }

  /* ================= Lightweight Frontend Polling ================= */
  async function pollUpdates() {
    if (state.polling || !state.config || !api()) return;
    state.polling = true;
    try {
      const res = await api().poll_updates(state.versions);
      if (!res) return;
      if (res.stats) renderStats(res.stats);
      if (res.weather) renderWeather(res.weather);
      if (res.clipboard_history) {
        state.config.clipboard_history = res.clipboard_history;
        renderDrawer();
      }
      if (res.launcher || Array.isArray(res.launcher_windows) || typeof res.launcher_title === "string") {
        if (Array.isArray(res.launcher)) state.config.launcher = res.launcher;
        if (typeof res.launcher_title === "string") state.config.launcher_title = res.launcher_title;
        if (Array.isArray(res.launcher_windows)) state.config.launcher_windows = res.launcher_windows;
        if (res.icons) state.icons = Object.assign({}, state.icons, res.icons);
        renderLauncher();
      }
      if (res.ui) {
        state.config.ui = Object.assign({}, state.config.ui, res.ui);
        if (Array.isArray(res.notes) && !state.editingNoteId) {
          state.config.notes = res.notes;
        }
        applyTheme(state.config.ui.theme);
        updateBlurBadge();
        applyLockedState();
        if (!state.editingNoteId) renderDrawer();
      }
      if (res.window) {
        state.config.window = res.window;
      }
      if (res.bubbles) {
        state.config.bubbles = res.bubbles;
        applyBubblesLayout();
      }
      if (res.window || res.bubbles || Array.isArray(res.launcher_windows)) {
        applyShadedState();
      }
      if (res.versions) {
        state.versions = res.versions;
      }
    } catch (_) {
    } finally {
      state.polling = false;
    }
  }

  /* ================= Init & Event Listeners ================= */
  async function initApp() {
    if (WINDOW_MODE.mode === "bubble") {
      const shell = document.getElementById("app-shell");
      shell.classList.add("bubble-mode");
      if (IS_EXTRA_LAUNCHER) {
        shell.classList.add("extra-launcher-mode");
        document.getElementById("bubble-title").textContent = "應用程式";
        document.getElementById("bubble-close-btn").addEventListener("click", async (e) => {
          e.stopPropagation();
          const items = getCurrentLauncherItems();
          if (items.length === 0) {
            await api()?.delete_launcher_window(WINDOW_MODE.moduleId);
            return;
          }
          const title = getCurrentLauncherTitle();
          document.getElementById("delete-window-desc").textContent =
            `確定要刪除「${title}」視窗嗎？內含的 ${items.length} 個項目也會一併移除。`;
          const modalEl = document.getElementById("delete-window-modal");
          modalEl.classList.remove("hidden");
          modalEl.focus();
        });
      } else {
        document.getElementById("bubble-title").textContent =
          MODULE_TITLES[WINDOW_MODE.moduleId] || "小工具";
        document.getElementById("bubble-dock-btn").addEventListener("click", async (e) => {
          e.stopPropagation();
          await api()?.dock_module(WINDOW_MODE.moduleId);
        });
      }
    }
    applyBubblesLayout();

    updateClockAndSchedule();
    setInterval(updateClockAndSchedule, 1000);
    renderTimer();

    // Detach buttons
    document.querySelectorAll(".detach-btn").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const mod = btn.dataset.detach;
        const res = await api()?.detach_module(mod);
        if (res && res.ok) {
          state.config.bubbles = res.bubbles;
          applyBubblesLayout();
        } else if (res && res.error) {
          showToast(res.error);
        }
      });
    });

    // 8-direction resize handles
    document.querySelectorAll(".resize-handle").forEach((handle) => {
      handle.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        if (state.config && state.config.ui && state.config.ui.locked) return;
        if (document.getElementById("app-shell").classList.contains("shaded")) return;
        e.preventDefault();
        e.stopPropagation();
        api()?.begin_resize(handle.dataset.edge);
      });
    });

    // Lock button
    document.getElementById("lock-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      const curLocked = Boolean(state.config && state.config.ui && state.config.ui.locked);
      const res = await api()?.set_locked(!curLocked);
      if (res && res.ok) {
        if (state.config && state.config.ui) state.config.ui.locked = res.locked;
        applyLockedState();
        showToast(res.locked ? "已鎖定位置與尺寸，避免誤拖" : "已解除位置鎖定");
      }
    });

    // Theme switcher dots
    document.querySelectorAll(".theme-dot").forEach((dot) => {
      dot.addEventListener("click", async (e) => {
        e.stopPropagation();
        const theme = dot.dataset.themeVal;
        applyTheme(theme);
        if (state.config && state.config.ui) state.config.ui.theme = theme;
        await api()?.set_theme(theme);
      });
    });

    // Drag header + double-click shade collapse
    const dragHeader = document.getElementById("drag-header");
    dragHeader.addEventListener("mousedown", (e) => {
      if (
        e.button !== 0 ||
        e.target.closest(".header-actions") ||
        e.target.closest(".theme-dots") ||
        e.target.closest(".bubble-dock-btn") ||
        e.target.closest(".bubble-close-btn") ||
        e.target.closest("#menu-dropdown")
      ) {
        return;
      }
      if (state.config && state.config.ui && state.config.ui.locked) {
        return;
      }
      api()?.begin_drag();
    });

    dragHeader.addEventListener("dblclick", async (e) => {
      if (
        e.target.closest(".header-actions") ||
        e.target.closest(".theme-dots") ||
        e.target.closest(".bubble-dock-btn") ||
        e.target.closest(".bubble-close-btn") ||
        e.target.closest("#menu-dropdown")
      ) {
        return;
      }
      e.preventDefault();
      const res = await api()?.toggle_shade();
      if (res && res.ok && state.config) {
        if (IS_EXTRA_LAUNCHER) {
          const obj = getCurrentLauncherWindowObj();
          if (obj) obj.shaded = res.shaded;
        } else if (WINDOW_MODE.mode === "bubble") {
          if (state.config.bubbles && state.config.bubbles[WINDOW_MODE.moduleId]) {
            state.config.bubbles[WINDOW_MODE.moduleId].shaded = res.shaded;
          }
        } else if (state.config.window) {
          state.config.window.shaded = res.shaded;
        }
        applyShadedState();
      }
    });

    // Menu dropdown
    const menuBtn = document.getElementById("menu-btn");
    const menuDropdown = document.getElementById("menu-dropdown");
    const contextMenu = document.getElementById("context-menu");
    menuBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = menuDropdown.classList.contains("hidden");
      menuDropdown.classList.toggle("hidden");
      if (willOpen) menuDropdown.scrollTop = 0;
    });

    menuDropdown.addEventListener("click", (e) => e.stopPropagation());
    contextMenu.addEventListener("click", (e) => e.stopPropagation());

    document.addEventListener("click", () => {
      menuDropdown.classList.add("hidden");
      contextMenu.classList.add("hidden");
    });

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      const hourlyModal = document.getElementById("hourly-modal");
      const itemModal = document.getElementById("item-modal");
      const folderModal = document.getElementById("folder-modal");
      const deleteWinModal = document.getElementById("delete-window-modal");
      const ctxMenu = document.getElementById("context-menu");

      if (deleteWinModal && !deleteWinModal.classList.contains("hidden")) {
        e.preventDefault();
        deleteWinModal.classList.add("hidden");
      } else if (!hourlyModal.classList.contains("hidden")) {
        e.preventDefault();
        closeHourlyModal();
      } else if (!itemModal.classList.contains("hidden")) {
        e.preventDefault();
        closeItemModal();
      } else if (!folderModal.classList.contains("hidden")) {
        e.preventDefault();
        closeFolderModal();
      } else if (!ctxMenu.classList.contains("hidden") || !menuDropdown.classList.contains("hidden")) {
        e.preventDefault();
        ctxMenu.classList.add("hidden");
        menuDropdown.classList.add("hidden");
      } else if (state.timer.panelOpen) {
        e.preventDefault();
        state.timer.panelOpen = false;
        document.getElementById("timer-panel").classList.add("hidden");
      }
    });

    menuDropdown.querySelectorAll(".menu-item").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const act = btn.dataset.action;
        if (act !== "toggle-autostart" && act !== "toggle-blur" && act !== "toggle-lock") {
          menuDropdown.classList.add("hidden");
        }
        if (act === "refresh") {
          const w = await api()?.refresh_weather();
          if (w) renderWeather(w);
          const s = await api()?.get_system_stats();
          if (s) renderStats(s);
          showToast("資料已重新整理");
        } else if (act === "toggle-autostart") {
          const res = await api()?.toggle_autostart(!state.autostart);
          if (res && res.ok) {
            state.autostart = res.autostart;
            updateAutostartBadge();
            showToast(state.autostart ? "已開啟開機自動啟動" : "已關閉開機自動啟動");
          }
        } else if (act === "toggle-blur") {
          const curBlur = Boolean(state.config && state.config.ui && state.config.ui.glass_blur);
          const res = await api()?.set_glass_blur(!curBlur);
          if (res && res.ok) {
            if (state.config && state.config.ui) state.config.ui.glass_blur = res.glass_blur;
            updateBlurBadge();
            showToast(res.glass_blur ? "已開啟微霧玻璃效果" : "已切換為純淨透明玻璃");
          }
        } else if (act === "toggle-lock") {
          const curLocked = Boolean(state.config && state.config.ui && state.config.ui.locked);
          const res = await api()?.set_locked(!curLocked);
          if (res && res.ok) {
            if (state.config && state.config.ui) state.config.ui.locked = res.locked;
            applyLockedState();
            showToast(res.locked ? "已鎖定位置與尺寸，避免誤拖" : "已解除位置鎖定");
          }
        } else if (act === "toggle-shade") {
          const res = await api()?.toggle_shade();
          if (res && res.ok && state.config) {
            if (IS_EXTRA_LAUNCHER) {
              const obj = getCurrentLauncherWindowObj();
              if (obj) obj.shaded = res.shaded;
            } else if (WINDOW_MODE.mode === "bubble" && state.config.bubbles?.[WINDOW_MODE.moduleId]) {
              state.config.bubbles[WINDOW_MODE.moduleId].shaded = res.shaded;
            } else if (state.config.window) {
              state.config.window.shaded = res.shaded;
            }
            applyShadedState();
          }
        } else if (act === "new-launcher-window") {
          const res = await api()?.create_launcher_window();
          if (res && res.ok) {
            if (Array.isArray(res.launcher_windows)) state.config.launcher_windows = res.launcher_windows;
            showToast(`已新增「${(res.window && res.window.title) || "應用程式"}」視窗`);
          }
        } else if (act === "preset-left" || act === "preset-right" || act === "preset-corners") {
          const preset = act.replace("preset-", "");
          const res = await api()?.apply_layout_preset(preset);
          if (res && res.ok) {
            if (res.window) state.config.window = res.window;
            if (res.bubbles) state.config.bubbles = res.bubbles;
            applyBubblesLayout();
            applyShadedState();
            const labels = { left: "左側排版", right: "右側排版", corners: "四角排版" };
            showToast(`已切換為${labels[preset] || "指定排版"}`);
          }
        } else if (act === "detach-all") {
          const res = await api()?.detach_all();
          if (res && res.ok) {
            state.config.bubbles = res.bubbles;
            applyBubblesLayout();
            showToast("已拆分為獨立桌面泡泡");
          }
        } else if (act === "dock-all") {
          const res = await api()?.dock_all();
          if (res && res.ok) {
            state.config.bubbles = res.bubbles;
            applyBubblesLayout();
            showToast("已全部收回主視窗");
          }
        } else if (act === "export") {
          const res = await api()?.export_config();
          if (res && res.ok) showToast("設定已匯出");
        } else if (act === "import") {
          const res = await api()?.import_config();
          if (res && res.ok) {
            state.config = res.config;
            state.icons = res.icons || {};
            applyTheme(state.config?.ui?.theme);
            renderWeather(res.weather);
            renderLauncher();
            renderDrawer();
            showToast("設定已匯入");
          }
        } else if (act === "repin") {
          await api()?.repin_desktop();
          showToast("已重新釘選於桌面底層");
        } else if (act === "quit") {
          await api()?.quit_app();
        }
      });
    });

    // Schedule capsule & quick timer
    document.getElementById("schedule-capsule").addEventListener("click", () => {
      state.timer.panelOpen = !state.timer.panelOpen;
      document.getElementById("timer-panel").classList.toggle("hidden", !state.timer.panelOpen);
      if (state.timer.done) {
        state.timer.done = false;
        state.timer.remainingSec = state.timer.totalSec;
        renderTimer();
      }
    });

    document.querySelectorAll(".preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => setTimerMinutes(Number(btn.dataset.mins)));
    });

    document.getElementById("timer-custom-input").addEventListener("change", (e) => {
      if (e.target.value) setTimerMinutes(Number(e.target.value));
    });

    document.getElementById("timer-toggle-btn").addEventListener("click", () => {
      if (state.timer.running) pauseTimer();
      else startTimer();
    });

    document.getElementById("timer-reset-btn").addEventListener("click", () => {
      setTimerMinutes(state.timer.totalSec / 60);
    });

    // Weather manual refresh
    const weatherRefreshBtn = document.getElementById("weather-refresh-btn");
    weatherRefreshBtn.addEventListener("click", async () => {
      weatherRefreshBtn.classList.add("spinning");
      try {
        const w = await api()?.refresh_weather();
        if (w) renderWeather(w);
      } finally {
        weatherRefreshBtn.classList.remove("spinning");
      }
    });

    // Launcher add, new window, rename & OS file drag highlight
    document.getElementById("launcher-add-btn").addEventListener("click", () => openItemModal(null, null));
    document.getElementById("launcher-new-window-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      const res = await api()?.create_launcher_window();
      if (res && res.ok) {
        if (state.config && Array.isArray(res.launcher_windows)) {
          state.config.launcher_windows = res.launcher_windows;
        }
        showToast(`已新增「${(res.window && res.window.title) || "應用程式"}」視窗`);
      }
    });
    document.getElementById("launcher-section-title").addEventListener("click", startLauncherTitleEdit);
    document.getElementById("launcher-rename-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      startLauncherTitleEdit();
    });
    const launcherTitleInput = document.getElementById("launcher-title-input");
    launcherTitleInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        finishLauncherTitleEdit(true);
      } else if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        finishLauncherTitleEdit(false);
      }
    });
    launcherTitleInput.addEventListener("blur", () => finishLauncherTitleEdit(true));

    document.getElementById("folder-add-item-btn").addEventListener("click", () => {
      openItemModal(null, state.activeFolderId);
    });

    document.addEventListener("dragover", (e) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) {
        e.preventDefault();
        document.getElementById("launcher-card").classList.add("drag-over-os");
        document.getElementById("drop-hint").classList.remove("hidden");
      }
    });

    document.addEventListener("dragleave", (e) => {
      if (e.clientX <= 0 || e.clientY <= 0 || e.clientX >= window.innerWidth || e.clientY >= window.innerHeight) {
        document.getElementById("launcher-card").classList.remove("drag-over-os");
        document.getElementById("drop-hint").classList.add("hidden");
      }
    });

    document.addEventListener("drop", () => {
      document.getElementById("launcher-card").classList.remove("drag-over-os");
      document.getElementById("drop-hint").classList.add("hidden");
    });

    // Modals close & folder title rename
    document.querySelectorAll("[data-close='hourly']").forEach((el) => {
      el.addEventListener("click", closeHourlyModal);
    });
    document.querySelectorAll("[data-close='folder']").forEach((el) => {
      el.addEventListener("click", closeFolderModal);
    });
    document.querySelectorAll("[data-close='item']").forEach((el) => {
      el.addEventListener("click", closeItemModal);
    });
    document.querySelectorAll("[data-close='delete-window']").forEach((el) => {
      el.addEventListener("click", () => {
        document.getElementById("delete-window-modal").classList.add("hidden");
      });
    });
    document.getElementById("confirm-delete-window-btn").addEventListener("click", async () => {
      document.getElementById("delete-window-modal").classList.add("hidden");
      await api()?.delete_launcher_window(WINDOW_MODE.moduleId);
    });

    document.getElementById("folder-title-input").addEventListener("change", async (e) => {
      if (!state.activeFolderId) return;
      const res = await api()?.update_launcher_item({
        id: state.activeFolderId,
        type: "folder",
        name: e.target.value,
      });
      if (res && res.ok) {
        applyLauncherResponse(res);
      }
    });

    document.querySelectorAll("#item-type-tabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => setItemModalType(btn.dataset.itemType));
    });

    document.getElementById("pick-file-btn").addEventListener("click", async () => {
      const res = await api()?.pick_local_file();
      if (res && res.ok) {
        document.getElementById("item-path-input").value = res.path;
        if (!document.getElementById("item-name-input").value.trim()) {
          document.getElementById("item-name-input").value = res.name;
        }
      }
    });

    document.getElementById("pick-folder-btn").addEventListener("click", async () => {
      const res = await api()?.pick_local_folder();
      if (res && res.ok) {
        document.getElementById("item-path-input").value = res.path;
        if (!document.getElementById("item-name-input").value.trim()) {
          document.getElementById("item-name-input").value = res.name;
        }
      }
    });

    document.getElementById("item-save-btn").addEventListener("click", saveItemModal);

    // Drawer toggle & tabs
    document.getElementById("drawer-toggle-btn").addEventListener("click", () => {
      if (!state.config) return;
      state.config.ui.drawer_open = !state.config.ui.drawer_open;
      api()?.set_drawer_state(state.config.ui.drawer_open, state.config.ui.drawer_tab);
      renderDrawer();
    });

    document.querySelectorAll(".drawer-header .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!state.config) return;
        state.config.ui.drawer_tab = btn.dataset.tab;
        state.config.ui.drawer_open = true;
        api()?.set_drawer_state(true, state.config.ui.drawer_tab);
        renderDrawer();
      });
    });

    document.getElementById("clear-clip-btn").addEventListener("click", async () => {
      const res = await api()?.clear_clipboard_history();
      if (res && res.ok) {
        state.config.clipboard_history = res.clipboard_history || [];
        renderDrawer();
      }
    });

    // Hydrate initial state from Python
    const hydrate = async () => {
      if (!api()) return;
      const init = await api().get_initial_state();
      state.config = init.config;
      state.autostart = Boolean(init.autostart);
      state.icons = init.icons || {};
      if (init.versions) state.versions = init.versions;
      applyTheme(state.config?.ui?.theme);
      updateAutostartBadge();
      updateBlurBadge();
      applyLockedState();
      applyBubblesLayout();
      applyShadedState();
      updateClockAndSchedule();
      renderWeather(init.weather);
      renderStats(init.stats);
      renderLauncher();
      renderDrawer();
      api().enable_file_drop();
      if (!state.pollTimerId) {
        state.pollTimerId = setInterval(pollUpdates, 1500);
      }
    };

    if (api()) {
      await hydrate();
    } else {
      window.addEventListener("pywebviewready", hydrate, { once: true });
    }
  }

  window.addEventListener("DOMContentLoaded", initApp);
})();
