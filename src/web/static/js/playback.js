/**
 * PlaybackController & Exact Kinematic Interpolator for 60 FPS Web Animation.
 *
 * Computes exact trapezoidal/triangular continuous car position x(t) (including
 * C1-continuous mid-flight diverted legs with non-zero final speed), smooth
 * door-opening ratio [0..1], and passenger waiting/riding/exiting sets with
 * multi-retry chain handoff and progressive passenger-level KPIs.
 */

const KINEMATICS_EPS = 1e-6;
const EXIT_FADE_DURATION_S = 2.0;
const DIVERSION_ACCEL_FIT_TOL = 0.05;
const RETRY_ID_PATTERN = /^(.+?)_retry(\d+)$/;

/**
 * Sample exact continuous floor position inside a MOVING AnimationSegment.
 * Handles both full rest-ending legs (v_end == 0) and mid-flight diverted
 * partial legs (v_end > 0) without premature braking or visual jumps.
 *
 * @param {object} segment - AnimationSegment from backend
 * @param {object} elevSpec - Elevator static kinematic parameters
 * @param {number} timeS - Current playback clock timestamp
 * @returns {number} Continuous floor coordinate
 */
function interpolateSegmentPosition(segment, elevSpec, timeS) {
  if (segment.status !== "MOVING") {
    return segment.end_floor;
  }
  const delta = segment.end_floor - segment.start_floor;
  const distance = Math.abs(delta);
  if (distance <= KINEMATICS_EPS) {
    return segment.end_floor;
  }

  const elapsed = Math.max(0, timeS - segment.start_time_s);
  const segDuration = Math.max(KINEMATICS_EPS, segment.end_time_s - segment.start_time_s);
  if (elapsed >= segDuration) {
    return segment.end_floor;
  }

  const dir = delta > 0 ? 1 : -1;
  const vMax = elevSpec.max_speed_floors_per_s;
  const accel = elevSpec.acceleration_floors_per_s2;
  const v0 = Math.min(Math.abs(segment.initial_speed_floors_per_s || 0), vMax);
  const v1 = Math.min(Math.abs(segment.final_speed_floors_per_s || 0), vMax);

  // Mid-flight diverted partial segment (car still moving at v1 > 0 at segment end)
  if (v1 > KINEMATICS_EPS) {
    const tToMax = Math.max(0, (vMax - v0) / accel);
    const dToMax = v0 * tToMax + 0.5 * accel * tToMax * tToMax;
    const dPred =
      segDuration <= tToMax
        ? v0 * segDuration + 0.5 * accel * segDuration * segDuration
        : dToMax + vMax * (segDuration - tToMax);

    let traveled = 0;
    if (Math.abs(dPred - distance) <= DIVERSION_ACCEL_FIT_TOL) {
      traveled =
        elapsed <= tToMax
          ? v0 * elapsed + 0.5 * accel * elapsed * elapsed
          : dToMax + vMax * (elapsed - tToMax);
    } else {
      // C1-smooth cubic Hermite fallback for rare diversions during deceleration
      const u = elapsed / segDuration;
      const u2 = u * u;
      const u3 = u2 * u;
      const m0 = v0 * segDuration;
      const m1 = v1 * segDuration;
      traveled = (u3 - 2 * u2 + u) * m0 + (-2 * u3 + 3 * u2) * distance + (u3 - u2) * m1;
    }
    return segment.start_floor + dir * Math.max(0, Math.min(traveled, distance));
  }

  // Standard stop-ending leg (exact trapezoidal / triangular deceleration to rest)
  const dTrap = (2 * vMax * vMax - v0 * v0) / (2 * accel);
  let vPeak = vMax;
  let tAccel = 0;
  let dAccel = 0;
  let tCruise = 0;
  let dCruise = 0;

  if (distance >= dTrap - KINEMATICS_EPS) {
    vPeak = vMax;
    tAccel = Math.max(0, (vPeak - v0) / accel);
    dAccel = v0 * tAccel + 0.5 * accel * tAccel * tAccel;
    const tDecel = vPeak / accel;
    const dDecel = 0.5 * accel * tDecel * tDecel;
    dCruise = Math.max(0, distance - dAccel - dDecel);
    tCruise = dCruise / vPeak;
  } else {
    vPeak = Math.sqrt(Math.max(v0 * v0, accel * distance + 0.5 * v0 * v0));
    tAccel = Math.max(0, (vPeak - v0) / accel);
    dAccel = v0 * tAccel + 0.5 * accel * tAccel * tAccel;
  }

  let traveled = 0;
  if (elapsed <= tAccel) {
    traveled = v0 * elapsed + 0.5 * accel * elapsed * elapsed;
  } else if (elapsed <= tAccel + tCruise) {
    traveled = dAccel + vPeak * (elapsed - tAccel);
  } else {
    const dt = elapsed - (tAccel + tCruise);
    traveled = dAccel + dCruise + vPeak * dt - 0.5 * accel * dt * dt;
  }

  return segment.start_floor + dir * Math.min(traveled, distance);
}

