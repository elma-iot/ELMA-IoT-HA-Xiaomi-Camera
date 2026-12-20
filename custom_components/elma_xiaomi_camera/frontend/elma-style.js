export const styles = `
:host {display:block; min-width:0; --elma-accent:#5ae4d6; color:#fff; font:500 14px/1.35 var(--primary-font-family,system-ui,sans-serif)}
*,*:before,*:after {box-sizing:border-box}
[hidden] {display:none !important}
ha-card {display:block; position:relative; width:100%; min-width:0; max-width:100%; background:#0d1117; border:0; overflow:hidden;
  aspect-ratio:16/9; min-height:218px; color:#fff; border-radius:var(--ha-card-border-radius,14px)}
dialog {width:100%;height:100%;border:0;background:#080c10;overflow:hidden;
  inset:0;position:absolute;max-height:none;max-width:none;margin:0;padding:0;color:#fff;font:inherit}
dialog:modal {position:fixed; width:100vw;height:100vh; width:100dvw;height:100dvh; margin:auto}
dialog::backdrop {background:#07090c}
.stage {position:relative;width:100%;height:100%;isolation:isolate;container-type:size;
  --edge:14px; --pad:120px; --glass:rgba(13,20,29,.76);
  user-select:none;-webkit-user-select:none; -webkit-tap-highlight-color:transparent}
#picture, #surface {position:absolute;inset:0;overflow:hidden;width:min(100cqw,177.7778cqh);height:min(100cqh,56.25cqw);margin:auto}
#picture {display:grid;place-items:center;pointer-events:none;transform-origin:0 0}
#picture ha-camera-stream {display:block;width:100%;height:100%;
  --video-max-height:100%; overflow:hidden; object-fit:contain}
#surface {cursor:zoom-in;outline-offset:-3px;-webkit-touch-callout:none}
:modal #surface {cursor:default}
#surface.grab {cursor:grab}
#surface.grab:active {cursor:grabbing}
#shade {position:absolute;inset:0;pointer-events:none;
  background:linear-gradient(180deg,#01060960,transparent 25%,transparent 62%,#01060965)}
.glass {background:var(--glass);border:1px solid rgba(255,255,255,.16);
  box-shadow:0 2px 8px #0002;backdrop-filter:blur(14px) saturate(118%);-webkit-backdrop-filter:blur(14px) saturate(118%)}
button,select {font:inherit;color:inherit}
button {border:0;display:inline-grid;place-items:center;min-height:40px;min-width:40px;
  cursor:pointer;background:transparent;line-height:1;border-radius:50%;padding:0;touch-action:manipulation}
button:disabled,select:disabled,input:disabled {cursor:default;opacity:.45}
button:focus-visible,select:focus-visible,input:focus-visible,#surface:focus-visible {outline:2px solid var(--elma-accent);outline-offset:-2px}
button:not(:disabled):active {background:#ffffff42;transform:scale(.94)}
@media (hover:hover) {button:enabled:hover {background:#ffffff25}}
button[aria-pressed="true"],.active {color:var(--elma-accent)}
ha-icon {--mdc-icon-size:22px;display:block;pointer-events:none}
header,.bottom {position:absolute;inset-inline:var(--edge);display:flex;align-items:center;gap:8px;pointer-events:none}
header {top:max(var(--edge),env(safe-area-inset-top,0px))}
.bottom {bottom:max(var(--edge),env(safe-area-inset-bottom,0px));align-items:flex-end}
header>*,.bottom>* {pointer-events:auto}
.row {display:flex;align-items:center;border-radius:30px;padding:2px;gap:1px}
#title {height:36px;display:flex;gap:9px;align-items:center;border-radius:24px;
  padding:0 13px;min-width:0;pointer-events:none}
#name {overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
#status {font-size:10px;letter-spacing:.09em;font-weight:700;text-transform:uppercase;display:flex;gap:6px;align-items:center}
#status:before {content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:#eeb75e}
#status.live:before {background:#4fe3a3;box-shadow:0 0 7px #4fe3a377}
#status.offline:before {background:#fd8f83}
#title #name:not(:empty) {border-inline-start:1px solid #ffffff47;padding-inline-start:9px}
#window {margin-left:auto}
#pad {display:grid;grid-template-columns:repeat(3,1fr);grid-template-rows:repeat(3,1fr);
  min-width:var(--pad);width:var(--pad);height:var(--pad);padding:2px;border-radius:50%}
#pad button {min-width:0;min-height:0}
#pad ha-icon {--mdc-icon-size:26px}
[data-action=up] {grid-area:1/2}
[data-action=left] {grid-area:2/1}
[data-action=stop] {grid-area:2/2;background:#ffffff20}
[data-action=stop] ha-icon {--mdc-icon-size:20px!important}
[data-action=right] {grid-area:2/3}
[data-action=down] {grid-area:3/2}
#actions {margin-left:auto}
#level {display:flex;flex-direction:column;gap:3px;font-size:13px;font-variant-numeric:tabular-nums;font-weight:650;border-radius:16px}
#level::after {content:attr(data-source);font-size:8px;line-height:1;letter-spacing:.02em;text-transform:uppercase;font-weight:600;color:#cdd6df}
#level[data-source="Camera"]::after {color:var(--elma-accent)}
[data-action=mic_help] {color:#d1dae4}
[data-action=alarm] {color:#ffada8}
[data-action=alarm].sounding,#sound {color:#fff;background:#b92637}
#retry {position:absolute;left:50%;top:45%;transform:translate(-50%,-50%);border-radius:24px;padding:0 16px}
#notice {position:absolute;left:50%;top:31%;transform:translate(-50%,-50%);z-index:4;
  padding:8px 14px;font-size:13px;text-align:center;border-radius:16px;max-width:85%;width:max-content;pointer-events:none}
#notice.talking {background:#ad2637}
#panel {position:absolute;inset:auto var(--edge) max(var(--edge),env(safe-area-inset-bottom,0px)) auto;
  width:min(310px,calc(100% - 2 * var(--edge)));max-height:calc(100% - 2 * var(--edge));overflow:auto;
  padding:10px 14px 14px;border-radius:18px;--glass:rgba(13,20,29,.95);overscroll-behavior:contain;z-index:3}
#panel h3 {margin:0;font-size:15px}
#panel .line {display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:42px}
#panel select {width:58%;padding:8px;background:#202b35;border:1px solid #ffffff55;border-radius:8px;min-height:38px}
#panel input[type=range] {display:block;width:100%;margin:0;height:26px;accent-color:var(--elma-accent)}
#panel p {font-size:13px;line-height:1.45;margin:4px 0 12px;color:#e3e9ed}
#panel .pill {border-radius:24px;padding:0 13px;background:#ffffff22;gap:6px;display:inline-flex;justify-content:center;line-height:1.3}
#panel .confirm {background:#bd2334}
#panel .line + .line {margin-top:6px}
#panel .wide {width:100%}
#panel .presets {display:flex;flex-wrap:wrap;gap:6px}
#panel .presets button {flex:1}
#panel #close-panel {margin-right:-7px}
#panel-title {overflow-wrap:anywhere}
#light-level {display:block;margin:10px 0 6px}
#level-label {float:right;font-variant-numeric:tabular-nums}
#scrim {position:absolute;inset:0;background:#0004;z-index:2;touch-action:none}
.plain #shade,.plain #title,.plain .bottom {display:none}
@container (max-width: 525px) {
  header,.bottom {--edge:9px;gap:5px}
  #pad {--pad:112px}
  #zoom {position:absolute;bottom:53px;right:0}
  #actions {max-width:calc(100% - 117px);flex-wrap:wrap;justify-content:flex-end}
  #title {font-size:13px}
  #notice {top:33%;font-size:12px}
  #actions,#window,#zoom {gap:0}
  #zoom button {min-width:36px;min-height:36px}
}
@container (max-width: 333px) {
  #pad {--pad:96px}
  #actions {max-width:calc(100% - 100px)}
  #actions button {min-width:35px}
  #title #name {display:none}
}
@container (min-width: 526px) and (max-height: 256px) {
  .bottom {--pad:106px}
}
@container (max-width: 278px) {
  #actions {flex-wrap:nowrap;max-width:none}
  #zoom {bottom:52px}
  #pad {--pad:86px;position:absolute;left:0;bottom:52px}
}
@container (max-width: 230px) {
  #zoom {bottom:58px}
  #zoom button {min-width:30px}
  #pad {--pad:78px}
  #title {padding-inline:8px}
}
@container (min-width: 760px) {
  header,.bottom {--edge:22px;gap:14px}
  #pad {--pad:144px}
  .row {padding:4px;gap:4px}
  .row button {min-width:44px;min-height:44px}
  #title {height:42px;font-size:15px}
}
@container (max-height: 289px) {#notice {top:27%}}
`;
