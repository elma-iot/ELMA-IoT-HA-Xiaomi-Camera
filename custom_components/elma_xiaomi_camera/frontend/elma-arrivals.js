// Admin-only calibration. All media stays in memory on this page and in the
// short-lived draft held by the same Home Assistant instance.
const API = "elma_xiaomi_camera/arrivals";
const SETTINGS = "/config/integrations/integration/elma_xiaomi_camera";
const SLOTS = Array.from({length:16}, (_, i) => "vehicle_" + (i + 1));
const PLATE_SLOTS = Array.from({length:20}, (_, i) => "vehicle_" + (i + 1));
const slotName = slot => "Vehicle " + slot.slice(8);
const validEntity = value => typeof value === "string" && /^binary_sensor\.[a-z0-9_]+$/.test(value);
const validPlate = value => typeof value === "string" && /^[A-Z0-9]{5,8}$/.test(value) &&
  /[0-9]/.test(value);
function normalizePlate(text) {
  if (/[^A-Za-z0-9 -]/.test(text)) return "";
  const plate = text.replace(/[ -]/g,"").toUpperCase();
  return validPlate(plate) ? plate : "";
}
const STEPS = [
  ["Search area", "Outline the approach lane. Keep the garage and parked cars outside."],
  ["Far zone", "Inside the search area, mark where the plate center first comes into view."],
  ["Near zone", "Mark where the plate center arrives before parking. Leave a gap from the far zone."],
  ["Fixed landmark", "Mark a permanent textured area outside the search area, such as brickwork. Use at least 48 × 48 pixels."],
];
const COLORS = ["#ffd24a", "#60dffe", "#8af5a2", "#ffaadb"];
const DIRECTIONS = {down:[0,1],up:[0,-1],left:[-1,0],right:[1,0]};
const WHOLE = [0,0,1,1];
const completeVehicle = views => views?.includes("view") ||
  (views?.includes("front") && views.includes("rear"));
const normalized = value => Number.isFinite(value) && value >= 0 && value <= 1;
const validArea = box => Array.isArray(box) && box.length === 4 && box.every(normalized) &&
  box[0] < box[2] && box[1] < box[3];
