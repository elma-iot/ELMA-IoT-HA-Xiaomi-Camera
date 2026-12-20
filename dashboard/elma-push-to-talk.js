// Optional local Lovelace module. This card never touches the microphone on load.
const processor = new URL("./elma-voice-processor.js", import.meta.url);

// Use only the existing authenticated HA connection. A subscription alone never
// opens the camera speaker. Confirm only while the original press is still held.
function secureTalkConnection(connection) {
  const socket = connection?.socket;
  const endpoint = new URL("/api/websocket", location.origin);
  endpoint.protocol = "wss:";
  return socket?.readyState === 1 && socket.url === endpoint.href &&
    typeof connection.subscribeMessage === "function";
}

function talkSocket(p, stop) {
  const {connection, socket} = p;
  const current = () => !p.abort.signal.aborted && secureTalkConnection(connection) &&
    connection.socket === socket && p.ha.connection === connection;
  if (!current()) throw Error("Secure HA connection required");
  return new Promise((resolve, reject) => {
    let handler, unsubscribe, ack, ready = false;
    const fail = () => {
      if (!p.abort.signal.aborted) stop("Speaker connection ended · microphone off");
    };
    const cancel = async fn => {
      try { await fn(); } catch { /* HA may already have closed this login. */ }
    };
    const cleanup = () => {
      clearTimeout(timer);
      socket.removeEventListener("close", fail);
      reject(Error("Press closed"));
      ack?.reject(Error("Upload cancelled"));
      ack = undefined;
      if (unsubscribe) cancel(unsubscribe);
    };
    const send = bytes => {
      // Never queue audio on a congested socket or follow an HA reconnect.
      if (!current() || socket.bufferedAmount > 8192) throw Error("Socket unavailable");
      socket.send(bytes);
    };
    const receive = event => {
      if (p.abort.signal.aborted) return;
      if (!current() || event?.ended) return fail();
      if (!handler && Number.isInteger(event?.handler) && event.handler >= 1 && event.handler <= 255) {
        handler = event.handler;
        try { send(Uint8Array.of(handler, 255)); } catch { fail(); }
      } else if (handler && !ready && event?.ready === true) {
        ready = true;
        clearTimeout(timer);
        resolve(body => new Promise((ok, err) => {
          if (ack || p.sequence >= 150) throw Error("Invalid upload");
          const bytes = new Uint8Array(body.byteLength + 2);
          bytes[0] = handler;
          bytes[1] = p.sequence++;
          bytes.set(new Uint8Array(body), 2);
          ack = {sequence:bytes[1], resolve:ok, reject:err};
          send(bytes);
        }));
      } else if (ready && ack && event?.ack === ack.sequence) {
        ack.resolve();
        ack = undefined;
      } else {
        fail();
      }
    };
    const timer = setTimeout(fail, 5000);
    p.abort.signal.addEventListener("abort", cleanup, {once:true});
    socket.addEventListener("close", fail, {once:true});
    connection.subscribeMessage(receive, {
      type:"elma_xiaomi_camera/talk", entity_id:p.entity
    }, {resubscribe:false}).then(unsub => {
      if (p.abort.signal.aborted) cancel(unsub);
      else unsubscribe = unsub;
    }).catch(fail);
  });
}

// Keep the overlay and optional standalone card interoperable without extra resources.
// At most one upload in flight plus the two most recent 80 ms microphone blocks.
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

