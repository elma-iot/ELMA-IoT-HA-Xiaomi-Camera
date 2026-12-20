// Hold only. The surrounding camera overlay owns the visible status message.
const processor = new URL("./elma-voice-processor.js", import.meta.url);

// Keep the overlay and optional standalone card interoperable without extra resources.
// At most one POST in flight plus the two most recent 80 ms microphone blocks.
async function sendSpeech(p, data, post, stop) {
  if (p.abort.signal.aborted) return;
  if (!(data instanceof ArrayBuffer) || data.byteLength !== 2560) {
    stop("Audio format error · microphone off");
    return;
  }
  const now = performance.now();
  const gap = now - p.lastInput;
  if (gap >= 650) {
    stop("Audio interrupted · microphone off");
    return;
  }
  p.lastInput = now;
  p.node.port.postMessage(1);
  // A suspended main thread may wake with an old worklet message. Discard it.
  if (gap > 240) {
    p.pending.length = 0;
    return;
  }
  if (p.pending.length === 2) p.pending.shift();
  p.pending.push({data, at:now});
  if (p.busy) return;
  p.busy = true;
  try {
    while (!p.abort.signal.aborted && p.pending.length) {
      const sentAt = performance.now();
      while (p.pending.length && sentAt - p.pending[0].at > 180) p.pending.shift();
      if (!p.pending.length) break;
      let body = p.pending.shift().data;
      if (p.pending.length) {
        const joined = new Uint8Array(5120);
        joined.set(new Uint8Array(body));
        joined.set(new Uint8Array(p.pending.shift().data), 2560);
        body = joined.buffer;
      }
      p.deadline = setTimeout(() => stop("Network stalled · microphone off"), 480);
      await post(body);
      clearTimeout(p.deadline);
      if (performance.now() - sentAt >= 480) {
        stop("Network stalled · microphone off");
        return;
      }
    }
  } catch {
    stop("Speaker connection ended · microphone off");
  } finally {
    clearTimeout(p.deadline);
    p.busy = false;
  }
}
const holdKey = key => key === " " || key === "Enter";

class ElmaOverlayMic extends HTMLElement {
  #button;
  #entity;
  #ha;
  #press;
  #suspended = false;

