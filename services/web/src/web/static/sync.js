// Level 3 · Aware (the idea is worth knowing at Level 1: see trafficml/hls.py)
// Answers one question: which boxes belong to the video frame on screen right now?
//
// The worker names every frame by segment number and seconds into that segment. The player
// knows when each segment starts on its own clock. Together they place every message on the
// player's clock, without either side knowing the real time.

const MAX_GAP_S = 0.5; // don't slide boxes between messages that are further apart
const HOLD_S = 0.2; // how long the last boxes stay when no newer message exists
const KEEP_SEGMENTS = 12;

export class Timeline {
  #starts = new Map(); // segment number -> start on the player's clock, in seconds
  #messages = []; // in the order the worker sent them

  /** The player restarted, so its clock did too. */
  clearSegments() { this.#starts.clear(); }

  /** Called on every connect: the worker then sends its last 90 seconds again. */
  clearMessages() { this.#messages = []; }

  addSegment(seq, start) {
    this.#starts.set(seq, start);
    for (const old of this.#starts.keys()) if (old < seq - KEEP_SEGMENTS) this.#starts.delete(old);
  }

  addMessage(message) {
    const last = this.#messages.at(-1);
    if (last && message.seq < last.seq) this.clearMessages(); // the stream restarted
    this.#messages.push(message);
  }

  /** Boxes for this moment of the video, or null if the worker has none for it. */
  at(time) {
    const next = this.#firstAfter(time);
    const before = this.#messages[next - 1];
    if (!before) return null;
    if (next > 100) { this.#messages.splice(0, next - 50); } // already shown

    const startedAt = this.#timeOf(before);
    const after = this.#messages[this.#messages.indexOf(before) + 1];
    const gap = after ? this.#timeOf(after) - startedAt : NaN;
    if (!(gap > 0 && gap <= MAX_GAP_S)) {
      return time - startedAt <= HOLD_S ? { message: before, tracks: before.tracks, gap: null } : null;
    }
    return { message: before, tracks: slide(before.tracks, after.tracks, (time - startedAt) / gap), gap };
  }

  /** Position of a message on the player's clock. Segments not loaded yet count as "later". */
  #timeOf(message) {
    const start = this.#starts.get(message.seq);
    if (start !== undefined) return start + message.off;
    const oldest = Math.min(...this.#starts.keys());
    return message.seq < oldest ? -Infinity : Infinity;
  }

  /** Binary search: messages are in time order. */
  #firstAfter(time) {
    let low = 0, high = this.#messages.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (this.#timeOf(this.#messages[middle]) <= time) low = middle + 1;
      else high = middle;
    }
    return low;
  }
}

/** The video has twice as many frames as we check, so boxes glide between two messages. */
function slide(from, to, share) {
  const later = new Map(to.map((track) => [track.id, track]));
  return from.map((track) => {
    const target = later.get(track.id);
    if (!target) return track;
    return { ...track, box: track.box.map((value, i) => value + (target.box[i] - value) * share) };
  });
}