class ElmaPushToTalk extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"}).innerHTML = `
      <style>
        ha-card { display:block; padding:14px }
        button { width:100%; border:0; border-radius:14px; min-height:58px;
          background:var(--primary-color); color:var(--text-primary-color, white);
          font:inherit; font-weight:600; touch-action:none; user-select:none; cursor:pointer }
        button[aria-pressed=true] { background:var(--error-color, #bc2929) }
        button:disabled { opacity:.55; cursor:default }
        p { margin:9px 0 0; text-align:center; color:var(--secondary-text-color) }
      </style>
      <ha-card><button type="button" aria-pressed="false">Hold to talk</button>
      <p role="status" aria-live="polite">Microphone off</p></ha-card>`;
    this.button = this.shadowRoot.querySelector("button");
    this.status = this.shadowRoot.querySelector("p");
    this.release = () => this.end();
    this.button.addEventListener("pointerdown", e => {
      if (!e.isTrusted || !e.isPrimary || e.button !== 0 || this.press) return;
      e.preventDefault();
      this.button.setPointerCapture(e.pointerId);
      if ((e.pointerType === "touch" || e.pointerType === "pen") &&
          navigator.userActivation?.hasBeenActive === false) {
        this.status.textContent = "Release, then hold again to talk";
        return;
      }
      this.begin();
    });
    this.button.addEventListener("keydown", e => {
      if (e.isTrusted && !e.repeat && [" ", "Enter"].includes(e.key)) {
        e.preventDefault();
        this.begin();
      }
    });
    this.button.addEventListener("keyup", e => {
      if ([" ", "Enter"].includes(e.key)) this.end();
    });
    for (const type of ["blur", "lostpointercapture", "pointerup", "pointercancel"]) {
      this.button.addEventListener(type, this.release);
    }
    this.button.addEventListener("contextmenu", e => e.preventDefault());
  }

  setConfig(config) {
    if (!/^camera\.[a-z0-9_]{1,128}$/.test(config.entity)) throw Error("Choose an ELMA camera entity");
    this.end();
    this.entity = config.entity;
    this.update();
  }

  set hass(value) {
    this.ha = value;
    this.update();
  }

  update() {
    const camera = this.ha?.states?.[this.entity];
    const optedIn = camera?.attributes?.elma_push_to_talk === true;
    const live = camera?.state === "streaming";
    const ready = !!(optedIn && live && this.ha.user?.is_admin && this.ha.connected !== false
      && window.isSecureContext && location.protocol === "https:" && processor.origin === location.origin
      && (camera.attributes.elma_talk_ws !== true || secureTalkConnection(this.ha.connection))
      && navigator.mediaDevices?.getUserMedia && window.AudioWorkletNode);
    if (!ready || (this.press && (this.press.connection !== this.ha.connection ||
        this.press.user !== this.ha.user.id ||
        (this.press.useSocket && this.press.socket !== this.ha.connection?.socket)))) this.end();
    else if (this.button.disabled) this.status.textContent = "Microphone off";
    this.button.disabled = !ready;
    this.button.textContent = (this.press ? "Release to mute · " : "Hold to talk · ")
      + (camera?.attributes?.friendly_name || this.entity || "camera");
    if (!ready) this.status.textContent = !optedIn ? "Enable talk for a supported ELMA camera first"
      : !live ? "Open the live view to talk" : "Requires HTTPS, microphone access and an administrator";
  }

  connectedCallback() {
    window.addEventListener("blur", this.release);
    window.addEventListener("pagehide", this.release);
    document.addEventListener("visibilitychange", this.release);
  }

  disconnectedCallback() {
    this.end();
    window.removeEventListener("blur", this.release);
    window.removeEventListener("pagehide", this.release);
    document.removeEventListener("visibilitychange", this.release);
  }

  async post(p, operation, body) {
    const headers = {"Content-Type": "application/octet-stream", "X-ELMA-Lease": p.lease};
    if (body) headers["X-ELMA-Sequence"] = String(p.sequence++);
    const response = await p.ha.fetchWithAuth("/api/elma_xiaomi_camera/talk/" + p.entity + "/" + operation, {
      method:"POST", headers, body, mode:"same-origin", redirect:"error", cache:"no-store",
      signal:operation === "pcm" ? p.abort.signal : AbortSignal.timeout(5000)
    });
    if (response.status !== 204) throw Error("Speaker unavailable");
  }

  async begin() {
    if (this.press || this.button.disabled || !this.isConnected || document.hidden) return;
    if (this.ha.states[this.entity]?.attributes?.elma_talk_ws === true &&
        !secureTalkConnection(this.ha.connection)) return;
    const p = this.press = {ha:this.ha, entity:this.entity, sequence:0, busy:false, pending:[],
      connection:this.ha.connection, user:this.ha.user.id, socket:this.ha.connection?.socket,
      abort:new AbortController(), lease:crypto.randomUUID().replaceAll("-", "")};
    this.button.setAttribute("aria-pressed", "true");
    this.update();
    this.status.textContent = "Connecting · release to cancel";
    p.useSocket = p.ha.states[p.entity].attributes.elma_talk_ws === true;
    p.timeout = setTimeout(() => this.end("Time limit reached · microphone off"), 12000);
    try {
      p.context = new AudioContext({sampleRate:16000});
      await p.context.resume();
      if (this.press !== p) return;
      if (p.context.sampleRate !== 16000) throw Error("Rate unavailable");
      await p.context.audioWorklet.addModule(processor.href);
      if (this.press !== p) return;
      const media = await navigator.mediaDevices.getUserMedia({
        audio:{channelCount:1, echoCancellation:true, noiseSuppression:true}, video:false
      });
      if (this.press !== p) {
        media.getTracks().forEach(track => track.stop());
        return;
      }
      p.media = media;
      for (const track of media.getTracks()) {
        track.onended = track.onmute = () => { if (this.press === p) this.end(); };
      }
      if (p.useSocket) {
        p.upload = await talkSocket(p, message => {
          if (this.press === p) this.end(message);
        });
      } else {
        // Compatibility with an older backend. Never switch transports mid-press.
        p.starting = true;
        await this.post(p, "start");
      }
      if (this.press !== p) {
        if (p.starting) await this.post(p, "stop").catch(() => {});
        return;
      }
      p.node = new AudioWorkletNode(p.context, "elma-voice", {numberOfOutputs:0});
      p.lastInput = performance.now();
      p.node.onprocessorerror = () => { if (this.press === p) this.end(); };
      const watchInput = () => {
        clearTimeout(p.idle);
        p.idle = setTimeout(() => {
          if (this.press === p) this.end("Audio interrupted · microphone off");
        }, 650);
      };
      p.node.port.onmessage = ({data}) => {
        if (this.press !== p) return;
        watchInput();
        return sendSpeech(p, data, p.upload ?? (body => this.post(p, "pcm", body)), message => {
          if (this.press === p) this.end(message);
        });
      };
      p.source = p.context.createMediaStreamSource(media);
      p.source.connect(p.node);
      watchInput();
      this.status.textContent = "Microphone live · release to mute";
    } catch {
      if (this.press === p) this.end("Microphone off · check permissions and the live view");
    }
  }

  end(message = "Microphone off") {
    const p = this.press;
    if (!p) return;
    this.press = null;
    clearTimeout(p.timeout);
    clearTimeout(p.idle);
    clearTimeout(p.deadline);
    p.pending.length = 0;
    p.media?.getTracks().forEach(track => track.stop());
    p.abort.abort();
    p.source?.disconnect();
    p.node?.port.close();
    p.context?.close().catch(() => {});
    if (p.starting) this.post(p,"stop").catch(() => {});
    this.button.setAttribute("aria-pressed","false");
    this.status.textContent = message;
    this.update();
  }

  getCardSize() { return 2; }
}

if (!customElements.get("elma-push-to-talk")) {
  customElements.define("elma-push-to-talk", ElmaPushToTalk);
}