  constructor() {
    super();
    this.attachShadow({mode: "open"}).innerHTML = `
      <style>
        :host { display:inline-grid; width:40px; height:40px; vertical-align:middle }
        :host([hidden]) { display:none }
        button { display:grid; place-items:center; width:40px; height:40px; padding:0;
          background:transparent; border:0; border-radius:50%; color:inherit;
          cursor:pointer; touch-action:none; user-select:none; -webkit-touch-callout:none }
        button:enabled:hover { background:rgba(255,255,255,.14) }
        button:focus-visible { outline:2px solid currentColor; outline-offset:-2px }
        button:disabled { opacity:.45; cursor:default }
        button:enabled[aria-pressed=true] { color:white; background:#c42c38 }
        ha-icon { pointer-events:none; --mdc-icon-size:22px }
      </style>
      <button type="button" disabled aria-pressed="false" aria-label="Hold to talk" title="Hold to talk">
        <ha-icon icon="mdi:microphone" aria-hidden="true"></ha-icon>
      </button>`;
    const button = this.#button = this.shadowRoot.querySelector("button");
    button.addEventListener("pointerdown", e => {
      if (!e.isTrusted || !e.isPrimary || e.button !== 0 || this.#press || button.disabled) return;
      e.preventDefault();
      e.stopPropagation();
      try { button.setPointerCapture(e.pointerId); } catch { return; }
      this.#begin();
    });
    button.addEventListener("keydown", e => {
      if (!e.isTrusted || !holdKey(e.key)) return;
      e.preventDefault();
      e.stopPropagation();
      if (!e.repeat) this.#begin();
    });
    button.addEventListener("keyup", e => {
      if (holdKey(e.key)) this.end();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) {
      button.addEventListener(type, this.#release);
    }
    for (const type of ["contextmenu", "click"]) {
      button.addEventListener(type, e => { e.preventDefault(); e.stopPropagation(); });
    }
  }

  setConfig(config) {
    const id = config?.entity;
    if (typeof id !== "string" || !/^camera\.[a-z0-9_]{1,128}$/.test(id)) {
      this.#entity = undefined;
      this.#update();
      throw Error("Choose an ELMA camera entity");
    }
    this.#entity = id;
    this.#update();
  }

  set hass(value) {
    this.#ha = value;
    this.#update();
  }

  #release = () => this.end();
  #suspend = () => { this.#suspended = true; this.#update(); };
  #restore = () => { this.#suspended = false; this.#update(); };
  #visibility = () => this.#update();

  static observedAttributes = ["hidden"];
  attributeChangedCallback() { this.#update(); }

  connectedCallback() {
    window.addEventListener("blur", this.#release);
    window.addEventListener("pagehide", this.#suspend);
    window.addEventListener("pageshow", this.#restore);
    document.addEventListener("freeze", this.#suspend);
    document.addEventListener("resume", this.#restore);
    document.addEventListener("visibilitychange", this.#visibility);
    this.#update();
  }

  disconnectedCallback() {
    window.removeEventListener("blur", this.#release);
    window.removeEventListener("pagehide", this.#suspend);
    window.removeEventListener("pageshow", this.#restore);
    document.removeEventListener("freeze", this.#suspend);
    document.removeEventListener("resume", this.#restore);
    document.removeEventListener("visibilitychange", this.#visibility);
    this.end();
  }

  get unavailableReason() { return this.#blocked(true); }

  #blocked(ignoreHidden = false) {
    const ha = this.#ha;
    const camera = ha?.states?.[this.#entity];
    if (!this.isConnected || this.#suspended || document.hidden || (!ignoreHidden && this.hidden)) return "Microphone off";
    if (camera?.attributes?.elma_push_to_talk !== true) return "Enable talk for this camera first";
    if (camera.state !== "streaming") return "Open the live view to talk";
    if (ha.user?.is_admin !== true || ha.connected === false || !ha.fetchWithAuth) return "Administrator required";
    if (!window.isSecureContext || location.protocol !== "https:" || processor.origin !== location.origin)
      return "Use your HTTPS Home Assistant address to talk";
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode || !window.AudioContext ||
        !crypto.randomUUID || !AbortSignal.timeout) return "Open in a browser with microphone support";
    return "";
  }

  #update() {
    const reason = this.#blocked();
    const p = this.#press;
    if (p && (reason || p.entity !== this.#entity || p.user !== this.#ha.user.id ||
        p.connection !== this.#ha.connection)) {
      this.end();
      return;
    }
    this.#button.disabled = !!reason;
    this.#button.title = reason || (p ? "Release to mute" : "Hold to talk");
    this.#button.setAttribute("aria-label", this.#button.title);
    this.#button.setAttribute("aria-pressed", String(!!p));
  }

  #state(message) {
    this.dispatchEvent(new CustomEvent("elma-mic-state", {
      bubbles: true, composed: true, detail: {active: !!this.#press, message}
    }));
  }

  #current(p) {
    if (this.#press === p && this.#blocked()) this.end();
    return this.#press === p;
  }

  async #post(p, op, body) {
    const headers = {"Content-Type": "application/octet-stream", "X-ELMA-Lease": p.lease};
    if (body) headers["X-ELMA-Sequence"] = String(p.sequence++);
    const response = await p.ha.fetchWithAuth("/api/elma_xiaomi_camera/talk/" + p.entity + "/" + op, {
      method: "POST", mode: "same-origin", redirect: "error", cache: "no-store",
      headers, body, keepalive: op === "stop",
      signal: op === "pcm" ? p.abort.signal : AbortSignal.timeout(5000)
    });
    if (response.status !== 204) throw Error("Speaker unavailable");
  }

  async #begin() {
    if (this.#press || this.#blocked()) return;
    const p = this.#press = {
      ha: this.#ha, user: this.#ha.user.id, connection: this.#ha.connection, entity: this.#entity,
      lease: crypto.randomUUID().replaceAll("-", ""), sequence: 0, abort: new AbortController(), pending: []
    };
    this.#update();
    p.limit = setTimeout(() => {
      if (this.#press === p) this.#finish("Time limit reached · microphone off");
    }, 12000);
    this.#state("Connecting · release to cancel");
    try {
      if (!this.#current(p)) return;
      p.context = new AudioContext({sampleRate: 16000});
      await p.context.resume();
      if (!this.#current(p)) return;
      if (p.context.sampleRate !== 16000) throw Error("Rate unavailable");
      await p.context.audioWorklet.addModule(processor.href);
      if (!this.#current(p)) return;
      const media = await navigator.mediaDevices.getUserMedia({
        audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true}, video: false
      });
      if (!this.#current(p)) {
        media.getTracks().forEach(track => track.stop());
        return;
      }
      p.media = media;
      const stop = () => { if (this.#press === p) this.end(); };
      for (const track of media.getTracks()) track.onended = track.onmute = stop;
      p.starting = true;
      await this.#post(p, "start");
      if (!this.#current(p)) {
        // A release can reach HA before the start. Only close this old lease.
        await this.#post(p, "stop").catch(() => {});
        return;
      }
      p.node = new AudioWorkletNode(p.context, "elma-voice", {numberOfOutputs: 0});
      p.lastInput = performance.now();
      p.node.onprocessorerror = stop;
      p.node.port.onmessage = ({data}) => this.#audio(p, data);
      p.source = p.context.createMediaStreamSource(media);
      p.source.connect(p.node);
      this.#watch(p);
      this.#state("Microphone live · release to mute");
    } catch (error) {
      if (this.#press !== p) return;
      if (p.starting) this.#finish("Speaker unavailable · check the live stream and talk settings");
      else if (error?.name === "NotAllowedError") this.#finish("Allow microphone access for Home Assistant, then hold again");
      else this.#finish("Microphone off · check the input device and browser permissions");
    }
  }

  #watch(p) {
    clearTimeout(p.idle);
    p.idle = setTimeout(() => {
      if (this.#press === p) this.#finish("Audio interrupted · microphone off");
    }, 650);
  }

  async #audio(p, data) {
    if (!this.#current(p)) return;
    this.#watch(p);
    await sendSpeech(p, data, body => this.#post(p, "pcm", body), message => {
      if (this.#press === p) this.#finish(message);
    });
  }

  end() { this.#finish("Microphone off"); }

  #finish(message) {
    const p = this.#press;
    if (!p) return;
    this.#press = null;
    clearTimeout(p.limit);
    clearTimeout(p.idle);
    clearTimeout(p.deadline);
    p.pending.length = 0;
    p.abort.abort();
    p.media?.getTracks().forEach(track => track.stop());
    p.source?.disconnect();
    p.node?.port.close();
    p.context?.close().catch(() => {});
    if (p.starting) this.#post(p, "stop").catch(() => {});
    this.#update();
    this.#state(message);
  }
}

if (!customElements.get("elma-overlay-mic")) {
  customElements.define("elma-overlay-mic", ElmaOverlayMic);
}
