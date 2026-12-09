/**
 * Live Real-Time Dashboard Application Controller for Single Simulation & 3-Way Race.
 *
 * Connects to /ws/simulate and /ws/race over WebSockets so requests are allocated
 * strictly in real time (including live ESP32-S3 HTTP dispatch & mid-run Call Injection),
 * rendered smoothly at 60 FPS via LiveStreamInterpolator with zero scroll hijacking.
 */

const RACE_ALGORITHMS = ["fcfs", "scan", "smart_dd"];
const LOG_NEAR_BOTTOM_PX = 24;
const DEFAULT_LIVE_SPEED = 1.0;

const ALGO_LABELS = {
  fcfs: "FCFS (First Come, First Served)",
  scan: "SCAN (One-Way Sweep)",
  smart_dd: "Smart Destination Dispatch (DD)",
  esp32: "ESP32-S3 Remote (WiFi HTTP)",
};

const ELEVATOR_STATE_META = {
  IDLE: { label: "Idle", cls: "state-idle" },
  MOVING: { label: "Moving", cls: "state-moving" },
  DOOR_OPENING: { label: "Opening", cls: "state-opening" },
  BOARDING_ALIGHTING: { label: "Boarding", cls: "state-boarding" },
  DOOR_CLOSING: { label: "Closing", cls: "state-closing" },
};

class DashboardApp {
  constructor() {
    this.mode = "single";
    this.presets = [];
    this.activeConfig = null;
    this.activeBuildingMeta = null;
    this.activeRequests = [];
    this.activeRequestsCsv = "";

    // Live WebSocket & 60 FPS rendering state
    this.ws = null;
    this.wsGeneration = 0;
    this.liveActive = false;
    this.livePaused = false;
    this.liveSpeed = DEFAULT_LIVE_SPEED;
    this.singleInterpolator = null;
    this.raceInterpolators = {};
    this.finalizedSingleResult = null;
    this._rafId = null;

    // Progressive Event Log state (container-only scroll, respects user scroll)
    this.liveEventRows = [];
    this.userScrolledUp = false;
    this._meterElements = new Map();
    this._lastSingleKpiKey = "";
    this._lastRaceKpiText = {};

    this.singleRenderer = new BuildingRenderer(document.getElementById("single-canvas"));
    this.raceRenderers = {
      fcfs: new BuildingRenderer(document.getElementById("race-canvas-fcfs")),
      scan: new BuildingRenderer(document.getElementById("race-canvas-scan")),
      smart_dd: new BuildingRenderer(document.getElementById("race-canvas-smart_dd")),
    };

    this._bindElements();
    this._bindEvents();
    this.init();
  }

  _bindElements() {
    this.elStatusPill = document.getElementById("status-pill");
    this.elErrorBanner = document.getElementById("error-banner");
    this.elPresetSelect = document.getElementById("preset-select");
    this.elConfigBadge = document.getElementById("config-badge");
    this.elBuildingMeta = document.getElementById("building-meta");
    this.elRequestsBadge = document.getElementById("requests-badge");
    this.elProfileSelect = document.getElementById("profile-select");
    this.elInputCount = document.getElementById("input-count");
    this.elInputDuration = document.getElementById("input-duration");
    this.elInputSeed = document.getElementById("input-seed");
    this.elAlgoSelect = document.getElementById("algorithm-select");
    this.elEsp32Field = document.getElementById("esp32-url-field");
    this.elEsp32Url = document.getElementById("input-esp32-url");

    this.elBtnModeSingle = document.getElementById("btn-mode-single");
    this.elBtnModeRace = document.getElementById("btn-mode-race");
    this.elSingleView = document.getElementById("single-view");
    this.elRaceView = document.getElementById("race-view");

    this.elLiveBadge = document.getElementById("live-badge");
    this.elLiveBadgeText = document.getElementById("live-badge-text");
    this.elTimeCurrent = document.getElementById("time-current");
    this.elEsp32RttPill = document.getElementById("esp32-rtt-pill");
    this.elBtnPlayPause = document.getElementById("btn-play-pause");
    this.elIconPlay = document.getElementById("icon-play");
    this.elIconPause = document.getElementById("icon-pause");
    this.elLabelPlayPause = document.getElementById("label-play-pause");
    this.elBtnStop = document.getElementById("btn-stop");
    this.elSpeedPills = document.getElementById("speed-pills");

    this.elInjectSrc = document.getElementById("inject-src");
    this.elInjectDst = document.getElementById("inject-dst");
    this.elBtnInjectCall = document.getElementById("btn-inject-call");

    this.elBtnDownloadReqs = document.getElementById("btn-download-requests");
    this.elBtnDownloadOut = document.getElementById("btn-download-output");

    this.elKpiTotal = document.getElementById("kpi-total");
    this.elKpiWait = document.getElementById("kpi-wait");
    this.elKpiRide = document.getElementById("kpi-ride");
    this.elKpiCompleted = document.getElementById("kpi-completed");
    this.elKpiRetriesSub = document.getElementById("kpi-retries-sub");
    this.elMeters = document.getElementById("elevator-meters");
    this.elEventLog = document.getElementById("event-log");
    this.elLogCount = document.getElementById("log-count");
    this.elBtnJumpLatest = document.getElementById("btn-jump-latest");
    this.elSingleTitle = document.getElementById("single-canvas-title");
    this.elRaceLeaderboard = document.getElementById("race-leaderboard-body");
    this.elRaceWinnerPill = document.getElementById("race-winner-pill");
  }

