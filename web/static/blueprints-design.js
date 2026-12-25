/* Design pages: open or close all topics. Compare: open a topic, choose the designs, show only the differences. */
"use strict";
(function () {
  document.addEventListener("click", function (event) {
    const all = event.target.closest("[data-open-all]");
    if (all) {
      const open = all.textContent === "Open all";
      all.textContent = open ? "Close all" : "Open all";
      all.closest("article").querySelectorAll(".fold").forEach(function (d) { d.open = open; });
      return;
    }
    const topic = event.target.closest(".cmp .grp button");
    if (topic) {
      const open = topic.getAttribute("aria-expanded") !== "true";
      topic.setAttribute("aria-expanded", String(open));
      topic.closest("tbody").querySelectorAll(".row").forEach(function (r) { r.hidden = !open; });
    }
  });

  const pick = document.getElementById("pick"), table = document.getElementById("cmp");
  if (!pick || !table) return;
  const boxes = Array.from(pick.querySelectorAll('input[name="d"]')), only = document.getElementById("only");

  function update() {
    const on = boxes.filter(function (b) { return b.checked; }).map(function (b) { return b.value; });
    table.querySelectorAll("[data-d]").forEach(function (c) { c.hidden = on.indexOf(c.getAttribute("data-d")) < 0; });
    boxes.forEach(function (b) { b.disabled = b.checked ? on.length <= 2 : on.length >= 4; });      // two to four designs
    table.querySelectorAll(".row").forEach(function (r) {
      const seen = new Set(Array.from(r.cells).slice(1).filter(function (c) { return !c.hidden; }).map(function (c) { return c.textContent; }));
      r.classList.toggle("same", seen.size === 1);
    });
    table.classList.toggle("onlydiff", only.checked);
    return on;
  }

  pick.addEventListener("change", function () {
    const on = update();
    history.replaceState(null, "", "/compare?" + on.map(function (id) { return "d=" + encodeURIComponent(id); }).join("&"));
  });
  update();
})();
