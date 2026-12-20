// Admin-only calibration. All media stays in memory on this page and in the
// short-lived draft held by the same Home Assistant instance.
const API = "elma_xiaomi_camera/arrivals";
const SETTINGS = "/config/integrations/integration/elma_xiaomi_camera";
const SLOTS = Array.from({length:16}, (_, i) => "vehicle_" + (i + 1));
const STEPS = [
  ["Search area", "Outline the approach lane. Keep the garage and parked cars outside."],
  ["Far zone", "Inside the search area, mark where the plate center first comes into view."],
  ["Near zone", "Mark where the plate center arrives before parking. Leave a gap from the far zone."],
  ["Fixed landmark", "Mark a permanent textured area outside the search area, such as brickwork. Use at least 48 × 48 pixels."],
];
const COLORS = ["#ffd24a", "#60dffe", "#8af5a2", "#ffaadb"];
const directions = "Settings → Devices & services → ELMA-IoT Xiaomi Camera → Configure → Vehicle arrivals";
// Inline controls keep the panel usable before HA's icon modules load.
const paths = {
  "arrow-left":"M20 12H4m7-7-7 7 7 7",
  "arrow-right":"M4 12h16m-7-7 7 7-7 7",
  "shield-lock-outline":"M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM9 11h6v5H9Zm1 0V9a2 2 0 0 1 4 0v2",
  "refresh":"M20 10a8 8 0 1 0-1 6M20 4v6h-6",
  "camera-outline":"M5 7h2l2-3h6l2 3h2q3 0 3 3v7q0 3-3 3H5q-3 0-3-3v-7q0-3 3-3ZM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  "image-outline":"M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM3 17l5-5 4 4 4-5 5 5M10 8a1 1 0 1 1-2 0 1 1 0 1 1 2 0",
  "undo":"M9 4 3 10l6 6M3 10h10q8 0 8 10",
  "hand-back-right-outline":"M7 12V6a1.6 1.6 0 0 1 3.2 0v4-6a1.6 1.6 0 0 1 3.2 0v6-5a1.6 1.6 0 0 1 3.2 0v6-3a1.6 1.6 0 0 1 3.2 0v6q0 8-7 8-4 0-7-5l-3-5q1-3 4 0l.2.3Z",
  "image-remove":"M6 6l12 12M6 18 18 6",
  "minus":"M4 12h16", "plus":"M4 12h16M12 4v16"
};
const icon = name => '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' + paths[name] + '"/></svg>';
const template = `
<style>
  :host{display:block;height:100%;overflow:auto;container-type:inline-size;
    background:var(--primary-background-color,#f4f6f8);color:var(--primary-text-color,#18232f);
    font:400 14px/1.5 var(--paper-font-body1_-_font-family,system-ui,sans-serif);
    --paper:var(--card-background-color,#fff);--ink:var(--primary-text-color,#18232f);
    --sub:var(--secondary-text-color,#546272);--line:var(--divider-color,#dce2e7);
    --accent:var(--primary-color,#0675ac);--action:color-mix(in srgb,var(--accent) 75%,var(--ink));
    --tint:color-mix(in srgb,var(--accent) 10%,var(--paper));--ok:var(--success-color,#16794d)}
  :host([dark]){color-scheme:dark;--paper:var(--card-background-color,#1c2228);
    --ink:var(--primary-text-color,#eef3f7);--sub:var(--secondary-text-color,#b8c2cd);
    --line:var(--divider-color,#404953);--accent:var(--primary-color,#55bff2);
    color:var(--ink);background:var(--primary-background-color,#12171c)}
  *{box-sizing:border-box} [hidden]{display:none!important} h1,h2,h3,p{margin:0}
  h1{font-size:19px;font-weight:550;letter-spacing:-.2px} h2{font-size:17px} h3{font-size:15px}
  p,small{color:var(--sub);overflow-wrap:anywhere} small{font-size:13px}
  header,.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  header{position:sticky;top:0;z-index:2;background:var(--paper);border-bottom:1px solid var(--line);
    padding:calc(8px + env(safe-area-inset-top)) max(12px,env(safe-area-inset-right)) 8px max(12px,env(safe-area-inset-left))}
  .spread{justify-content:space-between}.row.end{justify-content:flex-end}
  .lock{margin-left:auto;display:flex;gap:6px;align-items:center;color:var(--sub);font-size:13px}
  main{max-width:1240px;margin:auto;padding:24px 24px calc(28px + env(safe-area-inset-bottom))}
  #grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(296px,30%);gap:18px;align-items:start}
  section,aside,#empty{border:1px solid var(--line);border-radius:16px;overflow:hidden;background:var(--paper)}
  .pad,aside>div{padding:18px}aside>div+div{border-top:1px solid var(--line)}
  .stack{display:grid;gap:12px;grid-template-columns:minmax(0,1fr)}
  .camera{margin-bottom:16px}.camera label{font-weight:600}.camera select{min-width:200px}
  #status{display:flex;align-items:center;gap:8px;color:var(--sub)}
  #status:before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
  #status[data-ready=true]:before{background:var(--ok)}
  button,select,a{display:inline-flex;align-items:center;justify-content:center;gap:6px;
    min-height:42px;max-width:100%;font:inherit;font-weight:550;color:var(--ink);cursor:pointer;
    border:1px solid var(--line);border-radius:10px;padding:8px 13px;background:var(--paper);
    text-decoration:none;text-align:center;touch-action:manipulation}
  select{text-align:left;font-size:16px;padding-inline:10px}
  button:disabled,select:disabled{opacity:.43;cursor:default}
  :is(button,a,select):focus-visible{outline:3px solid var(--accent);outline-offset:2px}
  :is(button,a):not(:disabled):hover{filter:brightness(.94)}
  .icon{width:42px;padding:0}.plain{background:transparent;border:0;color:var(--action)}
  svg{flex-shrink:0}
  .primary{background:var(--accent);border-color:transparent;color:var(--text-primary-color,#fff)}
  :host([dark]) .primary{color:var(--text-primary-color,#071c29)}
  [aria-pressed=true]{background:var(--tint);color:var(--action);border-color:var(--accent)}
  button.danger{color:var(--error-color,#bf4747);font-size:13px;padding:6px}
  .step{display:inline-grid;place-items:center;min-width:26px;height:26px;border-radius:50%;
    background:var(--tint);color:var(--action);font-size:14px;font-weight:650}
  .tabs{display:grid;grid-template-columns:1fr 1fr;gap:8px}.tabs button{padding-inline:5px}
  #empty{padding:42px 24px;text-align:center}#empty p{max-width:480px;margin:8px auto 0}
  .message,#warning{border-radius:12px;padding:14px 16px;margin-bottom:16px;
    background:var(--tint);border:1px solid var(--line);overflow-wrap:anywhere}
  .message[data-error=true]{border-color:var(--error-color,#c84a4a)}
  #warning{border-color:var(--warning-color,#de9c22)} #warning>div{flex:1 1 245px}
  #fixed{font-size:13px;color:var(--sub)} #fixed[data-ready=true]{color:var(--ok)}
  #refresh[aria-busy=true] svg{animation:spin 1s linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}
  @media(prefers-reduced-motion:reduce){#refresh[aria-busy=true] svg{animation:none}}
  #editor{scroll-margin-top:76px}#editor .row{gap:8px}
  #stage{position:relative;aspect-ratio:16/9;background:#121e2a;display:grid;place-items:center;overflow:hidden}
  #placeholder{color:#dae6f1;text-align:center;max-width:385px;padding:8px}
  #placeholder svg{display:block;margin:0 auto 8px;width:120px;max-height:10vh}
  canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:none;cursor:crosshair;user-select:none}
  canvas[data-pan=true]{cursor:grab}canvas[data-pan=true]:active{cursor:grabbing}
  #tools{background:var(--paper);padding:8px 14px;border-bottom:1px solid var(--line)}
  #tools button{padding:6px 9px;min-width:40px}#tools .row{gap:4px}
  #guide{display:flex;align-items:start;gap:12px} #guide .step{box-shadow:inset 0 0 0 3px var(--marker);color:#19212a;background:#fff}
  #guide h3{margin-bottom:3px} #saveHint{font-size:13px} #next{margin-top:16px}
  @container(max-width:870px){
    #grid{grid-template-columns:minmax(0,1fr)}
    main{padding:14px 12px calc(26px + env(safe-area-inset-bottom))}
    .pad,aside>div{padding:14px}.camera{margin-bottom:12px}.camera label{display:none}
    .camera select{flex:1;min-width:0}#status{font-size:13px}
    #tools{padding:6px 8px}#tools button{min-height:44px}
    button,select,a{min-height:44px}
  }
  @container(max-width:560px){
    .lock,.wide{display:none}h1{font-size:17px}h2{font-size:16px}
    #status{flex-basis:100%}#title{width:100%}.source{flex:1;padding-inline:6px}
    #stage{aspect-ratio:4/3}#tools .row{gap:3px}#tools button{min-width:37px;padding-inline:6px}
    #tools{gap:3px}#editor .pad{padding:12px}.pad .row.end button{flex:1}
    #placeholder{font-size:13px} #editor{scroll-margin-top:calc(70px + env(safe-area-inset-top))}
  }
</style>
<header>
  <a class="icon plain" href="${SETTINGS}" aria-label="Back to integration" title="Back to integration">${icon("arrow-left")}</a>
  <h1>Vehicle arrivals</h1>
  <span class="lock">${icon("shield-lock-outline")} Private setup</span>
</header>
<main>
  <div class="row camera">
    <label for="camera">Camera</label>
    <select id="camera" aria-label="Camera" disabled></select>
    <button id="refresh" class="icon" aria-label="Refresh cameras" title="Refresh cameras">${icon("refresh")}</button>
    <span id="status"></span>
    <span id="fixed" role="status" hidden></span>
    <button id="reopen" hidden>Open calibration</button>
  </div>
  <div id="warning" class="row spread" hidden>
    <div>
      <strong id="reasons" aria-live="polite"></strong>
      <p id="automatic" hidden>Enabling monitoring in Configure also switches off active automatic movement modes. They stay off and may affect coverage.</p>
    </div>
    <button id="prepare" hidden>Set fixed view</button>
  </div>
  <div class="message" id="notice" role="status" aria-live="polite" hidden></div>
  <div id="empty"><h2>Calibrate a fixed driveway view</h2>
    <p>Choose a CW700S to mark one lane and enroll vehicles. Images are processed by your Home Assistant. Monitoring stays off during setup.</p></div>
  <div id="grid" hidden>
    <section id="editor">
      <div class="row pad"><h2 id="title" style="margin-right:auto"></h2>
        <button id="capture" class="source">${icon("camera-outline")}Capture still</button>
        <button id="choose" class="source">${icon("image-outline")}Choose image</button>
        <input id="file" type="file" accept="image/jpeg,image/png" hidden>
      </div>
      <div id="stage">
        <div id="placeholder">
          <svg viewBox="0 0 150 92" aria-hidden="true" fill="none" stroke-width="2" stroke-linejoin="round">
            <path d="M51 8 14 84h122L99 8Z" fill="#23394b" stroke="#7690a5"/>
            <path d="M75 13v67" stroke="#89a0af" stroke-dasharray="6 7"/>
            <path d="M52 19h46l6 14H46Z" stroke="#60dffe" fill="#60dffe25"/>
            <path d="M36 55h78l9 19H27Z" stroke="#8af5a2" fill="#8af5a225"/>
            <path d="M112 8h26v23h-26Z" stroke="#ffaadb" fill="#ffaadb22"/>
          </svg>
          <div id="prompt"></div>
        </div>
        <canvas id="image" aria-label="Drag on the image to draw a rectangle" hidden></canvas>
      </div>
      <div class="row spread" id="tools" hidden>
        <div class="row">
          <button id="undo" title="Undo rectangle" aria-label="Undo rectangle">${icon("undo")}<span class="wide">Undo</span></button>
          <button id="pan" title="Move image" aria-label="Move image" aria-pressed="false">${icon("hand-back-right-outline")}<span class="wide">Move</span></button>
          <button id="clear" title="Clear image" aria-label="Clear image">${icon("image-remove")}</button>
        </div>
        <div class="row">
          <button id="minus" aria-label="Zoom out">${icon("minus")}</button>
          <button id="fit" aria-label="Fit image" title="Fit image">1×</button>
          <button id="plus" aria-label="Zoom in">${icon("plus")}</button>
        </div>
      </div>
      <div class="pad stack">
        <div id="guide"><span id="number" class="step"></span>
          <div><h3 id="task"></h3><p id="hint"></p></div>
        </div>
        <small id="help" hidden>Drag to mark. Pinch or use ± for detail. Move with two fingers or the hand tool.</small>
        <div class="row end">
          <button id="check" title="Compare this still with the current draft">Test match</button>
          <button id="use" class="primary">Use lane</button>
        </div>
      </div>
    </section>
    <aside>
      <div class="stack">
        <div class="row"><span class="step">1</span><h2>Lane calibration</h2></div>
        <button id="lane" aria-pressed="true"></button>
      </div>
      <div class="stack">
        <div class="row"><span class="step">2</span><h2>Vehicle references</h2></div>
        <select id="vehicle" aria-label="Vehicle alias"></select>
        <div class="tabs"><button id="front"></button><button id="rear"></button></div>
        <small>Mark both ends of the same vehicle. ELMA compares visual features without reading plate numbers.</small>
        <button id="remove" class="plain danger">Remove vehicle</button>
      </div>
      <div class="stack">
        <div class="row"><span class="step">3</span><h2>Private profile</h2></div>
        <p id="saveHint"></p>
        <button id="save" class="primary">Save calibration</button>
        <small>Only zones and visual descriptors are saved. Stills expire after 3 minutes. Drafts expire after 15 minutes of inactivity or when you leave.</small>
        <button id="discard" class="plain">Close draft</button>
        <button id="delete" class="plain danger">Delete saved calibration</button>
      </div>
    </aside>
  </div>
  <section id="next" class="pad stack" hidden>
    <h2>Enable monitoring in the integration</h2>
    <p>${directions}. Choose this camera, the arriving side and vehicle aliases, then confirm background monitoring.</p>
    <a href="${SETTINGS}">Open integration ${icon("arrow-right")}</a>
  </section>
</main>`;

