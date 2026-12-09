/**
 * Main Dashboard Application Controller for Single Simulation & Synchronized Algorithm Race.
 *
 * Uses strictly container-local progressive event-log scrolling (NEVER scrollIntoView)
 * and in-place DOM updates during 60 FPS playback so manual scrolling is never hijacked.
 */

const RACE_ALGORITHMS = ["fcfs", "scan", "smart_dd"];
const LOG_NEAR_BOTTOM_PX = 24;

const ALGO_LABELS = {
  fcfs: "FCFS (First Come, First Served)",
  scan: "SCAN (One-Way Sweep)",
  smart_dd: "Smart Destination Dispatch (DD)",
  esp32: "ESP32 Remote (WiFi HTTP)",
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
    this.activeRequests = [];
    this.activeRequestsCsv = "";
    this.singleResult = null;
    this.singleTimeline = null;
    this.raceTimelines = {};
    this.raceResult = null;

    // Progressive Event Log state (container-only scroll, respects user scroll)
    this.allOutputRows = [];
    this.renderedLogCount = 0;
    this.userScrolledUp = false;
    this._meterElements = new Map();
    this._activeSimAbort = null;
    this._lastSingleKpiKey = "";

    this.singleRenderer = new BuildingRenderer(document.getElementById("single-canvas"));
    this.raceRenderers = {
      fcfs: new BuildingRenderer(document.getElementById("race-canvas-fcfs")),
      scan: new BuildingRenderer(document.getElementById("race-canvas-scan")),
      smart_dd: new BuildingRenderer(document.getElementById("race-canvas-smart_dd")),
    };

    this.playback = new PlaybackController((timeS) => this.renderFrame(timeS));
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

    this.elBtnPlayPause = document.getElementById("btn-play-pause");
    this.elIconPlay = document.getElementById("icon-play");
    this.elIconPause = document.getElementById("icon-pause");
    this.elLabelPlayPause = document.getElementById("label-play-pause");
    this.elBtnRestart = document.getElementById("btn-restart");
    this.elBtnStepBack = document.getElementById("btn-step-back");
    this.elBtnStepFwd = document.getElementById("btn-step-fwd");
    this.elScrubber = document.getElementById("timeline-scrubber");
    this.elTimeCurrent = document.getElementById("time-current");
    this.elTimeTotal = document.getElementById("time-total");
    this.elSpeedSlider = document.getElementById("speed-slider");
    this.elSpeedDisplay = document.getElementById("speed-display");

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
    document.getElementById("btn-run-single").addEventListener("click", () => this.runSingleSimulation());
    document.getElementById("btn-run-race").addEventListener("click", () => this.runAlgorithmRace());
    this.elBtnDownloadReqs.addEventListener("click", () => this.downloadRequestsCsv());
    this.elBtnDownloadOut.addEventListener("click", () => this.downloadOutputCsv());

    this.elBtnPlayPause.addEventListener("click", () => {
      this.playback.toggle();
      this._updatePlayButton();
    });
    this.elBtnRestart.addEventListener("click", () => {
      this.playback.pause();
      this.playback.seek(0);
      this._updatePlayButton();
    });
    this.elBtnStepBack.addEventListener("click", () => {
      this.playback.pause();
      this.playback.seek(this.playback.currentTimeS - 2.0);
      this._updatePlayButton();
    });
    this.elBtnStepFwd.addEventListener("click", () => {
      this.playback.pause();
      this.playback.seek(this.playback.currentTimeS + 2.0);
      this._updatePlayButton();
    });

    this.elScrubber.addEventListener("input", () => {
      this.playback.pause();
      this.playback.seek(parseFloat(this.elScrubber.value));
      this._updatePlayButton();
    });

    this.elSpeedSlider.addEventListener("input", () => {
      const sp = parseFloat(this.elSpeedSlider.value);
      this.elSpeedDisplay.textContent = `${sp.toFixed(1)}x`;
      this.playback.setSpeed(sp);
    });

    // Track manual user scroll inside the Event Log container only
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

    window.addEventListener("resize", () => this.renderFrame(this.playback.currentTimeS));
  }

  async _parseJsonSafe(resp) {
    try {
      return await resp.json();
    } catch (_err) {
      return { detail: `HTTP ${resp.status} ${resp.statusText || "Request failed"}` };
    }
  }

  _beginRunAbortScope() {
    if (this._activeSimAbort) {
      this._activeSimAbort.abort();
    }
    this._activeSimAbort = new AbortController();
    return this._activeSimAbort.signal;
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
        await this.runSingleSimulation();
      }
      this._setStatus("Ready", false);
    } catch (err) {
      this._showError(`Failed to initialize app: ${err.message}`);
      this._setStatus("Error", false);
    }
  }

  switchMode(mode) {
    this.mode = mode;
    const isRace = mode === "race";
    this.elBtnModeSingle.classList.toggle("active", !isRace);
    this.elBtnModeSingle.setAttribute("aria-selected", String(!isRace));
    this.elBtnModeRace.classList.toggle("active", isRace);
    this.elBtnModeRace.setAttribute("aria-selected", String(isRace));
    this.elSingleView.classList.toggle("hidden", isRace);
    this.elRaceView.classList.toggle("hidden", !isRace);

    if (isRace && !this.raceResult && this.activeRequests.length > 0) {
      this.runAlgorithmRace();
    } else {
      const targetDur = isRace
        ? (this.raceResult ? this.raceResult.max_end_time_s : 0)
        : (this.singleTimeline ? this.singleTimeline.endTimeS : 0);
      this.playback.pause();
      this.playback.setDuration(targetDur);
      this._syncTransportControls(targetDur);
      if (this.elBtnDownloadOut) {
        this.elBtnDownloadOut.disabled = isRace || !this.singleResult;
      }
      this.renderFrame(this.playback.currentTimeS);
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

  _invalidateSimulationResults() {
    if (this._activeSimAbort) {
      this._activeSimAbort.abort();
      this._activeSimAbort = null;
    }
    this.singleResult = null;
    this.singleTimeline = null;
    this.raceResult = null;
    this.raceTimelines = {};
    this._lastRaceKpiText = {};
    this._lastSingleKpiKey = "";

    if (this.playback) {
      this.playback.pause();
      this.playback.currentTimeS = 0;
      this.playback.setDuration(0);
    }
    if (this.elScrubber) {
      this._syncTransportControls(0);
      this.elTimeCurrent.textContent = "0.00s";
    }
    if (this.elBtnDownloadOut) {
      this.elBtnDownloadOut.disabled = true;
    }
    if (this.elKpiTotal) {
      this.elKpiTotal.textContent = "—";
      this.elKpiWait.textContent = "—";
      this.elKpiRide.textContent = "—";
      this.elKpiCompleted.textContent = "0 / 0";
      this.elKpiRetriesSub.textContent = "0 retries";
    }
    if (this.elMeters) {
      this.elMeters.textContent = "";
      this._meterElements.clear();
    }
    if (this.elEventLog) {
      this._resetEventLog([]);
    }
    if (this.elRaceLeaderboard) {
      this.elRaceLeaderboard.textContent = "";
    }
    if (this.elRaceWinnerPill) {
      this.elRaceWinnerPill.textContent = "Run Race to Compare";
    }
    if (this.singleRenderer) {
      this.singleRenderer.clear();
    }
    for (const alg of RACE_ALGORITHMS) {
      if (this.raceRenderers && this.raceRenderers[alg]) {
        this.raceRenderers[alg].clear();
      }
    }
  }

  _applyConfig(config) {
    this._invalidateSimulationResults();
    this.activeConfig = config;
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
    if (this.mode === "race") await this.runAlgorithmRace();
    else await this.runSingleSimulation();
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
      this._invalidateSimulationResults();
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
      this._invalidateSimulationResults();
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

  async runSingleSimulation() {
    if (!this.activeConfig) return;
    if (this.activeRequests.length === 0) {
      this._showError("Generate or upload requests.csv before running a simulation.");
      return;
    }
    this._clearError();
    this.mode = "single";
    this.elBtnModeSingle.classList.add("active");
    this.elBtnModeSingle.setAttribute("aria-selected", "true");
    this.elBtnModeRace.classList.remove("active");
    this.elBtnModeRace.setAttribute("aria-selected", "false");
    this.elSingleView.classList.remove("hidden");
    this.elRaceView.classList.add("hidden");

    this.playback.pause();
    const signal = this._beginRunAbortScope();
    this._setStatus("Simulating…", true);
    try {
      const algorithm = this.elAlgoSelect.value;
      const payload = {
        config: this.activeConfig,
        requests: this.activeRequests,
        algorithm,
        esp32_url: algorithm === "esp32" ? this.elEsp32Url.value.trim() : null,
      };
      const resp = await fetch("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal,
      });
      const data = await this._parseJsonSafe(resp);
      if (!resp.ok) {
        this._showError(data.detail || "Simulation failed");
        return;
      }

      this.singleResult = data;
      this.singleTimeline = new SimulationTimeline(data);
      this._lastSingleKpiKey = "";
      this.elSingleTitle.textContent =
        `${data.building.name} — ${ALGO_LABELS[data.algorithm] || data.algorithm}`;
      this._initElevatorMeters(data.building.elevators);
      this._resetEventLog(data.output_rows);
      this.elBtnDownloadOut.disabled = false;

      this.playback.setDuration(this.singleTimeline.endTimeS);
      this.playback.seek(0);
      this._syncTransportControls(this.singleTimeline.endTimeS);
      this.playback.play();
      this._updatePlayButton();
    } catch (err) {
      if (err.name !== "AbortError") {
        this._showError(`Simulation error: ${err.message}`);
      }
    } finally {
      this._setStatus("Ready", false);
    }
  }

  async runAlgorithmRace() {
    if (!this.activeConfig) return;
    if (this.activeRequests.length === 0) {
      this._showError("Generate or upload requests.csv before starting a race.");
      return;
    }
    this._clearError();
    this.mode = "race";
    this.elBtnModeSingle.classList.remove("active");
    this.elBtnModeSingle.setAttribute("aria-selected", "false");
    this.elBtnModeRace.classList.add("active");
    this.elBtnModeRace.setAttribute("aria-selected", "true");
    this.elSingleView.classList.add("hidden");
    this.elRaceView.classList.remove("hidden");

    this.playback.pause();
    const signal = this._beginRunAbortScope();
    if (this.elBtnDownloadOut) {
      this.elBtnDownloadOut.disabled = true;
    }
    this._setStatus("Racing FCFS vs SCAN vs Smart DD…", true);
    try {
      const resp = await fetch("/api/race", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          config: this.activeConfig,
          requests: this.activeRequests,
          algorithms: RACE_ALGORITHMS,
        }),
        signal,
      });
      const data = await this._parseJsonSafe(resp);
      if (!resp.ok) {
        this._showError(data.detail || "Race failed");
        return;
      }

      this.raceResult = data;
      this.raceTimelines = {};
      for (const alg of data.algorithms) {
        this.raceTimelines[alg] = new SimulationTimeline(data.runs[alg]);
      }
      this._populateLeaderboard(data.leaderboard);

      this.playback.setDuration(data.max_end_time_s);
      this.playback.seek(0);
      this._syncTransportControls(data.max_end_time_s);
      this.playback.play();
      this._updatePlayButton();
    } catch (err) {
      if (err.name !== "AbortError") {
        this._showError(`Algorithm Race error: ${err.message}`);
      }
    } finally {
      this._setStatus("Ready", false);
    }
  }

  _syncTransportControls(durationS) {
    const enabled = durationS > 0;
    this.elBtnPlayPause.disabled = !enabled;
    this.elBtnRestart.disabled = !enabled;
    this.elBtnStepBack.disabled = !enabled;
    this.elBtnStepFwd.disabled = !enabled;
    this.elScrubber.disabled = !enabled;
    this.elScrubber.max = String(durationS);
    this.elTimeTotal.textContent = `/ ${durationS.toFixed(2)}s`;
    this._updatePlayButton();
  }

  _updatePlayButton() {
    const isPlaying = this.playback.playing;
    this.elIconPlay.classList.toggle("hidden", isPlaying);
    this.elIconPause.classList.toggle("hidden", !isPlaying);
    this.elLabelPlayPause.textContent = isPlaying ? "Pause" : "Play";
  }

  _updateSingleLiveKpis(snap, summary) {
    const key = `${snap.completedCount}|${snap.liveRetriesCount}|${snap.liveAvgTotalS.toFixed(2)}`;
    if (this._lastSingleKpiKey === key) return;
    this._lastSingleKpiKey = key;

    if (snap.completedCount === 0) {
      this.elKpiTotal.textContent = "—";
      this.elKpiWait.textContent = "—";
      this.elKpiRide.textContent = "—";
    } else {
      this.elKpiTotal.textContent = `${snap.liveAvgTotalS.toFixed(2)}s`;
      this.elKpiWait.textContent = `${snap.liveAvgWaitS.toFixed(2)}s`;
      this.elKpiRide.textContent = `${snap.liveAvgRideS.toFixed(2)}s`;
    }
    this.elKpiCompleted.textContent =
      `${snap.completedCount} / ${summary.total_requests}`;
    const retryWord = snap.liveRetriesCount === 1 ? "retry" : "retries";
    this.elKpiRetriesSub.textContent = `${snap.liveRetriesCount} ${retryWord}`;
  }

  /**
   * Build elevator load meter DOM nodes once per simulation for zero-reflow 60 FPS updates.
   */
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
      const meta = ELEVATOR_STATE_META[car.status] || {
        label: car.status,
        cls: "state-idle",
      };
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

  _resetEventLog(rows) {
    this.allOutputRows = [...rows].sort((a, b) => a.time_s - b.time_s);
    this.renderedLogCount = 0;
    this.userScrolledUp = false;
    this.elEventLog.innerHTML = "";
    this.elBtnJumpLatest.classList.add("hidden");
    this.elLogCount.textContent = `0 / ${this.allOutputRows.length}`;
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

  /**
   * Append newly reached events to the Event Log container.
   * Only scrolls logEl internally when new events arrive AND user is near bottom.
   */
  _syncEventLog(timeS) {
    const total = this.allOutputRows.length;
    if (total === 0) return;

    // Count how many events have occurred up to timeS
    let targetCount = 0;
    while (
      targetCount < total &&
      this.allOutputRows[targetCount].time_s <= timeS + 0.001
    ) {
      targetCount++;
    }

    // If user scrubbed backward, rebuild cleanly up to targetCount
    if (targetCount < this.renderedLogCount) {
      this.elEventLog.textContent = "";
      this.renderedLogCount = 0;
      this.elLogCount.textContent = `0 / ${total}`;
    }

    if (targetCount > this.renderedLogCount) {
      const frag = document.createDocumentFragment();
      for (let i = this.renderedLogCount; i < targetCount; i++) {
        frag.appendChild(this._createLogRowElement(this.allOutputRows[i]));
      }
      this.elEventLog.appendChild(frag);
      this.renderedLogCount = targetCount;
      this.elLogCount.textContent = `${targetCount} / ${total}`;

      // Highlight latest event only
      const prevActive = this.elEventLog.querySelector(".log-row.active-event");
      if (prevActive) prevActive.classList.remove("active-event");
      if (this.elEventLog.lastElementChild) {
        this.elEventLog.lastElementChild.classList.add("active-event");
      }

      // Container-only auto-scroll ONLY when user has not scrolled up
      if (!this.userScrolledUp) {
        this.elEventLog.scrollTop = this.elEventLog.scrollHeight;
      }
    }
  }

  _populateLeaderboard(leaderboard) {
    const fcfsEntry = leaderboard.find((x) => x.algorithm === "fcfs");
    const fcfsBase = fcfsEntry ? fcfsEntry.avg_total_time_s : 0;
    this.elRaceLeaderboard.textContent = "";

    leaderboard.forEach((row, idx) => {
      const tr = document.createElement("tr");
      if (idx === 0) tr.className = "winner-row";
      let vsFcfs = "Baseline";
      let gainClass = "";
      if (row.algorithm !== "fcfs" && fcfsBase > 0) {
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

      addCell(`#${idx + 1}`);
      addCell(ALGO_LABELS[row.algorithm] || row.algorithm);
      addCell(`${row.avg_total_time_s.toFixed(2)}s`, "", true);
      addCell(`${row.avg_waiting_time_s.toFixed(2)}s`);
      addCell(`${row.avg_ride_time_s.toFixed(2)}s`);
      addCell(`${row.p95_total_time_s.toFixed(2)}s`);
      addCell(String(row.overflow_requeues));
      addCell(vsFcfs, gainClass);
      this.elRaceLeaderboard.appendChild(tr);
    });

    if (leaderboard.length > 0) {
      const winner = leaderboard[0];
      this.elRaceWinnerPill.textContent =
        `Winner: ${ALGO_LABELS[winner.algorithm] || winner.algorithm} (${winner.avg_total_time_s.toFixed(2)}s)`;
    }
  }

  renderFrame(timeS) {
    this.elTimeCurrent.textContent = `${timeS.toFixed(2)}s`;
    this.elScrubber.value = String(timeS);
    this._updatePlayButton();

    if (this.mode === "single" && this.singleTimeline) {
      const snap = this.singleTimeline.sampleAt(timeS);
      this.singleRenderer.render(this.singleTimeline.building, snap);
      this._updateSingleLiveKpis(snap, this.singleTimeline.summary);
      this._updateElevatorMeters(snap.cars);
      this._syncEventLog(timeS);
    } else if (this.mode === "race" && this.raceResult) {
      for (const alg of RACE_ALGORITHMS) {
        const tl = this.raceTimelines[alg];
        const renderer = this.raceRenderers[alg];
        if (!tl || !renderer) continue;
        const snap = tl.sampleAt(timeS);
        renderer.render(tl.building, snap);
        const kpiEl = document.getElementById(`race-kpi-${alg}`);
        if (kpiEl) {
          const key = `${snap.completedCount}/${tl.summary.total_requests}|${snap.liveAvgTotalS.toFixed(1)}`;
          if (!this._lastRaceKpiText) this._lastRaceKpiText = {};
          if (this._lastRaceKpiText[alg] !== key) {
            this._lastRaceKpiText[alg] = key;
            kpiEl.textContent = "";
            const line1 = document.createTextNode(
              `${snap.completedCount}/${tl.summary.total_requests} done`
            );
            const br = document.createElement("br");
            const small = document.createElement("small");
            small.textContent = `${snap.liveAvgTotalS.toFixed(1)}s avg`;
            kpiEl.append(line1, br, small);
          }
        }
      }
    }
  }

  downloadRequestsCsv() {
    if (!this.activeRequestsCsv) return;
    this._triggerDownload(this.activeRequestsCsv, "requests.csv");
  }

  async downloadOutputCsv() {
    if (!this.singleResult) return;
    try {
      const resp = await fetch("/api/export-csv", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ output_rows: this.singleResult.output_rows }),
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