function validCorners(points) {
  // The server returns four distinct corners in clockwise screen order.
  return Array.isArray(points) && points.length === 4 &&
    points.every(p => Array.isArray(p) && p.length === 2 && p.every(normalized)) &&
    points.every(([x,y],i)=>{
      const [a,b] = points[(i+1)%4], [c,d] = points[(i+2)%4];
      return (a-x)*(d-y) - (b-y)*(c-x) > 0;
    });
}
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
  "expand":"M9 3H3v6M15 3h6v6M3 15v6h6M21 15v6h-6",
  "collapse":"M3 9h6V3M21 9h-6V3M9 21v-6H3M15 21v-6h6",
  "copy":"M8 8h12v13H8zM4 16V3h12",
  "code":"m7 7-5 5 5 5m10-10 5 5-5 5m-3-13-4 16",
  "minus":"M4 12h16", "plus":"M4 12h16M12 4v16"
};
const icon = name => '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' + paths[name] + '"/></svg>';
const template = `
<style>
  :host{display:block;width:100%;height:100%;min-width:0;overflow:auto;scrollbar-gutter:stable;container-type:inline-size;
    background:var(--primary-background-color,#f4f6f8);color:var(--primary-text-color,#18232f);
    font:400 14px/1.5 var(--paper-font-body1_-_font-family,system-ui,sans-serif);
    --paper:var(--card-background-color,#fff);--ink:var(--primary-text-color,#18232f);
    --sub:var(--secondary-text-color,#546272);--line:var(--divider-color,#dce2e7);
    --accent:var(--primary-color,#0675ac);--action:color-mix(in srgb,var(--accent) 75%,var(--ink));
    --tint:color-mix(in srgb,var(--accent) 10%,var(--paper));--ok:var(--success-color,#16794d)}
  :host([dark]){color-scheme:dark;--paper:var(--card-background-color,#1c2228);
    --ok:color-mix(in srgb,var(--success-color,#35bc82) 72%,white);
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
  main{width:100%;padding:16px clamp(14px,1.35cqw,30px) calc(28px + env(safe-area-inset-bottom))}
  #grid{display:grid;grid-template-columns:minmax(0,1fr) clamp(300px,24cqw,372px);
    gap:clamp(12px,1.2cqw,24px);align-items:start}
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
  #plates label{font-weight:600}
  #registration{min-width:0;width:100%;border:1px solid var(--line);background:var(--paper);
    border-radius:10px;color:var(--ink);font:600 18px ui-monospace,monospace;letter-spacing:1px;
    text-transform:uppercase;padding:12px}
  #plates input:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
  #plates input[aria-invalid=true]{border-color:var(--error-color,#c84a4a)}
  #plateState{display:flex;align-items:center;gap:9px;font-weight:600;color:var(--sub)}
  #plateState:before{content:"";width:10px;height:10px;border-radius:50%;background:currentColor}
  #plateState[data-detected=true]{color:var(--ok)}
  #plateFeedback{color:var(--error-color,#bf4747)}
  #trigger{gap:10px;min-width:0}
  #entityId,#copyFallback,#enrollPlate{font:550 14px/1.5 ui-monospace,monospace}
  #entityId,#copyFallback{display:block;min-width:0;width:100%;overflow-wrap:anywhere;
    background:var(--tint);color:var(--ink);border-radius:8px;padding:10px;user-select:all}
  #copyFallback{border:1px solid var(--line);resize:vertical}
  #trigger .row{gap:8px}#trigger button{font-size:13px;flex:1 1 auto;padding-inline:8px}
  #trigger button svg{width:16px;height:16px}
  #enrollPlate{font-size:19px;letter-spacing:1px}
  #spotlightLabel{display:flex;align-items:center;gap:9px;cursor:pointer;min-height:40px}
  #spotlight{width:20px;height:20px;margin:0;accent-color:var(--accent);flex-shrink:0}
  #enrollSpotlight{padding:10px 12px;border-left:3px solid var(--warning-color,#de9c22);color:var(--ink)}
  #enrollReading{padding:10px 12px;background:var(--tint);border-radius:10px;color:var(--ink)}
  #regionBar{padding:8px 14px}#regionBar small{flex:1 1 225px}
  #focus #regionBar{display:none}
  #preview{grid-area:title;display:flex;align-items:center;gap:12px;min-width:0;
    padding:6px 14px;border-top:1px solid var(--line);background:var(--tint)}
  #signal{display:flex;align-items:center;gap:6px;font-size:13px;font-weight:600}
  #signal:before{content:"";width:8px;height:8px;border-radius:50%;background:var(--sub)}
  #signal[data-live=true]:before{background:var(--ok)}
  #readout{display:flex;align-items:center;gap:9px;flex:1;min-width:0;flex-wrap:wrap}
  #plate{font:650 17px ui-monospace,monospace;white-space:nowrap;letter-spacing:.4px}
  #plateAction{display:flex;align-items:center;gap:8px}
  #offer{font-size:14px;color:var(--action);border-color:var(--accent)}
  #plateNote{font-size:13px;color:var(--sub)}
  #live{min-width:88px;padding-inline:8px}
  #focus #title,#focus #readout small{display:none}
  #focus #preview{border:0;background:transparent;padding-inline:8px}
  #empty{padding:42px 24px;text-align:center}#empty p{max-width:480px;margin:8px auto 0}
  .message,#warning{border-radius:12px;padding:14px 16px;margin-bottom:16px;
    background:var(--tint);border:1px solid var(--line);overflow-wrap:anywhere}
  .message[data-error=true]{border-color:var(--error-color,#c84a4a)}
  #warning{border-color:var(--warning-color,#de9c22)} #warning>div{flex:1 1 245px}
  #fixed{font-size:13px;color:var(--sub)} #fixed[data-ready=true]{color:var(--ok)}
  #refresh[aria-busy=true] svg{animation:spin 1s linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}
  @media(prefers-reduced-motion:reduce){#refresh[aria-busy=true] svg{animation:none}}
  #editor{min-width:0;scroll-margin-top:76px}#editor .row{gap:8px}
  #bar{padding-block:12px}#expand{color:var(--action)}
  #stage{position:relative;width:100%;min-width:0;aspect-ratio:16/9;max-height:max(300px,calc(100dvh - 305px));
    background:#101b27;display:grid;place-items:center;overflow:hidden}
  #placeholder{color:#dae6f1;text-align:center;max-width:385px;padding:8px}
  #placeholder svg{display:block;margin:0 auto 8px;width:120px;max-height:10vh}
  canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:none;cursor:crosshair;user-select:none;
    -webkit-user-select:none;-webkit-touch-callout:none}
  canvas[data-pan=true]{cursor:grab}canvas[data-pan=true]:active{cursor:grabbing}
  #tools{background:var(--paper);padding:8px 14px;border-bottom:1px solid var(--line)}
  #tools button{padding:6px 10px;min-width:42px;min-height:42px}#tools .row{gap:5px}
  #fit{font-variant-numeric:tabular-nums} #tools #fit{min-width:58px}
  #detail{grid-template-columns:minmax(0,1fr) auto;align-items:center;column-gap:16px;row-gap:4px;padding-block:14px}
  #actions{grid-column:2;grid-row:1/3}#help{grid-column:1;padding-left:38px}
  #guide small{display:block;margin-top:4px;font-variant-numeric:tabular-nums}
  #directionLabel,.advanced{display:flex;gap:9px;align-items:center}
  #directionLabel{margin-top:8px;font-weight:550}
  #direction{min-height:40px;padding-block:5px}
  .advanced{cursor:pointer;min-height:36px;font-size:13px}
  .advanced input{width:18px;height:18px;accent-color:var(--accent);flex-shrink:0}
  #number[data-candidate=true]{background:#52ffcb}
  #actions{max-width:310px} #range{color:var(--action);font-weight:550}
  #guide>div{min-width:0;overflow-wrap:anywhere}
  #guide{display:flex;align-items:start;gap:12px} #guide .step{box-shadow:inset 0 0 0 3px var(--marker);color:#19212a;background:#fff}
  #guide h3{margin-bottom:3px} #saveHint{font-size:13px} #next{margin-top:16px}
  @container(max-width:1120px){
    #grid #detail{grid-template-columns:minmax(0,1fr);row-gap:10px}
    #grid #actions{grid-area:auto;max-width:none}#grid #help{padding-left:0}
  }
  @container(max-width:940px){
    #grid{grid-template-columns:minmax(0,1fr)}
    main{padding:14px 12px calc(26px + env(safe-area-inset-bottom))}
    .pad,aside>div{padding:14px}.camera{margin-bottom:12px}.camera label{display:none}
    .camera select{flex:1 1 165px;min-width:0}#status{font-size:13px}
    #tools{padding:6px 8px}#tools button{min-height:44px}
    button,select,a{min-height:44px}
  }
  @container(max-width:680px){
    #editor[data-simple=true] #preview{display:grid;grid-template-columns:auto 1fr auto;row-gap:2px}
    #plateAction{grid-row:2;grid-column:1/-1;min-height:44px}
    #plateAction:has(#offer[hidden]):has(#plateNote[hidden])::after{
      content:"Keep one plate in view to register it.";color:var(--sub);font-size:13px}
    #offer{width:100%}
  }
  @container(max-width:560px){
    .camera select{flex-basis:calc(100% - 54px)}
    #legacy{margin-left:auto;padding-inline:6px}
    #readout small{display:none}
    #preview{gap:8px;padding-inline:8px}
    #plate{font-size:15px}
    #live{min-width:72px;font-size:13px}
    .lock,.wide{display:none}h1{font-size:17px}h2{font-size:16px}
    #status{flex-basis:100%}#grid #title{flex:1 0 52%}.source{flex:1 1 44%;padding-inline:6px}
    #grid #expand{order:-1}#grid #title{order:-2}
    #stage{aspect-ratio:4/3}#tools .row{gap:3px}#tools button{min-width:40px;padding-inline:6px}
    #editor #tools{gap:3px}#editor .pad{padding:12px}.pad .row.end button{flex:1}
    #placeholder{font-size:13px} #editor{scroll-margin-top:calc(70px + env(safe-area-inset-top))}
  }
  @container(max-width:370px){
    main{padding-inline:6px}#tools #fit{min-width:46px}
    #editor #tools{padding-inline:4px}.source{font-size:13px;padding-inline:3px;gap:4px}
  }
  #enroll{width:min(440px,calc(100vw - 24px));max-height:calc(100dvh - 32px);
    background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:16px;
    box-shadow:0 10px 48px #0003;padding:clamp(14px,3vw,24px);overflow-wrap:anywhere}
  #enroll::backdrop{background:#09152166}
  @media(min-width:1040px){#enroll{margin-right:24px}}
  #focus{position:fixed;inset:0;width:100%;height:100vh;height:100dvh;max-width:none;max-height:none;
    margin:0;padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left);
    border:none;overflow:hidden;overscroll-behavior:contain;color:var(--ink);background:var(--paper)}
  #focus::backdrop{background:#101b27}
  #focus #editor{display:grid;width:100%;height:100%;min-height:0;border:0;border-radius:0;
    grid-template-areas:"title tools exit" "stage stage stage" "detail detail detail";
    grid-template-columns:minmax(0,1fr) auto auto;grid-template-rows:auto minmax(0,1fr) auto}
  #focus #bar{display:contents}#focus .source,#focus #help,#focus #clear{display:none}
  @media(max-width:480px){
    #focus #signal{font-size:0;gap:0}
    #focus #expand{font-size:0;gap:0;padding:6px;min-width:44px}
  }
  #focus #expand{grid-area:exit;align-self:center;justify-self:end;margin:6px 12px 6px 0;min-height:44px}
  #focus #stage{grid-area:stage;aspect-ratio:auto;min-width:0;min-height:0;max-height:none}
  #focus #tools{grid-area:tools;border:0;gap:20px;padding:6px;justify-content:center}
  #focus #tools button{min-height:44px;min-width:44px}
  #focus #detail{grid-area:detail;max-height:32dvh;overflow:auto;align-items:center;padding:12px 18px}
  #focus #notice{grid-column:1;grid-row:2;padding:5px 9px;margin:0;font-size:13px}
  #focus #guide{grid-column:1;grid-row:1}
  #focus #actions{align-self:center}
  @media(max-width:860px){
    #focus .wide{display:none}
    #focus #editor{grid-template-areas:"title exit" "stage stage" "tools tools" "detail detail";
      grid-template-columns:minmax(0,1fr) auto;grid-template-rows:auto minmax(0,1fr) auto auto}
    #focus #tools{justify-content:space-between;padding:6px 12px;gap:6px;border-bottom:1px solid var(--line)}
    #focus #detail{max-height:39dvh;grid-template-columns:minmax(0,1fr);padding:10px 12px;gap:8px}
    #focus #actions{grid-column:1;grid-row:3;max-width:none}#focus #actions button{flex:1;min-height:44px}
    #focus #guide{gap:9px;overflow:auto;min-height:0}
    #focus #detail{grid-template-rows:minmax(0,1fr) auto auto}
  }
  @media(max-height:520px) and (orientation:landscape){
    #focus #editor{grid-template-areas:"title exit" "stage tools" "stage detail";
      grid-template-columns:minmax(0,1fr) clamp(184px,26vw,240px);grid-template-rows:auto auto minmax(0,1fr)}
    #focus #signal{font-size:0;gap:0}
    #focus #title,#focus .wide,#focus #number{display:none}
    #focus #expand{justify-self:stretch;margin:6px 8px}
    #focus #tools{display:grid;justify-content:center;gap:4px;padding:0 4px 6px}
    #focus #tools .row{justify-content:center}
    #focus #detail{max-height:none;grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr) auto auto;
      padding:4px 8px 6px;gap:4px;font-size:13px;line-height:1.35}
    #focus #guide{height:100%;overflow:auto}
    #focus #guide>div{display:flex;flex-direction:column}
    #focus #directionLabel{order:-1;margin:0 0 4px;gap:4px;font-size:12px}
    #focus #direction{padding:4px;font-size:14px}
    #focus #task{font-size:14px}
    #focus #notice{overflow:auto;max-height:20dvh}
    #focus #actions{grid-area:3/1;gap:4px}
    #focus #actions button{flex:1;padding:4px;min-height:42px;font-size:13px}
    #focus #check:disabled{display:none}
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
    <button class="plain" id="legacy" hidden>Advanced setup</button>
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
    <p>Select a camera to see the live feed. Park the vehicle in good light with the plate visible. You can draw a search area directly on the video.</p></div>
  <div id="grid" hidden>
    <section id="editor" aria-labelledby="title">
      <div id="bar" class="row pad"><h2 id="title" style="margin-right:auto"></h2>
        <button id="capture" class="source">${icon("camera-outline")}<span id="captureLabel" aria-live="polite">Capture still</span></button>
        <button id="choose" class="source">${icon("image-outline")}Choose image</button>
        <input id="file" type="file" accept="image/jpeg,image/png" hidden>
        <button id="expand" aria-haspopup="dialog" aria-expanded="false" hidden>${icon("expand")}Expand</button>
      </div>
      <div id="preview">
        <span id="signal"></span>
        <div id="readout"><small>Detected plate · experimental</small>
          <strong id="plate" role="status" aria-label="Detected plate" aria-live="polite" aria-atomic="true">—</strong>
        </div>
        <div id="plateAction" hidden>
          <button id="offer" hidden></button>
          <span id="plateNote" hidden></span>
        </div>
        <button id="live">Go live</button>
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
        <canvas id="image" aria-label="Drag to draw a rectangle. Adjust its corners to resize." aria-describedby="task hint" hidden></canvas>
      </div>
      <div class="row spread" id="tools" role="group" aria-label="Drawing controls" hidden>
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
      <div id="regionBar" class="row spread">
        <small id="regionHint"></small>
        <button id="full" class="plain">Whole frame</button>
      </div>
      <div id="detail" class="pad stack">
        <div id="guide"><span id="number" class="step"></span>
          <div><h3 id="task" aria-live="polite"></h3><p id="hint"></p><small id="selection" hidden></small>
            <label id="directionLabel" for="direction">Arrival
              <select id="direction" aria-label="Direction of travel from far to near">
                <option value="down">↓ Down</option><option value="up">↑ Up</option>
                <option value="left">← Left</option><option value="right">→ Right</option>
              </select>
            </label>
          </div>
        </div>
        <small id="help" hidden>Drag to mark. Adjust the last rectangle by its corners. Pinch or use ± to zoom. Pan with two fingers or Move.</small>
        <div class="row end" id="actions">
          <button id="range" class="plain" hidden>Whole photo</button>
          <button id="check" title="Compare this still with the current draft">Test match</button>
          <button id="use" class="primary">Use area</button>
          <button id="accept" class="primary" hidden>Confirm plate</button>
          <button id="adjust" hidden>Adjust area</button>
        </div>
      </div>
    </section>
    <aside id="plates" aria-label="Plate registration">
      <div class="stack">
        <label for="slot">Vehicle</label>
        <select id="slot"></select>
        <label for="registration">Plate number</label>
        <input id="registration" type="text" placeholder="ABC1234" autocomplete="off" spellcheck="false"
          autocapitalize="characters" maxlength="18" aria-describedby="plateHint plateReason plateFeedback">
        <small id="plateHint">Use 5–8 characters (A–Z or 0–9) with at least one digit. Spaces and hyphens are ignored when matching.</small>
        <label id="spotlightLabel" for="spotlight">
          <input id="spotlight" type="checkbox" autocomplete="off" aria-describedby="spotlightHint" disabled>
          Use spotlight for color
        </label>
        <small id="spotlightHint"></small>
        <span id="plateState" role="status" aria-describedby="plateReason"></span>
        <small id="plateReason"></small>
        <small id="plateFeedback" role="status" hidden></small>
        <button id="register" class="primary" aria-haspopup="dialog">Register</button>
        <button id="unregister" class="plain danger" hidden>Remove</button>
      </div>
      <div id="trigger" class="stack" hidden>
        <h3>Automation trigger</h3>
        <small id="triggerHint"></small>
        <code id="entityId" aria-label="Home Assistant entity ID" hidden></code>
        <div id="copyActions" class="row" hidden>
          <button id="copyEntity">${icon("copy")} Copy entity ID</button>
          <button id="copyTrigger">${icon("code")} Copy trigger</button>
        </div>
        <small id="copyStatus" role="status" hidden></small>
        <textarea id="copyFallback" aria-label="Select and copy" rows="5" readonly hidden></textarea>
      </div>
    </aside>
    <aside id="setup">
      <div class="stack">
        <div class="row"><span class="step">1</span><h2>Lane calibration</h2></div>
        <button id="lane" aria-pressed="true"></button>
        <label class="advanced" for="advanced"><input type="checkbox" id="advanced">Advanced · draw four rectangles</label>
      </div>
      <div class="stack">
        <div class="row"><span class="step">2</span><h2>Vehicle references</h2></div>
        <select id="vehicle" aria-label="Vehicle alias"></select>
        <button id="view"></button>
        <small>Confirm one view per vehicle. Live plate readings are experimental and stay in the preview. Monitoring uses saved visual features.</small>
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
    <p>${directions}. Choose this camera and vehicle aliases, then confirm background monitoring.</p>
    <a href="${SETTINGS}">Open integration ${icon("arrow-right")}</a>
  </section>
</main>
<dialog id="enroll" aria-labelledby="enrollTitle" aria-describedby="enrollPlate enrollReading enrollInfo">
  <div class="stack">
    <h2 id="enrollTitle"></h2>
    <strong id="enrollPlate"></strong>
    <p id="enrollReading" hidden></p>
    <p id="disableInfo" hidden>Keep the saved plate, vehicle reference and search area. Future checks for this vehicle will use ambient light. No live preview or parked vehicle is needed.</p>
    <div id="enrollInfo" class="stack">
      <p>Confirm that the vehicle is parked in view with its plate and body color visible in good light. Registration checks fresh frames before saving.</p>
      <p id="enrollSpotlight" hidden>
        The spotlight can turn on briefly now and during later color checks, even with this panel closed.
        Keep the vehicle stationary. Switch the spotlight and night mode off first, with spotlight brightness above zero.
        A cooldown limits repeat checks. Internet delays can slow Xiaomi cloud commands.
        If the connection fails, check the light and switch it off manually if needed.
      </p>
      <p>Home Assistant stores the plate in plain text and vehicle features in private storage. Backups may include them.</p>
      <p>Local background monitoring uses the selected area for all vehicles on this camera. Motion tracking, human tracking, pan and tilt cruise and AI frame will stay off. Coverage may change.</p>
      <p>A parked vehicle can still show as detected. Never use detection alone to open a gate or unlock a door.</p>
    </div>
    <small id="waitingLive" role="status" hidden>Waiting for live video…</small>
    <div class="row end">
      <button id="cancelEnrollment" autofocus>Cancel</button>
      <button id="confirmEnrollment" class="primary">Register</button>
    </div>
  </div>
</dialog>
<dialog id="focus" aria-label="Drawing area" aria-describedby="task hint"></dialog>`;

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