function allowed(ha) {
  if (!ha?.user?.is_admin || ha.connected === false || !ha.callApi) return false;
  if (!window.isSecureContext || !(location.protocol === "https:" ||
      ["127.0.0.1","localhost","[::1]"].includes(location.hostname))) return false;
  try {
    return new URL(ha.auth?.data?.hassUrl || location.origin).origin === location.origin;
  } catch { return false; }
}

// Re-encode locally to remove EXIF, location and filename before upload.
async function encodePhoto(file) {
  if (!["image/jpeg","image/png"].includes(file.type) || file.size > 24*1024*1024) throw Error();
  const raw = await createImageBitmap(file);
  const canvas = document.createElement("canvas");
  try {
    const scale = Math.min(1,4096/raw.width,2304/raw.height);
    canvas.width = Math.floor(raw.width*scale);
    canvas.height = Math.floor(raw.height*scale);
    canvas.getContext("2d").drawImage(raw,0,0,canvas.width,canvas.height);
    for (const quality of [.94,.84,.72,.6]) {
      const data = canvas.toDataURL("image/jpeg",quality);
      if (data.startsWith("data:image/jpeg;base64,") && data.length <= 2400023) return data.slice(23);
    }
    throw Error();
  } finally {
    raw.close();
    canvas.width = canvas.height = 1;
  }
}

