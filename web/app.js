const $ = id => document.getElementById(id);
const STAGES = [["read", "Read the bug", "#ffc21f"], ["test", "Write a test", "#38b6ff"], ["red", "See it fail", "#ff2440"],
  ["fix", "Write a fix", "#ff5fa2"], ["green", "See it pass", "#1fe08a"], ["sabotage", "Try to break it", "#b28bff"]];
const STATUS = { running: ["Working on it", "#ffc21f"], fixed: ["Fixed", "#6fe3a6"], reproduced: ["Reproduced, no fix yet", "#ff93a1"],
  not_reproduced: ["Not reproduced", "#dfe5df"], error: ["Stopped", "#ffb37a"] };
const CARE = {
  box: '<path d="M5 13h32v22H5zM5 13l5-7h22l5 7M16 20h10"/>',
  net: '<path d="M4 14h34l-5 20H9z"/><path d="M4 14q4 4 8.500 0t8.500 0 8.500 0 8.500 0M8 38 34 6"/>',
  twice: '<circle cx="21" cy="21" r="15"/><path d="M14 21h0M28 21h0" stroke-width="6"/>',
  suite: '<path d="M6 7h30v28H6z"/><circle cx="21" cy="21" r="9"/><path d="m17 21 3 3 5-6"/>',
  hand: '<path d="M4 12h34l-5 22H9z"/><path d="M14 28v-9q0-3 3-3t3 3v-6q0-2 2-2t2 2v7q5-1 5 4v5"/>' };
let state = null, chosen = null, replay = null, shown = "";

function el(tag, props = {}, ...kids) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter(k => k != null));
  return node;
}
const link = (href, text) => /^https:\/\//.test(href || "") ? el("a", { href, textContent: text, target: "_blank", rel: "noopener" }) : null;

// What the page should show after the first `count` events of a case
function moment(item, count) {
  const events = item.events.slice(0, count), done = count >= item.events.length && item.status !== "running";
  const last = [...events].reverse().find(e => STAGES.some(s => s[0] === e.stage));
  const ok = stage => events.some(e => e.stage === stage && e.kind === "ok");
  return { events, done, broke: !!item.proof.sabotage, red: ok("red"), green: ok("green"), now: done ? null : last?.stage,
    reached: last ? STAGES.findIndex(s => s[0] === last.stage) : -1 };
}

function drawLights(m) {
  const stages = STAGES.filter(s => s[0] !== "sabotage" || !m?.done || m.broke); // older runs never tried
  $("lights").replaceChildren(...stages.map(([id, name, glow], i) => {
    const passed = id === "red" ? m?.red : id === "green" ? m?.green : m && (i < m.reached || m.done && i === m.reached);
    const li = el("li", { className: (passed || m?.now === id ? "lit " : "") + (m?.now === id ? "now" : "") },
      el("span", { className: "bulb" }), name);
    if (m?.now === id) li.setAttribute("aria-current", "step");
    li.style.setProperty("--glow", glow);
    return li;
  }));
}

function code(text, diff) {
  const pre = el("pre", { tabIndex: 0 });
  if (!diff) pre.textContent = text.trimEnd();
  else for (const line of text.trimEnd().split("\n")) {
    const kind = /^\+(?!\+\+)/.test(line) ? "add" : /^-(?!--)/.test(line) ? "del" : "";
    pre.append(el("span", { className: kind, textContent: line || " " }), kind ? "" : "\n");
    if (kind) pre.lastElementChild.style.display = "block";
  }
  return pre;
}
const panel = (kind, title, note, ...body) => el("section", { className: kind }, el("h3", { textContent: title }), el("p", { textContent: note }), ...body);

function verdict(item, m) {
  const p = item.proof;
  if (!m.done) return m.events.at(-1)?.text + "…";
  if (item.status === "fixed" && p.sabotage) {
    const caught = p.sabotage.filter(b => b.caught).length, all = p.sabotage.length;
    return `The new test failed before the fix and passes after it. Then Red Nose broke the fix ${all} ways, and the tests caught ${caught === all ? "every one" : caught}.`;
  }
  if (item.status === "fixed") return "The new test failed before the fix and passes after it. The rest of the suite still passes.";
  if (item.status === "reproduced") return "The bug is real: the test below fails. No fix passed every test, so this one needs a person.";
  if (item.status === "not_reproduced") return p.reason || "No test would fail for this report. Exact inputs and results would help.";
  return item.events.findLast(e => e.stage === "error")?.text || "The run ended early. Start it again.";
}