async function decodeFrame(result) {
  if (!result?.shot || typeof result.image !== "string" || result.image.length > 2400000) throw Error();
  const bytes = Uint8Array.from(atob(result.image),c=>c.charCodeAt(0));
  try {
    const bitmap = await createImageBitmap(new Blob([bytes],{type:"image/jpeg"}));
    if (bitmap.width === result.width && bitmap.height === result.height) return bitmap;
    bitmap.close();
    throw Error();
  } finally { bytes.fill(0); }
}

class ElmaArrivals extends HTMLElement {
  #ha;
  #epoch = 0;
  #draft;
  #shot;
  #expiry;
  #idle;
  #raw;
  #stream;
  #resume = false;
  #liveShot = false;
  #detection;
  #legacy = false;
  #registrations;
  #slot = PLATE_SLOTS[0];
  #occupancy;
  #entities;
  #disabledSlots = [];
  #fromOffer = false;
  #copyRequest;
  #boxes = [];
  #candidate;
  #whole = false;
  #advanced = false;
  #alias = SLOTS[0];
  #touches = new Map();
  #drag;
  #zoom = 1;
  #left = 0;
  #top = 0;
  #pan = false;
  #mode = "lane";
  #busy = false;
  #capturing = false;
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
  #drawingSize;
  #fitScale = 0;
  #$ = id => this.shadowRoot.getElementById(id);
  constructor() {
    super();
    this.attachShadow({mode:"open"}).innerHTML = template;
    const $ = this.#$;
    for (const id of ["refresh","prepare","reopen","capture","check","save","remove","delete","use","lane","view","live",
      "register","unregister","full","legacy",
      "choose","undo","pan","clear","minus","plus","fit","discard","expand","range","accept","adjust"]) {
      $(id).onclick = () => this.#click(id);
    }
    $("focus").oncancel = event => {
      event.preventDefault();
      this.#drawingMode(false);
    };
    $("camera").onchange = () => this.#select($("camera").value);
    $("slot").onchange = () => {
      if (this.#busy || !PLATE_SLOTS.includes($("slot").value)) return;
      this.#slot = $("slot").value;
      this.#loadNumber();
      this.#message("");
    };
    $("registration").oninput = () => {
      this.#feedback();
      this.#renderRegistration();
    };
    $("spotlight").onchange = () => {
      this.#feedback();
      this.#renderRegistration();
    };
    $("registration").onkeydown = e => { if (e.key === "Enter" && !e.isComposing) $("register").click(); };
    $("offer").onclick = () => this.#useReading();
    $("copyEntity").onclick = () => this.#copy(false);
    $("copyTrigger").onclick = () => this.#copy(true);
    $("cancelEnrollment").onclick = () => $("enroll").close();
    $("enroll").onclose = () => {
      if (!$("enroll").open) {
        $("enrollTitle").textContent = "";
        $("enrollPlate").textContent = "";
        $("enrollSpotlight").hidden = true;
        this.#fromOffer = false;
        this.#renderRegistration();
      }
    };
    $("confirmEnrollment").onclick = () => {
      if (!$("enroll").open || $("confirmEnrollment").disabled) return;
      const plate = normalizePlate($("registration").value);
      if (!$("disableInfo").hidden) {
        if (!this.#canRevoke() || plate !== $("enrollPlate").textContent) return;
        $("enroll").close();
        return this.#request("disable_spotlight",{vehicle:this.#slot,plate,confirm:true});
      }
      if (!this.#canEnroll() || this.#canRevoke()) return;
      if (this.#fromOffer && (plate !== this.#livePlate() || plate !== $("enrollPlate").textContent)) return;
      const spotlight = $("spotlight").checked;
      const disclosed = !$("enrollSpotlight").hidden;
      $("enroll").close();
      if (!plate || spotlight !== disclosed) return;
      const body = {vehicle:this.#slot,plate,box:this.#searchArea(),confirm:true};
      if (!this.#registrations.slots[this.#slot]) body.create_only = true;
      if (spotlight) body.spotlight = true;
      this.#request("register",body);
    };
    $("vehicle").onchange = () => this.#edit("view",$("vehicle").value);
    $("direction").onchange = () => { this.#message(""); this.#paint(); };
    $("advanced").onchange = () => {
      if (this.#busy || this.#draft?.watch || this.#mode !== "lane") return;
      if (this.#boxes.length > 1 && !confirm("Keep the search area and discard the other drawn rectangles?")) {
        $("advanced").checked = this.#advanced;
        return;
      }
      this.#advanced = $("advanced").checked;
      this.#boxes = this.#boxes.slice(0,1);
      this.#message("");
      this.#render();
      this.#paint();
    };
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
    this.#resize = new ResizeObserver(()=>{
      const size = image.getBoundingClientRect();
      if (this.#drawingSize && (Math.abs(size.width-this.#drawingSize.width)>1 ||
          Math.abs(size.height-this.#drawingSize.height)>1)) this.#cancel();
      else this.#paint();
    });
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
    const entity = this.#sensor();
    const changed = entity && this.#ha?.states?.[entity]?.state !== ha?.states?.[entity]?.state;
    this.#ha = ha;
    this.toggleAttribute("dark",ha?.themes?.darkMode ?? matchMedia("(prefers-color-scheme:dark)").matches);
    this.#start();
    if (changed) this.#renderRegistration();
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
      this.#resume = !!this.#stream && !this.#stream.stopping;
      this.#pause(true);
      this.#stopPolling();
      this.#forgetNumbers();
      this.#wipe();
    } else {
      this.#start();
      if (this.#busy) return;
      if (!this.#legacy && this.#draft) return this.#request("slots");
      this.#poll();
      if (this.#resume) this.#play();
      this.#resume = false;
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
    this.#resume = false;
    this.#stopFrames();
    this.#stopPolling();
    this.#readiness = undefined;
    clearTimeout(this.#idle);
    const ha = this.#ha, id = this.#draft?.draft;
    if (id) this.#lastCall = this.#lastCall.then(()=>release(ha,id));
    this.#draft = this.#selected = undefined;
    this.#capturing = this.#dirty = this.#busy = false;
    this.#mode = "lane";
    this.#legacy = false;
    this.#slot = PLATE_SLOTS[0];
    this.#forgetNumbers();
    this.#advanced = false;
    this.#alias = SLOTS[0];
    this.#$("direction").value = "down";
    this.#$("file").value = "";
    this.#$("vehicle").replaceChildren();
    this.#wipe();
  }
  #wipe() {
    if (this.#$("enroll").open) this.#$("enroll").close();
    this.#$("enrollTitle").textContent = "";
    this.#$("enrollPlate").textContent = "";
    this.#fromOffer = false;
    clearTimeout(this.#expiry);
    this.#liveShot = false;
    this.#detection = undefined;
    this.#occupancy = undefined;
    this.#fitScale = 0;
    this.#raw?.close();
    this.#raw = this.#shot = undefined;
    this.#candidate = undefined;
    this.#whole = false;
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
    return !(this.#dirty || this.#boxes.length || this.#candidate || (this.#shot && !this.#liveShot) ||
        (!this.#legacy && this.#registrations && (this.#whole || this.#numberEdited() || this.#spotlightEdited()))) ||
      confirm("Discard unsaved work for this camera?");
  }
  #select(value) {
    if (this.#busy || !this.#discard()) {
      this.#$("camera").value = this.#selected?.id ?? "";
      return;
    }
    this.#close();
    this.#message("");
    this.#selected = this.#cameras.find(cam=>cam.id === value);
    if (this.#selected) this.#request(this.#selected.monitoring ? "watch" : "open",{camera:value});
    this.#render();
  }
  #edit(mode,alias=this.#alias) {
    if (this.#draft?.watch) return;
    if (mode !== this.#mode || alias !== this.#alias) {
      if (this.#busy || !SLOTS.includes(alias) || ((this.#candidate || this.#boxes.length) &&
          !confirm("Switch selection? The photo stays open, but unconfirmed markings will be discarded."))) {
        this.#$("vehicle").value = this.#alias;
        return;
      }
      this.#mode = mode;
      this.#alias = alias;
      this.#candidate = undefined;
      this.#whole = this.#pan = false;
      this.#boxes = [];
      this.#zoom = 1;
      this.#left = this.#top = 0;
      this.#cancel();
      this.#message("");
      this.#render();
    }
    this.#$("editor").scrollIntoView({block:"nearest"});
  }
  #searchArea() {
    const region = this.#legacy ? this.#draft?.region : this.#registrations?.region;
    return this.#boxes[0] ?? (this.#whole ? WHOLE : region ?? WHOLE);
  }
  #forgetNumbers() {
    this.#registrations = this.#occupancy = undefined;
    this.#entities = undefined;
    this.#disabledSlots = [];
    this.#feedback();
    this.#$("registration").value = "";
    this.#$("spotlight").checked = false;
    this.#$("enrollSpotlight").hidden = true;
    this.#$("slot").replaceChildren();
    this.#renderRegistration();
  }
  #loadNumber() {
    this.#feedback();
    this.#$("registration").value = this.#registrations?.slots[this.#slot] ?? "";
    this.#$("spotlight").checked = !!this.#registrations?.spotlight.includes(this.#slot);
    this.#renderRegistration();
  }
  #spotlightEdited() {
    return this.#$("spotlight").checked !== !!this.#registrations?.spotlight.includes(this.#slot);
  }
  #canRevoke() {
    return !!this.#registrations?.spotlight.includes(this.#slot) && !this.#$("spotlight").checked &&
      !this.#numberEdited() && !this.#drag?.box &&
      this.#searchArea().every((value,i)=>value === this.#registrations.region[i]);
  }
  #canEnroll() {
    return this.#liveShot && this.#stream && !this.#stream.waiting &&
      !this.#stream.stopping && !document.hidden;
  }
  #numberEdited() {
    const text = this.#$("registration").value;
    return (normalizePlate(text) || text.trim()) !== (this.#registrations?.slots[this.#slot] ?? "");
  }
  #readOccupancy(result) {
    this.#occupancy = result?.available === true && Array.isArray(result.detected) &&
      result.detected.every(alias=>PLATE_SLOTS.includes(alias)) ? result.detected : undefined;
    // Only the backend can map slots to authorized, possibly renamed sensors.
    // A successful response supersedes all prior IDs, even when the map is empty.
    this.#entities = result?.entities;
    this.#disabledSlots = Array.isArray(result?.disabled_slots) ? result.disabled_slots : [];
  }
  #livePlate() {
    const seen = this.#detection;
    if (this.#legacy || !this.#canEnroll() || !seen?.confirmed || this.#drag?.box ||
        this.#candidate || seen.box !== this.#searchArea()) return;
    return seen.plate;
  }
  #offerChoice() {
    const plate = this.#livePlate(), slots = this.#registrations?.slots;
    if (!plate || !slots || this.#busy || this.#$("enroll").open) return {};
    const known = PLATE_SLOTS.find(slot=>slots[slot] === plate);
    if (known === this.#slot) return {note:"Registered · " + slotName(known)};
    const slot = known || (!slots[this.#slot] ? this.#slot : PLATE_SLOTS.find(key=>!slots[key]));
    if (!slot) return {note:"All 20 vehicle slots are in use."};
    // A live frame must never replace an edit or move an opt-in to another car.
    if ((this.#numberEdited() && (this.#slot !== slot || normalizePlate(this.#$("registration").value) !== plate)) ||
        (this.#spotlightEdited() && this.#slot !== slot)) {
      return {note:"Finish your edit to use this reading."};
    }
    return {slot,plate,known};
  }
  #renderOffer() {
    const $ = this.#$, {slot,known,note} = this.#offerChoice();
    const label = slot ? (known ? "View " : "Register as ") + slotName(slot) : "";
    $("plateAction").hidden = this.#legacy || !this.#registrations;
    $("plateNote").hidden = !note;
    if ($("plateNote").textContent !== (note || "")) $("plateNote").textContent = note || "";
    $("offer").hidden = $("offer").disabled = !slot;
    if ($("offer").textContent !== label) $("offer").textContent = label;
  }
  #useReading() {
    const $ = this.#$, {slot,plate,known} = this.#offerChoice();
    if (!slot || !this.#active || !allowed(this.#ha)) return;
    if ($("focus").open) this.#drawingMode(false);
    if (this.#slot !== slot) {
      this.#slot = $("slot").value = slot;
      this.#loadNumber();
    }
    this.#feedback();
    this.#message("");
    if (!known && !$("registration").value.trim()) $("registration").value = plate;
    this.#renderRegistration();
    $("plates").scrollIntoView({block:"nearest"});
    if (known) {
      $("slot").focus({preventScroll:true});
      return;
    }
    this.#changeRegistration(false,true);
  }
  #sensor() {
    if (this.#legacy || document.hidden || !this.#registrations?.slots[this.#slot] || this.#numberEdited()) return "";
    if (this.#disabledSlots.includes(this.#slot)) return "";
    const entity = this.#entities?.[this.#slot];
    return validEntity(entity) ? entity : "";
  }
  #renderTrigger() {
    const $ = this.#$, entity = this.#sensor();
    $("trigger").hidden = this.#legacy || document.hidden || !this.#registrations?.slots[this.#slot] || this.#numberEdited();
    if ($("entityId").textContent !== entity) {
      this.#copyRequest = undefined;
      $("copyFallback").value = $("copyStatus").textContent = "";
      $("copyStatus").hidden = $("copyFallback").hidden = true;
      $("entityId").textContent = entity;
    }
    const hint = entity ? slotName(this.#slot) + " detected · Clear (off) → Detected (on)" :
      this.#disabledSlots.includes(this.#slot) ?
        "Sensor disabled. In Settings → Devices & services → Entities, enable " + slotName(this.#slot) + " detected for this camera." :
      this.#entities === undefined ?
        "The running integration did not return sensor IDs. Check the installed version, restart Home Assistant when safe after updating, then refresh this page." :
      "Waiting for the Home Assistant entity. Check that the sensor is enabled and you have access.";
    if ($("triggerHint").textContent !== hint) $("triggerHint").textContent = hint;
    $("copyActions").hidden = $("entityId").hidden = !entity;
    $("copyEntity").disabled = $("copyTrigger").disabled = !entity || this.#busy;
  }
  async #copy(trigger) {
    const $ = this.#$, entity = this.#sensor();
    if (!entity || this.#busy || !this.#active || !allowed(this.#ha)) return;
    const value = trigger ? '- trigger: state\n  entity_id: ' + entity + '\n  from: "off"\n  to: "on"' : entity;
    const request = this.#copyRequest = {};
    $("copyStatus").hidden = $("copyFallback").hidden = true;
    $("copyFallback").value = "";
    try {
      await navigator.clipboard.writeText(value);
      if (this.#copyRequest !== request) return;
      $("copyStatus").textContent = trigger ? "Trigger copied. Paste it into the triggers list in your automation YAML." : "Entity ID copied.";
    } catch {
      if (this.#copyRequest !== request) return;
      $("copyStatus").textContent = "Clipboard access is unavailable. Copy the selected text below.";
      $("copyFallback").value = value;
      $("copyFallback").hidden = false;
      $("copyFallback").select();
    }
    $("copyStatus").hidden = false;
  }
  #feedback(text="") {
    const feedback = this.#$("plateFeedback");
    feedback.textContent = text;
    feedback.hidden = !text;
  }
  #setSlots(result,keepEntry) {
    const spotlight = result?.spotlight ?? [];
    if (!result?.slots || typeof result.slots !== "object" || Array.isArray(result.slots) ||
        !Object.entries(result.slots).every(([k,v])=>PLATE_SLOTS.includes(k) && validPlate(v)) ||
        !Array.isArray(spotlight) || !spotlight.every(key=>PLATE_SLOTS.includes(key) && Object.hasOwn(result.slots,key)) ||
        !validArea(result.region)) throw Error();
    this.#registrations = {slots:result.slots,region:result.region,spotlight};
    this.#readOccupancy(result);
    const dropdown = this.#$("slot");
    dropdown.replaceChildren(...PLATE_SLOTS.map((key,i)=>
      new Option("Vehicle " + (i+1) + (result.slots[key] ? " · Registered" : ""),key)));
    dropdown.value = this.#slot;
    // Keep formatting in the current input only. A new slot or camera always
    // loads its own value from HA, without retaining a second copy of the text.
    if (!keepEntry || result.slots[this.#slot] !== normalizePlate(this.#$("registration").value)) {
      this.#loadNumber();
    } else {
      this.#$("spotlight").checked = spotlight.includes(this.#slot);
      this.#renderRegistration();
    }
  }
  #readingHint(plate) {
    const seen = this.#detection;
    if (!seen?.confirmed || seen.box !== this.#searchArea() || this.#drag?.box) {
      return "No stable reading yet. Keep the plate visible in good light and include just one vehicle in the search area.";
    }
    return seen.plate === plate ? "The live reading matches your entry. Keep the vehicle still." :
      "The live reading differs from your entry. Check the characters and the selected area.";
  }
  #renderRegistration() {
    this.#renderOffer();
    this.#renderTrigger();
    const $ = this.#$, state = $("plateState"), input = $("registration");
    const saved = this.#registrations?.slots[this.#slot], plate = normalizePlate(input.value);
    const disabled = this.#busy || !this.#registrations || this.#legacy;
    const edited = this.#numberEdited(), revoke = this.#canRevoke();
    // Preview frames and the background monitor are independent. Never replay
    // the previous frame's occupancy during a delay or an enrollment check.
    const live = this.#canEnroll(), sensor = this.#sensor(), check = this.#stream?.check;
    const reading = sensor && this.#ha?.states?.[sensor]?.state;
    const native = this.#ha?.states !== undefined;
    const known = saved && !edited && !this.#disabledSlots.includes(this.#slot) &&
      (native ? reading === "on" || reading === "off" : live && !!this.#occupancy);
    const detected = known && (native ? reading === "on" : this.#occupancy.includes(this.#slot));
    const status = !known ? "Unavailable" : detected ? "Detected" : "Clear";
    if (state.textContent !== status) state.textContent = status;
    state.dataset.detected = String(!!detected);
    const hint = live && plate && !revoke ? this.#readingHint(plate) : "";
    if ($("enrollReading").textContent !== hint) $("enrollReading").textContent = hint;
    $("enrollReading").hidden = !hint;
    const reason = !this.#registrations ? "Waiting for vehicle settings." :
      check === "spotlight" ? "Checking the vehicle and spotlight. Please wait while Home Assistant verifies the light is off." :
      check === "vehicle" ? "Checking the plate, vehicle and color. Preview will resume automatically." :
      check === "resuming" ? "Waiting for a fresh preview frame." :
      revoke ? "The saved plate and vehicle reference will stay the same." :
      !live && known ? "Showing the Home Assistant sensor. A live preview is needed to update this vehicle." :
      !live ? "A live camera view is required to register or update." :
      !saved || edited ? (hint || "Park in view with the plate visible. Good lighting is required to capture the vehicle’s color and appearance.") :
      !known ? "Waiting for live monitoring status." : "Based on the saved search area.";
    if ($("plateReason").textContent !== reason) $("plateReason").textContent = reason;
    $("slot").disabled = input.disabled = $("spotlight").disabled = disabled;
    const lightHint = !this.#registrations ? "" :
      revoke ? "Save without spotlight to stop future spotlight checks for this vehicle. The saved setting stays in effect until you confirm." :
      saved && this.#spotlightEdited() && !$("spotlight").checked && !edited ?
        "The search area changed. Undo the area change to turn off spotlight alone, or choose Update to verify the vehicle in the new area." :
      saved && this.#spotlightEdited() ? "Choose Update to apply this change. Until then, the saved setting stays in effect." :
      $("spotlight").checked ? "Allows brief illumination for this vehicle during registration and later checks, even when this panel is closed." :
      "ELMA will leave the spotlight unchanged for this vehicle.";
    if ($("spotlightHint").textContent !== lightHint) $("spotlightHint").textContent = lightHint;
    input.setAttribute("aria-invalid",String(!!input.value.trim() && !plate));
    $("register").disabled = disabled || !plate || (!live && !revoke);
    $("confirmEnrollment").disabled = $("register").disabled ||
      ($("enroll").open && revoke !== !$("disableInfo").hidden) ||
      (this.#fromOffer && $("enroll").open && plate !== this.#livePlate());
    $("waitingLive").hidden = !!live || revoke;
    $("register").textContent = revoke ? "Save without spotlight" : saved ? "Update" : "Register";
    $("unregister").hidden = !saved;
    $("unregister").disabled = disabled || !saved;
  }
  #changeRegistration(remove,fromOffer=false) {
    if (this.#legacy || !this.#registrations || document.hidden) return;
    const vehicle = this.#slot, saved = this.#registrations.slots[vehicle];
    const label = slotName(vehicle) + " on " + this.#selected.name;
    if (remove) {
      if (saved && confirm("Remove " + label + " and stop monitoring this registration?")) {
        this.#request("unregister",{vehicle,confirm:true});
      }
      return;
    }
    // window.confirm blocks the preview loop and can expire the live reader.
    const $ = this.#$;
    const revoke = this.#canRevoke();
    if (!normalizePlate($("registration").value) || (!revoke && !this.#canEnroll())) return;
    const action = saved ? "Update" : "Register", spotlight = $("spotlight").checked;
    this.#fromOffer = fromOffer;
    $("enrollPlate").textContent = normalizePlate($("registration").value);
    $("disableInfo").hidden = !revoke;
    $("enrollInfo").hidden = revoke;
    $("enroll").setAttribute("aria-describedby",revoke ? "enrollPlate disableInfo" : "enrollPlate enrollReading enrollInfo");
    $("enrollSpotlight").hidden = !spotlight;
    $("confirmEnrollment").textContent = revoke ? "Save without spotlight" : spotlight ? action + " with spotlight" : action;
    $("enrollTitle").textContent = (revoke ? "Stop spotlight checks for " : action + " ") + label + "?";
    $("enroll").showModal();
    this.#renderRegistration();
  }
  #matchesSelection(found) {
    return found && this.#shot && found.shot === this.#shot && found.draft === this.#draft?.draft &&
      found.vehicle === this.#alias && found.side === this.#mode;
  }
  #drawingMode(expanded) {
    const $ = this.#$, modal = $("focus"), editor = $("editor"), button = $("expand");
    if ((editor.parentElement === modal) === expanded) return;
    this.#cancel();
    // Reuse the same controls, status region and drawing surface. A native
    // modal keeps focus inside the editor and can cover HA's sidebar too.
    if (expanded) {
      modal.append(editor);
      $("detail").prepend($("notice"));
      modal.showModal();
    } else {
      if (modal.open) modal.close();
      $("grid").prepend(editor);
      $("empty").before($("notice"));
    }
    button.setAttribute("aria-expanded",String(expanded));
    button.title = expanded ? "Exit focus (Esc)" : "Expand drawing area";
    button.innerHTML = expanded ? icon("collapse") + "Exit focus" : icon("expand") + "Expand";
    if (this.isConnected && !document.hidden && this.#shot) {
      button.focus({preventScroll:true});
    }
    this.#paint();
  }
  #click(id) {
    const $ = this.#$;
    if (id === "expand" && $("focus").open) return this.#drawingMode(false);
    if (!this.#active || this.#busy || !allowed(this.#ha) || $(id).disabled) return;
    if (id === "refresh") {
      if (!this.#legacy && this.#draft && !this.#registrations) this.#request("slots");
      else if (this.#selected) this.#poll(true);
      else this.#request("list");
      return;
    }
    if (id === "reopen" && !this.#draft && this.#readiness) {
      return this.#request(this.#readiness.monitoring ? "watch" : "open",{camera:this.#selected.id});
    }
    if (!this.#draft) return;
    if (id === "register" || id === "unregister") return this.#changeRegistration(id === "unregister");
    if (id === "full" && !this.#legacy) {
      this.#whole = true;
      this.#boxes = [];
      this.#pan = false;
      this.#message("");
      return this.#scale(1);
    }
    if (id === "legacy" && !this.#draft.watch) {
      if (!this.#discard()) return;
      this.#legacy = !this.#legacy;
      this.#mode = "lane";
      this.#advanced = false;
      this.#message("");
      if (this.#legacy) {
        this.#forgetNumbers();
        this.#pause(true);
        this.#wipe();
      } else {
        this.#close();
        this.#select($("camera").value);
      }
      return;
    }
    if (id === "live") {
      if (this.#stream) return this.#pause();
      this.#message("");
      return this.#play();
    }
    if (id === "expand") { if (this.#shot) this.#drawingMode(true); return; }
    if (!this.#legacy && !["undo","pan","minus","plus","fit"].includes(id)) return;
    const vehicle = this.#alias;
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
      case "view": case "lane": return this.#edit(id);
      case "choose": return $("file").click();
      case "undo": this.#boxes.pop(); this.#whole = false; this.#paint(); this.#message(""); return this.#render();
      case "range":
        this.#whole = !this.#whole || this.#boxes.length > 0;
        this.#boxes = [];
        this.#message("");
        this.#pan = false;
        return this.#scale(1);
      case "adjust":
        this.#candidate = undefined;
        this.#pan = false;
        this.#message("");
        return this.#scale(1);
      case "accept":
        if (this.#matchesSelection(this.#candidate)) {
          this.#request("accept",{shot:this.#shot,candidate:this.#candidate.key});
        }
        return;
      case "clear": this.#pause(true); this.#message(""); return this.#wipe();
      case "pan": this.#pan = !this.#pan; return this.#render();
      case "plus": case "minus": case "fit":
        return this.#scale(id === "fit" ? 1 : this.#zoom * (id === "plus" ? 1.5 : 1/1.5));
      case "remove":
        if (confirm("Remove " + vehicle + " from this draft?")) this.#request("remove",{vehicle});
        return;
      case "delete":
        if (confirm("Permanently delete this camera’s saved calibration and all its vehicle references?")) this.#request("delete");
        return;
      case "check": return this.#request("check",{shot:this.#shot});
      case "use":
        if (this.#mode !== "lane") {
          if (!this.#candidate) this.#request("locate",{shot:this.#shot,vehicle,side:this.#mode,box:this.#searchArea()});
          return;
        }
        if (this.#advanced) return this.#request("lane",{shot:this.#shot,boxes:this.#boxes});
        return this.#request("area",{shot:this.#shot,box:this.#boxes[0],direction:$("direction").value});
      case "capture": case "save": return this.#request(id);
    }
  }

  #stopPolling() {
    clearTimeout(this.#timer);
    this.#reading = undefined;
  }
  #stopFrames() {
    clearTimeout(this.#stream?.next);
    clearTimeout(this.#stream?.stale);
    this.#stream = undefined;
  }
  #pause(discard=false) {
    const stream = this.#stream;
    if (!stream) return;
    if (discard) this.#stopFrames();
    if (stream.stopping) return;
    // A live response replaces the server's shot. Finish decoding any in-flight
    // frame before freezing, so the canvas and the next action use the same shot.
    stream.stopping = true;
    clearTimeout(stream.next);
    clearTimeout(stream.stale);
    const ha = this.#ha, draft = this.#draft.draft, epoch = this.#epoch;
    this.#lastCall = this.#lastCall.then(async ()=>{
      if (epoch !== this.#epoch || !allowed(ha)) return;
      try {
        await ha.callApi("POST",API,{action:"pause",draft});
      } catch (error) {
        if (epoch === this.#epoch && !this.#denied(error)) {
          this.#message("Could not confirm the preview stopped. Check the connection.",true);
        }
      }
    }).finally(()=>{
      if (this.#stream === stream) {
        this.#stopFrames();
        this.#render();
      }
    });
    this.#renderPreview();
  }
  #expiryTimer() {
    clearTimeout(this.#expiry);
    this.#expiry = setTimeout(()=>{
      this.#pause(true);
      this.#wipe();
      this.#message("Still expired. Resume live or choose a new image.");
    },180000);
  }
  #play() {
    if (!this.#draft || this.#stream || this.#busy || this.#candidate ||
        !this.#active || document.hidden || !allowed(this.#ha)) return;
    if (this.#shot && !this.#liveShot) {
      if (this.#boxes.length && !confirm("Discard these image markings and open the live camera?")) return;
      this.#wipe();
    }
    const stream = this.#stream = {failures:0,waiting:true};
    this.#detection = this.#occupancy = undefined;
    this.#render();
    this.#paint();
    this.#frame(stream);
  }
  #watchFrame(stream) {
    clearTimeout(stream.stale);
    stream.stale = setTimeout(()=>{
      if (stream !== this.#stream || stream.stopping || document.hidden ||
          (stream.check && stream.check !== "resuming")) return;
      this.#detection = this.#occupancy = undefined;
      stream.check = undefined;
      stream.waiting = true;
      this.#paint();
    },4000);
  }
  #frame(stream) {
    const current = () => this.#stream === stream && this.isConnected && this.#active &&
      !document.hidden && allowed(this.#ha);
    this.#lastCall = this.#lastCall.then(async ()=>{
      if (!current() || stream.stopping || this.#busy) return;
      const box = this.#searchArea();
      stream.nextAt = performance.now()+334;
      const result = await this.#ha.callApi("POST",API,{action:"live",draft:this.#draft.draft,box});
      if (!current()) return;
      const bitmap = await decodeFrame(result);
      if (!current()) { bitmap.close(); return; }
      const first = stream.waiting;
      stream.failures = 0;
      stream.waiting = false;
      stream.check = undefined;
      this.#raw?.close();
      this.#raw = bitmap;
      this.#shot = result.shot;
      this.#liveShot = true;
      this.#expiryTimer();
      const corners = validCorners(result.corners) ? result.corners : undefined;
      if (!this.#legacy) this.#readOccupancy(result);
      const plate = corners && validPlate(result.plate)
        ? result.plate : undefined;
      const previous = this.#detection;
      this.#detection = box === this.#searchArea() ? {box,corners,plate,
        confirmed:!!plate && previous?.box === box && previous.plate === plate} : undefined;
      if (!stream.stopping) this.#watchFrame(stream);
      if (first) this.#render();
      this.#paint();
    }).catch(error=>{
      if (!current() || this.#denied(error)) return;
      this.#detection = this.#occupancy = undefined;
      stream.check = undefined;
      stream.waiting = true;
      this.#paint();
      if (stream.stopping || ++stream.failures >= 3) {
        this.#pause(true);
        this.#wipe();
        this.#message("Live preview unavailable. Check the camera and try Go live again.",true);
      }
    }).finally(()=>{
      if (current()) this.#scheduleFrame();
    });
  }
  #scheduleFrame() {
    const stream = this.#stream;
    if (!stream || stream.stopping || this.#busy || document.hidden) return;
    clearTimeout(stream.next);
    const wait = stream.failures ? 1000*stream.failures : Math.max(0,stream.nextAt - performance.now());
    stream.next = setTimeout(()=>this.#frame(stream),wait);
  }
  #renderPreview() {
    const $ = this.#$, stream = this.#stream;
    if (this.#detection && this.#detection.box !== this.#searchArea()) this.#detection = undefined;
    const reading = this.#drag?.box || this.#candidate ? undefined : this.#detection;
    const value = reading?.confirmed ? reading.plate : reading?.plate ? "Checking…" :
      reading?.corners ? "Unclear" : reading ? "No plate" : "—";
    if ($("plate").textContent !== value) $("plate").textContent = value;
    const signal = stream?.stopping ? "Pausing" :
      stream?.check === "resuming" ? "Resuming" : stream?.check ? "Checking" :
      stream?.waiting ? (this.#shot ? "Delayed" : "Connecting") :
      stream ? "Live" : this.#shot ? (this.#liveShot ? "Paused" : "Still") : "Offline";
    if ($("signal").textContent !== signal) $("signal").textContent = signal;
    $("signal").dataset.live = String(signal === "Live");
    $("live").textContent = stream ? "Pause" : this.#liveShot ? "Resume" : "Go live";
    $("live").disabled = this.#busy || !!stream?.stopping || !!this.#candidate;
    if (!this.#legacy) this.#renderRegistration();
    else $("plateAction").hidden = true;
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
    $("reopen").hidden = !!this.#draft || this.#busy || !info;
    $("reopen").textContent = info?.monitoring ? "Open preview" : "Open calibration";
    const reasons = info && !info.fixed ? info.reasons.join(" ") : "";
    $("warning").hidden = !reasons;
    if ($("reasons").textContent !== reasons) $("reasons").textContent = reasons;
    const suggested = !!reasons && !!info.can_prepare && !info.monitoring;
    $("prepare").hidden = !suggested || !this.#draft || !this.#legacy;
    $("automatic").hidden = !suggested || !this.#legacy;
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
      this.#close();
      this.#$("camera").value = "";
      this.#message("Monitoring changed. Select the camera again to open the current view.");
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
    const opening = action === "open" || action === "watch";
    const revoking = action === "disable_spotlight";
    const registration = revoking || ["slots","register","unregister"].includes(action);
    if (this.#selected?.monitoring && action !== "watch" && !registration) return;
    if (registration && (!this.#draft || this.#legacy || document.hidden)) return;
    // Enrollment needs the live reader to sample the vehicle in color. Stop
    // fetching UI frames while the server uses that reader, without releasing it.
    const enrolling = action === "register";
    if ((enrolling && !this.#canEnroll()) || (revoking && !this.#canRevoke())) return;
    if (registration) this.#feedback();
    if (enrolling || revoking) clearTimeout(this.#stream?.next);
    const freeze = !!this.#stream && !enrolling && !revoking;
    if (registration && freeze && !this.#stream.stopping) this.#resume = true;
    if (freeze) this.#pause(action === "upload");
    clearTimeout(this.#timer);
    const ha = this.#ha, epoch = this.#epoch, $ = this.#$;
    const current = () => this.#active && this.isConnected && epoch === this.#epoch && allowed(this.#ha);
    const body = {action,...extra};
    if (this.#draft) body.draft = this.#draft.draft;
    // A candidate is single-use and bound to this exact draft, photo and vehicle.
    // A failed acceptance leaves the still in place for a fresh search.
    if (this.#candidate && action !== "check") {
      this.#candidate = undefined;
      this.#paint();
    }
    if (action === "upload") this.#wipe();
    this.#capturing = action === "capture";
    this.#busy = true;
    this.#message("");
    this.#render();
    try {
      if (file) {
        body.image = await encodePhoto(file);
        if (!current() || document.hidden) return;
      }
      await this.#lastCall;
      if (!current() || ((this.#capturing || registration) && document.hidden)) return;
      if (enrolling && !this.#canEnroll()) {
        return this.#message("Wait for the live camera view to recover, then try again.",true);
      }
      if (enrolling) {
        // Verification now owns the reader. Do not let the old preview timeout
        // signal a stall, or count its plate towards a new offer on return.
        clearTimeout(this.#stream.stale);
        this.#stream.check = body.spotlight ? "spotlight" : "vehicle";
        this.#stream.waiting = true;
        this.#detection = this.#occupancy = undefined;
        this.#paint();
      }
      if ("shot" in body) {
        if (!this.#shot || document.hidden || (!freeze && body.shot !== this.#shot)) return;
        body.shot = this.#shot;
      }
      const call = Promise.resolve(ha.callApi("POST",API,body));
      this.#lastCall = call.then(result=>{
        if (!current() && opening) return release(ha,result?.draft);
      },()=>{});
      const result = await call;
      if (!current()) {
        return;
      }
      if (action !== "list" && action !== "slots") {
        clearTimeout(this.#idle);
        this.#idle = setTimeout(()=>{
          this.#close();
          $("camera").value = "";
          this.#message("Setup expired. Select a camera again to continue.");
        },900000);
      }
      if (typeof result?.error === "string") {
        if (enrolling || revoking) {
          if (!document.hidden) this.#feedback(revoking ? result.error + " Saved settings still apply." : result.error);
          return;
        }
        return this.#message(result.error,true,action === "prepare");
      }
      if (action === "list") {
        if (!Array.isArray(result?.cameras)) throw Error();
        this.#cameras = result.cameras;
        $("camera").replaceChildren(new Option("Select a CW700S",""),
          ...this.#cameras.map(cam=>new Option(cam.name,cam.id)));
        if (!this.#cameras.length) this.#message("No eligible CW700S cameras found in this integration.");
      } else if (registration) {
        if (document.hidden) return;
        if (revoking && (result?.slots?.[body.vehicle] !== body.plate ||
            !Array.isArray(result.spotlight) || result.spotlight.includes(body.vehicle))) throw Error();
        this.#setSlots(result,enrolling || revoking);
        if (action === "register") {
          this.#boxes = [];
          this.#whole = false;
          this.#message("Registration saved. Home Assistant is monitoring locally.");
        } else if (revoking) this.#message("Spotlight checks disabled for " + slotName(body.vehicle) + ". The vehicle reference is unchanged.");
        else if (action === "unregister") this.#message("Registration removed.");
      } else if (action === "capture" || action === "upload") {
        // The server replaced the previous still only once a new one was ready.
        if (this.#capturing) this.#wipe();
        if (document.hidden) return;
        const bitmap = await decodeFrame(result);
        if (!current() || document.hidden) {
          bitmap.close();
          return;
        }
        this.#shot = result.shot;
        this.#raw = bitmap;
        this.#expiryTimer();
      } else if (action === "prepare") {
        this.#acceptStatus(result);
        if (this.#readiness?.fixed) this.#message("Fixed view confirmed. Check framing before monitoring.",false,true);
      } else if (action === "check") {
        if (typeof result.message !== "string") throw Error();
        this.#message(result.message);
      } else if (action === "locate") {
        if (!this.#matchesSelection(body) || document.hidden) return;
        if (!validCorners(result?.corners) || typeof result.candidate !== "string" ||
            !result.candidate || result.candidate.length > 256) {
          return this.#message("No usable outline. Adjust the area and try again.",true);
        }
        this.#candidate = {...body,key:result.candidate,corners:result.corners};
        this.#pan = false;
        this.#zoom = 1;
        this.#left = this.#top = 0;
      } else {
        if (!result.draft || !result.vehicles || typeof result.lane !== "boolean" ||
            !!result.watch !== (action === "watch") ||
            (result.lane && !validArea(result.region))) throw Error();
        this.#draft = result;
        this.#dirty = ["area","lane","accept","remove"].includes(action);
        if (opening || action === "delete") this.#mode = "lane";
        if (action === "lane" || action === "area") this.#mode = "view";
        if (action === "area" && this.#shot === body.shot) {
          // The original expiry is unchanged. A vehicle already in the lane
          // can be enrolled without requesting the same frame twice.
          this.#boxes = [];
          this.#pan = this.#whole = false;
          this.#left = this.#top = 0;
          this.#zoom = 1;
          this.#drawingMode(false);
        } else this.#wipe();
        if (action === "save") {
          this.#message("Calibration saved. Confirm monitoring separately in the integration.");
          $("next").scrollIntoView({block:"nearest"});
        } else if (action === "area") this.#message("Arrival area added. Find the vehicle plate in this frame, resume live or choose another photo.");
        else if (action === "delete") this.#message("Saved calibration deleted.");
        else if (this.#dirty) this.#message("Draft updated. Save calibration to keep your changes.");
      }
    } catch (error) {
      if (current() && !this.#denied(error)) {
        if (revoking) this.#feedback("Could not confirm the change. Assume saved settings still apply. Reopen the camera to check.");
        else this.#message(file ? "Unable to use this image. Choose a smaller JPEG or PNG." :
          "Unable to complete that step. Check your connection or refresh the camera list.",true);
      }
    } finally {
      if (current()) {
        this.#capturing = this.#busy = false;
        if (enrolling && this.#stream?.check) {
          this.#stream.check = "resuming";
          this.#watchFrame(this.#stream);
        }
        this.#render();
        this.#paint();
        if (opening && this.#draft) {
          this.#resume = true;
          if (!document.hidden) this.#request("slots");
        } else if ((enrolling || revoking) && this.#resume && !document.hidden && !this.#registrations) {
          // The tab was hidden and reopened during a failed update. Reload
          // the cleared slot data before starting another preview.
          this.#request("slots");
        } else {
          // Fetch a new frame before the next settings poll, even on a failed
          // enrollment. A stalled reader must still trip the regular timeout.
          if ((enrolling || revoking) && this.#stream) this.#frame(this.#stream);
          this.#poll();
          if (registration && this.#resume && !document.hidden) {
            this.#resume = false;
            this.#play();
          }
        }
      }
    }
  }

  #sizeHint() {
    const label = this.#$("selection");
    const box = this.#drag?.box ?? this.#boxes.at(-1);
    label.hidden = !this.#raw || !box || !!this.#candidate;
    if (label.hidden) { label.textContent = ""; return; }
    // Match the outward rounding of the source rectangle in plate_vision.
    const [left,top,right,bottom] = box;
    const {width,height} = this.#raw;
    const w = Math.ceil(right*width) - Math.floor(left*width);
    const h = Math.ceil(bottom*height) - Math.floor(top*height);
    label.textContent = w + " × " + h + " source px";
  }

  #render() {
    const $ = this.#$, cam = this.#selected, draft = this.#draft, busy = this.#busy;
    this.setAttribute("aria-busy",String(busy));
    $("camera").disabled = !this.#active || busy || !this.#cameras.length;
    this.#renderReadiness();
    const watch = !!draft?.watch, simple = !this.#legacy;
    $("grid").hidden = !draft;
    $("editor").dataset.simple = String(simple);
    $("setup").hidden = $("capture").hidden = $("choose").hidden = $("detail").hidden = $("clear").hidden = simple;
    $("plates").hidden = $("regionBar").hidden = !simple;
    $("legacy").hidden = !draft || watch;
    $("legacy").disabled = busy;
    $("legacy").textContent = simple ? "Advanced setup" : "Plate registration";
    this.#renderPreview();
    if ($("grid").hidden) this.#candidate = undefined;
    if (!this.#shot || $("grid").hidden) this.#drawingMode(false);
    $("expand").hidden = !this.#shot;
    $("expand").disabled = busy && !$("focus").open;
    $("empty").hidden = !!draft || !!cam || !this.#active;
    $("next").hidden = simple || !(cam?.monitoring || (draft?.saved && !this.#dirty));
    $("next").querySelector("h2").textContent = cam?.monitoring ? "Manage monitoring" : "Enable monitoring in the integration";
    $("next").querySelector("p").textContent = directions + (cam?.monitoring
      ? ". Choose this camera, select Off and save before editing its calibration. Return here to recheck the camera."
      : ". Choose this camera and vehicle aliases, then confirm background monitoring. Enabling monitoring automatically turns off active movement modes. They stay off and may affect coverage.");
    $("status").hidden = simple;
    $("status").textContent = busy ? "Working…" : !cam ? "" : cam.monitoring ? "Monitoring on" :
      this.#dirty ? "Unsaved changes" : draft?.saved ? "Saved profile" : draft ? "New profile" : "Setup unavailable";
    $("status").dataset.ready = String(!busy && !this.#dirty && !!draft?.saved);
    if (!draft) return;
    const alias = this.#alias, sides = draft.vehicles[alias] || [];
    const lane = this.#mode === "lane", photo = !!this.#shot;
    const advanced = lane && this.#advanced, found = !!this.#matchesSelection(this.#candidate);
    const complete = SLOTS.filter(v=>completeVehicle(draft.vehicles[v])).length;
    const partial = Object.values(draft.vehicles).length > complete;
    const ready = draft.lane && complete > 0 && !partial;
    const n = this.#boxes.length, done = n === (advanced ? 4 : 1);
    const count = n + (done ? 0 : 1);
    const vehicle = "Vehicle " + alias.slice(8);
    $("title").textContent = simple ? "Plate detection" : lane ? "Lane setup" : vehicle + " · Reference";
    $("captureLabel").textContent = this.#capturing ? "Capturing…" : "Capture still";
    $("prompt").textContent = this.#capturing ? "Waiting for a fresh frame. Temporary failures retry automatically." :
      this.#stream ? "Connecting to the camera…" : simple ? "Choose Go live to open the camera." :
      lane ? "Use a full, uncropped view of the approach lane." :
      "Use a clear view with the plate and surrounding bodywork visible.";
    $("placeholder").hidden = photo;
    $("image").hidden = !photo;
    $("image").setAttribute("aria-describedby",simple ? "regionHint" : "task hint");
    $("tools").hidden = $("help").hidden = !photo;
    const full = this.#searchArea().every((coord,i)=>coord===WHOLE[i]);
    $("full").disabled = busy || !photo || full;
    $("regionHint").textContent = (full ? "Whole frame." : "Selected area.") +
      " Drag to change the search area for all vehicles on this camera. " +
      (this.#whole || n ? "Register or update to save it." : "Pinch or use ± to zoom.");
    $("number").textContent = found || (lane && done) ? "✓" : lane ? String(count) : "2";
    $("number").dataset.candidate = String(found);
    $("number").style.setProperty("--marker",COLORS[count-1]);
    const whole = this.#whole || !draft.region;
    const step = advanced ? (done ? ["Review the selection","Undo to redraw, or add this selection to your draft."] : STEPS[n]) :
      lane ? (done ? ["Check direction","Point from far to near. ELMA sets both zones and the landmark."] :
        draft.lane && photo ? ["Review the lane","The dashed rectangles show the current layout. Draw a new area to replace it."] :
        ["Draw one arrival area","Include the full path of the arriving plate. Keep parked vehicles and the garage outside."]) :
      found ? ["Check the highlighted plate", "Confirm only if the outline matches the plate of " + alias + ". Otherwise adjust and retry."] :
      ["Find the vehicle plate", n ? "Search inside your rectangle. Drag again to replace it." :
        whole ? "Search the whole photo, or draw a broad area around one vehicle." :
        "The dashed lane is selected. For a parked vehicle, choose Whole photo or draw a different area."];
    $("task").textContent = (!done && advanced ? count + " of 4 · " : "") + step[0];
    $("hint").textContent = step[1];
    $("directionLabel").hidden = !lane || advanced;
    $("direction").disabled = busy;
    $("advanced").parentElement.hidden = !lane;
    $("advanced").checked = this.#advanced;
    $("advanced").disabled = busy;
    $("help").textContent = found ? "Pinch or use ± to inspect. Pan with two fingers or Move." :
      "Drag to mark. Adjust the latest rectangle by its corners. Pinch or use ± to zoom.";
    this.#sizeHint();
    $("vehicle").replaceChildren(...SLOTS.map(v=>{
      const refs = draft.vehicles[v] ?? [];
      return new Option(v + (completeVehicle(refs) ? " · Complete" : refs.length ? " · Incomplete" : ""),v);
    }));
    $("vehicle").value = alias;
    $("view").textContent = completeVehicle(sides) ? "Replace vehicle reference" : "Add vehicle reference";
    $("view").setAttribute("aria-pressed",String(!lane));
    $("lane").textContent = draft.lane ? "Review arrival area ✓" : "Mark arrival area";
    $("lane").setAttribute("aria-pressed",String(lane));
    $("saveHint").textContent = !draft.lane ? (advanced ? "Mark all four rectangles to define the lane." : "Mark the arrival area and choose a direction.") :
      partial ? "Replace or remove incomplete vehicle references." :
      !complete ? "Confirm a reference for at least one vehicle." :
      complete + (complete === 1 ? " vehicle ready" : " vehicles ready");
    for (const id of ["capture","choose","vehicle","view","lane","clear","discard"]) $(id).disabled = busy || simple;
    $("fit").disabled = busy;
    $("remove").hidden = !sides.length;
    $("remove").disabled = $("delete").disabled = busy;
    $("delete").hidden = !draft.saved;
    $("save").disabled = busy || found || !this.#dirty || !ready;
    $("check").hidden = found || !ready;
    $("check").disabled = busy || !ready || !photo;
    $("use").hidden = found;
    $("use").disabled = busy || found || (lane && !done) || !photo;
    $("use").textContent = advanced ? "Use lane" : lane ? "Use area" : "Find plate";
    $("range").hidden = lane || !photo || found || (!n && !draft.region);
    $("range").disabled = busy || found;
    $("range").textContent = !n && this.#whole ? "Restore lane area" : "Whole photo";
    $("accept").hidden = $("adjust").hidden = !found;
    $("accept").disabled = $("adjust").disabled = !found || busy;
    $("accept").textContent = "Confirm vehicle";
    $("undo").disabled = busy || found || (!n && !(simple && this.#whole));
    $("fit").textContent = (Math.round(this.#zoom * 10)/10) + "×";
    $("minus").disabled = $("pan").disabled = busy || this.#zoom <= 1;
    $("plus").disabled = busy || this.#zoom >= 10;
    $("pan").setAttribute("aria-pressed",String(this.#pan));
    $("image").dataset.pan = String(this.#pan);
  }

  #view() {
    const {width:w,height:h} = this.#$("image").getBoundingClientRect();
    const fit = Math.min(w / this.#raw.width,h / this.#raw.height);
    if (!fit) return {w:0,h:0};
    if (this.#fitScale && this.#fitScale !== fit) {
      // Keep the same source pixel centered across rotation and focus changes.
      this.#left *= fit / this.#fitScale;
      this.#top *= fit / this.#fitScale;
    }
    this.#fitScale = fit;
    const scale = fit * this.#zoom;
    const width = this.#raw.width * scale, height = this.#raw.height * scale;
    const dx = Math.max(0,(width-w)/2), dy = Math.max(0,(height-h)/2);
    this.#left = Math.min(dx,Math.max(-dx,this.#left));
    this.#top = Math.min(dy,Math.max(-dy,this.#top));
    return {w,h,width,height,x:(w-width)/2+this.#left,y:(h-height)/2+this.#top};
  }
  #arrow(ctx,l,t,w,h) {
    const [dx,dy] = DIRECTIONS[this.#$("direction").value] ?? DIRECTIONS.down;
    const length = (dx ? w : h) * .56;
    if (length < 16) return;
    const head = Math.min(14,length*.25);
    const cx=l+w/2, cy=t+h/2;
    const a=cx-dx*length/2, b=cy-dy*length/2;
    const x=cx+dx*length/2, y=cy+dy*length/2;
    ctx.save();
    ctx.lineCap = ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(a,b);
    ctx.lineTo(x,y);
    for (const sign of [-1,1]) {
      ctx.moveTo(x,y);
      ctx.lineTo(x-head*dx+sign*dy*head*.7,y-head*dy+sign*dx*head*.7);
    }
    ctx.strokeStyle = "#0c1b2c";
    ctx.lineWidth = 8;
    ctx.stroke();
    ctx.strokeStyle = "#f9fcff";
    ctx.lineWidth = 4;
    ctx.stroke();
    if (length >= 55 && Math.min(w,h) >= 66) {
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = "bold 13px system-ui";
      for (const [text,px,py] of [["Far",a-dx*21,b-dy*16],["Near",x+dx*24,y+dy*16]]) {
        ctx.lineWidth = 4;
        ctx.strokeStyle = "#0c1b2c";
        ctx.strokeText(text,px,py);
        ctx.fillStyle = "#fff";
        ctx.fillText(text,px,py);
      }
    }
    ctx.restore();
  }
  #outline(ctx,{x,y,width,height,w,h},corners,review) {
    const points = corners.map(([u,v])=>[x+u*width,y+v*height]);
    const polygon = new Path2D();
    polygon.moveTo(...points[0]);
    for (const p of points.slice(1)) polygon.lineTo(...p);
    polygon.closePath();
    if (!review) {
      ctx.lineWidth = 4;
      ctx.strokeStyle = "#08111d";
      ctx.stroke(polygon);
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#52ffcb";
      ctx.stroke(polygon);
      return;
    }
    const shade = new Path2D(polygon);
    shade.rect(0,0,w,h);
    ctx.fillStyle = "#08111d80";
    ctx.fill(shade,"evenodd");
    ctx.lineWidth = 7;
    ctx.strokeStyle = "#08111d";
    ctx.stroke(polygon);
    ctx.lineWidth = 3;
    ctx.strokeStyle = "#52ffcb";
    ctx.stroke(polygon);
    ctx.fillStyle = "#52ffcb";
    ctx.strokeStyle = "#08111d";
    ctx.lineWidth = 2;
    for (const p of points) {
      ctx.beginPath();
      ctx.arc(...p,4.5,0,Math.PI*2);
      ctx.fill();
      ctx.stroke();
    }
  }
  #paint() {
    if (!this.#raw) return;
    this.#renderPreview();
    this.#sizeHint();
    const {w,h,width,height,x,y} = this.#view();
    if (!w || !h) return;
    const c = this.#$("image"), dpr = Math.min(3,devicePixelRatio,Math.sqrt(15000000/(w*h)));
    const dw = Math.round(w*dpr), dh = Math.round(h*dpr);
    if (c.width !== dw) c.width = dw;
    if (c.height !== dh) c.height = dh;
    const ctx = c.getContext("2d");
    ctx.setTransform(dw/w,0,0,dh/h,0,0);
    ctx.setLineDash([]);
    ctx.clearRect(0,0,w,h);
    ctx.drawImage(this.#raw,x,y,width,height);
    if (this.#matchesSelection(this.#candidate)) return this.#outline(ctx,{x,y,width,height,w,h},this.#candidate.corners,true);
    if (this.#detection?.corners && !this.#drag?.box) this.#outline(ctx,{x,y,width,height},this.#detection.corners,false);
    const boxes = [...this.#boxes];
    if (this.#drag?.box) boxes[boxes.length-(this.#drag.edit ? 1 : 0)] = this.#drag.box;
    const lane = this.#legacy && this.#mode === "lane", preview = !boxes.length;
    if (preview && !this.#legacy && this.#searchArea().some((n,i)=>n!==WHOLE[i])) {
      boxes.push(this.#searchArea());
      ctx.setLineDash([8,5]);
    } else if (preview && this.#legacy && this.#draft?.lane && !this.#whole && !(lane && this.#advanced)) {
      const {region,outside,approach,anchor} = this.#draft;
      boxes.push(region);
      if (lane && !this.#stream && !this.#draft.watch && [outside,approach,anchor].every(validArea)) boxes.push(outside,approach,anchor);
      ctx.setLineDash([8,5]);
    }
    boxes.forEach(([a,b,r,s],i)=>{
      const l = x+a*width, t = y+b*height, bw = (r-a)*width, bh = (s-b)*height;
      ctx.lineWidth = 4;
      ctx.strokeStyle = "#071725ad";
      ctx.strokeRect(l,t,bw,bh);
      ctx.lineWidth = 2;
      ctx.strokeStyle = ctx.fillStyle = COLORS[i];
      ctx.strokeRect(l,t,bw,bh);
      if (lane && !this.#advanced && !preview && !this.#detection?.corners) this.#arrow(ctx,l,t,bw,bh);
      if (lane && (this.#advanced || (preview && !this.#stream && !this.#draft.watch))) {
        ctx.font = "600 13px system-ui";
        const full = (i+1)+" · "+STEPS[i][0];
        const title = ctx.measureText(full).width+28 < bw ? full : String(i+1);
        const left = Math.round(l+7), top = Math.round(t+7);
        ctx.fillRect(left,top,Math.ceil(ctx.measureText(title).width)+12,22);
        ctx.fillStyle = "#121e2a";
        ctx.fillText(title,left+6,top+16);
      }
      if (!preview && i === boxes.length-1 && !this.#pan) {
        ctx.strokeStyle = "#0a1825";
        ctx.fillStyle = COLORS[i];
        for (const cx of [l,l+bw]) for (const cy of [t,t+bh]) {
          ctx.beginPath();
          ctx.arc(cx,cy,5,0,Math.PI*2);
          ctx.fill();
          ctx.stroke();
        }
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
    this.#$("detail").style.removeProperty("height");
    this.#drawingSize = undefined;
    this.#touches.clear();
    this.#drag = undefined;
    this.#paint();
  }
  #corner(point,touch) {
    const last = this.#boxes.at(-1);
    if (!last || this.#pan) return;
    const {width,height,x,y} = this.#view();
    let best = touch ? 17 : 10, opposite;
    for (const i of [0,2]) for (const j of [1,3]) {
      const gap = Math.hypot(x+last[i]*width-point[0],y+last[j]*height-point[1]);
      if (gap < best) {
        best = gap;
        opposite = [last[2-i],last[4-j]];
      }
    }
    return opposite;
  }
  #down(e) {
    if (!this.#raw || this.#busy || e.button !== 0) return;
    e.preventDefault();
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { return; }
    const point = this.#point(e);
    this.#touches.set(e.pointerId,point);
    if (this.#touches.size > 1) { this.#drag = undefined; this.#paint(); return; }
    // Keep feedback from moving the canvas under an active pointer.
    const detail = this.#$("detail");
    detail.style.height = detail.offsetHeight+"px";
    this.#drawingSize = e.currentTarget.getBoundingClientRect();
    const origin = this.#normalized(point);
    const opposite = this.#corner(point,e.pointerType !== "mouse");
    const single = this.#mode !== "lane" || !this.#advanced;
    if (this.#pan || this.#candidate) this.#drag = {move:true};
    else if (opposite) this.#drag = {origin:opposite, edit:true};
    else if (origin.every(v=>0 <= v && v <= 1) && (single || this.#boxes.length < 4)) {
      this.#drag = {origin,edit:single && this.#boxes.length===1};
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
      if (this.#drag.edit) this.#boxes[this.#boxes.length-1] = box;
      else this.#boxes.push(box);
      this.#message("");
    }
    this.#drag = undefined;
    if (!this.#touches.size) this.#cancel();
    this.#render();
    this.#paint();
  }
}

if (!customElements.get("elma-arrivals")) customElements.define("elma-arrivals",ElmaArrivals);
