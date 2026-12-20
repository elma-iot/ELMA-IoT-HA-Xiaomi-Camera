// Local Lovelace card. No global dialog overrides, service templates or stream URLs.
import {styles} from "./elma-style.js";
import {CameraGestures} from "./elma-gestures.js";
import "./elma-mic.js";

const ACTIONS = ["left", "right", "up", "down", "stop"];
const OPPOSITE = {left:"right", right:"left", up:"down", down:"up"};
const DOMAINS = {siren:"siren", night_vision:"select", spotlight:"switch", brightness:"number"};
const LENS = [1,2.8,3,6,9];
const zoomKey = n => "zoom_"+String(n).replace(".","_");
const LOCAL = [1,1.5,2,3,4,6,8];
const TOOLS = ["ptz","speaker","microphone","alarm","spotlight","night_vision","presets"];
const icon = (action, name, title) =>
  `<button type="button" data-action="${action}" aria-label="${title}" title="${title}">
    <ha-icon icon="mdi:${name}" aria-hidden="true"></ha-icon></button>`;
const markup = `
<style>${styles}</style>
<ha-card>
  <dialog open aria-label="Camera viewer">
    <div class="stage">
      <div id="picture"></div>
      <div id="shade"></div>
      <div id="surface" role="button" tabindex="0" aria-label="Expand camera"></div>
      <button type="button" id="retry" class="glass" data-action="retry" hidden>Retry video</button>
      <header>
        <div class="glass" id="title"><span id="status">Connecting</span><span id="name"></span></div>
        <div id="window" class="row glass">
          ${icon("show","eye-off-outline","Hide controls")}
          ${icon("expand","fullscreen","Expand camera")}
        </div>
      </header>
      <div class="bottom">
        <div id="pad" aria-label="Move camera" class="glass" role="group" hidden>
          ${icon("up","chevron-up","Tilt up")}${icon("left","chevron-left","Pan left")}
          ${icon("stop","stop","Stop nudge")}${icon("right","chevron-right","Pan right")}
          ${icon("down","chevron-down","Tilt down")}
        </div>
        <div id="zoom" class="row glass" hidden>
          ${icon("out","minus","Zoom out")}
          <button id="level" type="button" data-action="reset" title="Reset zoom">1×</button>
          ${icon("in","plus","Zoom in")}
        </div>
        <div id="actions" class="row glass" hidden>
          ${icon("listen","volume-off","Listen to camera audio")}
          <elma-overlay-mic hidden></elma-overlay-mic>
          ${icon("mic_help","microphone-off","Microphone setup")}
          ${icon("settings","lightbulb-outline","Lighting and positions")}
          ${icon("alarm","bullhorn-outline","Siren controls")}
        </div>
      </div>
      <div id="notice" class="glass" role="status" aria-live="polite" hidden></div>
      <div id="scrim" hidden></div>
      <section class="glass" id="panel" role="group" aria-labelledby="panel-title" hidden>
        <div class="line"><h3 id="panel-title"></h3>${icon("dismiss","close","Close panel")}</div>
        <div id="settings-panel">
          <div class="line" id="lamp-line">Spotlight<button class="pill" data-action="lamp"></button></div>
          <label id="light-level">Brightness <output id="level-label"></output>
            <input type="range" min="0" max="100" aria-label="Spotlight brightness" step="1">
          </label>
          <label class="line" id="night-line">Night vision<select aria-label="Night vision"></select></label>
          <div id="preset-line"><p>Saved positions</p><div class="presets">
            ${[1,2,3].map(n => `<button class="pill" data-action="preset_${n}">${n}</button>`).join("")}
          </div></div>
        </div>
        <div id="confirm-panel"><p id="warning"></p>
          <button class="pill wide" data-action="confirm"></button>
        </div>
      </section>
    </div>
  </dialog>
</ha-card>`;

