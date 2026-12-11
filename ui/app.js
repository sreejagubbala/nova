/* Nova UI — talks to Python through pywebview.api and listens for pushed events. */

const $ = (id) => document.getElementById(id);
const chat = $("chat");
const input = $("input");
const toastEl = $("toast");
const replyEl = $("reply");
const offerEl = $("offer");
const offerText = $("offerText");
const offerBtn = $("offerBtn");
let view = "compact";
let offerModel = null;

let current = null;      // the assistant bubble being streamed into
let muted = false;
let wakeOn = false;
let toastTimer = null;

/* ------------------------------------------------------------ helpers */
function scrollDown() { chat.scrollTop = chat.scrollHeight; }

function toast(text) {
  toastEl.textContent = text;
  toastEl.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2600);
}

function timeLabel() {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function bubble(kind, text, opts = {}) {
  const el = document.createElement("div");
  el.className = "msg " + kind;
  const meta = document.createElement("div");
  meta.className = "meta";
  const who = kind === "user" ? "You" : kind === "nova" ? "Nova" : "System";
  meta.innerHTML = `<span>${who}</span>` + (opts.tag ? `<span class="tag">${opts.tag}</span>` : "") +
                   (kind === "system" ? "" : `<span>${timeLabel()}</span>`);
  const body = document.createElement("div");
  body.className = "body";
  body.textContent = text;
  el.appendChild(meta);
  el.appendChild(body);
  chat.appendChild(el);
  scrollDown();
  return el;
}

function clearChat() {
  chat.innerHTML = "";
  current = null;
  bubble("system", "Conversation cleared. Ask me anything.");
}

function setState(state, detail) {
  document.body.dataset.state = state;
  const names = { idle: "Ready", listening: "Listening", thinking: "Thinking", speaking: "Speaking", booting: "Starting" };
  $("stateText").textContent = names[state] || state;
  $("stateDetail").textContent = detail && detail !== names[state] ? "· " + detail : "";
}

/* --------------------------------------------------------- python bridge */
window.nova = {
  emit(event, data) {
    switch (event) {
      case "state":
        setState(data.state, data.detail);
        break;
      case "level":
        onLevel(data.level || 0);
        break;
      case "user":
        bubble("user", data.text);
        if (replyEl) replyEl.textContent = "…";
        break;
      case "assistant_start":
        current = bubble("nova", "");
        current.querySelector(".body").innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
        break;
      case "delta": {
        if (!current) { current = bubble("nova", ""); }
        const body = current.querySelector(".body");
        if (body.querySelector(".typing")) body.textContent = "";
        body.textContent += data.text;
        if (replyEl) {
          const text = body.textContent.trim();
          replyEl.textContent = text.length > 240 ? text.slice(0, 237) + "…" : text;
        }
        scrollDown();
        break;
      }
      case "assistant_end": {
        if (current) {
          const body = current.querySelector(".body");
          if (data && data.text) body.textContent = data.text;
          if (replyEl && data && data.text) replyEl.textContent = data.text;
          if (data && data.skill) {
            const meta = current.querySelector(".meta");
            const tag = document.createElement("span");
            tag.className = "tag";
            tag.textContent = data.skill.replace(/_/g, " ");
            meta.insertBefore(tag, meta.children[1] || null);
          }
          current = null;
        }
        scrollDown();
        break;
      }
      case "greeting":
        bubble("nova", data.text);
        if (replyEl) replyEl.textContent = "Nova is ready. Click the orb or press Ctrl + Alt + N.";
        if (data.model) $("modelInfo").textContent = "local model: " + data.model;
        break;
      case "info":
        if (data.model) $("modelInfo").textContent = "local model: " + (data.model === "none" ? "not found" : data.model);
        muted = !!data.muted;
        wakeOn = !!data.wake;
        if (data.free_gb >= 0 && $("memInfo")) {
          $("memInfo").textContent = "free ram: " + data.free_gb.toFixed(1) + " GB";
        }
        $("muteBtn").classList.toggle("active", muted);
        $("wakeBtn").classList.toggle("active", wakeOn);
        break;
      case "offer":
        if (!data || !data.model) {
          offerEl.classList.remove("show");
          offerModel = null;
          break;
        }
        offerModel = data.model;
        offerBtn.disabled = false;
        offerBtn.textContent = "Download";
        offerText.textContent = "Nova has no model to run. Download " + (data.label || data.model) + "?";
        offerEl.classList.add("show");
        break;
      case "download":
        offerEl.classList.add("show");
        if (data.phase === "start") {
          offerBtn.disabled = true;
          offerBtn.textContent = "…";
          offerText.textContent = data.text;
        } else if (data.phase === "progress") {
          offerBtn.disabled = true;
          offerText.textContent = data.text + (data.percent != null ? " · " + data.percent + "%" : "");
        } else if (data.phase === "done") {
          offerBtn.disabled = false;
          offerBtn.textContent = "Download";
          offerText.textContent = data.text;
          setTimeout(() => offerEl.classList.remove("show"), 4000);
        } else {
          offerBtn.disabled = false;
          offerBtn.textContent = "Retry";
          offerText.textContent = data.text;
        }
        break;
      case "asset":
        if (data.path) bubble("system", "Saved: " + data.path);
        break;
      case "toast":
        toast(data.text);
        break;
      default:
        break;
    }
  }
};

/* --------------------------------------------------------------- audio */
const BARS = 34;
const bars = [];
const levels = new Array(BARS).fill(0);

(function buildBars() {
  const host = $("bars");
  for (let i = 0; i < BARS; i++) {
    const bar = document.createElement("i");
    host.appendChild(bar);
    bars.push(bar);
  }
})();

function onLevel(level) {
  const shaped = Math.pow(Math.min(1, level * 6), 0.62);
  levels.push(shaped);
  if (levels.length > BARS) levels.shift();
  document.documentElement.style.setProperty("--lvl", shaped.toFixed(3));
}

function drawBars() {
  const active = document.body.dataset.state !== "idle";
  const t = performance.now() / 240;
  for (let i = 0; i < BARS; i++) {
    const center = 1 - Math.abs(i - (BARS - 1) / 2) / ((BARS - 1) / 2);
    const wave = active
      ? (Math.sin(t + i * 0.55) * 0.5 + 0.5) * (i % 2 ? 0.55 : 1)
      : 0.06;
    const value = levels[i] * 46 + wave * 22 * (0.35 + center * 0.65) + 3;
    bars[i].style.height = Math.min(46, Math.max(3, value)).toFixed(1) + "px";
    bars[i].style.opacity = (0.35 + Math.min(0.65, value / 40)).toFixed(2);
  }
  requestAnimationFrame(drawBars);
}
requestAnimationFrame(drawBars);

/* --------------------------------------------------------------- actions */
function api() { return window.pywebview && window.pywebview.api; }

function startListening() {
  if (!api()) { toast("Still starting up…"); return; }
  api().listen();
}

function sendText(text) {
  text = (text || "").trim();
  if (!text || !api()) return;
  input.value = "";
  api().ask(text);
}

$("orbZone").addEventListener("click", startListening);
$("orbZone").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") startListening(); });
$("talkBtn").addEventListener("click", startListening);

$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  sendText(input.value);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (api()) api().stop();
    return;
  }
  if (e.ctrlKey && e.altKey && (e.key === "n" || e.key === "N")) {
    e.preventDefault();
    startListening();
  }
});

