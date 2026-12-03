(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const log = $("log"), input = $("input"), form = $("composer"), sendBtn = form.querySelector(".send");
  const suggestions = $("suggestions"), mic = $("mic");
  const STEPS = ["name", "symptoms", "days", "questions", "result"];
  const SCALE_MAX = 26, THRESHOLD = 13, HISTORY_KEY = "midi.history.v1";

  let state, searchTimer, searchSeq = 0;

  // ── fit the screen ────────────────────────────────────
  // While chatting the page is one fixed screen. Its height follows the visible
  // viewport, so phone keyboards and browser toolbars don't push it up and down.
  const vv = window.visualViewport;
  function fitScreen() {
    const h = vv ? vv.height : window.innerHeight;
    document.documentElement.style.setProperty("--app-h", `${Math.round(h)}px`);
    if (window.scrollY || (vv && vv.offsetTop)) window.scrollTo(0, 0);
    requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });
  }
  (vv || window).addEventListener("resize", fitScreen);
  if (vv) vv.addEventListener("scroll", () => { if (window.scrollY) window.scrollTo(0, 0); });
  fitScreen();

  // On touch screens, only bring the keyboard back if the person was typing,
  // so it doesn't open and close by itself at every step.
  const touch = window.matchMedia("(pointer: coarse)").matches;
  let typingNow = false;
  input.addEventListener("focus", () => { typingNow = true; });
  function focusInput() {
    if (touch && !typingNow) return;
    input.focus({ preventScroll: true });
  }

  // ── chart drawer (phones and tablets in portrait) ─────
  const chartBtn = $("chart-toggle");
  function setChart(open) {
    document.body.classList.toggle("chart-open", open);
    chartBtn.setAttribute("aria-expanded", String(open));
    if (open) $("chart-close").focus({ preventScroll: true });
    else if (document.activeElement && $("chart").contains(document.activeElement)) chartBtn.focus({ preventScroll: true });
  }
  chartBtn.addEventListener("click", () => setChart(!document.body.classList.contains("chart-open")));
  $("chart-close").addEventListener("click", () => setChart(false));
  $("scrim").addEventListener("click", () => setChart(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && document.body.classList.contains("chart-open")) setChart(false); });
  window.matchMedia("(min-width: 900px)").addEventListener("change", (m) => { if (m.matches) setChart(false); });

  // ── helpers ───────────────────────────────────────────
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  const pct = (p) => `${Math.round(p * 100)}%`;
  const scroll = () => requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const daysText = (n) => (n === 1 ? "1 day" : `${n} days`);

  async function api(path, body) {
    let res;
    try {
      res = await fetch(path, body ? {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      } : undefined);
    } catch {
      throw new Error("Midi can't reach its server. Check your connection, then try again.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "Midi's server returned an error. Try again.");
    return data;
  }

  const answers = () => ({
    yes: state.yes.map((s) => s.id), no: state.no, unsure: state.unsure, days: state.days,
  });

  // ── history (this browser only) ───────────────────────
  function readHistory() {
    try { return JSON.parse(localStorage.getItem(HISTORY_KEY)) || []; } catch { return []; }
  }
  function writeHistory(list) {
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, 8))); } catch { /* storage off */ }
  }
  function renderHistory() {
    const list = readHistory();
    const ul = $("history-list");
    ul.textContent = "";
    list.forEach((h) => {
      const li = el("li");
      const when = new Date(h.at).toLocaleDateString(undefined, { day: "numeric", month: "short" });
      li.append(el("span", "h-date", when), el("span", "h-name", h.top), el("span", `h-level ${h.level}`, LEVEL_TEXT[h.level]));
      ul.append(li);
    });
    $("history").hidden = list.length === 0;
  }
  $("history-clear").addEventListener("click", () => { writeHistory([]); renderHistory(); $("start").focus(); });

  // ── side panel ────────────────────────────────────────
  function note(id, text, empty) {
    const d = $(id);
    d.textContent = text || empty;
    d.classList.toggle("empty", !text);
  }

  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const fmt = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(1));
  let shownScore = 0, countFrame = 0;

  // The number counts up or down alongside the mercury (same 1.1 s ease).
  function countTo(target) {
    const out = $("score");
    cancelAnimationFrame(countFrame);
    if (calm.matches || target === shownScore) { shownScore = target; out.textContent = fmt(target); return; }
    const from = shownScore, t0 = performance.now(), dur = 1100;
    const whole = Number.isInteger(from) && Number.isInteger(target);
    out.classList.remove("bump"); void out.offsetWidth; out.classList.add("bump");
    const tick = (now) => {
      const k = Math.min((now - t0) / dur, 1);
      const v = from + (target - from) * (1 - Math.pow(1 - k, 3));
      out.textContent = k < 1 ? v.toFixed(whole ? 0 : 1) : fmt(target);
      if (k < 1) countFrame = requestAnimationFrame(tick);
    };
    shownScore = target;
    countFrame = requestAnimationFrame(tick);
  }

  function setThermometer(score) {
    const hot = score > THRESHOLD;
    $("mercury").style.height = `calc(${Math.min(score / SCALE_MAX, 1) * 100}% + 6px)`;
    ["mercury", "thermo", "readout", "chart-toggle"].forEach((id) => $(id).classList.toggle("hot", hot));
    $("chart-score").textContent = fmt(score);
    countTo(score);
    $("thermo").setAttribute("aria-label", `Severity estimate ${fmt(score)} of ${SCALE_MAX}`);
  }

  // Rows are reused between questions, so the bars slide to their new length.
  function renderRanking(list) {
    const box = $("ranking");
    while (box.children.length > list.length) box.lastChild.remove();
    list.forEach((c, i) => {
      let row = box.children[i];
      if (!row) {
        row = el("div", "bar");
        const track = el("div", "bar-track");
        const fill = el("span", "bar-fill");
        fill.style.width = "0%";
        track.append(fill);
        row.append(el("span", "bar-label"), el("span", "bar-val"), track);
        box.append(row);
        void fill.offsetWidth;  // start from 0 so the first width animates
      }
      row.classList.toggle("lead", i === 0);
      row.querySelector(".bar-label").textContent = c.name;
      row.querySelector(".bar-val").textContent = pct(c.probability);
      row.querySelector(".bar-fill").style.width = `${Math.max(c.probability * 100, 1.5)}%`;
    });
    $("likely").hidden = list.length === 0;
  }

  function refreshSymptomsNote() {
    note("f-symptoms", state.yes.map((s) => cap(s.label)).join(", "), "None yet");
  }

  // ── messages ──────────────────────────────────────────
  function userSays(text) { log.append(el("div", "msg user", text)); scroll(); }

  async function botSays(text, pre, cls = "") {
    const t = el("div", "msg bot typing");
    t.append(el("i"), el("i"), el("i"));
    log.append(t); scroll();
    await wait(Math.min(300 + text.length * 5, 800));
    t.className = `msg bot ${cls}`.trim();
    t.textContent = "";
    if (pre) t.append(el("span", "qn", pre));
    t.append(document.createTextNode(text));
    scroll();
  }

  function choices(items, onPick) {
    const row = el("div", "choices");
    items.forEach((it) => {
      const b = el("button", "chip " + (it.cls || ""), it.label);
      b.type = "button";
      b.addEventListener("click", () => {
        row.querySelectorAll("button").forEach((x) => { x.disabled = true; });
        b.classList.add("picked");
        typingNow = false;
        onPick(it);
      });
      row.append(b);
    });
    log.append(row); scroll();
    const first = row.querySelector("button");
    if (first && input.disabled) first.focus({ preventScroll: true });
  }

  const lockOldChoices = () => log.querySelectorAll(".choices button").forEach((b) => { b.disabled = true; });

  async function warnRedFlags(flags) {
    for (const f of flags) {
      if (state.warned.has(f.id)) continue;
      state.warned.add(f.id);
      await botSays(`${cap(f.label)} can be a sign of something serious. If it is severe or came on suddenly, call emergency services now. You can keep answering if you're safe.`, null, "urgent");
    }
  }

  // ── composer / steps ──────────────────────────────────
  function setStep(step, placeholder) {
    state.step = step;
    const i = STEPS.indexOf(step);
    document.querySelectorAll("#steps li").forEach((li, j) => {
      li.classList.toggle("done", j < i);
      li.classList.toggle("active", j === i);
      if (j === i) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
    const typing = step === "name" || step === "symptoms" || step === "days";
    input.disabled = sendBtn.disabled = !typing;
    mic.disabled = !typing;
    input.type = step === "days" ? "number" : "text";
    input.min = "1"; input.max = "365";
    input.placeholder = typing ? placeholder
      : step === "result" ? "Check complete" : "Use the buttons above";
    input.value = "";
    hideSuggestions();
    $("tray").hidden = step !== "symptoms";
    if (typing) focusInput();
  }

  const busy = () => { input.disabled = sendBtn.disabled = mic.disabled = true; };
  // During the symptoms step the suggestion row keeps its place even when empty,
  // so the chat above doesn't jump up and down while you type.
  function hideSuggestions() {
    suggestions.textContent = "";
    suggestions.hidden = !(state && state.step === "symptoms");
    state && (state.suggested = []);
  }

  function showSuggestions(list) {
    state.suggested = list;
    suggestions.textContent = "";
    list.forEach((s) => {
      const b = el("button", "chip" + (s.red_flag ? " flag" : ""), cap(s.label));
      b.type = "button";
      b.addEventListener("click", () => addSymptom(s));
      suggestions.append(b);
    });
    suggestions.hidden = false;
  }

  // Search results are cached per query, so retyping or deleting letters costs no request.
  const searchCache = new Map();
  async function searchSymptoms(q) {
    const key = q.toLowerCase();
    if (!searchCache.has(key)) {
      const req = api(`/api/symptoms?q=${encodeURIComponent(q)}&limit=20`);
      searchCache.set(key, req);
      req.catch(() => searchCache.delete(key));
    }
    const chosen = new Set(state.yes.map((s) => s.id));
    return (await searchCache.get(key)).filter((s) => !chosen.has(s.id)).slice(0, 10);
  }

  input.addEventListener("input", () => {
    if (state.step !== "symptoms") return;
    clearTimeout(searchTimer);
    const q = input.value.trim();
    if (q.length < 2) { hideSuggestions(); return; }
    searchTimer = setTimeout(async () => {
      const seq = ++searchSeq;
      try {
        const list = await searchSymptoms(q);
        if (seq === searchSeq && state.step === "symptoms") showSuggestions(list);
      } catch { /* suggestions are optional */ }
    }, 150);
  });

  // ── symptom tray ──────────────────────────────────────
  function renderTray() {
    const ul = $("picked");
    ul.textContent = "";
    state.yes.forEach((s) => {
      const li = el("li", s.red_flag ? "flag" : "");
      li.append(el("span", null, cap(s.label)));
      const x = el("button", "remove", "×");
      x.type = "button";
      x.setAttribute("aria-label", `Remove ${s.label}`);
      x.addEventListener("click", () => {
        state.yes = state.yes.filter((y) => y.id !== s.id);
        renderTray(); refreshSymptomsNote(); focusInput();
      });
      li.append(x);
      ul.append(li);
    });
    $("symptoms-done").disabled = state.yes.length === 0;
    $("symptoms-done").textContent = state.yes.length ? `Continue with ${state.yes.length}` : "Add a symptom to continue";
  }

  function addSymptom(s) {
    if (state.step !== "symptoms" || state.yes.some((y) => y.id === s.id)) return;
    state.yes.push(s);
    input.value = "";
    hideSuggestions();
    renderTray(); refreshSymptomsNote();
    focusInput();
  }

  $("symptoms-done").addEventListener("click", async () => {
    if (state.step !== "symptoms" || !state.yes.length) return;
    typingNow = false;
    userSays(state.yes.map((s) => cap(s.label)).join(", "));
    busy(); $("tray").hidden = true; hideSuggestions();
    await warnRedFlags(state.yes.filter((s) => s.red_flag));
    await botSays("How many days have you had these symptoms?");
    setStep("days", "Number of days");
    choices([1, 2, 3, 7, 14].map((d) => ({ label: daysText(d), d })), (c) => pickDays(c.d));
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || input.disabled) return;

    if (state.step === "name") {
      state.name = text;
      note("f-name", text, "Not given yet");
      userSays(text);
      busy();
      await botSays(`Nice to meet you, ${text}. What symptoms do you have? Type one, pick it from the list, and add as many as you like.`);
      setStep("symptoms", "Type a symptom, e.g. headache");
      renderTray();
      return;
    }

    if (state.step === "symptoms") {
      const list = state.suggested && state.suggested.length ? state.suggested : await searchSymptoms(text).catch(() => []);
      if (list.length) { addSymptom(list[0]); return; }
      busy();
      await botSays(`"${text}" isn't in Midi's symptom list. Try one plain word, like fever, pain or cough.`);
      setStep("symptoms", "Type a symptom");
      return;
    }

    if (state.step === "days") {
      const n = Number(text);
      if (!Number.isInteger(n) || n < 1 || n > 365) {
        busy();
        await botSays("Enter a whole number of days from 1 to 365.");
        setStep("days", "Number of days");
        return;
      }
      pickDays(n);
    }
  });

  // ── voice input (browsers that support it) ────────────
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (Speech) {
    mic.hidden = false;
    let rec = null;
    mic.addEventListener("click", () => {
      if (rec) { rec.stop(); return; }
      rec = new Speech();
      rec.lang = document.documentElement.lang || "en-US";
      rec.interimResults = false;
      mic.classList.add("listening");
      mic.setAttribute("aria-label", "Stop listening");
      rec.onresult = (ev) => {
        const said = ev.results[0][0].transcript.trim().replace(/[.?!]$/, "");
        input.value = state.step === "days" ? (said.match(/\d+/) || [""])[0] : said;
        input.dispatchEvent(new Event("input"));
        input.focus({ preventScroll: true });
      };
      rec.onend = () => { rec = null; mic.classList.remove("listening"); mic.setAttribute("aria-label", "Speak your answer"); };
      rec.onerror = rec.onend;
      rec.start();
    });
  }

  // ── interview ─────────────────────────────────────────
  async function pickDays(n) {
    if (state.step !== "days") return;
    state.days = n;
    note("f-days", daysText(n), "Not given yet");
    userSays(daysText(n));
    lockOldChoices();
    setStep("questions");
    await botSays("Thanks. A few quick questions now. Each answer helps Midi narrow it down.");
    step();
  }

  async function step() {
    let s;
    try {
      s = await api("/api/next", { ...answers(), asked: state.asked });
    } catch (err) {
      await botSays(err.message);
      choices([{ label: "Try again" }], () => step());
      return;
    }
    renderRanking(s.ranking);
    setThermometer(s.severity.score);
    if (s.done) return finish();

    const q = s.question;
    await botSays(`Do you also have ${q.label}?`, `Question ${state.asked + 1}`);
    choices([
      { label: "Yes", cls: "yes", v: "yes" },
      { label: "No", cls: "no", v: "no" },
      { label: "Not sure", cls: "unsure", v: "unsure" },
    ], async (c) => {
      userSays(c.label);
      state.asked += 1;
      if (c.v === "yes") {
        state.yes.push(q); refreshSymptomsNote();
        if (q.red_flag) await warnRedFlags([q]);
      } else {
        state[c.v].push(q.id);
      }
      step();
    });
  }

  const LEVEL_TEXT = { urgent: "Get urgent care", doctor: "See a doctor", home: "Self-care may be enough" };

  async function finish() {
    let r;
    try {
      r = await api("/api/result", answers());
    } catch (err) {
      await botSays(err.message);
      choices([{ label: "Try again" }], () => finish());
      return;
    }
    setStep("result");
    setThermometer(r.severity.score);
    $("score-note").textContent = r.severity.see_doctor
      ? "Above 13, the point where Midi recommends seeing a doctor."
      : r.level === "home"
        ? "Below 13. Self-care may be enough, but see a doctor if things get worse."
        : "Below 13, but your answers still point to something a doctor should check.";
    await botSays(`${state.name}, here is what your answers point to.`);
    log.append(slip(r));
    scroll();

    const list = readHistory();
    list.unshift({ at: Date.now(), top: r.conditions[0].name, level: r.level });
    writeHistory(list);
  }

  function slip(r) {
    const card = el("article", `slip ${r.level}`);
    card.append(
      el("span", "verdict", LEVEL_TEXT[r.level]),
      el("h2", null, `Most likely: ${r.conditions[0].name}`),
      el("p", "why", `${r.advice} Based on ${r.symptoms.length} symptom${r.symptoms.length === 1 ? "" : "s"} over ${daysText(r.days)}.`),
    );
    r.conditions.forEach((c) => {
      const sec = el("section", "cond");
      const head = el("div", "cond-head");
      head.append(el("h3", null, c.name), el("span", "cond-pct", `${pct(c.probability)} match`));
      const meter = el("div", "cond-meter");
      const fill = el("span");
      fill.style.width = `${Math.max(c.probability * 100, 1.5)}%`;
      meter.append(fill);
      sec.append(head, meter);
      if (c.description) sec.append(el("p", null, c.description));
      if (c.precautions.length) {
        const ol = el("ol", "todo");
        c.precautions.forEach((p) => { const li = el("li"); li.append(el("span", null, p)); ol.append(li); });
        sec.append(ol);
      }
      card.append(sec);
    });

    const actions = el("div", "slip-actions");
    const save = el("button", "go", "Save as PDF");
    save.type = "button";
    save.addEventListener("click", () => window.print());
    const again = el("button", "restart", "Start a new check");
    again.type = "button";
    again.addEventListener("click", start);
    actions.append(save, again);
    card.append(actions);

    const printed = el("p", "print-only", `Midi Medical Chatbot report for ${state.name}, ${new Date().toLocaleString()}. This is an estimate, not a diagnosis.`);
    card.append(printed);
    return card;
  }

  // ── start / restart ───────────────────────────────────
  async function start() {
    state = {
      step: "name", name: "", yes: [], no: [], unsure: [], days: 0, asked: 0,
      suggested: [], warned: new Set(),
    };
    log.textContent = "";
    setChart(false);
    note("f-name", "", "Not given yet"); note("f-symptoms", "", "None yet"); note("f-days", "", "Not given yet");
    $("likely").hidden = true;
    $("ranking").textContent = "";
    $("score-note").textContent = "Severity rises with each symptom you confirm and how long you've had it.";
    setThermometer(0);
    setStep("name", "Type your name");
    busy();
    await botSays("Hi, I'm Midi, your medical chatbot. I'll ask about your symptoms, then suggest what it might be and what to do.");
    await botSays("First, what's your name?");
    setStep("name", "Type your name");
  }

  function openChat() {
    $("welcome").hidden = true;
    $("desk").hidden = false;
    document.body.classList.add("chatting");
    window.scrollTo(0, 0);
    fitScreen();
    start();
  }

  $("start").addEventListener("click", openChat);
  // focus Start without scrolling the page down to it on short screens
  if (!touch) $("start").focus({ preventScroll: true });
  $("restart").addEventListener("click", () => ($("welcome").hidden ? start() : openChat()));
  renderHistory();
})();
