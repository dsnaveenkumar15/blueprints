/* Design my agent, both ways: the text and its samples, and the instant answer. The text goes along when the visitor switches
   the way. The server sends the answer as escaped html; everything else is set with textContent. */
"use strict";
(function () {
  const PLAIN = ["latency", "risk", "data_sensitivity", "autonomy", "volume_per_day", "budget_usd_month", "task_kinds"];
  const NUMBERS = ["volume_per_day", "budget_usd_month", "task_kinds"];
  const FLAGS = ["open_ended", "parallelizable", "knowledge", "quality_critical"];

  function readProfile(v) {
    const p = {capabilities: Array.isArray(v.capabilities) ? v.capabilities : []};
    for (const name of PLAIN) p[name] = NUMBERS.indexOf(name) >= 0 ? parseInt(v[name], 10) : v[name];
    for (const name of FLAGS) p[name] = Boolean(v[name]);
    return p;
  }

  if (typeof module !== "undefined" && module.exports) module.exports = {readProfile: readProfile};
  if (typeof document === "undefined") return;

  const form = document.querySelector("form.ask");
  if (!form) return;
  const text = document.getElementById("ask-text"), note = document.getElementById("ask-note");
  const status = document.getElementById("ask-status"), out = document.getElementById("answer");
  const samples = Array.from(document.querySelectorAll(".ask-sample")).map(function (b) {
    return {button: b, data: JSON.parse(b.getAttribute("data-sample"))};
  });
  const store = {
    get: function () { try { return sessionStorage.getItem("bp-text") || ""; } catch (e) { return ""; } },
    set: function (v) { try { sessionStorage.setItem("bp-text", v); } catch (e) { /* private window: the text just stays here */ } },
  };

  function fill(fields) {
    for (const name of PLAIN) if (fields[name] !== undefined) form.elements[name].value = String(fields[name]);
    for (const name of FLAGS) if (fields[name] !== undefined) form.elements[name].checked = Boolean(fields[name]);
    if (Array.isArray(fields.capabilities)) {
      for (const box of form.querySelectorAll('input[name="capabilities"]')) box.checked = fields.capabilities.indexOf(box.value) >= 0;
    }
  }

  function say(message) { status.textContent = message; status.hidden = !message; }

  function clear() { if (out) out.replaceChildren(); }                 // an earlier answer does not belong to new fields

  /* Which sample is in the box, if any: marks its button and says what to look for. */
  function mark() {
    let current = null;
    for (const s of samples) {
      if (s.data.text === text.value) { current = s; s.button.setAttribute("aria-current", "true"); } else s.button.removeAttribute("aria-current");
    }
    note.textContent = current ? current.data.note : "";
    return current;
  }

  function use(sample) {
    text.value = sample.text;
    store.set(sample.text);
    if (out) fill(sample.profile);
    clear();
    say("");
    mark();
  }

  for (const s of samples) s.button.addEventListener("click", function () { use(s.data); });
  text.addEventListener("input", function () { store.set(text.value); mark(); });
  if (!text.value) text.value = store.get();
  const start = mark();
  if (start && out) fill(start.data.profile);
  if (!out) return;                                                     // the AI way: blueprints-architect.js sends the form

  form.addEventListener("input", function (event) { if (event.target !== text) clear(); });

  async function send(url, payload) {
    try {
      return await fetch(url, {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify(payload)});
    } catch (e) {
      return null;
    }
  }

  function problem(response, field) {
    if (!response) return "Could not reach the server. Try again.";
    if (response.status === 422) return field;
    if (response.status === 429) return "Too many requests. Wait a minute, then try again.";
    return "Something went wrong (" + response.status + "). Try again.";
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    const values = {};
    for (const name of PLAIN) values[name] = form.elements[name].value;
    for (const name of FLAGS) values[name] = form.elements[name].checked;
    values.capabilities = Array.from(form.querySelectorAll('input[name="capabilities"]:checked')).map(function (n) { return n.value; });
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    say("");
    const response = await send("/api/finder/answer", readProfile(values));
    button.disabled = false;
    if (!response || !response.ok) { clear(); say(problem(response, "Some fields are out of range. Check the numbers.")); return; }
    out.innerHTML = await response.text();
    const calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    out.scrollIntoView({block: "start", behavior: calm ? "auto" : "smooth"});
  });

  const prefill = document.getElementById("ask-prefill");
  prefill.addEventListener("click", async function () {
    if (text.value.trim().length < 10) { say("Write a few words about your system first."); return; }
    const before = prefill.textContent;
    prefill.disabled = true;
    prefill.textContent = "Reading your text…";
    say("");
    const response = await send("/api/finder/prefill", {text: text.value});
    prefill.disabled = false;
    prefill.textContent = before;
    if (!response || !response.ok) {
      say(response && response.status === 429 ? problem(response) : "Could not read the text right now. Fill the fields by hand, it takes a minute.");
      return;
    }
    fill((await response.json()).fields);
    clear();
    note.textContent = "Fields filled from your text. Check them, then press Get the answer.";
  });
})();