$("chips").addEventListener("click", (e) => {
  if (e.target.classList.contains("chip")) sendText(e.target.textContent);
});

$("muteBtn").addEventListener("click", () => {
  muted = !muted;
  $("muteBtn").classList.toggle("active", muted);
  if (api()) api().set_mute(muted);
  toast(muted ? "Nova's voice is off" : "Nova's voice is on");
});

$("wakeBtn").addEventListener("click", () => {
  wakeOn = !wakeOn;
  $("wakeBtn").classList.toggle("active", wakeOn);
  if (api()) api().set_wake(wakeOn);
  toast(wakeOn ? "Say “Hey Nova” any time" : "Wake word off");
});

$("clearBtn").addEventListener("click", () => {
  clearChat();
  if (api()) api().ask("reset");
});

function setView(next) {
  view = next;
  document.body.dataset.view = view;
  if (api()) api().set_view(view);
}

$("viewBtn").addEventListener("click", () => setView(view === "compact" ? "full" : "compact"));

/* The orb view shows nothing else, so a right-click opens the full view. */
document.addEventListener("contextmenu", (e) => {
  if (view === "compact") {
    e.preventDefault();
    setView("full");
  }
});

offerBtn.addEventListener("click", () => {
  if (!offerModel || !api()) return;
  offerBtn.disabled = true;
  offerBtn.textContent = "…";
  offerText.textContent = "Starting the download…";
  api().pull_model(offerModel);
});

$("minBtn").addEventListener("click", () => { if (api()) api().minimize(); });
$("closeBtn").addEventListener("click", () => { if (api()) api().close(); });

/* ---------------------------------------------------------- boot sequence */
bubble("system", "Nova is waking up…");

window.addEventListener("pywebviewready", () => {
  setTimeout(async () => {
    try {
      const info = await api().status();
      if (info && info.model) {
        $("modelInfo").textContent = "local model: " + (info.model === "none" ? "not found" : info.model);
      }
    } catch (err) { /* first paint, ignore */ }
  }, 300);
});