/**
 * Binary-search sorted AnimationSegments for the active or last completed segment at timeS.
 * @param {Array<object>} segs - Sorted trace segments for one elevator
 * @param {number} timeS - Playback clock timestamp
 * @returns {{activeSeg: object|null, lastPastSeg: object|null}}
 */
function findSegmentAt(segs, timeS) {
  if (!segs || segs.length === 0) {
    return { activeSeg: null, lastPastSeg: null };
  }
  let lo = 0;
  let hi = segs.length - 1;
  let candidate = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (segs[mid].start_time_s <= timeS) {
      candidate = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  if (candidate < 0) {
    return { activeSeg: null, lastPastSeg: null };
  }
  // Handle zero-duration or overlapping boundary segments near candidate
  for (let i = candidate; i >= 0 && segs[i].start_time_s >= timeS - KINEMATICS_EPS; i--) {
    if (timeS >= segs[i].start_time_s && timeS <= segs[i].end_time_s) {
      return { activeSeg: segs[i], lastPastSeg: null };
    }
  }
  const seg = segs[candidate];
  if (timeS >= seg.start_time_s && timeS <= seg.end_time_s) {
    return { activeSeg: seg, lastPastSeg: null };
  }
  return { activeSeg: null, lastPastSeg: seg };
}

/**
 * Parse root passenger ID and 0-based retry index from a request_id.
 * @param {string} requestId
 * @returns {{rootId: string, retryNum: number}}
 */
function parseRetryChainId(requestId) {
  const match = RETRY_ID_PATTERN.exec(requestId);
  if (!match) {
    return { rootId: requestId, retryNum: 0 };
  }
  return { rootId: match[1], retryNum: parseInt(match[2], 10) };
}

/**
 * Pre-index one simulation run for fast O(log N) segment lookups and 60 FPS frame queries.
 */
class SimulationTimeline {
  constructor(simPayload) {
    this.algorithm = simPayload.algorithm;
    this.building = simPayload.building;
    this.summary = simPayload.summary;
    this.outputRows = simPayload.output_rows || [];
    this.endTimeS = simPayload.summary.simulation_end_time_s || 0;

    this.segmentsByElevator = {};
    this.elevatorSpecById = {};
    for (const elev of this.building.elevators) {
      this.segmentsByElevator[elev.id] = [];
      this.elevatorSpecById[elev.id] = elev;
    }
    for (const seg of simPayload.trace_segments || []) {
      if (this.segmentsByElevator[seg.elevator_id]) {
        this.segmentsByElevator[seg.elevator_id].push(seg);
      }
    }
    for (const id of Object.keys(this.segmentsByElevator)) {
      this.segmentsByElevator[id].sort((a, b) => a.start_time_s - b.start_time_s);
    }

    const byReq = new Map();
    for (const row of this.outputRows) {
      let rec = byReq.get(row.request_id);
      if (!rec) {
        const { rootId, retryNum } = parseRetryChainId(row.request_id);
        rec = {
          request_id: row.request_id,
          root_id: rootId,
          retry_num: retryNum,
          src: row.src,
          dst: row.dst,
          elevator_id: row.elevator_id,
          assign_t: null,
          root_assign_t: null,
          pickup_t: null,
          dropoff_t: null,
        };
        byReq.set(row.request_id, rec);
      }
      if (row.event === "ASSIGN") rec.assign_t = row.time_s;
      if (row.event === "PICKUP") rec.pickup_t = row.time_s;
      if (row.event === "DROPOFF") rec.dropoff_t = row.time_s;
    }

    this.passengers = Array.from(byReq.values());
    // Link arbitrary-length Section-9 retry chains (R1 -> R1_retry1 -> R1_retry2 -> ...)
    // and attach each passenger's original root_assign_t for exact KPI parity.
    for (const p of this.passengers) {
      const rootRec = byReq.get(p.root_id);
      p.root_assign_t =
        rootRec && rootRec.assign_t !== null ? rootRec.assign_t : p.assign_t;
      if (p.pickup_t === null) {
        const nextRetryId = `${p.root_id}_retry${p.retry_num + 1}`;
        const retryRec = byReq.get(nextRetryId);
        if (retryRec && retryRec.assign_t !== null) {
          p.retry_assign_t = retryRec.assign_t;
        }
      }
    }
  }

  /**
   * Compute full visual snapshot of every car, door, passenger, and live KPI at timestamp t.
   * @param {number} timeS
   * @returns {object} Render snapshot
   */
  sampleAt(timeS) {
    const cars = this.building.elevators.map((elev) => {
      const { activeSeg, lastPastSeg } = findSegmentAt(
        this.segmentsByElevator[elev.id],
        timeS
      );
      let floorPos = elev.initial_floor;
      let status = "IDLE";
      let doorOpenRatio = 0;
      let persons = 0;
      let loadKg = 0;

      if (activeSeg) {
        status = activeSeg.status;
        persons = activeSeg.persons;
        loadKg = activeSeg.load_kg;
        floorPos = interpolateSegmentPosition(activeSeg, elev, timeS);
        const dur = Math.max(KINEMATICS_EPS, activeSeg.end_time_s - activeSeg.start_time_s);
        const frac = Math.max(0, Math.min(1, (timeS - activeSeg.start_time_s) / dur));
        if (status === "DOOR_OPENING") doorOpenRatio = frac;
        else if (status === "BOARDING_ALIGHTING") doorOpenRatio = 1;
        else if (status === "DOOR_CLOSING") doorOpenRatio = 1 - frac;
      } else if (lastPastSeg) {
        floorPos = lastPastSeg.end_floor;
        persons = lastPastSeg.persons;
        loadKg = lastPastSeg.load_kg;
      }

      return {
        id: elev.id,
        spec: elev,
        floorPos,
        status,
        doorOpenRatio,
        persons,
        loadKg,
        ridingPassengers: [],
      };
    });

    const carMap = new Map(cars.map((c) => [c.id, c]));
    const waitingByFloor = new Map();
    const exitingByFloor = new Map();
    let completedCount = 0;
    let totalCompletedJourney = 0;
    let totalCompletedWait = 0;
    let totalCompletedRide = 0;
    let liveRetriesCount = 0;

    for (const p of this.passengers) {
      if (p.assign_t === null || timeS < p.assign_t) continue;
      if (p.retry_num > 0) liveRetriesCount += 1;

      if (p.pickup_t === null) {
        if (p.retry_assign_t === undefined || timeS < p.retry_assign_t) {
          if (!waitingByFloor.has(p.src)) waitingByFloor.set(p.src, []);
          waitingByFloor.get(p.src).push(p);
        }
        continue;
      }

      if (timeS < p.pickup_t) {
        if (!waitingByFloor.has(p.src)) waitingByFloor.set(p.src, []);
        waitingByFloor.get(p.src).push(p);
      } else if (p.dropoff_t === null || timeS < p.dropoff_t) {
        const car = carMap.get(p.elevator_id);
        if (car) car.ridingPassengers.push(p);
      } else {
        const originAssign = p.root_assign_t !== null ? p.root_assign_t : p.assign_t;
        completedCount += 1;
        totalCompletedJourney += p.dropoff_t - originAssign;
        totalCompletedWait += p.pickup_t - originAssign;
        totalCompletedRide += p.dropoff_t - p.pickup_t;
        if (timeS - p.dropoff_t <= EXIT_FADE_DURATION_S) {
          if (!exitingByFloor.has(p.dst)) exitingByFloor.set(p.dst, []);
          exitingByFloor.get(p.dst).push({
            ...p,
            fade: 1 - (timeS - p.dropoff_t) / EXIT_FADE_DURATION_S,
          });
        }
      }
    }

    for (const car of cars) {
      car.persons = car.ridingPassengers.length;
    }

    return {
      timeS,
      cars,
      waitingByFloor,
      exitingByFloor,
      completedCount,
      liveRetriesCount,
      liveAvgTotalS: completedCount > 0 ? totalCompletedJourney / completedCount : 0,
      liveAvgWaitS: completedCount > 0 ? totalCompletedWait / completedCount : 0,
      liveAvgRideS: completedCount > 0 ? totalCompletedRide / completedCount : 0,
    };
  }
}

/**
 * 60 FPS requestAnimationFrame playback engine driving single or synchronized race views.
 */
class PlaybackController {
  constructor(onFrame) {
    this.onFrame = onFrame;
    this.currentTimeS = 0;
    this.durationS = 0;
    this.speed = 4.0;
    this.playing = false;
    this._rafId = null;
    this._lastWallMs = null;
  }

  setDuration(durationS) {
    this.durationS = Math.max(0, durationS);
    this.currentTimeS = Math.min(this.currentTimeS, this.durationS);
    this.onFrame(this.currentTimeS);
  }

  setSpeed(speed) {
    this.speed = Math.max(0.5, Math.min(20, speed));
  }

  seek(timeS) {
    this.currentTimeS = Math.max(0, Math.min(this.durationS, timeS));
    this.onFrame(this.currentTimeS);
  }

  play() {
    if (this.durationS <= 0) return;
    if (this.currentTimeS >= this.durationS) {
      this.currentTimeS = 0;
    }
    this.playing = true;
    this._lastWallMs = performance.now();
    const tick = (nowMs) => {
      if (!this.playing) return;
      const dtWall = Math.min(0.1, Math.max(0, (nowMs - this._lastWallMs) / 1000));
      this._lastWallMs = nowMs;
      this.currentTimeS += dtWall * this.speed;
      if (this.currentTimeS >= this.durationS) {
        this.currentTimeS = this.durationS;
        this.playing = false;
        this.onFrame(this.currentTimeS);
        return;
      }
      this.onFrame(this.currentTimeS);
      this._rafId = requestAnimationFrame(tick);
    };
    this._rafId = requestAnimationFrame(tick);
  }

  pause() {
    this.playing = false;
    if (this._rafId !== null) {
      cancelAnimationFrame(this._rafId);
      this._rafId = null;
    }
    this.onFrame(this.currentTimeS);
  }

  toggle() {
    if (this.playing) this.pause();
    else this.play();
  }
}

/**
 * LiveStreamInterpolator smoothly interpolates 25 Hz server WebSocket frames
 * to 60 FPS canvas frames without ever pre-computing future simulation events.
 */
class LiveStreamInterpolator {
  constructor(building) {
    this.building = building;
    this.elevatorSpecById = {};
    for (const elev of building.elevators || []) {
      this.elevatorSpecById[elev.id] = elev;
    }
    this.latestFrame = null;
    this.receivedWallMs = performance.now();
    this.paused = false;
    this.speed = 1.0;
    this.finished = false;
  }

  ingestFrame(frame, paused, speed) {
    this.latestFrame = frame;
    this.receivedWallMs = performance.now();
    this.paused = Boolean(paused);
    this.speed = Math.max(0.5, Math.min(20, Number(speed) || 1.0));
    this.finished = Boolean(frame && frame.finished);
  }

  sampleLive(nowMs = performance.now()) {
    if (!this.latestFrame) {
      return this.buildIdleSnapshot();
    }
    const frame = this.latestFrame;
    const dtWall = this.paused || this.finished
      ? 0
      : Math.min(0.08, Math.max(0, (nowMs - this.receivedWallMs) / 1000));
    const dtSim = dtWall * this.speed;
    const simTimeS = frame.sim_time_s + dtSim;

    const cars = (frame.cars || []).map((c) => {
      const spec = this.elevatorSpecById[c.id] || {
        id: c.id,
        floors: this.building.floors,
        max_persons: 1,
        max_weight_kg: 1000,
        door_open_s: 2.0,
        door_close_s: 2.0,
      };
      let floorPos = c.floor_pos;
      if (c.status === "MOVING" && Math.abs(c.velocity || 0) > KINEMATICS_EPS) {
        let projected = floorPos + c.velocity * dtSim;
        if (Array.isArray(c.queue) && c.queue.length > 0) {
          const target = c.queue[0];
          projected = c.velocity > 0 ? Math.min(projected, target) : Math.max(projected, target);
        }
        floorPos = Math.max(this.building.min_floor, Math.min(this.building.max_floor, projected));
      }

      let doorOpenRatio = c.door_open_ratio || 0;
      if (c.status === "DOOR_OPENING" && spec.door_open_s > KINEMATICS_EPS) {
        doorOpenRatio = Math.min(1, doorOpenRatio + dtSim / spec.door_open_s);
      } else if (c.status === "DOOR_CLOSING" && spec.door_close_s > KINEMATICS_EPS) {
        doorOpenRatio = Math.max(0, doorOpenRatio - dtSim / spec.door_close_s);
      } else if (c.status === "BOARDING_ALIGHTING") {
        doorOpenRatio = 1;
      }

      return {
        id: c.id,
        spec,
        floorPos,
        status: c.status,
        doorOpenRatio,
        persons: c.persons || 0,
        loadKg: c.load_kg || 0,
        ridingPassengers: c.riding_passengers || [],
      };
    });

    const waitingByFloor = new Map();
    for (const [flStr, list] of Object.entries(frame.waiting_by_floor || {})) {
      waitingByFloor.set(parseInt(flStr, 10), list);
    }
    const exitingByFloor = new Map();
    for (const [flStr, list] of Object.entries(frame.exiting_by_floor || {})) {
      exitingByFloor.set(parseInt(flStr, 10), list);
    }

    return {
      timeS: simTimeS,
      cars,
      waitingByFloor,
      exitingByFloor,
      kpis: frame.kpis || null,
    };
  }

  buildIdleSnapshot() {
    const cars = (this.building.elevators || []).map((elev) => ({
      id: elev.id,
      spec: elev,
      floorPos: elev.initial_floor,
      status: "IDLE",
      doorOpenRatio: 0,
      persons: 0,
      loadKg: 0,
      ridingPassengers: [],
    }));
    return {
      timeS: 0,
      cars,
      waitingByFloor: new Map(),
      exitingByFloor: new Map(),
      kpis: null,
    };
  }
}

window.SimulationTimeline = SimulationTimeline;
window.PlaybackController = PlaybackController;
window.LiveStreamInterpolator = LiveStreamInterpolator;