async function release(ha,draft) {
  if (draft && allowed(ha)) {
    try { await ha.callApi("POST",API,{action:"close",draft}); } catch {}
  }
}

class ElmaArrivals extends HTMLElement {
  #ha;
  #epoch = 0;
  #draft;
  #shot;
  #expiry;
  #idle;
  #raw;
  #boxes = [];
  #touches = new Map();
  #drag;
  #zoom = 1;
  #left = 0;
  #top = 0;
  #pan = false;
  #mode = "lane";
  #busy = false;
  #dirty = false;
  #active = false;
  #lastCall = Promise.resolve();
  #timer;
  #reading;
  #readiness;
  #cameras = [];
  #selected;
  #path;
  #resize;
  #$ = id => this.shadowRoot.getElementById(id);
  constructor() {
    super();
    this.attachShadow({mode:"open"}).innerHTML = template;
    const $ = this.#$;
    for (const id of ["refresh","prepare","reopen","capture","check","save","remove","delete","use","lane","front","rear",
      "choose","undo","pan","clear","minus","plus","fit","discard"]) {
      $(id).onclick = () => this.#click(id);
    }
    $("camera").onchange = () => this.#select($("camera").value);
    $("vehicle").onchange = () => this.#edit("front");
    $("file").onchange = () => {
      const file = $("file").files[0];
      $("file").value = "";
      if (file && this.#draft && !this.#busy) this.#request("upload",{},file);
    };
    const image = $("image");
    image.onpointerdown = e => this.#down(e);
    image.onpointermove = e => this.#move(e);
    image.onpointerup = e => this.#up(e);
    image.onpointercancel = image.onlostpointercapture = e => {
      if (this.#touches.has(e.pointerId)) this.#cancel();
    };
    image.onwheel = e => {
      if (this.#busy || !this.#raw || this.#touches.size) return;
      e.preventDefault();
      this.#scale(this.#zoom * (e.deltaY < 0 ? 1.25 : .8),this.#point(e));
    };
    this.#resize = new ResizeObserver(()=>this.#paint());
    for (const link of this.shadowRoot.querySelectorAll("a")) {
      link.onclick = e => {
        if (!this.#discard()) e.preventDefault();
        else if (!e.metaKey && !e.ctrlKey && !e.shiftKey) this.#leave();
      };
    }
  }

  set hass(ha) {
    if (ha?.user?.id !== this.#ha?.user?.id || ha?.connection !== this.#ha?.connection ||
        !allowed(ha)) this.#leave();
    this.#ha = ha;
    this.toggleAttribute("dark",ha?.themes?.darkMode ?? matchMedia("(prefers-color-scheme:dark)").matches);
    this.#start();
  }
  connectedCallback() {
    this.#path = location.pathname;
    this.#resize.observe(this.#$("stage"));
    window.addEventListener("pagehide",this.#leave);
    window.addEventListener("pageshow",this.#start);
    window.addEventListener("location-changed",this.#navigation);
    window.addEventListener("popstate",this.#navigation);
    document.addEventListener("visibilitychange",this.#visibility);
    this.#start();
  }
  disconnectedCallback() {
    this.#resize.disconnect();
    window.removeEventListener("pagehide",this.#leave);
    window.removeEventListener("pageshow",this.#start);
    window.removeEventListener("location-changed",this.#navigation);
    window.removeEventListener("popstate",this.#navigation);
    document.removeEventListener("visibilitychange",this.#visibility);
    this.#leave();
  }
  #navigation = () => location.pathname === this.#path ? this.#start() : this.#leave();
  #visibility = () => {
    if (document.hidden) {
      this.#stopPolling();
      this.#wipe();
    } else {
      this.#start();
      this.#poll();
    }
  };
  #start = () => {
    if (!this.isConnected || this.#active || this.#path !== location.pathname || document.hidden) return;
    if (!allowed(this.#ha)) {
      this.#$("refresh").disabled = true;
      this.#message("Open this panel as an administrator over a secure Home Assistant connection.",true);
      return;
    }
    this.#active = true;
    this.#request("list");
  };
  #leave = () => {
    this.#active = false;
    this.#close();
    this.#cameras = [];
    this.#$("camera").replaceChildren();
    this.#message("");
    this.#render();
  };
  #close() {
    ++this.#epoch;
    this.#stopPolling();
    this.#readiness = undefined;
    clearTimeout(this.#idle);
    const ha = this.#ha, id = this.#draft?.draft;
    if (id) this.#lastCall = this.#lastCall.then(()=>release(ha,id));
    this.#draft = this.#selected = undefined;
    this.#dirty = this.#busy = false;
    this.#mode = "lane";
    this.#$("file").value = "";
    this.#$("vehicle").replaceChildren();
    this.#wipe();
  }
  #wipe() {
    clearTimeout(this.#expiry);
    this.#raw?.close();
    this.#raw = this.#shot = undefined;
    this.#boxes = [];
    this.#pan = false;
    this.#zoom = 1;
    this.#left = this.#top = 0;
    const image = this.#$("image");
    image.width = image.height = 1;
    this.#cancel();
    this.#render();
  }
  #message(text,error=false,preparation=false) {
    const notice = this.#$("notice");
    notice.textContent = text;
    notice.dataset.error = String(error);
    notice.dataset.preparation = String(preparation);
    notice.hidden = !text;
  }
  #discard() {
    return !(this.#dirty || this.#shot) || confirm("Discard unsaved work for this camera?");
  }
  #select(value) {
    if (this.#busy || !this.#discard()) {
      this.#$("camera").value = this.#selected?.id ?? "";
      return;
    }
    this.#close();
    this.#message("");
    this.#selected = this.#cameras.find(cam=>cam.id === value);
    if (this.#selected && !this.#selected.monitoring) this.#request("open",{camera:value});
    else this.#poll();
    this.#render();
  }
  #edit(mode) {
    this.#mode = mode;
    this.#message("");
    this.#wipe();
    this.#$("editor").scrollIntoView({block:"nearest"});
  }
  #click(id) {
    const $ = this.#$;
    if (!this.#active || this.#busy || !allowed(this.#ha) || $(id).disabled) return;
    if (id === "refresh") {
      if (this.#selected) this.#poll(true);
      else this.#request("list");
      return;
    }
    if (id === "reopen" && !this.#draft && this.#readiness?.monitoring === false) {
      return this.#request("open",{camera:this.#selected.id});
    }
    if (!this.#draft) return;
    const vehicle = $("vehicle").value;
    switch(id) {
      case "prepare": {
        if (!this.#canPrepare()) return;
        const question = "Set fixed view for " + this.#selected.name + "?\n\n" +
          this.#readiness.reasons.join(" ") +
          "\n\nELMA will check again and turn off only active modes among Motion tracking, Human tracking, Pan and tilt cruise and AI frame. " +
          "These settings stay off and may affect coverage. ELMA will not move the camera, change detection settings or turn on the camera.";
        if (confirm(question)) this.#request("prepare",{confirm:true});
        return;
      }
      case "discard": $("camera").value = ""; return this.#select("");
      case "front": case "rear": case "lane": return this.#edit(id);
      case "choose": return $("file").click();
      case "undo": this.#boxes.pop(); this.#paint(); this.#message(""); return this.#render();
      case "clear": this.#message(""); return this.#wipe();
      case "pan": this.#pan = !this.#pan; return this.#render();
      case "plus": case "minus": case "fit":
        return this.#scale(id === "fit" ? 1 : this.#zoom * (id === "plus" ? 1.5 : 1/1.5));
      case "remove":
        if (confirm("Remove both views of " + vehicle + " from this draft?")) this.#request("remove",{vehicle});
        return;
      case "delete":
        if (confirm("Permanently delete this camera’s saved calibration and all its vehicle references?")) this.#request("delete");
        return;
      case "check": return this.#request("check",{shot:this.#shot});
      case "use": return this.#mode === "lane"
        ? this.#request("lane",{shot:this.#shot,boxes:this.#boxes})
        : this.#request("reference",{shot:this.#shot,vehicle,side:this.#mode,box:this.#boxes[0]});
      case "capture": case "save": return this.#request(id);
    }
  }

  #stopPolling() {
    clearTimeout(this.#timer);
    this.#reading = undefined;
  }
  #canPrepare() {
    const info = this.#readiness;
    return !!this.#draft && !this.#selected.monitoring && info?.id === this.#selected.id &&
      info.fixed === false && info.can_prepare === true && info.reasons.length > 0 &&
      !this.#reading && !this.#busy && !document.hidden;
  }
  #renderReadiness() {
    const $ = this.#$, cam = this.#selected, info = this.#readiness;
    const refresh = $("refresh");
    refresh.disabled = !this.#active || this.#busy || !!this.#reading;
    refresh.title = cam ? "Recheck camera settings with Xiaomi" : "Refresh cameras";
    refresh.setAttribute("aria-label",refresh.title);
    refresh.setAttribute("aria-busy",String(!!this.#reading?.manual));
    $("fixed").hidden = !cam;
    const label = !cam ? "" : info?.fixed ? "Fixed view ready" :
      info ? "Fixed view required" : info === null ? "Settings unavailable · retrying" : "Checking settings…";
    if ($("fixed").textContent !== label) $("fixed").textContent = label;
    $("fixed").dataset.ready = String(!!info?.fixed);
    $("reopen").hidden = !!this.#draft || this.#busy || info?.monitoring !== false;
    const reasons = info && !info.fixed ? info.reasons.join(" ") : "";
    $("warning").hidden = !reasons;
    if ($("reasons").textContent !== reasons) $("reasons").textContent = reasons;
    const suggested = !!reasons && !!info.can_prepare && !info.monitoring;
    $("automatic").hidden = !suggested;
    $("prepare").hidden = !suggested || !this.#draft;
    $("prepare").disabled = !this.#canPrepare();
  }
  #acceptStatus(result) {
    // A one-time preparation notice must not contradict a subsequent check.
    const notice = this.#$("notice");
    if (notice.dataset.preparation === "true" &&
        (notice.dataset.error === "true" ? result?.fixed === true : result?.fixed !== true)) {
      this.#message("");
    }
    if (!result || result.id !== this.#selected.id ||
        typeof result.monitoring !== "boolean" || typeof result.fixed !== "boolean" ||
        typeof result.can_prepare !== "boolean" || !Array.isArray(result.reasons) ||
        !result.reasons.every(s=>typeof s==="string" && s.trim())) {
      this.#readiness = null;
      return;
    }
    this.#readiness = result;
    if (this.#selected.monitoring !== result.monitoring) {
      this.#selected.monitoring = result.monitoring;
      this.#render();
    }
  }
  #denied(error) {
    if (![error?.status,error?.status_code,error?.response?.status].some(s=>s===401 || s===403)) return false;
    this.#close();
    this.#cameras = [];
    this.#$("camera").replaceChildren();
    this.#message("Camera access unavailable. Check your permissions and refresh the camera list.",true);
    this.#render();
    return true;
  }
  #poll(manual=false) {
    const cam = this.#selected;
    if (!cam || this.#reading || this.#busy || !this.#active || document.hidden || !allowed(this.#ha)) return;
    clearTimeout(this.#timer);
    if (this.#touches.size && !manual) {
      this.#timer = setTimeout(()=>this.#poll(),1000);
      return;
    }
    const token = this.#reading = {manual};
    const current = () => this.#reading === token && cam === this.#selected &&
      this.#active && this.isConnected && !document.hidden && allowed(this.#ha);
    this.#renderReadiness();
    // Serialize with draft operations. Status has no shot, draft or idle-timer
    // side effects. Only a manual refresh requests a fresh Xiaomi settings read.
    this.#lastCall = this.#lastCall.then(async ()=>{
      if (!current() || this.#busy) return;
      const body = {action:"status",camera:cam.id};
      if (manual) body.refresh = true;
      const result = await this.#ha.callApi("POST",API,body);
      if (current() && !this.#busy && !this.#touches.size) this.#acceptStatus(result);
    }).catch(error=>{
      if (current() && !this.#denied(error)) this.#readiness = null;
    }).finally(()=>{
      if (this.#reading !== token) return;
      this.#reading = undefined;
      this.#renderReadiness();
      if (!this.#busy) this.#timer = setTimeout(()=>this.#poll(),10000);
    });
  }

  async #request(action,extra={},file) {
    if (this.#busy || !this.#active || !allowed(this.#ha)) return;
    if (this.#selected?.monitoring) return;
    clearTimeout(this.#timer);
    const ha = this.#ha, epoch = this.#epoch, $ = this.#$;
    const current = () => this.#active && this.isConnected && epoch === this.#epoch && allowed(this.#ha);
    const body = {action,...extra};
    if (this.#draft) body.draft = this.#draft.draft;
    if (action === "upload" || action === "capture") this.#wipe();
    this.#busy = true;
    this.#message("");
    this.#render();
    try {
      if (file) {
        body.image = await encodePhoto(file);
        if (!current() || document.hidden) return;
      }
      await this.#lastCall;
      if (!current()) return;
      const call = Promise.resolve(ha.callApi("POST",API,body));
      this.#lastCall = call.then(result=>{
        if (!current() && action === "open") return release(ha,result?.draft);
      },()=>{});
      const result = await call;
      if (!current()) {
        return;
      }
      if (action !== "list") {
        clearTimeout(this.#idle);
        this.#idle = setTimeout(()=>{
          this.#close();
          $("camera").value = "";
          this.#message("Setup expired. Select a camera again to continue.");
        },900000);
      }
      if (typeof result?.error === "string") return this.#message(result.error,true,action === "prepare");
      if (action === "list") {
        if (!Array.isArray(result?.cameras)) throw Error();
        this.#cameras = result.cameras;
        $("camera").replaceChildren(new Option("Select a CW700S",""),
          ...this.#cameras.map(cam=>new Option(cam.name,cam.id)));
        if (!this.#cameras.length) this.#message("No eligible CW700S cameras found in this integration.");
      } else if (action === "capture" || action === "upload") {
        if (document.hidden) return;
        if (!result.shot || typeof result.image !== "string" || result.image.length > 2400000) throw Error();
        const bytes = Uint8Array.from(atob(result.image),c=>c.charCodeAt(0));
        const bitmap = await createImageBitmap(new Blob([bytes],{type:"image/jpeg"}));
        bytes.fill(0);
        if (!current() || document.hidden || bitmap.width !== result.width || bitmap.height !== result.height) {
          bitmap.close();
          if (current() && !document.hidden) throw Error();
          return;
        }
        this.#shot = result.shot;
        this.#raw = bitmap;
        this.#expiry = setTimeout(()=>{
          this.#wipe();
          this.#message("Still expired. Capture or choose a new image.");
        },180000);
      } else if (action === "prepare") {
        this.#acceptStatus(result);
        if (this.#readiness?.fixed) this.#message("Fixed view confirmed. Check framing before monitoring.",false,true);
      } else if (action === "check") {
        if (typeof result.message !== "string") throw Error();
        this.#message(result.message);
      } else {
        if (!result.draft || !result.vehicles || typeof result.lane !== "boolean") throw Error();
        this.#draft = result;
        this.#dirty = ["lane","reference","remove"].includes(action);
        const vehicle = $("vehicle").value || SLOTS[0];
        if (action === "open" || action === "delete") this.#mode = "lane";
        if (action === "reference" && extra.side === "front" && !result.vehicles[vehicle]?.includes("rear")) {
          this.#mode = "rear";
        }
        if (action === "lane") this.#mode = "front";
        this.#wipe();
        if (action === "save") {
          this.#message("Calibration saved. Confirm monitoring separately in the integration.");
          $("next").scrollIntoView({block:"nearest"});
        } else if (action === "delete") this.#message("Saved calibration deleted.");
        else if (this.#dirty) this.#message("Draft updated. Save calibration to keep your changes.");
      }
    } catch (error) {
      if (current() && !this.#denied(error)) this.#message(file ? "Unable to use this image. Choose a smaller JPEG or PNG." :
        "Unable to complete that step. Check your connection or refresh the camera list.",true);
    } finally {
      if (current()) { this.#busy = false; this.#render(); this.#paint(); this.#poll(); }
    }
  }

  #render() {
    const $ = this.#$, cam = this.#selected, draft = this.#draft, busy = this.#busy;
    this.setAttribute("aria-busy",String(busy));
    $("camera").disabled = !this.#active || busy || !this.#cameras.length;
    this.#renderReadiness();
    $("grid").hidden = !draft || cam?.monitoring;
    $("empty").hidden = !!draft || !!cam || !this.#active;
    $("next").hidden = !(cam?.monitoring || (draft?.saved && !this.#dirty));
    $("next").querySelector("h2").textContent = cam?.monitoring ? "Manage monitoring" : "Enable monitoring in the integration";
    $("next").querySelector("p").textContent = directions + (cam?.monitoring
      ? ". Choose this camera, select Off and save before editing its calibration. Return here to recheck the camera."
      : ". Choose this camera, the arriving side and vehicle aliases, then confirm background monitoring. Enabling monitoring automatically turns off active movement modes. They stay off and may affect coverage.");
    $("status").textContent = busy ? "Working…" : !cam ? "" : cam.monitoring ? "Monitoring on" :
      this.#dirty ? "Unsaved changes" : draft?.saved ? "Saved profile" : draft ? "New profile" : "Setup unavailable";
    $("status").dataset.ready = String(!busy && !this.#dirty && !!draft?.saved);
    if (!draft) return;
    const alias = $("vehicle").value || SLOTS[0], sides = draft.vehicles[alias] || [];
    const lane = this.#mode === "lane", photo = !!this.#shot;
    const complete = SLOTS.filter(v=>["front","rear"].every(s=>draft.vehicles[v]?.includes(s))).length;
    const partial = Object.values(draft.vehicles).length > complete;
    const ready = draft.lane && complete > 0 && !partial;
    const n = this.#boxes.length, done = n === (lane ? 4 : 1);
    const count = n + (done ? 0 : 1);
    const vehicle = "Vehicle " + alias.slice(8);
    $("title").textContent = lane ? "Lane setup" : vehicle + " · " + this.#mode;
    $("prompt").textContent = lane ? "Use a full, uncropped view of the approach lane." :
      "Use a clear " + this.#mode + " view with the plate and surrounding bodywork visible.";
    $("placeholder").hidden = photo;
    $("image").hidden = $("tools").hidden = $("help").hidden = !photo;
    $("number").textContent = done ? "✓" : String(count);
    $("number").style.setProperty("--marker",COLORS[count-1]);
    const step = done ? ["Review the selection","Undo to redraw, or add this selection to your draft."] :
      lane ? STEPS[n] : ["Mark the " + this.#mode + " plate","Draw tightly around the whole bright plate, at least 96 pixels wide. Keep the bumper visible in the photo."];
    $("task").textContent = (!done && lane ? count + " of 4 · " : "") + step[0];
    $("hint").textContent = step[1];
    $("vehicle").replaceChildren(...SLOTS.map(v=>{
      const refs = draft.vehicles[v] ?? [];
      return new Option(v + (refs.length === 2 ? " · Complete" : refs.length ? " · 1 of 2" : ""),v);
    }));
    $("vehicle").value = alias;
    for (const side of ["front","rear"]) {
      $(side).textContent = (side === "front" ? "Front" : "Rear") + (sides.includes(side) ? " ✓" : "");
      $(side).setAttribute("aria-pressed",String(this.#mode === side));
    }
    $("lane").textContent = draft.lane ? "Lane marked ✓ · Redraw" : "Mark lane";
    $("lane").setAttribute("aria-pressed",String(lane));
    $("saveHint").textContent = !draft.lane ? "Mark all four rectangles to define the lane." :
      partial ? "Complete both views or remove any unfinished vehicles." :
      !complete ? "Add both views for at least one vehicle." :
      complete + (complete === 1 ? " vehicle ready" : " vehicles ready") + " · Both views marked";
    for (const id of ["capture","choose","vehicle","front","rear","lane","clear","discard","fit"]) $(id).disabled = busy;
    $("remove").hidden = !sides.length;
    $("remove").disabled = $("delete").disabled = busy;
    $("delete").hidden = !draft.saved;
    $("save").disabled = busy || !this.#dirty || !ready;
    $("check").disabled = busy || !ready || !photo;
    $("use").disabled = busy || !done || !photo;
    $("use").textContent = lane ? "Use lane" : "Use " + this.#mode + " view";
    $("undo").disabled = busy || !n;
    $("fit").textContent = (Math.round(this.#zoom * 10)/10) + "×";
    $("minus").disabled = $("pan").disabled = busy || this.#zoom <= 1;
    $("plus").disabled = busy || this.#zoom >= 10;
    $("pan").setAttribute("aria-pressed",String(this.#pan));
    $("image").dataset.pan = String(this.#pan);
  }

  #view() {
    const {width:w,height:h} = this.#$("image").getBoundingClientRect();
    const scale = Math.min(w / this.#raw.width,h / this.#raw.height) * this.#zoom;
    const width = this.#raw.width * scale, height = this.#raw.height * scale;
    const dx = Math.max(0,(width-w)/2), dy = Math.max(0,(height-h)/2);
    this.#left = Math.min(dx,Math.max(-dx,this.#left));
    this.#top = Math.min(dy,Math.max(-dy,this.#top));
    return {w,h,width,height,x:(w-width)/2+this.#left,y:(h-height)/2+this.#top};
  }
  #paint() {
    if (!this.#raw) return;
    const {w,h,width,height,x,y} = this.#view();
    if (!w || !h) return;
    const c = this.#$("image"), dpr = Math.min(2,devicePixelRatio);
    c.width = Math.round(w*dpr);
    c.height = Math.round(h*dpr);
    const ctx = c.getContext("2d");
    ctx.scale(dpr,dpr);
    ctx.drawImage(this.#raw,x,y,width,height);
    const boxes = [...this.#boxes];
    if (this.#drag?.box) boxes.push(this.#drag.box);
    boxes.forEach(([a,b,r,s],i)=>{
      const l = x+a*width, t = y+b*height, bw = (r-a)*width, bh = (s-b)*height;
      ctx.lineWidth = 4;
      ctx.strokeStyle = "#071725ad";
      ctx.strokeRect(l,t,bw,bh);
      ctx.lineWidth = 2;
      ctx.strokeStyle = ctx.fillStyle = COLORS[i];
      ctx.strokeRect(l,t,bw,bh);
      if (this.#mode === "lane") {
        ctx.fillRect(l,t,21,21);
        ctx.font = "bold 13px system-ui";
        ctx.fillStyle = "#121e2a";
        ctx.fillText(String(i+1),l+6,t+15);
      }
    });
  }
  #point(e) {
    const {left,top} = this.#$("image").getBoundingClientRect();
    return [e.clientX-left,e.clientY-top];
  }
  #normalized([a,b]) {
    const {x,y,width,height} = this.#view();
    return [(a-x)/width,(b-y)/height];
  }
  #scale(level,from,to=from) {
    if (!this.#raw) return;
    const {w,h} = this.#view(), next = Math.min(10,Math.max(1,level));
    const [a,b] = from ?? [w/2,h/2], [x,y] = to ?? [a,b];
    this.#left = x-w/2 - (a-w/2-this.#left) * next/this.#zoom;
    this.#top = y-h/2 - (b-h/2-this.#top) * next/this.#zoom;
    this.#zoom = next;
    if (next === 1) this.#pan = false;
    this.#paint();
    this.#render();
  }
  #cancel() {
    this.#touches.clear();
    this.#drag = undefined;
    this.#paint();
  }
  #down(e) {
    if (!this.#raw || this.#busy || e.button !== 0) return;
    e.preventDefault();
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { return; }
    const point = this.#point(e);
    this.#touches.set(e.pointerId,point);
    if (this.#touches.size > 1) { this.#drag = undefined; this.#paint(); return; }
    const origin = this.#normalized(point);
    if (this.#pan) this.#drag = {move:true};
    else if (origin.every(v=>0 <= v && v <= 1) && this.#boxes.length < (this.#mode === "lane" ? 4 : 1)) {
      this.#drag = {origin};
    }
  }
  #move(e) {
    if (!this.#raw || this.#busy || !this.#touches.has(e.pointerId)) return;
    const prev = this.#touches.get(e.pointerId), point = this.#point(e);
    this.#touches.set(e.pointerId,point);
    if (this.#touches.size === 2) {
      const [a,b] = [...this.#touches.values()].find(p=>p!==point);
      const length = p=>Math.max(1,Math.hypot(p[0]-a,p[1]-b));
      const middle = p=>[(p[0]+a)/2,(p[1]+b)/2];
      this.#scale(this.#zoom*length(point)/length(prev),middle(prev),middle(point));
    } else if (this.#drag?.move) {
      this.#left += point[0]-prev[0];
      this.#top += point[1]-prev[1];
      this.#paint();
    } else if (this.#drag?.origin) {
      const [x,y] = this.#drag.origin;
      const [a,b] = this.#normalized(point).map(v=>Math.min(1,Math.max(0,v)));
      this.#drag.box = [Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)];
      this.#paint();
    }
  }
  #up(e) {
    if (!this.#touches.has(e.pointerId)) return;
    this.#move(e);
    this.#touches.delete(e.pointerId);
    const box = this.#drag?.box;
    if (box && box[2]>box[0] && box[3]>box[1]) {
      this.#boxes.push(box);
      this.#message("");
    }
    this.#drag = undefined;
    this.#paint();
    this.#render();
  }
}

if (!customElements.get("elma-arrivals")) customElements.define("elma-arrivals",ElmaArrivals);
