// Direct input on the stationary video surface. Never queue or repeat a camera command.
const PAN_PX = 32;
const TAP_PX = 9;
const STEP_MS = 300;
const PINCH_RATIO = 1.18;
const MAX_PINCH_STEPS = 3;

export class CameraGestures {
  #element;
  #actions;
  #points = new Map();
  #cleanup = [];
  #gesture;
  #nextStep = 0;
  #wheelDelta = 0;
  #lastWheel = 0;
  #destroyed = false;

  constructor(element, {pan, zoom, tap, enabled}) {
    this.#element = element;
    this.#actions = {pan, zoom, tap, enabled};
    const doc = element.ownerDocument;
    const win = doc.defaultView;
    const touchAction = element.style.touchAction;
    element.style.touchAction = "none";
    this.#cleanup.push(() => {
      if (element.style.touchAction === "none") element.style.touchAction = touchAction;
    });

    const listen = (target, name, handle, options) => {
      const wrapped = event => {
        if (event.isTrusted === true && !this.#destroyed) handle(event);
      };
      target.addEventListener(name, wrapped, options);
      this.#cleanup.push(() => target.removeEventListener(name, wrapped, options));
    };
    listen(element, "pointerdown", event => this.#down(event));
    listen(element, "pointermove", event => this.#move(event));
    listen(element, "pointerup", event => this.#up(event));
    for (const name of ["lostpointercapture", "pointercancel"]) {
      listen(element, name, event => {
        if (this.#points.has(event.pointerId)) this.cancel();
      });
    }
    listen(element, "wheel", event => this.#wheel(event), {passive: false});
    listen(element, "dragstart", event => event.preventDefault());
    // A captured drag can still produce a click on the underlying Lovelace card.
    listen(element, "click", event => {
      if (event.detail > 0) {
        event.preventDefault();
        event.stopPropagation();
      }
    });
    listen(doc, "visibilitychange", () => this.cancel());
    listen(win, "blur", () => this.cancel());
    listen(win, "pagehide", () => this.cancel());
    listen(win, "keydown", event => {
      if (event.key === "Escape") this.cancel();
    });
  }

  cancel() {
    const captured = [...this.#points.keys()];
    this.#points.clear();
    this.#gesture = undefined;
    this.#wheelDelta = 0;
    for (const id of captured) {
      try {
        this.#element.releasePointerCapture(id);
      } catch {
        // Browser may already have ended or cancelled this pointer.
      }
    }
  }

  destroy() {
    this.#destroyed = true;
    this.cancel();
    for (const remove of this.#cleanup.splice(0)) remove();
  }

  #ready(event) {
    if (this.#element.isConnected && !this.#element.ownerDocument.hidden &&
        Number.isFinite(event.clientX) && Number.isFinite(event.clientY)) return true;
    this.cancel();
    return false;
  }

  #down(event) {
    if (!this.#ready(event)) return;
    const {pointerId, pointerType, clientX, clientY} = event;
    const active = this.#gesture;
    if (event.button !== 0 || !["mouse", "touch", "pen"].includes(pointerType) ||
        (!active && !event.isPrimary) || (active && (
          active.type !== "touch" || pointerType !== "touch" ||
          this.#points.has(pointerId) || this.#points.size !== 1))) {
      this.cancel();
      return;
    }
    event.preventDefault();
    const allowed = this.#actions.enabled(active ? "pinch" : "pan");
    try {
      this.#element.setPointerCapture(pointerId);
    } catch {
      this.cancel();
      return;
    }
    this.#points.set(pointerId, {x: clientX, y: clientY});
    this.#wheelDelta = 0;
    if (!active) {
      this.#gesture = {
        type: pointerType, x: clientX, y: clientY, start: performance.now(), moved: false,
        pan: allowed.pan === true, steps: 0
      };
    } else {
      active.span = this.#span();
      active.zoom = allowed.zoom === true;
    }
  }

  #span() {
    const [a, b] = this.#points.values();
    return Math.max(24, Math.hypot(b.x - a.x, b.y - a.y));
  }

  #move(event) {
    if (!this.#points.has(event.pointerId) || !this.#ready(event)) return;
    const gesture = this.#gesture;
    if (event.buttons !== 1 || event.pointerType !== gesture.type) {
      this.cancel();
      return;
    }
    const {clientX: x, clientY: y} = event;
    this.#points.set(event.pointerId, {x, y});
    if (this.#points.size === 1) {
      gesture.pan &&= this.#actions.enabled("pan").pan === true;
      gesture.moved ||= Math.hypot(x - gesture.x, y - gesture.y) >= TAP_PX;
      return;
    }
    gesture.zoom &&= this.#actions.enabled("pinch").zoom === true;
    if (!gesture.zoom || gesture.steps >= MAX_PINCH_STEPS) return;
    const span = this.#span();
    const ratio = span / gesture.span;
    if (Math.abs(span - gesture.span) < 8 || (ratio < PINCH_RATIO && ratio > 1 / PINCH_RATIO)) return;
    // Consume a threshold crossing even during cooldown, so a pause cannot replay it.
    gesture.span = span;
    const [a, b] = this.#points.values();
    if (this.#zoom(ratio > 1 ? 1 : -1, (a.x + b.x) / 2, (a.y + b.y) / 2)) gesture.steps++;
  }

  #up(event) {
    if (!this.#points.has(event.pointerId) || !this.#ready(event)) return;
    const gesture = this.#gesture;
    const single = this.#points.size === 1;
    // Lifting either finger ends the entire pinch, including the remaining pointer.
    this.cancel();
    if (!single || event.button !== 0 || event.pointerType !== gesture.type) return;
    const dx = event.clientX - gesture.x;
    const dy = event.clientY - gesture.y;
    const age = performance.now() - gesture.start;
    if (!gesture.moved && Math.hypot(dx, dy) < TAP_PX && age <= 450) {
      this.#actions.tap();
      return;
    }
    const x = Math.abs(dx), y = Math.abs(dy);
    if (!gesture.pan || age > 3000 || Math.max(x, y) < PAN_PX ||
        Math.max(x, y) < Math.min(x, y) * 1.2 ||
        this.#actions.enabled("pan").pan !== true || !this.#step()) return;
    // Grab the picture and pull it to reveal the view on the opposite side.
    this.#actions.pan(x > y ? (dx < 0 ? "right" : "left") : (dy < 0 ? "down" : "up"));
  }

  #step() {
    const now = performance.now();
    if (now < this.#nextStep) return false;
    this.#nextStep = now + STEP_MS;
    return true;
  }

  #zoom(delta, x, y) {
    const {left, top, width, height} = this.#element.getBoundingClientRect();
    if (![left, top, width, height].every(Number.isFinite) ||
        width <= 0 || height <= 0 || !this.#step()) return false;
    const clamp = v => Math.max(0, Math.min(1, v));
    this.#actions.zoom(delta, clamp((x - left) / width), clamp((y - top) / height));
    return true;
  }

  #wheel(event) {
    if (!this.#ready(event) || this.#gesture || !Number.isFinite(event.deltaY) ||
        !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    if (this.#actions.enabled("wheel").zoom !== true) {
      this.#wheelDelta = 0;
      return;
    }
    event.preventDefault();
    const now = performance.now();
    const dy = event.deltaY;
    if (now - this.#lastWheel > 140 || this.#wheelDelta * dy < 0 || now < this.#nextStep) {
      this.#wheelDelta = 0;
    }
    this.#lastWheel = now;
    if (now < this.#nextStep) return;
    // Trackpad pinch arrives as small Ctrl+wheel deltas on many browsers.
    const threshold = event.deltaMode ? 1 : (event.ctrlKey ? 4 : 36);
    this.#wheelDelta += dy;
    if (Math.abs(this.#wheelDelta) < threshold) return;
    this.#wheelDelta = 0;
    this.#zoom(dy < 0 ? 1 : -1, event.clientX, event.clientY);
  }
}