  _bindEvents() {
    this.elBtnModeSingle.addEventListener("click", () => this.switchMode("single"));
    this.elBtnModeRace.addEventListener("click", () => this.switchMode("race"));

    this.elPresetSelect.addEventListener("change", () => this.onPresetChanged());
    document.getElementById("input-config-file").addEventListener("change", (e) => this.onUploadConfig(e));
    document.getElementById("input-requests-file").addEventListener("change", (e) => this.onUploadRequests(e));

    this.elAlgoSelect.addEventListener("change", () => {
      const isEsp = this.elAlgoSelect.value === "esp32";
      this.elEsp32Field.classList.toggle("hidden", !isEsp);
    });

    document.getElementById("btn-generate").addEventListener("click", () => this.generateRequests());
    document.getElementById("btn-run-single").addEventListener("click", () => this.startLiveSingle());
    document.getElementById("btn-run-race").addEventListener("click", () => this.startLiveRace());
    this.elBtnDownloadReqs.addEventListener("click", () => this.downloadRequestsCsv());
    this.elBtnDownloadOut.addEventListener("click", () => this.downloadOutputCsv());

    this.elBtnPlayPause.addEventListener("click", () => this.toggleLivePause());
    this.elBtnStop.addEventListener("click", () => this.stopLiveSession());
    this.elBtnInjectCall.addEventListener("click", () => this.injectLiveCall());

    this.elSpeedPills.addEventListener("click", (e) => {
      const btn = e.target.closest(".speed-pill");
      if (!btn) return;
      const speed = parseFloat(btn.dataset.speed);
      if (Number.isFinite(speed)) this.setLiveSpeed(speed);
    });

    this.elEventLog.addEventListener(
      "scroll",
      () => {
        const el = this.elEventLog;
        const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
        this.userScrolledUp = distFromBottom > LOG_NEAR_BOTTOM_PX;
        this.elBtnJumpLatest.classList.toggle("hidden", !this.userScrolledUp);
      },
      { passive: true }
    );

    this.elBtnJumpLatest.addEventListener("click", () => {
      this.userScrolledUp = false;
      this.elBtnJumpLatest.classList.add("hidden");
      this.elEventLog.scrollTop = this.elEventLog.scrollHeight;
    });

    window.addEventListener("resize", () => this._renderCurrentFrame(performance.now()));
  }