function drawLabel(item, m) {
  const p = item.proof, parts = [], care = [];
  if (m.red && p.test_code) parts.push(
    panel("red", "The test", "Written from the bug report.", code(p.test_code)),
    panel("red", "Before the fix", "What happened when it ran.", code(p.red_log)));
  if (m.green && p.fix_diff) parts.push(
    panel("green", "The fix", `The change, in ${p.fix_file}.`, code(p.fix_diff, true)),
    panel("green", "After the fix", "The whole suite, including the new test.", code(p.green_log)));
  if (m.done && p.sabotage) parts.push(el("section", { className: "sabotage" }, el("h3", { textContent: "Breaking its own fix" }),
    el("p", { textContent: "A test that never complains proves nothing. Each line is damage done on purpose, and whether the tests noticed." + (p.strengthened ? " Some got past at first, so Red Nose made its test stronger." : "") }),
    el("ul", {}, ...p.sabotage.map(b => el("li", { className: b.caught ? "caught" : "missed" }, el("strong", { textContent: b.caught ? "Caught" : "Missed" }),
      el("code", {}, el("del", { textContent: b.was }), " ", el("ins", { textContent: b.now })), el("span", { textContent: `line ${b.line}` }))))));
  if (m.done) {
    if (m.red) care.push(["twice", "Failed twice before it counted"]);
    if (p.offline && m.red) care.push(["net", "Tests ran with the network off"]);
    if (m.green) care.push(["suite", "Whole suite passes"]);
    if (p.pull_url) care.push(["hand", "Draft only: a person merges it"]);
    if (p.box_file) care.push(["box", "Evidence filed in Box"]);
  }
  const wasOpen = $("label").querySelector("details")?.open;
  const careList = el("ul", { className: "care" });
  for (const [icon, text] of care) {
    const li = el("li");
    li.innerHTML = `<svg viewBox="0 0 42 42" aria-hidden="true">${CARE[icon]}</svg>`;
    li.append(el("span", { textContent: text }));
    careList.append(li);
  }
  const links = [link(item.url, `Issue ${item.number}`), m.done && link(p.pull_url, "Draft pull request"), m.done && link(p.comment_url, "Comment on GitHub")].filter(Boolean);
  $("label").replaceChildren(...[
    el("h2", { textContent: item.title }),
    el("p", { className: "verdict", role: "status", textContent: verdict(item, m) }),
    links.length ? el("div", { className: "links" }, ...links) : null,
    parts.length ? el("div", { className: "proof" }, ...parts) : null,
    care.length ? careList : null,
    el("details", { open: wasOpen ?? !m.done }, el("summary", { textContent: "Everything it did" }),
      el("ol", { className: "steps" }, ...m.events.map(e => el("li", { className: e.kind }, el("span", { textContent: e.t.toFixed(1) + " s" }), el("span", { textContent: e.text })))))
  ].filter(Boolean));
}

function draw() {
  if (!state) return;
  const item = state.cases.find(c => c.number === chosen) || state.cases[0];
  $("tags").hidden = !state.cases.length;
  if (!item) {
    drawLights(null); Knit.show("off", 1); $("replay").hidden = true;
    $("label").replaceChildren(el("h2", { textContent: "Nothing on the needles yet" }),
      el("p", { className: "verdict", textContent: `Open an issue on ${state.repo}, then start a run with its number.` }),
      el("div", { className: "links" }, link(`https://github.com/${state.repo}/issues/new`, "Open an issue")));
    return;
  }
  const count = replay?.number === item.number ? replay.count : item.events.length;
  const key = JSON.stringify([item.number, item.started, item.status, count, item.proof.comment_url, state.cases.map(c => [c.number, c.status])]);
  $("report").href = `https://github.com/${state.repo}/issues/new`; $("report").hidden = false;
  if (key === shown) return;
  shown = key;
  const m = moment(item, count);
  $("tags").replaceChildren(...state.cases.map(c => {
    const [text, color] = c.proof.reason ? ["Not a bug", STATUS.not_reproduced[1]] : STATUS[c.status], b = el("button", { type: "button", onclick: () => { stopReplay(); chosen = c.number; draw(); } },
      el("span", { textContent: `Issue ${c.number}: ${text.toLowerCase()}` }), c.title);
    b.setAttribute("aria-current", c === item); b.style.setProperty("--tag", color);
    return b;
  }));
  drawLights(m); drawLabel(item, m);
  Knit.show(m.now === "sabotage" ? "scared" : m.green ? "green" : m.red ? "red" : "off", m.done ? 1 : [.12, .3, .5, .68, .84, .95][Math.max(0, m.reached)]);
  $("replay").hidden = item.status === "running";
  $("replay").textContent = replay ? "Stop replay" : "Replay this run";
}

