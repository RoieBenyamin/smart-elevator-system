/**
 * PlaybackController & Exact Kinematic Interpolator for 60 FPS Web Animation.
 *
 * Computes exact trapezoidal/triangular continuous car position x(t), smooth
 * door-opening ratio [0..1], and passenger waiting/riding/exiting sets at any
 * simulation timestamp t without mutating simulator contract data.
 */

const KINEMATICS_EPS = 1e-6;
const EXIT_FADE_DURATION_S = 2.0;

/**
 * Sample exact continuous floor position inside a MOVING AnimationSegment.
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
    dCruise = 0;
    tCruise = 0;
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
 * Pre-index one simulation run for fast O(log N) 60 FPS frame queries.
 */
class SimulationTimeline {
  constructor(simPayload) {
    this.algorithm = simPayload.algorithm;
    this.building = simPayload.building;
    this.summary = simPayload.summary;
    this.outputRows = simPayload.output_rows || [];
    this.endTimeS = simPayload.summary.simulation_end_time_s || 0;

    // Group segments per elevator sorted by start_time_s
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

    // Build passenger lifecycles keyed by request_id for landing/cabin rendering
    const byReq = new Map();
    for (const row of this.outputRows) {
      let rec = byReq.get(row.request_id);
      if (!rec) {
        rec = {
          request_id: row.request_id,
          src: row.src,
          dst: row.dst,
          elevator_id: row.elevator_id,
          assign_t: null,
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
    // Link unfulfilled requests (R1) to their retry assignment timestamp (R1_retry1)
    for (const p of this.passengers) {
      if (p.pickup_t === null) {
        const retryRec = byReq.get(`${p.request_id}_retry1`);
        if (retryRec && retryRec.assign_t !== null) {
          p.retry_assign_t = retryRec.assign_t;
        }
      }
    }
  }

  /**
   * Compute full visual snapshot of every car, door, and passenger at timestamp t.
   * @param {number} timeS
   * @returns {object} Render snapshot
   */
  sampleAt(timeS) {
    const cars = [];
    for (const elev of this.building.elevators) {
      const segs = this.segmentsByElevator[elev.id] || [];
      let floorPos = elev.initial_floor;
      let status = "IDLE";
      let doorOpenRatio = 0;
      let persons = 0;
      let loadKg = 0;
      let activeSeg = null;

      for (let i = 0; i < segs.length; i++) {
        const s = segs[i];
        if (timeS >= s.start_time_s && timeS <= s.end_time_s) {
          activeSeg = s;
          break;
        }
        if (s.end_time_s < timeS) {
          floorPos = s.end_floor;
          persons = s.persons;
          loadKg = s.load_kg;
        }
      }

      if (activeSeg) {
        status = activeSeg.status;
        persons = activeSeg.persons;
        loadKg = activeSeg.load_kg;
        floorPos = interpolateSegmentPosition(activeSeg, elev, timeS);
        const dur = Math.max(KINEMATICS_EPS, activeSeg.end_time_s - activeSeg.start_time_s);
        const frac = Math.max(0, Math.min(1, (timeS - activeSeg.start_time_s) / dur));
        if (status === "DOOR_OPENING") {
          doorOpenRatio = frac;
        } else if (status === "BOARDING_ALIGHTING") {
          doorOpenRatio = 1;
        } else if (status === "DOOR_CLOSING") {
          doorOpenRatio = 1 - frac;
        }
      }

      cars.push({
        id: elev.id,
        spec: elev,
        floorPos,
        status,
        doorOpenRatio,
        persons,
        loadKg,
        ridingPassengers: [],
      });
    }

    const carMap = new Map(cars.map((c) => [c.id, c]));
    const waitingByFloor = new Map();
    const exitingByFloor = new Map();
    let completedCount = 0;
    let totalCompletedJourney = 0;

    for (const p of this.passengers) {
      if (p.assign_t === null || timeS < p.assign_t) continue;

      if (p.pickup_t === null) {
        // Unfulfilled original request replaced by a Section-9 retry:
        // keep passenger visible on landing until the retry request is assigned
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
        completedCount += 1;
        totalCompletedJourney += p.dropoff_t - p.assign_t;
        if (timeS - p.dropoff_t <= EXIT_FADE_DURATION_S) {
          if (!exitingByFloor.has(p.dst)) exitingByFloor.set(p.dst, []);
          exitingByFloor.get(p.dst).push({
            ...p,
            fade: 1 - (timeS - p.dropoff_t) / EXIT_FADE_DURATION_S,
          });
        }
      }
    }

    // Keep persons synchronized with ridingPassengers when idle between segments
    for (const car of cars) {
      car.persons = car.ridingPassengers.length;
    }

    return {
      timeS,
      cars,
      waitingByFloor,
      exitingByFloor,
      completedCount,
      liveAvgTotalS: completedCount > 0 ? totalCompletedJourney / completedCount : 0,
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

window.SimulationTimeline = SimulationTimeline;
window.PlaybackController = PlaybackController;
