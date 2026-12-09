/**
 * HiDPI 60 FPS HTML5 Canvas Building & Elevator Renderer.
 *
 * Carbon Graphite dark engineering theme — dynamically scales all building
 * floors cleanly inside the locked viewport container with crisp floor labels,
 * express skip shading, gliding elevator cabins, animated sliding double doors,
 * and high-contrast color-coded passenger badges.
 */

const CANVAS_THEME = {
  stageBg: "#0B0B0D",
  shaftBg: "#121215",
  shaftBorder: "#222226",
  guideCable: "#222226",
  floorGrid: "#1E1E22",
  lobbyFill: "rgba(245, 158, 11, 0.08)",
  lobbyLine: "rgba(245, 158, 11, 0.42)",
  lobbyLabel: "#F59E0B",
  floorLabel: "#71717A",
  skippedFill: "rgba(39, 39, 42, 0.55)",
  pillBg: "#1C1C21",
  pillBorder: "#2E2E34",
  pillText: "#FAFAFA",
  carBody: "#18181B",
  carDoor: "rgba(39, 39, 42, 0.90)",
  carBoarding: "#10B981",
  carMoving: "#34D399",
  carWarn: "#F59E0B",
  carFull: "#F43F5E",
  carIdle: "#52525B",
  badgeText: "#09090B",
  carCountText: "#FAFAFA",
  exitDot: "#34D399",
  overflowText: "#F59E0B",
};

const FLOOR_COLORS = [
  "#F59E0B", "#A78BFA", "#34D399", "#FB7185", "#FBBF24",
  "#C4B5FD", "#6EE7B7", "#FDA4AF", "#FB923C", "#E879F9",
];

const CANVAS_LAYOUT = {
  minWidth: 220,
  minHeight: 260,
  padTop: 30,
  padBottom: 10,
  labelColW: 42,
  waitingColMaxW: 104,
  waitingColMinW: 58,
  waitingColRatio: 0.23,
  exitColMaxW: 48,
  exitColMinW: 30,
  exitColRatio: 0.09,
  minShaftsW: 76,
  rightMargin: 8,
  loadWarnThreshold: 0.7,
  loadFullThreshold: 0.9,
  doorActiveThreshold: 0.05,
};

function destinationColor(dstFloor) {
  const idx = Math.abs(dstFloor * 7 + 3) % FLOOR_COLORS.length;
  return FLOOR_COLORS[idx];
}

class BuildingRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
  }

  _resizeIfNeeded() {
    const rect = this.canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const targetW = Math.max(CANVAS_LAYOUT.minWidth, Math.floor(rect.width));
    const targetH = Math.max(CANVAS_LAYOUT.minHeight, Math.floor(rect.height));
    if (
      this.canvas.width !== Math.floor(targetW * dpr) ||
      this.canvas.height !== Math.floor(targetH * dpr)
    ) {
      this.canvas.width = Math.floor(targetW * dpr);
      this.canvas.height = Math.floor(targetH * dpr);
    }
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { width: targetW, height: targetH };
  }

  clear() {
    const { width, height } = this._resizeIfNeeded();
    this.ctx.fillStyle = CANVAS_THEME.stageBg;
    this.ctx.fillRect(0, 0, width, height);
  }

  /**
   * Render a complete building frame at snapshot timeS.
   * @param {object} building - Building metadata & floor/elevator arrays
   * @param {object} snapshot - Output of SimulationTimeline.sampleAt(timeS)
   */
  render(building, snapshot) {
    const { width, height } = this._resizeIfNeeded();
    const ctx = this.ctx;

    ctx.fillStyle = CANVAS_THEME.stageBg;
    ctx.fillRect(0, 0, width, height);

    const minFloor = building.min_floor;
    const maxFloor = building.max_floor;
    const totalFloors = Math.max(1, maxFloor - minFloor + 1);
    const padTop = CANVAS_LAYOUT.padTop;
    const padBottom = CANVAS_LAYOUT.padBottom;
    const labelColW = CANVAS_LAYOUT.labelColW;
    const waitingColW = Math.min(
      CANVAS_LAYOUT.waitingColMaxW,
      Math.max(CANVAS_LAYOUT.waitingColMinW, width * CANVAS_LAYOUT.waitingColRatio)
    );
    const exitColW = Math.min(
      CANVAS_LAYOUT.exitColMaxW,
      Math.max(CANVAS_LAYOUT.exitColMinW, width * CANVAS_LAYOUT.exitColRatio)
    );
    const shaftsX = labelColW + waitingColW;
    const shaftsW = Math.max(
      CANVAS_LAYOUT.minShaftsW,
      width - shaftsX - exitColW - CANVAS_LAYOUT.rightMargin
    );

    const floorH = (height - padTop - padBottom) / totalFloors;
    const floorToY = (fl) => height - padBottom - (fl - minFloor + 1) * floorH;

    // Draw floor slabs, labels & lobby highlight
    const floorFontPx = Math.max(8, Math.min(11, Math.floor(floorH * 0.56)));
    const labelStride = floorH < 10 ? Math.ceil(11 / Math.max(1, floorH)) : 1;
    ctx.font = `600 ${floorFontPx}px "JetBrains Mono", monospace`;
    ctx.textBaseline = "middle";
    for (let fl = minFloor; fl <= maxFloor; fl++) {
      const y = floorToY(fl);
      const isLobby = building.lobby_floor === fl || (building.lobby_floor === null && fl === 0);

      if (isLobby) {
        ctx.fillStyle = CANVAS_THEME.lobbyFill;
        ctx.fillRect(0, y, width, floorH);
      }

      ctx.strokeStyle = isLobby ? CANVAS_THEME.lobbyLine : CANVAS_THEME.floorGrid;
      ctx.lineWidth = isLobby ? 1.5 : 1;
      ctx.beginPath();
      ctx.moveTo(0, y + floorH);
      ctx.lineTo(width, y + floorH);
      ctx.stroke();

      if (isLobby || fl === minFloor || fl === maxFloor || (fl - minFloor) % labelStride === 0) {
        ctx.fillStyle = isLobby ? CANVAS_THEME.lobbyLabel : CANVAS_THEME.floorLabel;
        ctx.textAlign = "right";
        const label = isLobby ? `L${fl}` : `F${fl}`;
        ctx.fillText(label, labelColW - 6, y + floorH * 0.5);
      }
    }

    // Draw elevator shafts & express skip indicators
    const carCount = building.elevators.length;
    const shaftSlotW = shaftsW / Math.max(1, carCount);
    const shaftPadX = Math.max(1, Math.min(10, shaftSlotW * 0.13));

    building.elevators.forEach((elev, idx) => {
      const sx = shaftsX + idx * shaftSlotW + shaftPadX;
      const sw = Math.max(8, shaftSlotW - shaftPadX * 2);
      const servedSet = new Set(elev.floors);

      // Shaft lane background & vertical rails
      ctx.fillStyle = CANVAS_THEME.shaftBg;
      ctx.fillRect(sx, padTop, sw, height - padTop - padBottom);
      ctx.strokeStyle = CANVAS_THEME.shaftBorder;
      ctx.lineWidth = 1;
      ctx.strokeRect(sx, padTop, sw, height - padTop - padBottom);

      // Center guide cable
      ctx.strokeStyle = CANVAS_THEME.guideCable;
      ctx.beginPath();
      ctx.moveTo(sx + sw * 0.5, padTop);
      ctx.lineTo(sx + sw * 0.5, height - padBottom);
      ctx.stroke();

      // Shaded skipped floors on express shafts
      for (let fl = minFloor; fl <= maxFloor; fl++) {
        if (!servedSet.has(fl)) {
          const fy = floorToY(fl);
          ctx.fillStyle = CANVAS_THEME.skippedFill;
          ctx.fillRect(sx + 1, fy + 1, sw - 2, Math.max(1, floorH - 2));
        }
      }

      // Crisp monochrome shaft header pill
      const pillW = Math.min(sw, 36);
      const pillX = sx + (sw - pillW) * 0.5;
      ctx.fillStyle = CANVAS_THEME.pillBg;
      this._roundRect(ctx, pillX, 6, pillW, 18, 4);
      ctx.fill();
      ctx.strokeStyle = CANVAS_THEME.pillBorder;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = CANVAS_THEME.pillText;
      ctx.font = '700 10px "JetBrains Mono", monospace';
      ctx.textAlign = "center";
      ctx.fillText(elev.id, sx + sw * 0.5, 15.5);
    });

    // Draw waiting passengers on landings (left of shafts)
    for (const [floor, paxList] of snapshot.waitingByFloor.entries()) {
      const yMid = floorToY(floor) + floorH * 0.5;
      const pillH = Math.max(9, Math.min(14, floorH * 0.74));
      const pillW = Math.max(16, Math.min(24, waitingColW / 4.2));
      const maxVisible = Math.max(1, Math.floor((waitingColW - 8) / (pillW + 3)));

      paxList.slice(0, maxVisible).forEach((p, idx) => {
        const px = shaftsX - 5 - (idx + 1) * (pillW + 3);
        const py = yMid - pillH * 0.5;
        ctx.fillStyle = destinationColor(p.dst);
        this._roundRect(ctx, px, py, pillW, pillH, 3.5);
        ctx.fill();

        ctx.fillStyle = CANVAS_THEME.badgeText;
        ctx.font = `700 ${Math.max(8, Math.min(10, Math.floor(pillH * 0.72)))}px "JetBrains Mono", monospace`;
        ctx.textAlign = "center";
        ctx.fillText(`${p.dst}`, px + pillW * 0.5, yMid + 0.5);
      });

      if (paxList.length > maxVisible) {
        ctx.fillStyle = CANVAS_THEME.overflowText;
        ctx.font = '700 9px "JetBrains Mono", monospace';
        ctx.textAlign = "left";
        ctx.fillText(`+${paxList.length - maxVisible}`, labelColW + 2, yMid);
      }
    }

    // Draw recently exited passengers fading out on right side
    for (const [floor, exitList] of snapshot.exitingByFloor.entries()) {
      const yMid = floorToY(floor) + floorH * 0.5;
      exitList.slice(0, 3).forEach((p, idx) => {
        const px = shaftsX + shaftsW + 7 + idx * 12;
        ctx.save();
        ctx.globalAlpha = Math.max(0.18, p.fade);
        ctx.fillStyle = CANVAS_THEME.exitDot;
        ctx.beginPath();
        ctx.arc(px, yMid, Math.max(3, Math.min(5, floorH * 0.25)), 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      });
    }

    // Draw gliding elevator cabins + sliding doors + onboard destination dots
    snapshot.cars.forEach((car, idx) => {
      const sx = shaftsX + idx * shaftSlotW + shaftPadX;
      const sw = Math.max(8, shaftSlotW - shaftPadX * 2);
      const carH = Math.max(12, floorH - 2);
      const carY = floorToY(car.floorPos) + (floorH - carH) * 0.5;
      const carX = sx + 2;
      const carW = Math.max(4, sw - 4);

      const paxRatio = car.persons / Math.max(1, car.spec.max_persons);
      const weightRatio = car.loadKg / Math.max(1, car.spec.max_weight_kg);
      const loadRatio = Math.max(paxRatio, weightRatio);
      let frameColor = CANVAS_THEME.carIdle;
      if (car.doorOpenRatio > CANVAS_LAYOUT.doorActiveThreshold) {
        frameColor = CANVAS_THEME.carBoarding;
      } else if (loadRatio >= CANVAS_LAYOUT.loadFullThreshold) {
        frameColor = CANVAS_THEME.carFull;
      } else if (loadRatio > CANVAS_LAYOUT.loadWarnThreshold) {
        frameColor = CANVAS_THEME.carWarn;
      } else if (car.status === "MOVING") {
        frameColor = CANVAS_THEME.carMoving;
      }

      ctx.fillStyle = CANVAS_THEME.carBody;
      this._roundRect(ctx, carX, carY, carW, carH, 4);
      ctx.fill();

      // Onboard passenger color dots
      if (car.ridingPassengers.length > 0) {
        const dotR = Math.max(2, Math.min(3.8, carH * 0.17));
        const cols = Math.max(2, Math.floor((carW - 6) / (dotR * 2.5)));
        car.ridingPassengers.slice(0, cols * 2).forEach((p, pIdx) => {
          const col = pIdx % cols;
          const row = Math.floor(pIdx / cols);
          const dx = carX + 4 + dotR + col * (dotR * 2.4);
          const dy = carY + carH - 3 - dotR - row * (dotR * 2.3);
          ctx.fillStyle = destinationColor(p.dst);
          ctx.beginPath();
          ctx.arc(dx, dy, dotR, 0, Math.PI * 2);
          ctx.fill();
        });
      }

      // Animated sliding double doors
      const closedFrac = 1 - car.doorOpenRatio;
      if (closedFrac > 0.01) {
        const panelW = (carW * 0.5) * closedFrac;
        ctx.fillStyle = CANVAS_THEME.carDoor;
        ctx.fillRect(carX + 1, carY + 1, Math.max(0, panelW - 1), carH - 2);
        ctx.fillRect(carX + carW - panelW, carY + 1, Math.max(0, panelW - 1), carH - 2);
      }

      // Crisp semantic cabin border with subtle glow when active
      ctx.save();
      ctx.strokeStyle = frameColor;
      ctx.lineWidth = car.doorOpenRatio > 0.05 ? 2 : 1.5;
      if (car.status !== "IDLE") {
        ctx.shadowColor = frameColor;
        ctx.shadowBlur = 6;
      }
      this._roundRect(ctx, carX, carY, carW, carH, 4);
      ctx.stroke();
      ctx.restore();

      // High-contrast passenger count centered on cabin
      if (car.persons > 0) {
        ctx.fillStyle = CANVAS_THEME.carCountText;
        ctx.font = `700 ${Math.max(8, Math.min(10, Math.floor(carH * 0.55)))}px "JetBrains Mono", monospace`;
        ctx.textAlign = "center";
        ctx.fillText(`${car.persons}`, carX + carW * 0.5, carY + carH * 0.52);
      }
    });
  }

  _roundRect(ctx, x, y, w, h, r) {
    const rad = Math.min(r, w * 0.5, h * 0.5);
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }
}

window.BuildingRenderer = BuildingRenderer;
