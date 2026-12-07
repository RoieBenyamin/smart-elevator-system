/**
 * HiDPI 60 FPS HTML5 Canvas Building & Elevator Renderer.
 *
 * Draws building floor slabs, express skip shading, gliding elevator cars with
 * sliding double doors, load meters, and color-coded passenger destination pills.
 */

const FLOOR_COLORS = [
  "#38bdf8", "#34d399", "#fbbf24", "#f472b6", "#a78bfa",
  "#fb923c", "#2dd4bf", "#60a5fa", "#f87171", "#c084fc",
];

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
    const targetW = Math.max(240, Math.floor(rect.width));
    const targetH = Math.max(360, Math.floor(rect.height));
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

  /**
   * Render a complete building frame at snapshot timeS.
   * @param {object} building - Building metadata & floor/elevator arrays
   * @param {object} snapshot - Output of SimulationTimeline.sampleAt(timeS)
   */
  render(building, snapshot) {
    const { width, height } = this._resizeIfNeeded();
    const ctx = this.ctx;

    // Clear dark architectural backdrop
    ctx.fillStyle = "#09101d";
    ctx.fillRect(0, 0, width, height);

    const minFloor = building.min_floor;
    const maxFloor = building.max_floor;
    const totalFloors = Math.max(1, maxFloor - minFloor + 1);
    const padTop = 32;
    const padBottom = 18;
    const labelColW = 46;
    const waitingColW = Math.min(110, Math.max(66, width * 0.24));
    const exitColW = Math.min(54, Math.max(36, width * 0.1));
    const shaftsX = labelColW + waitingColW;
    const shaftsW = Math.max(80, width - shaftsX - exitColW - 10);

    const floorH = (height - padTop - padBottom) / totalFloors;
    const floorToY = (fl) => height - padBottom - (fl - minFloor + 1) * floorH;

    // Draw floor lines, labels & lobby accent
    ctx.font = `${Math.max(9, Math.min(11, floorH * 0.55))}px "JetBrains Mono", monospace`;
    ctx.textBaseline = "middle";
    for (let fl = minFloor; fl <= maxFloor; fl++) {
      const y = floorToY(fl);
      const isLobby = building.lobby_floor === fl || (building.lobby_floor === null && fl === 0);

      if (isLobby) {
        ctx.fillStyle = "rgba(245, 158, 11, 0.08)";
        ctx.fillRect(0, y, width, floorH);
      }

      ctx.strokeStyle = isLobby ? "rgba(245, 158, 11, 0.45)" : "rgba(148, 163, 184, 0.14)";
      ctx.lineWidth = isLobby ? 1.5 : 1;
      ctx.beginPath();
      ctx.moveTo(0, y + floorH);
      ctx.lineTo(width, y + floorH);
      ctx.stroke();

      ctx.fillStyle = isLobby ? "#fbbf24" : "#64748b";
      ctx.textAlign = "right";
      const label = isLobby ? `L${fl}` : `F${fl}`;
      ctx.fillText(label, labelColW - 8, y + floorH * 0.5);
    }

    // Draw elevator shafts & express skip indicators
    const carCount = building.elevators.length;
    const shaftSlotW = shaftsW / Math.max(1, carCount);
    const shaftPadX = Math.max(4, Math.min(12, shaftSlotW * 0.14));

    building.elevators.forEach((elev, idx) => {
      const sx = shaftsX + idx * shaftSlotW + shaftPadX;
      const sw = Math.max(24, shaftSlotW - shaftPadX * 2);
      const servedSet = new Set(elev.floors);

      // Shaft background
      ctx.fillStyle = "rgba(15, 23, 42, 0.85)";
      ctx.fillRect(sx, padTop, sw, height - padTop - padBottom);
      ctx.strokeStyle = "#1e293b";
      ctx.lineWidth = 1;
      ctx.strokeRect(sx, padTop, sw, height - padTop - padBottom);

      // Shaft guide cable
      ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
      ctx.beginPath();
      ctx.moveTo(sx + sw * 0.5, padTop);
      ctx.lineTo(sx + sw * 0.5, height - padBottom);
      ctx.stroke();

      // Highlight skipped floors in express shafts
      for (let fl = minFloor; fl <= maxFloor; fl++) {
        if (!servedSet.has(fl)) {
          const fy = floorToY(fl);
          ctx.fillStyle = "rgba(51, 65, 85, 0.32)";
          ctx.fillRect(sx + 1, fy + 1, sw - 2, floorH - 2);
        }
      }

      // Shaft top header label
      ctx.fillStyle = "#cbd5e1";
      ctx.font = 'bold 11px "JetBrains Mono", monospace';
      ctx.textAlign = "center";
      ctx.fillText(elev.id, sx + sw * 0.5, padTop - 13);
    });

    // Draw waiting passengers on landings (left of shafts)
    for (const [floor, paxList] of snapshot.waitingByFloor.entries()) {
      const yMid = floorToY(floor) + floorH * 0.5;
      const pillH = Math.max(10, Math.min(15, floorH * 0.72));
      const pillW = Math.max(18, Math.min(26, waitingColW / 4.2));
      const maxVisible = Math.max(1, Math.floor((waitingColW - 8) / (pillW + 3)));

      paxList.slice(0, maxVisible).forEach((p, idx) => {
        const px = shaftsX - 6 - (idx + 1) * (pillW + 3);
        const py = yMid - pillH * 0.5;
        ctx.fillStyle = destinationColor(p.dst);
        this._roundRect(ctx, px, py, pillW, pillH, 4);
        ctx.fill();

        ctx.fillStyle = "#04101d";
        ctx.font = `bold ${Math.max(8, Math.min(10, pillH * 0.68))}px "JetBrains Mono", monospace`;
        ctx.textAlign = "center";
        ctx.fillText(`${p.dst}`, px + pillW * 0.5, yMid + 0.5);
      });

      if (paxList.length > maxVisible) {
        ctx.fillStyle = "#fbbf24";
        ctx.font = 'bold 9px "JetBrains Mono", monospace';
        ctx.textAlign = "left";
        ctx.fillText(`+${paxList.length - maxVisible}`, labelColW + 2, yMid);
      }
    }

    // Draw recently exited passengers fading out on right side
    for (const [floor, exitList] of snapshot.exitingByFloor.entries()) {
      const yMid = floorToY(floor) + floorH * 0.5;
      exitList.slice(0, 3).forEach((p, idx) => {
        const px = shaftsX + shaftsW + 8 + idx * 14;
        ctx.save();
        ctx.globalAlpha = Math.max(0.15, p.fade);
        ctx.fillStyle = "#34d399";
        ctx.beginPath();
        ctx.arc(px, yMid, Math.max(3.5, Math.min(5.5, floorH * 0.25)), 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      });
    }

    // Draw gliding elevator cabins + sliding doors + onboard destination dots
    snapshot.cars.forEach((car, idx) => {
      const sx = shaftsX + idx * shaftSlotW + shaftPadX;
      const sw = Math.max(24, shaftSlotW - shaftPadX * 2);
      const carH = Math.max(14, floorH - 2);
      const carY = floorToY(car.floorPos) + (floorH - carH) * 0.5;
      const carX = sx + 2;
      const carW = sw - 4;

      const loadRatio = car.persons / Math.max(1, car.spec.max_persons);
      const frameColor =
        car.doorOpenRatio > 0.05
          ? "#10b981"
          : loadRatio >= 0.9
            ? "#f43f5e"
            : "#38bdf8";

      // Cabin interior
      ctx.fillStyle = "#0f172a";
      this._roundRect(ctx, carX, carY, carW, carH, 4);
      ctx.fill();

      // Draw onboard passengers inside cabin
      if (car.ridingPassengers.length > 0) {
        const dotR = Math.max(2.3, Math.min(4.2, carH * 0.18));
        const cols = Math.max(2, Math.floor((carW - 6) / (dotR * 2.5)));
        car.ridingPassengers.slice(0, cols * 2).forEach((p, pIdx) => {
          const col = pIdx % cols;
          const row = Math.floor(pIdx / cols);
          const dx = carX + 5 + dotR + col * (dotR * 2.4);
          const dy = carY + carH - 4 - dotR - row * (dotR * 2.3);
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
        ctx.fillStyle = "rgba(51, 65, 85, 0.82)";
        ctx.fillRect(carX + 1, carY + 1, panelW - 1, carH - 2);
        ctx.fillRect(carX + carW - panelW, carY + 1, panelW - 1, carH - 2);
      }

      // Cabin outer glowing frame
      ctx.strokeStyle = frameColor;
      ctx.lineWidth = car.doorOpenRatio > 0.05 ? 2 : 1.5;
      this._roundRect(ctx, carX, carY, carW, carH, 4);
      ctx.stroke();

      // Compact passenger count badge centered on cabin
      if (car.persons > 0) {
        ctx.fillStyle = "#ffffff";
        ctx.font = `bold ${Math.max(8, Math.min(10, carH * 0.52))}px "JetBrains Mono", monospace`;
        ctx.textAlign = "center";
        ctx.fillText(`${car.persons}`, carX + carW * 0.5, carY + carH * 0.5);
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
