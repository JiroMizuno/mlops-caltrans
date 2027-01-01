// Level 3 · Aware
// Draws boxes, labels and short trails on a canvas that lies over the video.

const COLORS = { car: "#ffd23f", truck: "#ff8a3d", bus: "#7ee0ff", motorcycle: "#ff9ecf" };
const TRAIL_S = 1.5;

export class Overlay {
  #trails = new Map(); // track id -> recent [time, x, y] points

  constructor(canvas) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
  }

  /** `names` holds the word for each vehicle type in the visitor's language. */
  draw(tracks, time, names) {
    const { context } = this;
    const [width, height] = this.#fitToScreen();
    context.clearRect(0, 0, width, height);
    context.font = '600 14px "Overpass", sans-serif';
    context.lineWidth = 2;

    this.#extendTrails(tracks, time);
    for (const track of tracks) {
      const [x1, y1, x2, y2] = track.box.map((value, i) => value * (i % 2 ? height : width));
      const color = COLORS[track.cls] ?? "#ffffff";
      this.#drawTrail(track.id, color, width, height);
      context.strokeStyle = color;
      context.strokeRect(x1, y1, x2 - x1, y2 - y1);
      this.#drawLabel(`${names[track.cls]} ${track.id}`, x1, y1, color);
    }
  }

  /** Match the canvas to its size on screen, in real pixels, so lines stay sharp. */
  #fitToScreen() {
    const { clientWidth, clientHeight } = this.canvas;
    const ratio = window.devicePixelRatio || 1;
    const [w, h] = [Math.round(clientWidth * ratio), Math.round(clientHeight * ratio)];
    if (this.canvas.width !== w || this.canvas.height !== h) Object.assign(this.canvas, { width: w, height: h });
    this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
    return [clientWidth, clientHeight];
  }

  #extendTrails(tracks, time) {
    for (const { id, box } of tracks) {
      const trail = this.#trails.get(id) ?? [];
      trail.push([time, (box[0] + box[2]) / 2, box[3]]);
      this.#trails.set(id, trail);
    }
    for (const [id, trail] of this.#trails) {
      const recent = trail.filter(([at]) => at <= time && at > time - TRAIL_S);
      if (recent.length) this.#trails.set(id, recent);
      else this.#trails.delete(id);
    }
  }

  #drawTrail(id, color, width, height) {
    const { context } = this;
    context.strokeStyle = color;
    context.globalAlpha = 0.6;
    context.beginPath();
    for (const [, x, y] of this.#trails.get(id) ?? []) context.lineTo(x * width, y * height);
    context.stroke();
    context.globalAlpha = 1;
  }

  #drawLabel(text, x, y, color) {
    const { context } = this;
    const labelWidth = context.measureText(text).width + 8;
    const top = Math.max(0, y - 18);
    context.fillStyle = color;
    context.fillRect(x - 1, top, labelWidth, 18);
    context.fillStyle = "#23282b";
    context.fillText(text, x + 3, top + 14);
  }
}