function flags(input, keys) {
  if (input === undefined) input = {};
  if (!input || typeof input !== "object" || Array.isArray(input)
      || Object.entries(input).some(([k,v]) => !keys.includes(k) || typeof v !== "boolean")) {
    throw Error("Use true or false for " + keys.join(", "));
  }
  return Object.fromEntries(keys.map(k => [k,input[k] !== false]));
}

function settings(c) {
  if (typeof c?.entity !== "string" || !/^camera\.[a-z0-9_]{1,128}$/.test(c.entity)) {
    throw Error("Choose an ELMA camera, for example camera.camera_1");
  }
  const zoom = c.zoom ?? "auto", drag = c.drag_direction ?? "grab";
  const seconds = c.alarm_duration ?? 3;
  if (!["auto","digital","camera","off"].includes(zoom)) throw Error("zoom must be auto, digital, camera or off");
  if (c.mute_while_talking !== undefined && typeof c.mute_while_talking !== "boolean")
    throw Error("Use true or false for mute_while_talking");
  if (!["grab","follow"].includes(drag)) throw Error("drag_direction must be grab or follow");
  if (!Number.isInteger(seconds) || seconds < 1 || seconds > 5) throw Error("alarm_duration must be 1 to 5 seconds");
  if (c.name !== undefined && typeof c.name !== "string") throw Error("Use text for the camera name");
  if (c.tap_to_expand !== undefined && typeof c.tap_to_expand !== "boolean") throw Error("Use true or false for tap_to_expand");
  return {entity:c.entity, name:c.name, zoom, drag, seconds, muteOnTalk:c.mute_while_talking === true, controls:flags(c.controls,TOOLS),
    gestures:flags(c.gestures,["drag","pinch","wheel"]), tap:c.tap_to_expand !== false};
}

// HA lazy-loads this native player with its picture card. Never construct a second live view.
let nativeModule;
async function playerReady() {
  if (customElements.get("ha-camera-stream")) return;
  if (!nativeModule) {
    nativeModule = (async () => {
      const helpers = await window.loadCardHelpers();
      helpers.createCardElement({type:"picture-entity",entity:"camera.example",camera_view:"live"});
      let timer;
      try {
        await Promise.race([
          customElements.whenDefined("ha-camera-stream"),
          new Promise((_,reject) => { timer = setTimeout(() => reject(Error("Player unavailable")),12000); })
        ]);
      } finally { clearTimeout(timer); }
    })().catch(error => { nativeModule = null; throw error; });
  }
  await nativeModule;
}

