(() => {
  "use strict";
  const host = window.location.hostname;
  const local = ["127.0.0.1", "localhost", "[::1]"].includes(host);
  // The Linux Tailscale gateway forwards the macOS Caddy ports as plain TCP.
  // The historic public Funnel links (HTTPS 8443/10000) must remain unchanged.
  const linuxGateway = host === "100.125.224.119" || host === "mac-gateway" || host === "mac-gateway.tail1c55c5.ts.net";
  // HTTPS is required for RoomAudio / YT Transcriber session cookies.
  // Keep Linux-gateway public links on the Tailscale HTTPS Serve endpoints.
  const secureGateway = linuxGateway && window.location.protocol === "https:";
  const directPortAccess = local || (linuxGateway && !secureGateway) || (window.location.protocol === "http:" && window.location.port === "8080");
  const commanderGateway = host === "commander-hub.tail1c55c5.ts.net" && window.location.port === "8443";
  const localPorts = { "8443": "8081", "10000": "8082" };
  document.querySelectorAll("[data-port]").forEach((link) => {
    const port = link.dataset.port;
    const path = link.dataset.path || "/";
    if (commanderGateway && port === "8443") {
      link.href = `${window.location.origin}${path === "/" ? "/fly/" : path}`;
      return;
    }
    link.href = `${directPortAccess ? "http" : "https"}://${host}:${directPortAccess ? (localPorts[port] || port) : port}${path}`;
  });
  // LuCI has a private LAN address. Reach it through a tailnet-only TCP forwarder.
  if (linuxGateway || commanderGateway) {
    document.querySelectorAll('a[href^="http://192.168.1.115/"]').forEach((link) => {
      const target = new URL(link.href);
      if (commanderGateway) {
        link.href = `${window.location.origin}${target.pathname === "/" ? "/cgi-bin/luci/" : target.pathname}${target.search}${target.hash}`;
        return;
      }
      link.href = `${secureGateway ? "https" : "http"}://${host}:${secureGateway ? "10443" : "8115"}${target.pathname}${target.search}${target.hash}`;
    });
  }
  const dashboard = document.querySelector("[data-dashboard]");
  if (!dashboard) return; // The restricted Sprut.Hub page has no admin controls.
  const message = dashboard.querySelector(".catalog-message");
  const storageKey = "fly-gateway-view-v1";
  const themeStorageKey = "fly-gateway-theme-v1";
  const themeToggle = dashboard.querySelector("#gatewayThemeToggle");
  const styleStorageKey = "fly-gateway-style-v1";
  const styleToggle = dashboard.querySelector("#gatewayStyleToggle");
  const root = document.documentElement;
  const standalone = root.dataset.gatewayApp === "standalone";
  if (standalone) {
    // WebKit can ignore viewport zoom limits; cancel only multi-touch zoom,
    // leaving normal one-finger scrolling and native form controls intact.
    const cancelZoom = event => { if (event.cancelable) event.preventDefault(); };
    ["gesturestart", "gesturechange", "gestureend"].forEach(type =>
      dashboard.addEventListener(type, cancelZoom, { passive: false }));
    ["touchstart", "touchmove"].forEach(type => dashboard.addEventListener(type, event => {
      if (event.touches.length > 1) cancelZoom(event);
    }, { passive: false }));
    dashboard.addEventListener("contextmenu", event => {
      if (event.target.closest?.("button, a")) event.preventDefault();
    });
  }
  const lcdStorageKey = "fly-gateway-lcd-v1";
  const grainStorageKey = "fly-gateway-lcd-grain-v1";
  const lcdPresets = {
    olive: { mode: "light", pair: "phosphor", color: "#c6d59a", name: "Olive LCD" },
    silver: { mode: "light", pair: "blue", color: "#d3dce2", name: "Silver Matrix" },
    sand: { mode: "light", pair: "amber", color: "#eed7a3", name: "Sand LCD" },
    phosphor: { mode: "dark", pair: "olive", color: "#112718", name: "Night Phosphor" },
    amber: { mode: "dark", pair: "sand", color: "#25170d", name: "Amber Night" },
    blue: { mode: "dark", pair: "silver", color: "#101d35", name: "Blue Backlight" },
    white: { mode: "light", pair: "black", color: "#ffffff", name: "Pure White" },
    black: { mode: "dark", pair: "white", color: "#000000", name: "Pure Black" }
  };
  const stored = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  let baseTheme = stored(themeStorageKey) === "light" ? "light" : "dark";
  let baseStyle = stored(styleStorageKey) === "retro" ? "retro" : "classic";
  let lcdMode = Object.hasOwn(lcdPresets, root.dataset.gatewayLcd) ? root.dataset.gatewayLcd : "";
  const lcdToggle = dashboard.querySelector("#gatewayLcdToggle");
  const lcdDialog = dashboard.querySelector("#gatewayLcdDialog");
  const lcdGrain = dashboard.querySelector("#gatewayLcdGrain");
  const lcdGrainValue = dashboard.querySelector("#gatewayLcdGrainValue");
  const lcdOff = dashboard.querySelector("#gatewayLcdOff");
  function applyStyle(mode, persist = false) {
    baseStyle = mode === "retro" ? "retro" : "classic";
    const retro = !lcdMode && baseStyle === "retro";
    root.dataset.gatewayStyle = lcdMode ? "lcd" : baseStyle;
    styleToggle?.setAttribute("aria-pressed", String(retro));
    styleToggle?.setAttribute("aria-label", retro ? "Включить классический стиль" : "Включить стиль Retro Pixel");
    if (styleToggle) styleToggle.title = retro ? "Классический стиль" : "Retro Pixel";
    if (persist) {
      try { localStorage.setItem(styleStorageKey, baseStyle); } catch {}
    }
    applyTheme(lcdMode ? lcdPresets[lcdMode].mode : baseTheme);
  }
  function syncGatewayIcon() {
    const mark = dashboard.querySelector(".gateway-mark");
    const glyph = mark?.querySelector("[data-gateway-glyph]");
    const favicon = document.querySelector("#gatewayFavicon");
    if (!glyph || !favicon) return;
    const background = window.getComputedStyle(mark).backgroundColor;
    const foreground = window.getComputedStyle(glyph).fill;
    // Reuse the actual theme tokens and the header geometry for the browser tab.
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000">'
      + '<rect width="1000" height="1000" fill="' + background + '"/>'
      + '<g fill="' + foreground + '">' + glyph.innerHTML + '</g></svg>';
    favicon.href = "data:image/svg+xml," + encodeURIComponent(svg);
  }
  function applyTheme(mode, persist = false) {
    const light = mode === "light";
    document.documentElement.dataset.gatewayTheme = light ? "light" : "dark";
    themeToggle.setAttribute("aria-pressed", String(light));
    themeToggle.setAttribute("aria-label", light ? "Включить тёмную тему" : "Включить светлую тему");
    themeToggle.title = light ? "Тёмная тема" : "Светлая тема";
    const color = document.querySelector('meta[name="theme-color"]');
    if (color) color.content = lcdMode ? lcdPresets[lcdMode].color : root.dataset.gatewayStyle === "retro"
      ? (light ? "#f8d69a" : "#171d31") : (light ? "#f5f7fb" : "#0d1118");
    syncGatewayIcon();
    if (persist) {
      baseTheme = light ? "light" : "dark";
      try { localStorage.setItem(themeStorageKey, baseTheme); } catch {}
    }
  }
  function applyLcd(mode, persist = false) {
    lcdMode = Object.hasOwn(lcdPresets, mode) ? mode : "";
    root.dataset.gatewayLcd = lcdMode || "off";
    lcdToggle?.setAttribute("aria-pressed", String(Boolean(lcdMode)));
    if (lcdToggle) lcdToggle.title = lcdMode ? lcdPresets[lcdMode].name : "Retro LCD";
    lcdDialog?.querySelectorAll("[data-lcd]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.lcd === lcdMode)));
    if (lcdOff) lcdOff.disabled = !lcdMode;
    if (persist) {
      try { localStorage.setItem(lcdStorageKey, lcdMode || "off"); } catch {}
    }
    applyStyle(baseStyle);
  }
  function applyGrain(value, persist = false) {
    const number = value === null || !Number.isFinite(Number(value)) ? 75 : Number(value);
    const intensity = Math.max(0, Math.min(100, Math.round(number / 5) * 5));
    root.style?.setProperty("--lcd-grain", String(intensity / 100));
    if (lcdGrain) lcdGrain.value = String(intensity);
    if (lcdGrainValue) lcdGrainValue.textContent = intensity + "%";
    if (persist) {
      try { localStorage.setItem(grainStorageKey, String(intensity)); } catch {}
    }
  }
  applyGrain(stored(grainStorageKey));
  applyLcd(lcdMode);
  lcdToggle?.addEventListener("click", () => lcdDialog?.showModal());
  dashboard.querySelector("#gatewayLcdClose")?.addEventListener("click", () => lcdDialog?.close());
  lcdDialog?.querySelectorAll("[data-lcd]").forEach(button => button.addEventListener("click", () => applyLcd(button.dataset.lcd, true)));
  lcdGrain?.addEventListener("input", () => applyGrain(lcdGrain.value, true));
  lcdOff?.addEventListener("click", () => { applyLcd("", true); lcdDialog?.close(); });
  styleToggle?.addEventListener("click", () => {
    if (lcdMode) {
      applyLcd("", true);
      applyStyle("retro", true);
    } else applyStyle(root.dataset.gatewayStyle === "retro" ? "classic" : "retro", true);
  });
  themeToggle.addEventListener("click", () => {
    if (lcdMode) applyLcd(lcdPresets[lcdMode].pair, true);
    else applyTheme(root.dataset.gatewayTheme === "light" ? "dark" : "light", true);
  });
  const modes = ["tiles", "table"];
  const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch {} };
  const catalogCards = [...dashboard.querySelectorAll(".services .service")];
  const tileNames = new Map(catalogCards.map(card => [card.dataset.service, card.querySelector(".service-main strong").textContent]));
  let hiddenTiles = new Set(), preferencesLoaded = false;
  let tableContainer, tableMoves = [];
  function renderTable(active) {
    const services = dashboard.querySelector(".services");
    if (!services) return;
    if (active && !tableContainer) {
      tableContainer = document.createElement("div");
      tableContainer.className = "service-table-scroll";
      tableContainer.tabIndex = 0;
      tableContainer.setAttribute("role", "region");
      tableContainer.setAttribute("aria-label", "Таблица сервисов — горизонтальная прокрутка");
      const table = document.createElement("table");
      table.className = "service-table";
      const caption = table.createCaption();
      caption.textContent = "Каталог сервисов";
      const head = table.createTHead().insertRow();
      ["Сервис", "Состояние", "Действия"].forEach(label => {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = label;
        head.append(cell);
      });
      const body = table.createTBody();
      services.querySelectorAll(".service").forEach(card => {
        const row = body.insertRow();
        row.dataset.service = card.dataset.service;
        row.hidden = hiddenTiles.has(card.dataset.service);
        const name = document.createElement("th");
        name.scope = "row";
        row.append(name);
        const status = row.insertCell(), actions = row.insertCell();
        const move = (node, cell) => {
          if (!node) return;
          const marker = document.createComment("card position");
          node.before(marker);
          tableMoves.push({node, marker, cell});
        };
        move(card.querySelector(".service-main"), name);
        // Move existing nodes to preserve listeners and live statuses.
        card.querySelectorAll(".service-status").forEach(node => move(node, status));
        move(card.querySelector(".service-menu"), actions);
      });
      tableContainer.append(table);
      services.after(tableContainer);
    }
    if (tableContainer) {
      tableMoves.forEach(({node, marker, cell}) => active ? cell.append(node) : marker.after(node));
      tableContainer.hidden = !active || (preferencesLoaded && hiddenTiles.size === catalogCards.length);
    }
    services.hidden = active;
  }
  function setView(mode) {
    closeMenus();
    if (mode === "list") mode = "table"; // Migrate the saved list preference.
    dashboard.dataset.view = modes.includes(mode) ? mode : "tiles";
    renderTable(dashboard.dataset.view === "table");
    dashboard.querySelectorAll("[data-view-mode]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.viewMode === dashboard.dataset.view)));
  }
  setView(read(storageKey, "tiles"));
  write(storageKey, dashboard.dataset.view);
  dashboard.querySelectorAll("[data-view-mode]").forEach(button => button.addEventListener("click", () => {
    setView(button.dataset.viewMode);
    write(storageKey, dashboard.dataset.view);
  }));
  function closeMenus() {
    dashboard.querySelectorAll(".service-actions:popover-open").forEach(panel => panel.hidePopover());
  }
  const tileSettings = dashboard.querySelector("#gatewayTileSettings");
  const tileDialog = dashboard.querySelector("#tileSettingsDialog");
  const hiddenList = dashboard.querySelector("#hiddenTilesList");
  const tileMessage = dashboard.querySelector("#tileSettingsMessage");
  const hideButtons = [];
  const cpuWidget = dashboard.querySelector("#gatewayCpuWidget");
  const cpuIntervalSelect = dashboard.querySelector("#gatewayCpuInterval");
  const cpuIntervals = new Set([5, 10, 15, 30, 60]);
  let cpuInterval = 10, cpuStarted = false, cpuTimer = null, cpuController = null, cpuRefreshAgain = false;
  let cpuLastSample = null, cpuRows = [], cpuTotalSegments = [];
  const cpuFormat = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 1});
  function applyCpuInterval(value) {
    if (!cpuIntervals.has(value)) return;
    const changed = cpuInterval !== value;
    cpuInterval = value;
    if (cpuIntervalSelect) cpuIntervalSelect.value = String(value);
    if (changed && cpuStarted) scheduleCpu(false);
  }
  let preferencesCsrf = "", savingPreferences = false, loadingPreferences = false, preferenceVersion = 0;
  function applyHiddenTiles(hidden) {
    const next = new Set(hidden.filter(id => tileNames.has(id)));
    if (preferencesLoaded && next.size === hiddenTiles.size && [...next].every(id => hiddenTiles.has(id))) return;
    preferencesLoaded = true;
    hiddenTiles = next;
    catalogCards.forEach(card => { card.hidden = hiddenTiles.has(card.dataset.service); });
    tableContainer?.querySelectorAll("tr[data-service]").forEach(row => {
      row.hidden = hiddenTiles.has(row.dataset.service);
    });
    dashboard.querySelectorAll(".catalog-group-heading").forEach(heading => {
      let sibling = heading.nextElementSibling, visible = false;
      while (sibling && sibling.matches(".service")) {
        visible ||= !sibling.hidden;
        sibling = sibling.nextElementSibling;
      }
      heading.hidden = !visible;
    });
    const allHidden = hiddenTiles.size === catalogCards.length;
    dashboard.querySelector("#tileEmpty").hidden = !allHidden;
    if (tableContainer) tableContainer.hidden = dashboard.dataset.view !== "table" || allHidden;
    tileSettings.title = `Настройки плиток · скрыто: ${hiddenTiles.size}`;
    tileSettings.setAttribute("aria-label", tileSettings.title);
    renderHiddenList();
  }
  function renderHiddenList() {
    if (!hiddenList) return;
    hiddenList.replaceChildren();
    if (!hiddenTiles.size) {
      hiddenList.textContent = "Нет скрытых плиток.";
      return;
    }
    for (const [id, name] of tileNames) {
      if (!hiddenTiles.has(id)) continue;
      const row = document.createElement("div");
      row.className = "hidden-tile-row";
      const label = document.createElement("span");
      label.textContent = name;
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "Показать";
      button.setAttribute("aria-label", `Показать: ${name}`);
      button.disabled = savingPreferences || !preferencesCsrf;
      button.addEventListener("click", () => changeTileVisibility(id, false));
      row.append(label, button);
      hiddenList.append(row);
    }
  }
  function enablePreferenceControls() {
    hideButtons.forEach(button => { button.disabled = savingPreferences || !preferencesCsrf; });
    if (tileSettings) tileSettings.disabled = !preferencesCsrf;
    if (cpuIntervalSelect) cpuIntervalSelect.disabled = savingPreferences || !preferencesCsrf;
    hiddenList?.querySelectorAll("button").forEach(button => {
      button.disabled = savingPreferences || !preferencesCsrf;
    });
  }
  async function loadPreferences() {
    if (!tileSettings || savingPreferences || loadingPreferences) return;
    loadingPreferences = true;
    const version = preferenceVersion;
    try {
      const data = await request("/gateway-control/preferences", { signal: AbortSignal.timeout(5000) });
      if (version === preferenceVersion) {
        preferencesCsrf = data.csrf;
        if (!savingPreferences) {
          applyHiddenTiles(data.hidden);
          applyCpuInterval(data.cpu_interval);
        }
        if (message.textContent === "Не удалось загрузить настройки плиток.") message.textContent = "";
      }
    } catch {
      if (!preferencesLoaded && !message.textContent) {
        message.textContent = "Не удалось загрузить настройки плиток.";
        message.dataset.error = "true";
      }
    } finally {
      loadingPreferences = false;
      enablePreferenceControls();
    }
  }
  async function changeTileVisibility(id, hidden) {
    if (savingPreferences || !preferencesCsrf) return;
    savingPreferences = true;
    preferenceVersion++;
    enablePreferenceControls();
    const feedback = tileDialog.open ? tileMessage : message;
    feedback.textContent = "Сохраняем…";
    feedback.dataset.error = "false";
    try {
      const data = await request("/gateway-control/preferences", {
        method: "POST", signal: AbortSignal.timeout(10000),
        headers: {"Content-Type": "application/json", "X-Gateway-CSRF": preferencesCsrf},
        body: JSON.stringify({service: id, hidden})
      });
      applyHiddenTiles(data.hidden);
      feedback.textContent = hidden ? `${tileNames.get(id)}: плитка скрыта. Вернуть можно в настройках.` : `${tileNames.get(id)}: плитка восстановлена.`;
      if (hidden) tileSettings.focus({preventScroll: true});

    } catch (error) {
      feedback.textContent = "Не удалось сохранить настройку. Повторите попытку.";
      feedback.dataset.error = "true";
    } finally {
      savingPreferences = false;
      enablePreferenceControls();
      if (!hidden && tileDialog.open) {
        (hiddenList.querySelector("button:not(:disabled)") || dashboard.querySelector("#tileSettingsClose")).focus({preventScroll: true});
      }
      loadPreferences();
    }
  }
  async function changeCpuInterval(value) {
    if (savingPreferences || !preferencesCsrf || !cpuIntervals.has(value)) {
      if (cpuIntervalSelect) cpuIntervalSelect.value = String(cpuInterval);
      return;
    }
    savingPreferences = true;
    preferenceVersion++;
    enablePreferenceControls();
    const feedback = dashboard.querySelector("#gatewayCpuSettingsMessage");
    feedback.textContent = "Сохраняем…";
    feedback.dataset.error = "false";
    try {
      const data = await request("/gateway-control/preferences", {
        method: "POST", signal: AbortSignal.timeout(10000),
        headers: {"Content-Type": "application/json", "X-Gateway-CSRF": preferencesCsrf},
        body: JSON.stringify({cpu_interval: value})
      });
      if (data.cpu_interval !== value) throw new Error("Не удалось подтвердить настройку");
      applyCpuInterval(data.cpu_interval);
      feedback.textContent = "Сохранено";
    } catch {
      cpuIntervalSelect.value = String(cpuInterval);
      feedback.textContent = "Не удалось сохранить. Повторите попытку.";
      feedback.dataset.error = "true";
    } finally {
      savingPreferences = false;
      enablePreferenceControls();
      loadPreferences();
    }
  }
  function buildMeter(meter) {
    const segments = Array.from({length: 10}, () => {
      const item = document.createElement("span");
      item.className = "cpu-segment";
      item.setAttribute("aria-hidden", "true");
      meter.append(item);
      return item;
    });
    return segments;
  }
  function drawMeter(meter, segments, value) {
    const valid = typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100;
    segments.forEach((segment, i) => segment.style.setProperty("--segment-fill", valid ? Math.min(100, Math.max(0, value * 10 - i * 100)) + "%" : "0%"));
    if (valid) {
      meter.setAttribute("aria-valuenow", String(value));
      meter.setAttribute("aria-valuetext", cpuFormat.format(value) + "%");
    } else {
      meter.removeAttribute("aria-valuenow");
      meter.setAttribute("aria-valuetext", "Нет данных");
    }
  }
  function cpuState(state, message = "") {
    cpuWidget.dataset.cpuState = state;
    dashboard.querySelector("#gatewayCpuLiveText").textContent = {loading:"Загрузка", live:"LIVE", stale:"Нет связи", error:"Нет данных", paused:"Пауза"}[state];
    const notice = dashboard.querySelector("#gatewayCpuNotice");
    if (notice.textContent !== message) notice.textContent = message;
    notice.hidden = !message;
  }
  function renderCpu(data) {
    const validPercent = x => typeof x === "number" && Number.isFinite(x) && x >= 0 && x <= 100;
    if (!validPercent(data.cpu) || !Number.isFinite(data.sampled_at) || data.sampled_at <= 0 || !Array.isArray(data.processes) ||
        !data.processes.every(p => Number.isInteger(p.pid) && p.pid > 1 && typeof p.name === "string" && validPercent(p.cpu))) throw new Error("Некорректный замер CPU");
    cpuLastSample = data.sampled_at;
    dashboard.querySelector("#gatewayCpuTotal").textContent = cpuFormat.format(data.cpu) + "%";
    drawMeter(dashboard.querySelector("#gatewayCpuMeter"), cpuTotalSegments, data.cpu);
    cpuRows.forEach((row, i) => {
      const process = data.processes[i];
      row.name.textContent = process?.name || "—";
      row.name.title = process?.name || "";
      row.terminate.disabled = !process || !preferencesCsrf;
      row.terminate.dataset.pid = process ? String(process.pid) : "";
      row.percent.textContent = process ? cpuFormat.format(process.cpu) + "%" : "—";
      row.meter.setAttribute("aria-label", process ? "CPU: " + process.name : "Нет процесса");
      drawMeter(row.meter, row.segments, process?.cpu);
    });
    dashboard.querySelector("#gatewayCpuUpdated").textContent = new Date(data.sampled_at * 1000).toLocaleTimeString("ru-RU", {hour:"2-digit", minute:"2-digit", second:"2-digit"});
    cpuState("live");
  }
  function scheduleCpu(immediate = false) {
    clearTimeout(cpuTimer);
    cpuTimer = null;
    if (!cpuStarted || document.hidden) return;
    if (cpuController) {
      cpuRefreshAgain ||= immediate;
      return;
    }
    cpuTimer = setTimeout(refreshCpu, immediate ? 0 : cpuInterval * 1000);
  }
  async function refreshCpu() {
    cpuTimer = null;
    if (!cpuStarted || document.hidden || cpuController) return;
    const controller = new AbortController();
    cpuController = controller;
    const started = Date.now();
    const timeout = setTimeout(() => controller.abort(), 8500);
    try {
      const data = await request("/gateway-control/cpu", {signal: controller.signal});
      if (!document.hidden) renderCpu(data);
    } catch {
      if (!document.hidden) {
        cpuState(cpuLastSample ? "stale" : "error", cpuLastSample ? "Показан последний замер. Обновление недоступно." : "Нагрузка CPU пока недоступна.");
      }
    } finally {
      clearTimeout(timeout);
      cpuController = null;
      const again = cpuRefreshAgain;
      cpuRefreshAgain = false;
      if (cpuStarted && !document.hidden) {
        clearTimeout(cpuTimer);
        cpuTimer = setTimeout(refreshCpu, again ? 0 : Math.max(0, cpuInterval * 1000 - (Date.now() - started)));
      }
    }
  }
  function pauseCpu() {
    clearTimeout(cpuTimer);
    cpuTimer = null;
    cpuRefreshAgain = false;
    cpuController?.abort();
  }
  function initCpuWidget() {
    if (!cpuWidget) return;
    const totalMeter = dashboard.querySelector("#gatewayCpuMeter");
    cpuTotalSegments = buildMeter(totalMeter);
    drawMeter(totalMeter, cpuTotalSegments);
    const list = dashboard.querySelector("#gatewayCpuProcesses");
    for (let i = 0; i < 5; i++) {
      const row = document.createElement("div");
      row.className = "cpu-process-row";
      const name = document.createElement("span");
      name.className = "cpu-process-name";
      name.textContent = "—";
      const percent = document.createElement("span");
      percent.className = "cpu-process-percent";
      percent.textContent = "—";
      const meter = document.createElement("div");
      meter.className = "cpu-meter cpu-meter-horizontal";
      meter.setAttribute("role", "meter");
      meter.setAttribute("aria-label", "Нет процесса");
      meter.setAttribute("aria-valuemin", "0");
      meter.setAttribute("aria-valuemax", "100");
      const segments = buildMeter(meter);
      drawMeter(meter, segments);
      const terminate = document.createElement("button");
      terminate.type = "button";
      terminate.className = "cpu-process-terminate";
      terminate.textContent = "Завершить";
      terminate.setAttribute("aria-label", "Завершить процесс");
      terminate.disabled = true;
      terminate.addEventListener("click", async () => {
        const process = {pid: Number(terminate.dataset.pid), name: name.textContent};
        if (!Number.isInteger(process.pid) || !preferencesCsrf || !window.confirm(`Отправить SIGTERM процессу «${process.name}» (PID ${process.pid})?`)) return;
        terminate.disabled = true;
        try {
          await request("/gateway-control/process/terminate", {
            method: "POST", signal: AbortSignal.timeout(10000),
            headers: {"Content-Type": "application/json", "X-Gateway-CSRF": preferencesCsrf},
            body: JSON.stringify({pid: process.pid, confirmed: true})
          });
          cpuState("live", `Сигнал завершения отправлен: ${process.name} (PID ${process.pid}).`);
          scheduleCpu(true);
        } catch (error) {
          cpuState("live", error?.message || "Не удалось завершить процесс. Обновите список.");
          terminate.disabled = false;
        }
      });
      row.append(name, percent, meter, terminate);
      list.append(row);
      cpuRows.push({name, percent, meter, segments, terminate});
    }
    const dialog = dashboard.querySelector("#gatewayCpuDialog");
    dashboard.querySelector("#gatewayCpuSettings").addEventListener("click", () => {
      closeMenus();
      dashboard.querySelector("#gatewayCpuSettingsMessage").textContent = "";
      cpuIntervalSelect.value = String(cpuInterval);
      dialog.showModal();
      loadPreferences();
    });
    dashboard.querySelector("#gatewayCpuSettingsClose").addEventListener("click", () => dialog.close());
    cpuIntervalSelect.addEventListener("change", () => changeCpuInterval(Number(cpuIntervalSelect.value)));
    cpuStarted = true;
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        pauseCpu();
        cpuState("paused");
      } else scheduleCpu(true);
    });
    window.addEventListener("pagehide", pauseCpu);
    window.addEventListener("pageshow", event => { if (event.persisted) scheduleCpu(true); });
    scheduleCpu(true);
  }
  tileSettings?.addEventListener("click", () => {
    closeMenus();
    tileMessage.textContent = "";
    renderHiddenList();
    tileDialog.showModal();
  });
  dashboard.querySelector("#tileSettingsClose")?.addEventListener("click", () => tileDialog.close());
  dashboard.querySelectorAll(".service-menu").forEach(menu => {
    const trigger = menu.querySelector(".action-menu-trigger");
    const panel = menu.querySelector(".service-actions");
    const service = panel.id.replace(/^actions-/, "");
    if (tileNames.has(service)) {
      const hide = document.createElement("button");
      hide.type = "button";
      hide.className = "hide-tile-action";
      hide.textContent = "Скрыть плитку";
      hide.disabled = true;
      hide.addEventListener("click", () => changeTileVisibility(service, true));
      hideButtons.push(hide);
      panel.append(hide);
    }
    panel.addEventListener("beforetoggle", event => {
      trigger.setAttribute("aria-expanded", String(event.newState === "open"));
      if (event.newState !== "open") return;
      // Native beforetoggle may run a microtask checkpoint before opening.
      // Measure on the next frame, once the popover is in the top layer.
      panel.dataset.positioned = "false";
      requestAnimationFrame(() => {
        if (!panel.matches(":popover-open")) return;
        const anchor = trigger.getBoundingClientRect();
        const gap = 8;
        const height = panel.offsetHeight;
        const safe = standalone ? window.getComputedStyle(root) : null;
        const inset = side => parseFloat(safe?.getPropertyValue("--gateway-inset-" + side)) || 0;
        const minTop = inset("top") + gap, maxBottom = window.innerHeight - inset("bottom") - gap;
        const minLeft = inset("left") + gap, maxRight = window.innerWidth - inset("right") - gap;
        const below = maxBottom - anchor.bottom;
        const top = below >= height || below >= anchor.top - minTop
          ? Math.min(anchor.bottom + gap, maxBottom - height)
          : anchor.top - height - gap;
        panel.style.top = `${Math.max(minTop, top)}px`;
        panel.style.left = `${Math.max(minLeft, Math.min(anchor.right - panel.offsetWidth, maxRight - panel.offsetWidth))}px`;
        panel.dataset.positioned = "true";
        panel.scrollTop = 0;
        panel.querySelector("a, button:not(:disabled)")?.focus({preventScroll: true});
      });
    });
    panel.addEventListener("click", event => {
      const action = event.target.closest("a, button");
      if (!action || action.disabled) return;
      panel.hidePopover();
      if (action.tagName === "BUTTON") trigger.focus({preventScroll: true});
    }, true);
    panel.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        event.preventDefault();
        panel.hidePopover();
        trigger.focus({preventScroll: true});
      } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
        const items = [...panel.querySelectorAll("a, button:not(:disabled)")];
        if (!items.length) return;
        event.preventDefault();
        const index = items.indexOf(document.activeElement);
        const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1
          : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items[next].focus();
      }
    });
  });
  window.addEventListener("resize", closeMenus);
  // Close on user scrolling, not the browser scrolling a trigger into view.
  ["wheel", "touchmove"].forEach(type => document.addEventListener(type, event => {
    if (!(event.target instanceof Element) || !event.target.closest(".service-actions")) closeMenus();
  }, {capture: true, passive: true}));

  let csrf = "", pending = false;
  const labels = { start: "Запустить", stop: "Остановить", restart: "Перезапустить", "vpn-connect": "Подключить VPN", "vpn-disconnect": "Отключить VPN" };
  const names = { native: "браузер Native", fallback: "браузер Fallback", roomaudio: "сервер RoomAudio", yt: "YT Transcript", spruthub: "подключение к Sprut.Hub", openwrt: "Amnezia VPN" };
  const indicators = new Map();
  const overview = dashboard.querySelector(".gateway-overview");
  const overviewText = dashboard.querySelector("#gateway-overview-text");
  const overviewHint = dashboard.querySelector("#gateway-overview-hint");
  const servicesForOverview = [
    ["terminal"], ["native", "fallback"], ["roomaudio", "roomaudio_source"],
    ["yt"], ["networkmap"], ["spruthub"], ["openwrt"]
  ];
  function updateOverview() {
    if (!overview) return;
    let available = 0, failures = 0, partial = 0, unchecked = 0;
    for (const keys of servicesForOverview) {
      const states = keys.map(key => indicators.get(key)?.dataset.state || "checking");
      const up = states.some(state => state === "up");
      const down = states.some(state => state === "down");
      if (up) {
        available++;
        if (down) partial++;
      } else if (states.some(state => state === "checking" || state === "unknown")) {
        unchecked++;
      } else {
        failures++;
      }
    }
    const total = servicesForOverview.length;
    overview.dataset.overviewState = unchecked ? "checking" : failures || partial ? "attention" : "up";
    overviewText.textContent = unchecked === total ? "Проверка…" : `${available}/${total} доступны`;
    overviewHint.textContent = unchecked === total ? "Получаем текущие состояния" : unchecked
      ? `Проверяем: ${unchecked}`
      : failures || partial
        ? `Недоступны: ${failures} · частично: ${partial}`
        : "Все сервисы доступны";
  }
  dashboard.querySelectorAll("[data-health]").forEach(node => {
    if (node.hasAttribute("data-health-label")) {
      const label = document.createElement("span");
      label.className = "health-label";
      node.append(label);
    }
    const dot = document.createElement("span");
    dot.className = "service-health";
    dot.setAttribute("role", "status");
    node.append(dot);
    indicators.set(node.dataset.health, dot);
  });
  function indicator(key, state) {
    const dot = indicators.get(key);
    if (!dot) return;
    dot.dataset.state = state;
    dot.parentElement.dataset.state = state;
    const text = { up: "Доступен", down: "Недоступен", unknown: "Нет данных" }[state] || "Проверка";
    const label = dot.parentElement.querySelector(".health-label");
    if (label) label.textContent = state === "up" ? "Работает" : text;
    dot.title = text;
    dot.setAttribute("aria-label", `${label ? key : dot.parentElement.textContent.trim() || key}: ${text}`);
    updateOverview();
  }
  indicators.forEach((_, key) => indicator(key, "checking"));
  const controls = [];
  dashboard.querySelectorAll("[data-controls]").forEach(container => {
    const service = container.dataset.controls;
    const actions = service === "openwrt" ? ["vpn-connect", "vpn-disconnect"] : ["start", "stop", "restart"];
    actions.forEach(action => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = labels[action];
      button.dataset.service = service;
      button.dataset.action = action;
      button.disabled = true;
      button.addEventListener("click", () => act(service, action));
      container.append(button);
      controls.push(button);
    });
  });
  let supported = {};
  function enableControls() {
    controls.forEach(button => {
      button.disabled = pending || !csrf || !(supported[button.dataset.service] || []).includes(button.dataset.action);
    });
  }
  async function request(path, options = {}) {
    const response = await fetch(path, { credentials: "same-origin", cache: "no-store", ...options });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || "Сервис управления недоступен.");
    return data;
  }
  async function refresh() {
    const data = await request("/gateway-control/status", { signal: AbortSignal.timeout(15000) });
    csrf = data.csrf;
    supported = data.actions || {};
    indicators.forEach((_, key) => {
      if (key !== "networkmap") indicator(key, key === "openwrt" ? (data.openwrt.reachable ? "up" : "down") : data.services[key] || "unknown");
    });
    dashboard.querySelector(".router-status").textContent = data.openwrt.reachable
      ? (data.openwrt.connected ? `VPN: ${data.openwrt.location}` : "VPN отключён · интернет напрямую") : "Нет связи с роутером";
    enableControls();
  }
  async function act(service, action) {
    if (pending) return;
    const risky = ["stop", "restart", "vpn-disconnect"].includes(action);
    if (risky && !window.confirm(`${labels[action]}: ${names[service]}? Активные подключения этого сервиса будут прерваны.`)) return;
    pending = true;
    enableControls();
    message.textContent = `${labels[action]}: ${names[service]}…`;
    message.dataset.error = "false";
    try {
      const data = await request("/gateway-control/action", {
        method: "POST", signal: AbortSignal.timeout(90000),
        headers: { "Content-Type": "application/json", "X-Gateway-CSRF": csrf },
        body: JSON.stringify({ service, action, confirmed: risky })
      });
      message.textContent = data.message;
      await refresh();
    } catch (error) {
      message.textContent = error.name === "TimeoutError" ? "Время ожидания истекло. Проверьте состояние перед повторной командой." : error.message;
      message.dataset.error = "true";
      try { await refresh(); } catch {}
    } finally {
      pending = false;
      enableControls();
    }
  }
  async function pollNetworkMap() {
    try {
      const response = await fetch("/network-map/healthz", { credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(5000) });
      const data = await response.json();
      indicator("networkmap", response.ok && data.ok === true ? "up" : "down");
    } catch { indicator("networkmap", "down"); }
  }
  let polling = false;
  async function poll() {
    if (standalone && (document.hidden || polling)) return;
    pollNetworkMap();
    loadPreferences();
    if (pending) return;
    polling = true;
    try {
      await refresh();
      if (message.textContent === "Управление недоступно. Ссылки на сервисы продолжают работать.") message.textContent = "";
    }
    catch {
      csrf = "";
      enableControls();
      indicators.forEach((_, key) => { if (key !== "networkmap") indicator(key, "unknown"); });
      if (!message.textContent) message.textContent = "Управление недоступно. Ссылки на сервисы продолжают работать.";
    } finally { polling = false; }
  }
  if (standalone) {
    document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
    window.addEventListener("pageshow", event => { if (event.persisted) poll(); });
  }
  window.addEventListener("focus", loadPreferences);
  poll();
  setInterval(poll, 15000);
  initCpuWidget();
})();
