// Plays beats in order and never falls far behind: first it speeds up, then it skips ahead.

const TARGET = 520; // Try to finish what is waiting in this many milliseconds, about one poll.
const TOP_SPEED = 3;
const KEY_SPEED = 1.5; // A suspension and its recall are never skipped and only speed up a little.
const SKIP_ABOVE = 3600; // More waiting than this is applied without showing it.

export class Player {
  constructor(scene, { onBeat, onIdle }) {
    this.scene = scene;
    this.onBeat = onBeat;
    this.onIdle = onIdle;
    this.queue = [];
    this.isPlaying = false;
    this.round = 0; // Goes up at a reset, so that old work stops.
  }

  clear() {
    this.queue = [];
    this.isPlaying = false;
    this.round += 1;
  }

  add(beats) {
    this.queue.push(...beats);
    this.play();
  }

  freeze() {
    this.scene.freeze();
  }

  thaw() {
    this.scene.thaw();
    this.play();
  }

  waiting() {
    return this.queue.reduce((total, beat) => total + beat.ms, 0);
  }

  async play() {
    if (this.isPlaying || this.scene.isFrozen) return;
    this.isPlaying = true;
    const round = this.round;
    while (this.queue.length && !this.scene.isFrozen) {
      const waiting = this.waiting();
      const beat = this.queue.shift();
      this.scene.isInstant = waiting > SKIP_ABOVE && !beat.isKey;
      const speed = Math.min(beat.isKey ? KEY_SPEED : TOP_SPEED, Math.max(1, waiting / TARGET));
      this.onBeat(beat);
      await this.scene[beat.kind](beat, beat.ms / speed);
      if (round !== this.round) return;
    }
    this.scene.isInstant = false;
    this.isPlaying = false;
    if (!this.queue.length) this.onIdle();
  }
}