  _buildWsUrl(path) {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}${path}`;
  }

  async _parseJsonSafe(resp) {
    try {
      return await resp.json();
    } catch (_err) {
      return { detail: `HTTP ${resp.status} ${resp.statusText || "Request failed"}` };
    }
  }

  async init() {
    this._setStatus("Loading presets…", true);
    try {
      const resp = await fetch("/api/presets");
      const data = await this._parseJsonSafe(resp);
      if (!resp.ok) {
        this._showError(data.detail || "Failed to load presets");
        return;
      }
      this.presets = data.presets || [];
      this.elPresetSelect.innerHTML = "";
      for (const preset of this.presets) {
        const opt = document.createElement("option");
        opt.value = preset.id;
        opt.textContent = preset.label;
        this.elPresetSelect.appendChild(opt);
      }

      if (this.presets.length > 0) {
        this._applyConfig(this.presets[0].config);
        await this.generateRequests();
        this.startLiveSingle();
      }
      this._setStatus("Ready", false);
    } catch (err) {
      this._showError(`Failed to initialize app: ${err.message}`);
      this._setStatus("Error", false);
    }
  }

  _closeActiveWebSocket() {
    this.wsGeneration += 1;
    if (this.ws) {
      try {
        this.ws.onopen = null;
        this.ws.onmessage = null;
        this.ws.onerror = null;
        this.ws.onclose = null;
        this.ws.close();
      } catch (_err) {
        // Ignore already-closed sockets
      }
      this.ws = null;
    }
    this.liveActive = false;
    this.livePaused = false;
    this._stopRenderLoop();
    this._syncLiveButtons();
  }

  _startRenderLoop() {
    if (this._rafId !== null) return;
    const step = (nowMs) => {
      this._renderCurrentFrame(nowMs);
      if (this.liveActive) {
        this._rafId = requestAnimationFrame(step);
      } else {
        this._rafId = null;
      }
    };
    this._rafId = requestAnimationFrame(step);
  }

  _stopRenderLoop() {
    if (this._rafId !== null) {
      cancelAnimationFrame(this._rafId);
      this._rafId = null;
    }
  }

  _setLiveBadge(state, label) {
    this.elLiveBadge.className = `live-badge ${state}`;
    this.elLiveBadgeText.textContent = label;
  }

  _syncLiveButtons() {
    this.elBtnPlayPause.disabled = !this.liveActive;
    this.elBtnStop.disabled = !this.liveActive;
    this.elBtnInjectCall.disabled = !(this.liveActive && this.mode === "single");
    this.elIconPlay.classList.toggle("hidden", !this.livePaused);
    this.elIconPause.classList.toggle("hidden", this.livePaused);
    this.elLabelPlayPause.textContent = this.livePaused ? "Resume" : "Pause";
  }

  switchMode(mode) {
    if (this.mode === mode) return;
    this._closeActiveWebSocket();
    this.mode = mode;
    const isRace = mode === "race";
    this.elBtnModeSingle.classList.toggle("active", !isRace);
    this.elBtnModeSingle.setAttribute("aria-selected", String(!isRace));
    this.elBtnModeRace.classList.toggle("active", isRace);
    this.elBtnModeRace.setAttribute("aria-selected", String(isRace));
    this.elSingleView.classList.toggle("hidden", isRace);
    this.elRaceView.classList.toggle("hidden", !isRace);
    this.elBtnDownloadOut.disabled = isRace || !this.finalizedSingleResult;
    this._setLiveBadge("idle", "IDLE");
    this._syncLiveButtons();

    if (this.activeRequests.length > 0) {
      if (isRace) this.startLiveRace();
      else this.startLiveSingle();
    }
  }

  _setStatus(text, busy) {
    this.elStatusPill.textContent = text;
    this.elStatusPill.classList.toggle("busy", busy);
    this.elStatusPill.classList.toggle("ready", !busy);
  }

  _showError(msg) {
    this.elErrorBanner.textContent = msg;
    this.elErrorBanner.classList.remove("hidden");
  }

  _clearError() {
    this.elErrorBanner.classList.add("hidden");
    this.elErrorBanner.textContent = "";
  }

  _buildLocalBuildingMeta(config) {
    const b = config.building;
    let floors = [];
    if (Array.isArray(b.floors)) {
      floors = [...b.floors].sort((a, c) => a - c);
    } else {
      for (let fl = b.floors.min; fl <= b.floors.max; fl++) floors.push(fl);
    }
    return {
      name: b.name,
      floors,
      min_floor: floors[0],
      max_floor: floors[floors.length - 1],
      lobby_floor: b.metadata && b.metadata.lobby_floor !== undefined ? b.metadata.lobby_floor : null,
      elevators: b.elevators.map((e) => {
        let eFloors = [];
        if (Array.isArray(e.floors)) eFloors = [...e.floors].sort((a, c) => a - c);
        else for (let fl = e.floors.min; fl <= e.floors.max; fl++) eFloors.push(fl);
        return { ...e, floors: eFloors };
      }),
    };
  }

  _populateInjectFloorSelects(buildingMeta) {
    const floors = buildingMeta.floors || [];
    const lobby = buildingMeta.lobby_floor !== null ? buildingMeta.lobby_floor : floors[0];
    const defaultDst = floors[floors.length - 1] !== lobby ? floors[floors.length - 1] : floors[0];

    this.elInjectSrc.innerHTML = "";
    this.elInjectDst.innerHTML = "";
    for (const fl of floors) {
      const optSrc = document.createElement("option");
      optSrc.value = String(fl);
      optSrc.textContent = `F${fl}`;
      if (fl === lobby) optSrc.selected = true;
      this.elInjectSrc.appendChild(optSrc);

      const optDst = document.createElement("option");
      optDst.value = String(fl);
      optDst.textContent = `F${fl}`;
      if (fl === defaultDst) optDst.selected = true;
      this.elInjectDst.appendChild(optDst);
    }
  }

  _invalidateLiveResults() {
    this._closeActiveWebSocket();
    this.singleInterpolator = null;
    this.raceInterpolators = {};
    this.finalizedSingleResult = null;
    this._lastSingleKpiKey = "";
    this._lastRaceKpiText = {};
    this._setLiveBadge("idle", "IDLE");
    this.elTimeCurrent.textContent = "0.00s";
    this.elEsp32RttPill.classList.add("hidden");
    this.elBtnDownloadOut.disabled = true;

    this.elKpiTotal.textContent = "—";
    this.elKpiWait.textContent = "—";
    this.elKpiRide.textContent = "—";
    this.elKpiCompleted.textContent = "0 / 0";
    this.elKpiRetriesSub.textContent = "0 retries";

    this.elMeters.textContent = "";
    this._meterElements.clear();
    this._resetEventLog();
    this.elRaceLeaderboard.textContent = "";
    this.elRaceWinnerPill.textContent = "Start Live Race to Compare";

    if (this.activeBuildingMeta) {
      const idleInterp = new LiveStreamInterpolator(this.activeBuildingMeta);
      this.singleRenderer.render(this.activeBuildingMeta, idleInterp.buildIdleSnapshot());
      for (const alg of RACE_ALGORITHMS) {
        if (this.raceRenderers[alg]) {
          this.raceRenderers[alg].render(this.activeBuildingMeta, idleInterp.buildIdleSnapshot());
        }
      }
    }
  }

  _applyConfig(config) {
    this.activeConfig = config;
    this.activeBuildingMeta = this._buildLocalBuildingMeta(config);
    this._invalidateLiveResults();
    this._populateInjectFloorSelects(this.activeBuildingMeta);

    this.elInputSeed.value = config.seed;
    const b = config.building;
    const floorRange = Array.isArray(b.floors)
      ? `[${Math.min(...b.floors)}..${Math.max(...b.floors)}] (${b.floors.length})`
      : `${b.floors.min}..${b.floors.max}`;
    const elevIds = b.elevators.map((e) => e.id).join(", ");
    this.elBuildingMeta.textContent =
      `${b.name} | Floors: ${floorRange} | Cars: ${b.elevators.length} (${elevIds}) | Seed: ${config.seed}`;
    this.elConfigBadge.textContent = "Contract Valid";
    this.elConfigBadge.className = "badge ok";
  }

  async onPresetChanged() {
    const chosen = this.presets.find((p) => p.id === this.elPresetSelect.value);
    if (!chosen) return;
    this._clearError();
    this._applyConfig(chosen.config);
    await this.generateRequests();
    if (this.mode === "race") this.startLiveRace();
    else this.startLiveSingle();
  }

  async onUploadConfig(event) {
    const file = event.target.files[0];
    if (!file) return;
    this._clearError();
    const form = new FormData();
    form.append("file", file);
    try {
      const resp = await fetch("/api/upload-config", { method: "POST", body: form });
      const data = await this._parseJsonSafe(resp);
      if (!resp.ok) {
        this.elConfigBadge.textContent = "Invalid";
        this.elConfigBadge.className = "badge err";
        this._showError(data.detail || "Invalid config.json");
        return;
      }
      this._applyConfig(data.config);
      await this.generateRequests();
    } catch (err) {
      this._showError(`Config upload error: ${err.message}`);
    } finally {
      event.target.value = "";
    }
  }

  async onUploadRequests(event) {
    const file = event.target.files[0];
    if (!file || !this.activeConfig) return;
    this._clearError();
    const form = new FormData();
    form.append("file", file);
    form.append("config_json", JSON.stringify(this.activeConfig));
    try {
      const resp = await fetch("/api/upload-requests", { method: "POST", body: form });
      const data = await this._parseJsonSafe(resp);
      if (!resp.ok) {
        this._showError(data.detail || "Invalid requests.csv");
        return;
      }
      this._invalidateLiveResults();
      this.activeRequests = data.requests;
      this.activeRequestsCsv = data.requests_csv;
      this.elRequestsBadge.textContent = `${data.count} reqs`;
      this.elBtnDownloadReqs.disabled = false;
    } catch (err) {
      this._showError(`Requests upload error: ${err.message}`);
    } finally {
      event.target.value = "";
    }
  }

  async generateRequests() {
    if (!this.activeConfig) return;
    this._clearError();
    this._setStatus("Generating traffic…", true);
    try {
      const parsedCount = parseInt(this.elInputCount.value, 10);
      const parsedDuration = parseFloat(this.elInputDuration.value);
      const parsedSeed = parseInt(this.elInputSeed.value, 10);
      const payload = {
        config: this.activeConfig,
        profile: this.elProfileSelect.value,
        count: Number.isFinite(parsedCount) && parsedCount >= 1 ? parsedCount : 45,
        duration_s: Number.isFinite(parsedDuration) && parsedDuration >= 0 ? parsedDuration : 180,
        seed: Number.isFinite(parsedSeed) ? parsedSeed : this.activeConfig.seed,
      };
      const resp = await fetch("/api/generate-requests", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await this._parseJsonSafe(resp);
      if (!resp.ok) {
        this._showError(data.detail || "Failed to generate requests");
        return;
      }
      this._invalidateLiveResults();
      this.activeRequests = data.requests;
      this.activeRequestsCsv = data.requests_csv;
      this.elRequestsBadge.textContent = `${data.count} reqs`;
      this.elBtnDownloadReqs.disabled = false;
    } catch (err) {
      this._showError(`Generator error: ${err.message}`);
    } finally {
      this._setStatus("Ready", false);
    }
  }

  startLiveSingle() {
    if (!this.activeConfig) return;
    this._clearError();
    this._closeActiveWebSocket();

    this.mode = "single";
    this.elBtnModeSingle.classList.add("active");
    this.elBtnModeSingle.setAttribute("aria-selected", "true");
    this.elBtnModeRace.classList.remove("active");
    this.elBtnModeRace.setAttribute("aria-selected", "false");
    this.elSingleView.classList.remove("hidden");
    this.elRaceView.classList.add("hidden");

    this.finalizedSingleResult = null;
    this.elBtnDownloadOut.disabled = true;
    this.elEsp32RttPill.classList.add("hidden");
    this._lastSingleKpiKey = "";
    this._resetEventLog();

    const algorithm = this.elAlgoSelect.value;
    const esp32Url = algorithm === "esp32" ? this.elEsp32Url.value.trim() : null;
    const gen = this.wsGeneration;

    this._setStatus(algorithm === "esp32" ? "Connecting to ESP32-S3…" : "Starting live stream…", true);
    const socket = new WebSocket(this._buildWsUrl("/ws/simulate"));
    this.ws = socket;

    socket.onopen = () => {
      if (gen !== this.wsGeneration) return;
      socket.send(
        JSON.stringify({
          type: "start",
          config: this.activeConfig,
          requests: this.activeRequests,
          algorithm,
          esp32_url: esp32Url,
          speed: this.liveSpeed,
        })
      );
    };

    socket.onmessage = (event) => {
      if (gen !== this.wsGeneration) return;
      const msg = JSON.parse(event.data);
      this._handleSingleWsMessage(msg);
    };

    socket.onerror = () => {
      if (gen !== this.wsGeneration) return;
      this._showError("WebSocket connection error while streaming live simulation.");
      this._closeActiveWebSocket();
      this._setLiveBadge("idle", "ERROR");
      this._setStatus("Error", false);
    };

    socket.onclose = () => {
      if (gen !== this.wsGeneration) return;
      if (this.liveActive) {
        this.liveActive = false;
        this._stopRenderLoop();
        this._syncLiveButtons();
      }
    };
  }

  _handleSingleWsMessage(msg) {
    if (msg.type === "started") {
      this.singleInterpolator = new LiveStreamInterpolator(msg.building);
      this.liveActive = true;
      this.livePaused = false;
      this.elSingleTitle.textContent =
        `${msg.building.name} — ${ALGO_LABELS[msg.algorithm] || msg.algorithm}`;
      this._initElevatorMeters(msg.building.elevators);
      this._setLiveBadge("live", "LIVE");
      this._setStatus("Live Streaming", true);
      this._syncLiveButtons();
      this._startRenderLoop();
    } else if (msg.type === "frame" && this.singleInterpolator) {
      this.livePaused = Boolean(msg.paused);
      this.singleInterpolator.ingestFrame(msg, msg.paused, msg.speed);
      this._setLiveBadge(this.livePaused ? "paused" : "live", this.livePaused ? "PAUSED" : "LIVE");
      this._syncLiveButtons();
      if (Array.isArray(msg.new_events) && msg.new_events.length > 0) {
        this._appendLiveEvents(msg.new_events);
      }
      if (msg.kpis) {
        this._updateSingleLiveKpis(msg.kpis);
      }
      if (typeof msg.esp32_rtt_ms === "number") {
        this.elEsp32RttPill.textContent = `ESP32 RTT: ${msg.esp32_rtt_ms.toFixed(1)} ms`;
        this.elEsp32RttPill.classList.remove("hidden");
      }
      this._renderCurrentFrame(performance.now());
    } else if (msg.type === "injected") {
      this.elRequestsBadge.textContent = `${this.activeRequests.length}+ live`;
    } else if (msg.type === "completed") {
      this.finalizedSingleResult = msg.result;
      this.liveActive = false;
      this.livePaused = false;
      this._stopRenderLoop();
      this.elBtnDownloadOut.disabled = !msg.result || !msg.result.output_rows.length;
      if (msg.result && msg.result.summary) {
        this._updateSingleLiveKpis(msg.result.summary);
      }
      this._setLiveBadge("completed", msg.stopped ? "STOPPED" : "COMPLETED");
      this._setStatus(msg.stopped ? "Stopped" : "Completed", false);
      this._syncLiveButtons();
      this._renderCurrentFrame(performance.now());
    } else if (msg.type === "error") {
      this._showError(msg.detail || "Live simulation error");
      if (msg.fatal) {
        this._closeActiveWebSocket();
        this._setLiveBadge("idle", "ERROR");
        this._setStatus("Error", false);
      }
    }
  }

  startLiveRace() {
    if (!this.activeConfig) return;
    if (this.activeRequests.length === 0) {
      this._showError("Generate or upload requests.csv before starting a live race.");
      return;
    }
    this._clearError();
    this._closeActiveWebSocket();

    this.mode = "race";
    this.elBtnModeSingle.classList.remove("active");
    this.elBtnModeSingle.setAttribute("aria-selected", "false");
    this.elBtnModeRace.classList.add("active");
    this.elBtnModeRace.setAttribute("aria-selected", "true");
    this.elSingleView.classList.add("hidden");
    this.elRaceView.classList.remove("hidden");
    this.elBtnDownloadOut.disabled = true;
    this.elEsp32RttPill.classList.add("hidden");
    this._lastRaceKpiText = {};

    const gen = this.wsGeneration;
    this._setStatus("Starting Live 3-Way Race…", true);
    const socket = new WebSocket(this._buildWsUrl("/ws/race"));
    this.ws = socket;

    socket.onopen = () => {
      if (gen !== this.wsGeneration) return;
      socket.send(
        JSON.stringify({
          type: "start",
          config: this.activeConfig,
          requests: this.activeRequests,
          algorithms: RACE_ALGORITHMS,
          speed: this.liveSpeed,
        })
      );
    };

    socket.onmessage = (event) => {
      if (gen !== this.wsGeneration) return;
      const msg = JSON.parse(event.data);
      this._handleRaceWsMessage(msg);
    };

    socket.onerror = () => {
      if (gen !== this.wsGeneration) return;
      this._showError("WebSocket connection error during Live 3-Way Race.");
      this._closeActiveWebSocket();
      this._setLiveBadge("idle", "ERROR");
      this._setStatus("Error", false);
    };

    socket.onclose = () => {
      if (gen !== this.wsGeneration) return;
      if (this.liveActive) {
        this.liveActive = false;
        this._stopRenderLoop();
        this._syncLiveButtons();
      }
    };
  }

  _handleRaceWsMessage(msg) {
    if (msg.type === "started") {
      this.raceInterpolators = {};
      for (const alg of msg.algorithms || RACE_ALGORITHMS) {
        this.raceInterpolators[alg] = new LiveStreamInterpolator(msg.building);
      }
      this.liveActive = true;
      this.livePaused = false;
      this._setLiveBadge("live", "LIVE RACE");
      this._setStatus("Live Racing", true);
      this._syncLiveButtons();
      this._startRenderLoop();
    } else if (msg.type === "race_frame") {
      this.livePaused = Boolean(msg.paused);
      this._setLiveBadge(this.livePaused ? "paused" : "live", this.livePaused ? "PAUSED" : "LIVE RACE");
      this._syncLiveButtons();
      for (const alg of RACE_ALGORITHMS) {
        const interp = this.raceInterpolators[alg];
        const snap = msg.runs && msg.runs[alg];
        if (interp && snap) {
          interp.ingestFrame(snap, msg.paused, msg.speed);
        }
      }
      if (Array.isArray(msg.leaderboard)) {
        this._populateLeaderboard(msg.leaderboard, true);
      }
      this._renderCurrentFrame(performance.now());
    } else if (msg.type === "race_completed") {
      this.liveActive = false;
      this.livePaused = false;
      this._stopRenderLoop();
      if (Array.isArray(msg.leaderboard)) {
        this._populateLeaderboard(msg.leaderboard, false);
      }
      this._setLiveBadge("completed", msg.stopped ? "STOPPED" : "FINISHED");
      this._setStatus(msg.stopped ? "Race Stopped" : "Race Finished", false);
      this._syncLiveButtons();
      this._renderCurrentFrame(performance.now());
    } else if (msg.type === "error") {
      this._showError(msg.detail || "Live race error");
      if (msg.fatal) {
        this._closeActiveWebSocket();
        this._setLiveBadge("idle", "ERROR");
        this._setStatus("Error", false);
      }
    }
  }

  toggleLivePause() {
    if (!this.liveActive || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    const nextPaused = !this.livePaused;
    this.ws.send(JSON.stringify({ type: nextPaused ? "pause" : "resume" }));
  }

  stopLiveSession() {
    if (!this.liveActive || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify({ type: "stop" }));
  }

  setLiveSpeed(speed) {
    this.liveSpeed = speed;
    for (const pill of this.elSpeedPills.querySelectorAll(".speed-pill")) {
      pill.classList.toggle("active", parseFloat(pill.dataset.speed) === speed);
    }
    if (this.liveActive && this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "set_speed", speed }));
    }
  }

  injectLiveCall() {
    if (!this.liveActive || this.mode !== "single" || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
      return;
    }
    const src = parseInt(this.elInjectSrc.value, 10);
    const dst = parseInt(this.elInjectDst.value, 10);
    if (!Number.isInteger(src) || !Number.isInteger(dst) || src === dst) {
      this._showError("Select two different floors (From != To) to inject a live call.");
      return;
    }
    this._clearError();
    this.ws.send(JSON.stringify({ type: "inject_request", src, dst }));
  }

  _updateSingleLiveKpis(kpis) {
    const completed = kpis.completed_requests || 0;
    const totalReqs = kpis.total_requests || 0;
    const retries = kpis.overflow_requeues || 0;
    const avgTot = kpis.avg_total_time_s || 0;
    const key = `${completed}|${totalReqs}|${retries}|${avgTot.toFixed(2)}`;
    if (this._lastSingleKpiKey === key) return;
    this._lastSingleKpiKey = key;

    if (completed === 0) {
      this.elKpiTotal.textContent = "—";
      this.elKpiWait.textContent = "—";
      this.elKpiRide.textContent = "—";
    } else {
      this.elKpiTotal.textContent = `${avgTot.toFixed(2)}s`;
      this.elKpiWait.textContent = `${(kpis.avg_waiting_time_s || 0).toFixed(2)}s`;
      this.elKpiRide.textContent = `${(kpis.avg_ride_time_s || 0).toFixed(2)}s`;
    }
    this.elKpiCompleted.textContent = `${completed} / ${totalReqs}`;
    this.elKpiRetriesSub.textContent = `${retries} ${retries === 1 ? "retry" : "retries"}`;
  }

  _initElevatorMeters(elevators) {
    this.elMeters.textContent = "";
    this._meterElements.clear();

    for (const elev of elevators) {
      const item = document.createElement("div");
      item.className = "meter-item";

      const top = document.createElement("div");
      top.className = "meter-top";
      const left = document.createElement("div");
      left.className = "meter-left";

      const idEl = document.createElement("span");
      idEl.className = "meter-id";
      idEl.textContent = elev.id;
      const floorEl = document.createElement("span");
      floorEl.className = "meter-floor";
      floorEl.textContent = `F${elev.initial_floor}`;
      const stateEl = document.createElement("span");
      stateEl.className = "state-pill state-idle";
      stateEl.textContent = "Idle";
      left.append(idEl, floorEl, stateEl);

      const paxEl = document.createElement("span");
      paxEl.className = "meter-pax";
      paxEl.textContent = `0/${elev.max_persons} pax`;
      top.append(left, paxEl);

      const bar = document.createElement("div");
      bar.className = "meter-bar";
      const fillEl = document.createElement("div");
      fillEl.className = "meter-fill";
      fillEl.style.width = "0%";
      bar.appendChild(fillEl);

      item.append(top, bar);
      this.elMeters.appendChild(item);
      this._meterElements.set(elev.id, { floorEl, stateEl, paxEl, fillEl });
    }
  }

  _updateElevatorMeters(cars) {
    for (const car of cars) {
      const refs = this._meterElements.get(car.id);
      if (!refs) continue;
      const meta = ELEVATOR_STATE_META[car.status] || { label: car.status, cls: "state-idle" };
      refs.floorEl.textContent = `F${Math.round(car.floorPos)}`;
      refs.stateEl.textContent = meta.label;
      refs.stateEl.className = `state-pill ${meta.cls}`;
      refs.paxEl.textContent = `${car.persons}/${car.spec.max_persons} pax · ${Math.round(car.loadKg)}kg`;

      const paxRatio = car.persons / Math.max(1, car.spec.max_persons);
      const weightRatio = car.loadKg / Math.max(1, car.spec.max_weight_kg);
      const pct = Math.min(100, Math.max(paxRatio, weightRatio) * 100);
      refs.fillEl.style.width = `${pct.toFixed(0)}%`;
      refs.fillEl.className =
        pct >= 90 ? "meter-fill full" : pct > 70 ? "meter-fill warn" : "meter-fill";
    }
  }

  _resetEventLog() {
    this.liveEventRows = [];
    this.userScrolledUp = false;
    this.elEventLog.textContent = "";
    this.elBtnJumpLatest.classList.add("hidden");
    this.elLogCount.textContent = "0 events";
  }

  _createLogRowElement(row) {
    const div = document.createElement("div");
    div.className = "log-row";

    const timeSpan = document.createElement("span");
    timeSpan.textContent = `${row.time_s.toFixed(2)}s`;
    const reqSpan = document.createElement("span");
    reqSpan.textContent = row.request_id;
    const evSpan = document.createElement("span");
    const safeEvent = ["ASSIGN", "PICKUP", "DROPOFF"].includes(row.event) ? row.event : "";
    evSpan.className = `ev-pill ${safeEvent}`;
    evSpan.textContent = row.event;
    const detailSpan = document.createElement("span");
    detailSpan.textContent = `${row.elevator_id} @ F${row.floor} (${row.src}→${row.dst})`;

    div.append(timeSpan, reqSpan, evSpan, detailSpan);
    return div;
  }

  _appendLiveEvents(newRows) {
    const frag = document.createDocumentFragment();
    for (const row of newRows) {
      this.liveEventRows.push(row);
      frag.appendChild(this._createLogRowElement(row));
    }
    this.elEventLog.appendChild(frag);
    this.elLogCount.textContent = `${this.liveEventRows.length} events`;

    const prevActive = this.elEventLog.querySelector(".log-row.active-event");
    if (prevActive) prevActive.classList.remove("active-event");
    if (this.elEventLog.lastElementChild) {
      this.elEventLog.lastElementChild.classList.add("active-event");
    }
    if (!this.userScrolledUp) {
      this.elEventLog.scrollTop = this.elEventLog.scrollHeight;
    }
  }

  _populateLeaderboard(leaderboard, isLive) {
    const fcfsEntry = leaderboard.find((x) => x.algorithm === "fcfs");
    const fcfsBase = fcfsEntry && fcfsEntry.completed_requests > 0 ? fcfsEntry.avg_total_time_s : 0;
    this.elRaceLeaderboard.textContent = "";

    leaderboard.forEach((row, idx) => {
      const tr = document.createElement("tr");
      if (idx === 0 && row.completed_requests > 0) tr.className = "winner-row";
      let vsFcfs = row.algorithm === "fcfs" ? "Baseline" : "—";
      let gainClass = "";
      if (row.algorithm !== "fcfs" && fcfsBase > 0 && row.completed_requests > 0) {
        const pct = ((fcfsBase - row.avg_total_time_s) / fcfsBase) * 100;
        vsFcfs = `${pct >= 0 ? "−" : "+"}${Math.abs(pct).toFixed(1)}%`;
        gainClass = pct >= 0 ? "gain-good" : "gain-bad";
      }

      const addCell = (text, cls = "", bold = false) => {
        const td = document.createElement("td");
        if (cls) td.className = cls;
        if (bold) {
          const strong = document.createElement("strong");
          strong.textContent = text;
          td.appendChild(strong);
        } else {
          td.textContent = text;
        }
        tr.appendChild(td);
      };

      const hasData = row.completed_requests > 0;
      addCell(`#${idx + 1}`);
      addCell(ALGO_LABELS[row.algorithm] || row.algorithm);
      addCell(hasData ? `${row.avg_total_time_s.toFixed(2)}s` : "—", "", true);
      addCell(hasData ? `${row.avg_waiting_time_s.toFixed(2)}s` : "—");
      addCell(hasData ? `${row.avg_ride_time_s.toFixed(2)}s` : "—");
      addCell(hasData ? `${row.p95_total_time_s.toFixed(2)}s` : "—");
      addCell(String(row.overflow_requeues));
      addCell(vsFcfs, gainClass);
      this.elRaceLeaderboard.appendChild(tr);
    });

    if (leaderboard.length > 0 && leaderboard[0].completed_requests > 0) {
      const leader = leaderboard[0];
      const prefix = isLive ? "Leading" : "Winner";
      this.elRaceWinnerPill.textContent =
        `${prefix}: ${ALGO_LABELS[leader.algorithm] || leader.algorithm} (${leader.avg_total_time_s.toFixed(2)}s)`;
    } else if (isLive) {
      this.elRaceWinnerPill.textContent = "Live Race In Progress…";
    }
  }

  _renderCurrentFrame(nowMs) {
    if (this.mode === "single" && this.singleInterpolator) {
      const snap = this.singleInterpolator.sampleLive(nowMs);
      this.elTimeCurrent.textContent = `${snap.timeS.toFixed(2)}s`;
      this.singleRenderer.render(this.singleInterpolator.building, snap);
      this._updateElevatorMeters(snap.cars);
    } else if (this.mode === "race") {
      let displayT = 0;
      for (const alg of RACE_ALGORITHMS) {
        const interp = this.raceInterpolators[alg];
        const renderer = this.raceRenderers[alg];
        if (!interp || !renderer) continue;
        const snap = interp.sampleLive(nowMs);
        displayT = Math.max(displayT, snap.timeS);
        renderer.render(interp.building, snap);
        const kpiEl = document.getElementById(`race-kpi-${alg}`);
        if (kpiEl && snap.kpis) {
          const done = snap.kpis.completed_requests || 0;
          const tot = snap.kpis.total_requests || 0;
          const avg = snap.kpis.avg_total_time_s || 0;
          const key = `${done}/${tot}|${avg.toFixed(1)}`;
          if (this._lastRaceKpiText[alg] !== key) {
            this._lastRaceKpiText[alg] = key;
            kpiEl.textContent = "";
            kpiEl.append(
              document.createTextNode(`${done}/${tot} done`),
              document.createElement("br"),
              Object.assign(document.createElement("small"), {
                textContent: done > 0 ? `${avg.toFixed(1)}s avg` : "running…",
              })
            );
          }
        }
      }
      this.elTimeCurrent.textContent = `${displayT.toFixed(2)}s`;
    }
  }

  downloadRequestsCsv() {
    if (!this.activeRequestsCsv) return;
    this._triggerDownload(this.activeRequestsCsv, "requests.csv");
  }

  async downloadOutputCsv() {
    if (!this.finalizedSingleResult) return;
    try {
      const resp = await fetch("/api/export-csv", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ output_rows: this.finalizedSingleResult.output_rows }),
      });
      if (!resp.ok) {
        const data = await this._parseJsonSafe(resp);
        this._showError(data.detail || "CSV export failed");
        return;
      }
      const csvText = await resp.text();
      this._triggerDownload(csvText, "output.csv");
    } catch (err) {
      this._showError(`CSV export error: ${err.message}`);
    }
  }

  _triggerDownload(content, filename) {
    const blob = new Blob([content], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  window.dashboardApp = new DashboardApp();
});