function stopReplay() { clearTimeout(replay?.timer); replay = null; }
$("replay").onclick = () => {
  if (replay) { stopReplay(); return draw(); }
  const item = state.cases.find(c => c.number === chosen) || state.cases[0];
  replay = { number: item.number, count: 1 };
  scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  const next = () => {
    const at = item.events;
    if (replay.count >= at.length) { stopReplay(); shown = ""; draw(); return honk(); }
    // Real pauses, squeezed so a run takes seconds rather than minutes
    const gap = (at[replay.count].t - at[replay.count - 1].t) * 250;
    replay.timer = setTimeout(() => { replay.count++; draw(); next(); }, at[replay.count].stage === "sabotage" ? 650 : Math.min(2200, Math.max(1100, gap)));
  };
  draw(); next();
};

let audio;
function honk() {
  if (!audio) return; // browsers only allow sound after the nose has been pressed
  for (const [when, pitch] of [[0, 330], [.2, 247]]) {
    const o = audio.createOscillator(), g = audio.createGain(), f = audio.createBiquadFilter(), t = audio.currentTime + when;
    o.type = "sawtooth"; o.frequency.setValueAtTime(pitch * 1.12, t); o.frequency.exponentialRampToValueAtTime(pitch, t + .05);
    f.type = "bandpass"; f.frequency.value = 900; f.Q.value = 1.6;
    g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(.5, t + .02); g.gain.exponentialRampToValueAtTime(.0001, t + .19);
    o.connect(f).connect(g).connect(audio.destination); o.start(t); o.stop(t + .2);
  }
}
$("nose").onclick = () => { audio ??= new AudioContext(); audio.resume(); honk(); };

$("open-run").onclick = e => {
  const open = $("run").hidden;
  $("run").hidden = !open; e.target.setAttribute("aria-expanded", open);
  if (open) $("issue").focus();
};
try { $("key").value = sessionStorage.getItem("key") || ""; } catch {}
$("run").onsubmit = async e => {
  e.preventDefault();
  const number = +$("issue").value, go = $("run").querySelector("button"), note = $("run-note");
  go.disabled = true; note.textContent = "Casting on…";
  try {
    const res = await fetch("api/run", { method: "POST", headers: { "Content-Type": "application/json", "X-Rednose-Key": $("key").value }, body: JSON.stringify({ issue: number }) });
    const out = await res.json();
    if (!res.ok) throw Error(out.error);
    try { sessionStorage.setItem("key", $("key").value); } catch {}
    note.textContent = `Run started on issue ${number}.`; stopReplay(); chosen = number; poll();
  } catch (err) { note.textContent = err.message; }
  go.disabled = false;
};

// Look often while a run is on, seldom otherwise, and never in a hidden tab,
// so an idle page lets the Sprite go to sleep.
let timer, quiet = 0;
async function poll() {
  clearTimeout(timer);
  if (document.hidden) return;
  try {
    const before = state?.running;
    state = await (await fetch("api/state")).json();
    if (state.running && !before) chosen = state.cases[0]?.number;
    quiet = state.running ? 0 : quiet + 1;
    draw();
  } catch { quiet++; }
  if (quiet < 23) timer = setTimeout(poll, state?.running ? 900 : 8000);
}
document.addEventListener("visibilitychange", () => { quiet = 0; poll(); });
drawLights(null); poll();