class ElmaCameraCard extends HTMLElement {
  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(id => id.startsWith("camera.") && hass.states[id].attributes.elma_overlay);
    return {entity:entity || "camera.example"};
  }

  constructor() {
    super();
    this.attachShadow({mode:"open"}).innerHTML = markup;
    this.find = selector => this.shadowRoot.querySelector(selector);
    this.ui = Object.fromEntries(Array.from(this.shadowRoot.querySelectorAll("[id]"), e => [e.id,e]));
    this.buttons = Object.fromEntries(Array.from(this.shadowRoot.querySelectorAll("[data-action]"), e => [e.dataset.action,e]));
    this.mic = this.find("elma-overlay-mic");
    this.stage = this.find(".stage");
    this.dialog = this.find("dialog");
    this.range = this.find("input");
    this.night = this.find("select");
    this.epoch = 0;
    this.inView = false;
    this.muted = true;
    this.busy = new Set();
    this.shadowRoot.addEventListener("click", e => {
      if (!e.isTrusted) return;
      const button = e.target.closest("button[data-action]");
      if (!button || button.disabled || button.closest("[hidden]")) return;
      e.stopPropagation();
      this.onAction(button.dataset.action);
    });
    this.dialog.addEventListener("cancel",e => {
      e.preventDefault();
      if (this.panel) this.hidePanel(); else this.expand(false);
    });
    this.ui.surface.addEventListener("keydown",e => {
      if (e.isTrusted && !e.repeat && [" ","Enter"].includes(e.key)) {
        e.preventDefault();
        this.expand(!this.large);
      }
    });
    this.ui.scrim.addEventListener("click", () => this.hidePanel());
    this.shadowRoot.addEventListener("keydown",e => {
      if (e.key === "Escape" && this.panel) {
        e.preventDefault();
        e.stopPropagation();
        this.hidePanel();
      }
    });
    this.range.addEventListener("input", e => {
      if (!e.isTrusted) return;
      this.adjusting = true;
      this.ui["level-label"].textContent = this.range.value + "%";
    });
    this.range.addEventListener("pointercancel", () => { this.adjusting = false; this.render(); });
    this.range.addEventListener("change", e => {
      this.adjusting = false;
      if (e.isTrusted) this.applySetting("brightness", this.range.valueAsNumber);
    });
    this.night.addEventListener("change", e => {
      if (e.isTrusted) this.applySetting("night_vision",this.night.value);
    });
    this.mic.addEventListener("elma-mic-state", e => {
      this.talking = e.detail.active;
      if (this.talking && this.cfg.muteOnTalk) this.mute(true);
      this.buttons.listen.disabled = this.listenLocked || !this.online || !!this.failed;
      this.touch?.cancel();
      this.notify(e.detail.message,this.talking);
    });
    this.visibility = () => this.sync();
    this.pause = () => this.silence();
  }

  setConfig(raw) {
    const next = settings(raw);
    this.releasePlayer();
    this.cfg = next;
    this.resetZoom();
    this.showControls(true);
    this.mic.setConfig({entity:next.entity});
    this.sync();
  }
  set hass(value) {
    if (this.ha && (value?.connection !== this.ha.connection || value?.user?.id !== this.ha.user?.id)) this.releasePlayer();
    this.ha = value;
    this.sync();
  }
  getCardSize() { return 5; }
  getGridOptions() { return {columns:12,rows:"auto",min_columns:6}; }
  get camera() { return this.ha?.states?.[this.cfg?.entity]; }
  get online() {
    const cam = this.camera;
    return this.isConnected && !document.hidden && this.ha?.connected !== false &&
      cam?.attributes?.elma_overlay === true && !["unavailable","unknown"].includes(cam.state) && (this.inView || this.large);
  }
  get live() { return this.online && this.playing && this.camera.state === "streaming"; }
  get showing() { return !this.stage.classList.contains("plain"); }
  get listenLocked() { return !!(this.talking && this.cfg?.muteOnTalk); }

  connectedCallback() {
    this.inView = false;
    this.touch = new CameraGestures(this.ui.surface,{
      enabled:kind => {
        const ready = this.live && !this.panel && this.showing && !this.talking;
        return {pan:!!(ready && this.cfg.gestures.drag && this.canPan),
          zoom:!!(ready && this.cfg.gestures[kind] && this.levels.length)};
      },
      pan:direction => this.move(this.cfg.drag === "follow" ? OPPOSITE[direction] : direction),
      zoom:(delta,x,y) => this.zoom(delta,x,y),
      tap:() => {
        if (!this.showing) this.showControls(true);
        else if (this.cfg?.tap && !this.large) this.expand(true);
        else this.showControls(false);
      }
    });
    this.observer = new IntersectionObserver(([entry]) => {
      this.inView = entry.isIntersecting;
      this.sync();
    });
    this.observer.observe(this);
    document.addEventListener("visibilitychange",this.visibility);
    window.addEventListener("pagehide",this.pause);
    window.addEventListener("blur",this.pause);
    this.sync();
  }
  disconnectedCallback() {
    this.observer?.disconnect();
    this.touch?.destroy();
    this.touch = null;
    document.removeEventListener("visibilitychange",this.visibility);
    window.removeEventListener("pagehide",this.pause);
    window.removeEventListener("blur",this.pause);
    this.releasePlayer();
    this.expand(false);
    clearTimeout(this.flashTimer);
  }
  sync() {
    if (!this.cfg || !this.ha || !this.isConnected) return;
    if (!this.online) {
      if (this.player || this.loading || this.failed) this.releasePlayer();
    } else if (this.player) {
      if (this.player.stateObj !== this.camera) this.player.stateObj = this.camera;
    } else if (!this.loading && !this.failed) this.start();
    this.render();
  }
  async start() {
    const token = ++this.epoch;
    this.loading = true;
    try {
      await playerReady();
      if (token !== this.epoch || !this.online) return;
      const player = this.player = document.createElement("ha-camera-stream");
      Object.assign(player,{stateObj:this.camera, muted:true, controls:false, aspectRatio:16/9, fitMode:"contain"});
      this.watchPlayer(player);
      player.addEventListener("camera-stream-status-changed", e => {
        if (this.player !== player) return;
        const s = e.detail || {};
        this.audioTrack = s.hasAudio;
        this.failed = !!(s.disconnected || s.unavailable);
        this.playing = !!(!this.failed && !s.connecting && s.type);
        if (!this.playing) this.silence();
        if (this.playing || this.failed) {
          clearTimeout(this.watch);
          this.watch = null;
        } else this.watchPlayer(player);
        this.render();
      });
      this.ui.picture.replaceChildren(player);
    } catch {
      if (token === this.epoch) {
        this.failed = true;
        this.notify("Camera player unavailable · refresh Home Assistant");
        this.render();
      }
    } finally {
      if (token === this.epoch) this.loading = false;
    }
  }
  watchPlayer(player) {
    if (this.watch) return;
    this.watch = setTimeout(() => {
      this.watch = null;
      if (this.player !== player || this.playing) return;
      this.failed = true;
      this.render();
    },25000);
  }
  releasePlayer() {
    this.epoch++;
    clearTimeout(this.watch);
    this.watch = null;
    this.silence();
    this.playing = this.failed = this.loading = false;
    this.player = null;
    this.ui.picture.replaceChildren();
    this.audioTrack = undefined;
    this.busy.clear();
    this.resetZoom();
    this.lastBindings = null;
    clearTimeout(this.flashTimer);
    this.ui.notice.hidden = true;
  }
  silence() {
    this.mic.end();
    this.mute(true);
    this.touch?.cancel();
    this.hidePanel();
  }
  mute(muted) {
    this.muted = muted;
    if (this.player) {
      this.player.muted = muted;
      const video = this.player.videoElement;
      if (video) video.muted = muted;
    }
    this.setIcon("listen",muted ? "volume-off" : "volume-high",muted ? "Listen to camera audio" : "Mute camera audio");
    this.buttons.listen.setAttribute("aria-pressed",String(!muted));
  }
  showControls(flag) {
    if (!flag) this.silence();
    this.stage.classList.toggle("plain",!flag);
    this.updateTouch();
    this.setIcon("show",flag ? "eye-off-outline" : "eye-outline",flag ? "Hide controls" : "Show controls");
  }
  expand(flag) {
    if (flag === !!this.large) return;
    this.touch?.cancel();
    this.mic.end();
    this.hidePanel();
    this.dialog.close();
    this.large = flag;
    if (flag) this.dialog.showModal();
    else {
      this.dialog.open = true;
      this.mute(true);
    }
    this.showControls(true);
    const label = flag ? "Close expanded view" : "Expand camera";
    this.ui.surface.setAttribute("aria-label",flag ? "Show or hide controls" : label);
    this.setIcon("expand",flag ? "close" : "fullscreen",label);
    this.sync();
    if (this.isConnected) this.buttons.expand.focus({preventScroll:true});
  }
  notify(message,hold=false) {
    if (this.talking && !hold) return;
    clearTimeout(this.flashTimer);
    this.ui.notice.textContent = message;
    this.ui.notice.hidden = !message;
    this.ui.notice.classList.toggle("talking",hold);
    if (!hold) this.flashTimer = setTimeout(() => { this.ui.notice.hidden=true; },2900);
  }
  setIcon(key,icon,title) {
    const b = this.buttons[key];
    b.querySelector("ha-icon").setAttribute("icon","mdi:"+icon);
    b.title = title;
    b.setAttribute("aria-label",title);
  }

  // The backend resolves this camera's registered entities. YAML never supplies a service target.
  target(key) {
    const id = this.camera?.attributes?.elma_controls?.[key];
    const domain = DOMAINS[key] || "button";
    if (typeof id !== "string" || !id.startsWith(domain+".") || !/^[a-z_]+\.[a-z0-9_]+$/.test(id)) return;
    const item = this.ha.states[id];
    if (!item || item.state === "unavailable") return;
    const source = this.ha.entities?.[this.cfg.entity], dest = this.ha.entities?.[id];
    if (source?.platform !== "elma_xiaomi_camera" || dest?.platform !== source.platform ||
        !source.device_id || source.device_id !== dest.device_id) return;
    return id;
  }
  row(key) { return this.ha?.states?.[this.target(key)]; }
  get canPan() {
    return this.cfg.controls.ptz && ACTIONS.every(key => this.target(key));
  }
  get levels() {
    const mode = this.cfg.zoom;
    if (mode === "off") return [];
    if (mode === "digital") return LOCAL;
    const ready = this.camera?.attributes?.elma_telephoto === 2.8 && LENS.every(n => this.target(zoomKey(n)));
    if (mode === "camera") return ready ? LENS : [];
    return ready && this.canPan ? LENS : LOCAL;
  }
  resetZoom() {
    this.index = 0;
    this.x = this.y = 0;
    this.ui.picture.style.transform = "";
  }
  async zoom(delta,x=.5,y=.5) {
    const levels = this.levels;
    if (!this.live || !levels.length || this.talking || this.panel) return;
    const index = delta === 0 ? 0 : Math.max(0,Math.min(levels.length-1,this.index+delta));
    if (index === this.index && delta) return;
    const next = levels[index];
    if (levels === LENS) {
      if (!await this.call(zoomKey(next),"press",{},"motion") || this.levels !== LENS) return;
      const kind = next === 1 ? "wide" : next === 2.8 ? "telephoto" : "hybrid";
      this.notify("Requested " + next + "× " + kind + " zoom for all viewers");
    } else {
      // Keep the scene under the cursor or pinch midpoint stationary.
      const scale = next / levels[this.index];
      const offset = (old,anchor) => Math.max(1-next,Math.min(0,anchor-(anchor-old)*scale));
      this.x = offset(this.x,x);
      this.y = offset(this.y,y);
      this.ui.picture.style.transform = `translate(${this.x*100}%,${this.y*100}%) scale(${next})`;
    }
    this.index = index;
    this.render();
  }
  move(key) {
    if (!this.cfg.controls.ptz || !ACTIONS.includes(key) || this.panel) return;
    if (key !== "stop" && (!this.canPan || !this.live || this.talking)) return;
    this.call(key,"press",{},key === "stop" ? "stop" : "motion");
  }
  async call(key,service,data,group,expected) {
    const id = this.target(key);
    if (!this.online || !this.showing || !id || (expected && id !== expected) || this.busy.has(group)) return false;
    if (group === "motion" && (!this.live || this.talking || performance.now() < (this.nextMotion || 0))) return false;
    if (group === "motion") this.nextMotion = performance.now()+300;
    const token = this.epoch;
    this.busy.add(group);
    try {
      await this.ha.callService(id.split(".")[0],service,data,{entity_id:id});
      return token === this.epoch && this.target(key) === id;
    } catch {
      if (token === this.epoch) this.notify(key === "siren" ?
        "Check the siren in Xiaomi Home now" : "Command unconfirmed · check camera");
      return false;
    } finally {
      if (token === this.epoch) this.busy.delete(group);
    }
  }
  onAction(key) {
    if (key === "retry" && this.failed && this.online) {
      this.releasePlayer();
      this.sync();
      return;
    }
    if (key === "expand") return this.expand(!this.large);
    if (key === "show") return this.showControls(!this.showing);
    if (key === "dismiss") return this.hidePanel(true);
    if (key === "confirm") return this.confirmAction();
    if (!this.online || !this.showing) return;
    if (key === "lamp") return this.applySetting("spotlight");
    if (this.panel && !key.startsWith("preset_")) return;
    if (ACTIONS.includes(key)) return this.move(key);
    if (key === "mic_help") {
      if (this.cfg.controls.microphone) this.notify(this.buttons.mic_help.title);
    } else if (key === "listen") {
      if (!this.cfg.controls.speaker || this.listenLocked) return;
      if (!this.muted) return this.mute(true);
      if (!this.camera.attributes.elma_audio) return this.notify("Enable HLS and audio in Camera preferences to listen");
      if (!this.live || !this.player?.videoElement || this.audioTrack === false) return this.notify("Waiting for a camera audio track");
      const player = this.player;
      this.mute(false);
      player.videoElement.play()?.catch(() => {
        if (this.player !== player) return;
        this.mute(true);
        this.notify("Audio playback unavailable");
      });
    } else if (key === "in" || key === "out" || key === "reset") {
      this.zoom(key === "reset" ? 0 : key === "in" ? 1 : -1);
    } else if (key === "settings" || key === "alarm" || key.startsWith("preset_")) {
      this.openPanel(key);
    }
  }
  openPanel(kind) {
    if (this.talking) return;
    this.touch?.cancel();
    this.hidePanel();
    const u = this.ui;
    this.wasAlarm = false;
    this.panel = kind;
    this.pinned = {...this.camera.attributes.elma_controls};
    u["settings-panel"].hidden = kind !== "settings";
    u["confirm-panel"].hidden = kind === "settings";
    u.panel.hidden = u.scrim.hidden = false;
    this.backgroundInert(true);
    this.renderPanel();
    this.buttons.dismiss.focus({preventScroll:true});
  }
  hidePanel(restore=false) {
    if (!this.panel) return;
    const trigger = this.panel === "alarm" ? "alarm" : "settings";
    this.panel = this.pinned = null;
    this.adjusting = false;
    this.ui.panel.hidden = this.ui.scrim.hidden = true;
    this.backgroundInert(false);
    if (restore) this.buttons[trigger].focus({preventScroll:true});
  }
  backgroundInert(flag) {
    for (const el of [this.find("header"),this.find(".bottom"),this.ui.surface,this.ui.retry]) el.inert = flag;
  }
  async confirmAction() {
    const kind = this.panel;
    if (!this.online || !kind || kind === "settings") return;
    const key = kind === "alarm" ? "siren" : kind;
    const pinned = this.pinned[key];
    const start = this.sirenStart;
    this.hidePanel(true);
    if (!pinned || pinned !== this.target(key)) return;
    if (key === "siren" && this.cfg.controls.alarm) {
      if (start && this.row("siren")?.state !== "off") return;
      this.call(key,start ? "turn_on" : "turn_off",start ? {duration:this.cfg.seconds} : {},
        start ? "alarm" : "silence",pinned);
    } else if (this.live && this.cfg.controls.presets && /^preset_[123]$/.test(key)) {
      this.call(key,"press",{},"motion",pinned);
    }
  }
  applySetting(key,value) {
    if (this.panel !== "settings" || !this.pinned[key] || this.pinned[key] !== this.target(key)) return;
    const row = this.row(key);
    const c = this.cfg.controls;
    if (key === "spotlight" && c.spotlight && ["on","off"].includes(row.state)) {
      this.call(key,row.state === "on" ? "turn_off" : "turn_on",{},key,this.pinned[key]);
    } else if (key === "brightness" && c.spotlight && Number.isInteger(value) &&
      value >= 0 && value <= 100 && value >= +this.range.min && value <= +this.range.max) {
      this.call(key,"set_value",{value},key,this.pinned[key]);
    } else if (key === "night_vision" && c.night_vision && row.attributes.options?.includes(value)) {
      this.call(key,"select_option",{option:value},key,this.pinned[key]);
    }
  }
  renderPanel() {
    if (!this.panel) return;
    const u = this.ui, b = this.buttons, c = this.cfg.controls;
    const label = u["panel-title"];
    if (this.panel === "alarm") {
      const alarm = this.row("siren");
      if (!alarm || !c.alarm || this.target("siren") !== this.pinned.siren) return this.hidePanel();
      const start = alarm.state === "off";
      // Never switch an open stop prompt into an activation prompt.
      if (this.sirenStart === false && start && this.wasAlarm) return this.hidePanel();
      this.sirenStart = start;
      this.wasAlarm = true;
      label.textContent = start ? "Sound the siren?" : "Check the siren";
      u.warning.textContent = (this.camera.attributes.friendly_name || this.cfg.entity) +
        (start ? " · A connection failure can prevent automatic shutdown." :
          " · Stop an ELMA pulse. For other alarms use Xiaomi Home.");
      b.confirm.textContent = start ? `Sound for ${this.cfg.seconds} s` : "Stop siren";
      b.confirm.classList.add("confirm");
      return;
    }
    if (this.panel.startsWith("preset_")) {
      label.textContent = "Move camera?";
      u.warning.textContent = "Recall saved position " + this.panel.at(-1) + " on " + (this.camera.attributes.friendly_name || this.cfg.entity) + "?";
      b.confirm.textContent = "Move to position";
      b.confirm.classList.remove("confirm");
      return;
    }
    label.textContent = "Camera controls";
    const lamp = this.row("spotlight"), level = this.row("brightness"), night = this.row("night_vision");
    u["lamp-line"].hidden = !c.spotlight || !lamp;
    if (lamp) {
      b.lamp.disabled = !["on","off"].includes(lamp.state);
      b.lamp.textContent = lamp.state === "on" ? "Turn off" : "Turn on";
      b.lamp.setAttribute("aria-pressed",String(lamp.state === "on"));
    }
    u["light-level"].hidden = !c.spotlight || !level || !Number.isFinite(Number(level?.state));
    if (level && !this.adjusting) {
      this.range.min = String(level.attributes.min ?? 0);
      this.range.max = String(level.attributes.max ?? 100);
      this.range.step = String(level.attributes.step || 1);
      this.range.value = level.state;
      u["level-label"].textContent = this.range.value + "%";
    }
    const options = night?.attributes?.options;
    u["night-line"].hidden = !c.night_vision || !Array.isArray(options);
    if (Array.isArray(options) && options.length) {
      const current = JSON.stringify(options);
      if (current !== this.nightOptions) {
        this.nightOptions = current;
        this.night.replaceChildren(...options.map(x => new Option(
          this.ha.formatEntityState?.(night,x) || x.replaceAll("_"," "),x)));
      }
      this.night.value = night.state;
    }
    let presets = false;
    for (const n of [1,2,3]) {
      const key = "preset_"+n;
      b[key].hidden = !c.presets || !this.target(key);
      b[key].disabled = !this.live;
      presets ||= !b[key].hidden;
    }
    u["preset-line"].hidden = !presets;
  }
  updateTouch() {
    const grab = !!(this.live && this.showing && this.canPan && this.cfg.gestures.drag);
    this.ui.surface.classList.toggle("grab",grab);
    this.ui.surface.style.touchAction = grab || (this.live && this.showing && this.cfg.gestures.pinch && this.levels.length) ? "none" : "pan-y";
  }
  render() {
    const {ui:u,buttons:b} = this;
    const c = this.cfg.controls;
    const cam = this.camera, a = cam?.attributes || {};
    const current = JSON.stringify(a.elma_controls || {});
    if (current !== this.lastBindings || !this.online) {
      this.touch?.cancel();
      this.hidePanel();
      this.lastBindings = current;
    }
    const live = this.live;
    const available = this.online && !this.failed;
    u.status.textContent = live ? "Live" : this.failed ? "Disconnected" :
      available ? "Connecting" : !cam ? "Camera missing" : a.elma_overlay !== true ? "ELMA update required" : "Offline";
    u.status.className = live ? "live" : available ? "" : "offline";
    u.retry.hidden = !this.failed || !this.online;
    u.name.textContent = this.cfg.name ?? a.friendly_name ?? this.cfg.entity;
    u.pad.hidden = !this.canPan;
    for (const key of ACTIONS) b[key].disabled = key === "stop" ? !this.online : !live;
    this.updateTouch();
    const levels = this.levels;
    // A newly enabled or renamed zoom control must never reuse a local crop
    // index or turn an in-progress digital pinch into physical movement.
    if (this.lastLevels !== levels && (levels.length || this.lastLevels?.length)) {
      this.touch?.cancel();
      this.resetZoom();
      this.lastLevels = levels;
    }
    u.zoom.hidden = !levels.length;
    if (levels.length) {
      b.in.disabled = !live || this.index === levels.length-1;
      b.out.disabled = !live || this.index === 0;
      u.level.disabled = !live;
      u.level.textContent = levels[this.index] + "×";
      u.level.dataset.source = levels === LENS ? "Camera" : "Digital";
      u.level.title = levels === LENS ? "Request camera zoom 1×" : "Reset digital zoom";
      u.level.setAttribute("aria-label",u.level.dataset.source + " zoom " + u.level.textContent + ". " + u.level.title);
    }
    b.listen.hidden = !c.speaker;
    b.listen.disabled = !available || this.listenLocked;
    if ((!live || a.elma_audio !== true) && !this.muted) this.mute(true);
    b.listen.title = a.elma_audio ? this.muted ? "Listen only" : "Mute camera audio" : "Listening requires HLS audio";
    b.listen.setAttribute("aria-label",b.listen.title);
    this.mic.hass = this.ha;
    const hint = !live ? "Open a live camera to talk" :
      a.elma_push_to_talk !== true ? "Camera preferences → select this camera under " +
        (a.elma_telephoto === 2.8 ? "CW700S push-to-talk" : "Mi 360 2K and C300 push-to-talk") :
      this.mic.unavailableReason;
    this.mic.hidden = !c.microphone || !!hint;
    b.mic_help.hidden = !c.microphone || !hint;
    b.mic_help.title = hint || "Microphone setup";
    b.mic_help.setAttribute("aria-label",b.mic_help.title);
    const lamp = this.row("spotlight");
    b.settings.hidden = !((c.spotlight && (lamp || this.target("brightness"))) ||
      (c.night_vision && this.target("night_vision")) ||
      (c.presets && [1,2,3].some(n => this.target("preset_"+n))));
    b.settings.disabled = !this.online;
    b.settings.classList.toggle("active",c.spotlight && lamp?.state === "on");
    b.alarm.hidden = !c.alarm || !this.target("siren");
    b.alarm.disabled = !this.online;
    b.alarm.classList.toggle("sounding",this.row("siren")?.state === "on");
    u.actions.hidden = [this.mic,b.mic_help,b.listen,b.settings,b.alarm].every(el => el.hidden);
    this.renderPanel();
  }
}

if (!customElements.get("elma-camera")) {
  customElements.define("elma-camera",ElmaCameraCard);
  window.customCards = window.customCards || [];
  window.customCards.push({type:"elma-camera",name:"ELMA-IoT Camera",preview:false,
    description:"Live ELMA camera with pan, zoom, audio and lighting controls."});
}
