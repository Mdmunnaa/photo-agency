/* Kroma Post: small interactive pieces. No build step, no dependencies besides Bootstrap. */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- Before/after comparers ---------- */
  function setPos(compare, value) {
    compare.style.setProperty("--pos", value + "%");
    var range = compare.querySelector(".compare__range");
    if (range && Number(range.value) !== Number(value)) range.value = value;
    compare.dispatchEvent(new CustomEvent("compare:move", { detail: value }));
  }

  function initCompare(compare) {
    if (compare.dataset.ready) return;
    compare.dataset.ready = "1";
    var range = compare.querySelector(".compare__range");
    if (!range) return;
    range.addEventListener("input", function () { setPos(compare, range.value); });
  }

  document.querySelectorAll("[data-compare]").forEach(initCompare);

  /* ---------- Home hero: the editor window ---------- */
  var ws = document.querySelector("[data-workspace]");
  if (ws) {
    var compare = ws.querySelector("[data-compare]");
    var range = compare.querySelector(".compare__range");
    var canvas = ws.querySelector(".ws__canvas");
    var loupe = ws.querySelector(".ws__loupe");
    var loupeImg = ws.querySelector(".ws__loupe-img");
    var statusEl = ws.querySelector("[data-ws-status]");
    var afterImg = compare.querySelector(".compare__img");
    var beforeImg = compare.querySelector(".compare__before .compare__img");
    var state = { compare: true, retouch: true, loupe: false, path: false, last: 50 };
    var touched = false;
    var LOUPE = 150, ZOOM = 2.2;

    function say(text) { if (statusEl) statusEl.textContent = text; }

    function press(selector, on) {
      ws.querySelectorAll(selector).forEach(function (b) { b.setAttribute("aria-pressed", on ? "true" : "false"); });
    }

    function apply() {
      var live = state.compare && state.retouch;
      range.disabled = !live;
      compare.classList.toggle("is-static", !live);
      if (!state.retouch) { setPos(compare, 100); say("Showing the original photo, straight from the camera."); }
      else if (!state.compare) { setPos(compare, 0); say("Showing the retouched photo."); }
      else { setPos(compare, state.last); say("Drag the line across the photo to compare."); }
      press('[data-tool="compare"]', state.compare);
      press('[data-layer="retouch"]', state.retouch);
      press('[data-tool="loupe"]', state.loupe);
      press('[data-tool="path"], [data-layer="path"]', state.path);
      ws.classList.toggle("loupe-on", state.loupe);
      ws.classList.toggle("show-path", state.path);
    }

    range.addEventListener("input", function () { touched = true; state.last = Number(range.value); });
    range.addEventListener("pointerdown", function () { touched = true; });

    ws.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-tool], [data-layer]");
      if (!btn) return;
      touched = true;
      var key = btn.dataset.tool || btn.dataset.layer;
      if (key === "compare") state.compare = !state.compare;
      if (key === "retouch") state.retouch = !state.retouch;
      if (key === "path") state.path = !state.path;
      if (key === "loupe") state.loupe = !state.loupe;
      if (key === "retouch" && state.retouch) state.compare = true;
      apply();
      if (key === "loupe") say(state.loupe ? "Move over the photo to check the edges at 200%." : "Drag the line across the photo to compare.");
    });

    // The loupe shows whichever side of the line the pointer is on, zoomed in.
    function moveLoupe(e) {
      if (!state.loupe) return;
      var c = compare.getBoundingClientRect();
      var k = canvas.getBoundingClientRect();
      var x = e.clientX - c.left, y = e.clientY - c.top;
      if (x < 0 || y < 0 || x > c.width || y > c.height) { loupe.classList.remove("is-visible"); return; }
      loupe.classList.add("is-visible");
      loupe.style.left = (e.clientX - k.left) + "px";
      loupe.style.top = (e.clientY - k.top) + "px";

      var pos = parseFloat(getComputedStyle(compare).getPropertyValue("--pos")) || 50;
      var onBefore = (x / c.width) * 100 < pos;
      var img = onBefore ? beforeImg : afterImg;
      var nw = img.naturalWidth || c.width, nh = img.naturalHeight || c.height;
      var s = Math.max(c.width / nw, c.height / nh);
      var rw = nw * s, rh = nh * s, ox = (c.width - rw) / 2, oy = (c.height - rh) / 2;
      loupeImg.style.backgroundImage = 'url("' + img.currentSrc + '")';
      loupeImg.style.filter = onBefore && img.classList.contains("is-raw") ? getComputedStyle(img).filter : "none";
      loupeImg.style.backgroundSize = (rw * ZOOM) + "px " + (rh * ZOOM) + "px";
      loupeImg.style.backgroundPosition = (-((x - ox) * ZOOM - LOUPE / 2)) + "px " + (-((y - oy) * ZOOM - LOUPE / 2)) + "px";
    }
    canvas.addEventListener("pointermove", moveLoupe);
    canvas.addEventListener("pointerleave", function () { loupe.classList.remove("is-visible"); });

    // One short intro: the retouch sweeps across the original photo, once.
    function intro() {
      if (reduceMotion) { apply(); return; }
      setPos(compare, 100);
      say("Retouching...");
      var start = null, from = 100, to = 50, dur = 1500;
      function step(t) {
        if (touched) { apply(); return; }
        if (start === null) start = t;
        var p = Math.min((t - start) / dur, 1);
        var eased = 1 - Math.pow(1 - p, 3);
        setPos(compare, from + (to - from) * eased);
        if (p < 1) requestAnimationFrame(step); else apply();
      }
      setTimeout(function () { requestAnimationFrame(step); }, 650);
    }
    if (afterImg.complete) intro(); else afterImg.addEventListener("load", intro, { once: true });
    afterImg.addEventListener("error", apply, { once: true });
  }

  /* ---------- Tabs (home page lab) ---------- */
  document.querySelectorAll("[data-tabs]").forEach(function (box) {
    var tabs = Array.prototype.slice.call(box.querySelectorAll('[role="tab"]'));
    function select(tab, focus) {
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        t.tabIndex = on ? 0 : -1;
        var pane = document.getElementById(t.getAttribute("aria-controls"));
        if (pane) pane.hidden = !on;
      });
      if (focus) tab.focus();
    }
    tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function () { select(tab); });
      tab.addEventListener("keydown", function (e) {
        var next = null;
        if (e.key === "ArrowRight") next = tabs[(i + 1) % tabs.length];
        if (e.key === "ArrowLeft") next = tabs[(i - 1 + tabs.length) % tabs.length];
        if (next) { e.preventDefault(); select(next, true); }
      });
    });
  });

  /* ---------- Filmstrip arrows ---------- */
  var strip = document.querySelector("[data-strip]");
  if (strip) {
    var behavior = reduceMotion ? "auto" : "smooth";
    document.querySelectorAll("[data-strip-prev]").forEach(function (b) {
      b.addEventListener("click", function () { strip.scrollBy({ left: -strip.clientWidth * 0.75, behavior: behavior }); });
    });
    document.querySelectorAll("[data-strip-next]").forEach(function (b) {
      b.addEventListener("click", function () { strip.scrollBy({ left: strip.clientWidth * 0.75, behavior: behavior }); });
    });
  }

  /* ---------- Time zones: your clock vs the studio's ---------- */
  var overnight = document.querySelector("[data-overnight]");
  if (overnight) {
    var STUDIO_TZ = "Asia/Dhaka";
    var workStart = Number(overnight.dataset.workStart || 9) * 60;
    var workEnd = Number(overnight.dataset.workEnd || 18) * 60;
    var citySelect = overnight.querySelector("[data-city]");
    var track = overnight.querySelector(".dayline__track");
    var bar = overnight.querySelector("[data-work-bar]");
    var bar2 = bar.cloneNode();
    track.insertBefore(bar2, bar.nextSibling);
    var nowMark = overnight.querySelector("[data-now-mark]");

    function offsetMinutes(tz, date) {
      var parts = {};
      new Intl.DateTimeFormat("en-US", {
        timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).formatToParts(date).forEach(function (p) { parts[p.type] = p.value; });
      var asUTC = Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour % 24, +parts.minute, +parts.second);
      return Math.round((asUTC - date.getTime()) / 60000);
    }
    function minutesOfDay(tz, date) {
      var m = (date.getUTCHours() * 60 + date.getUTCMinutes() + offsetMinutes(tz, date)) % 1440;
      return (m + 1440) % 1440;
    }
    function fmt(mins) {
      mins = ((mins % 1440) + 1440) % 1440;
      var h = Math.floor(mins / 60), m = mins % 60;
      var suffix = h < 12 ? "am" : "pm";
      var h12 = h % 12 === 0 ? 12 : h % 12;
      return h12 + (m ? ":" + String(m).padStart(2, "0") : "") + " " + suffix;
    }
    function clockText(tz, date) {
      return new Intl.DateTimeFormat("en-US", { timeZone: tz, hour: "numeric", minute: "2-digit" }).format(date).toLowerCase();
    }
    function dayText(tz, date) {
      return new Intl.DateTimeFormat("en-US", { timeZone: tz, weekday: "long", day: "numeric", month: "long" }).format(date);
    }

    // Pre-select the visitor's own time zone when we can tell it.
    try {
      var mine = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (mine && mine !== STUDIO_TZ) {
        var found = Array.prototype.some.call(citySelect.options, function (o) { return o.value === mine; });
        if (!found) {
          var opt = document.createElement("option");
          opt.value = mine; opt.textContent = "Your time (" + mine.split("/").pop().replace(/_/g, " ") + ")";
          citySelect.insertBefore(opt, citySelect.firstChild);
        }
        citySelect.value = mine;
      }
    } catch (err) { /* keep the default */ }

    function render() {
      var tz = citySelect.value;
      var label = citySelect.options[citySelect.selectedIndex].textContent;
      var now = new Date();
      var diff = offsetMinutes(tz, now) - offsetMinutes(STUDIO_TZ, now);
      var start = ((workStart + diff) % 1440 + 1440) % 1440;
      var end = ((workEnd + diff) % 1440 + 1440) % 1440;

      overnight.querySelector("[data-city-name]").textContent = label;
      overnight.querySelector("[data-client-time]").textContent = clockText(tz, now);
      overnight.querySelector("[data-client-day]").textContent = dayText(tz, now);
      overnight.querySelector("[data-studio-time]").textContent = clockText(STUDIO_TZ, now);
      overnight.querySelector("[data-studio-day]").textContent = dayText(STUDIO_TZ, now);

      if (start < end) {
        bar.style.left = (start / 14.4) + "%"; bar.style.width = ((end - start) / 14.4) + "%";
        bar2.style.width = "0";
      } else {
        bar.style.left = (start / 14.4) + "%"; bar.style.width = ((1440 - start) / 14.4) + "%";
        bar2.style.left = "0"; bar2.style.width = (end / 14.4) + "%";
      }
      nowMark.style.left = (minutesOfDay(tz, now) / 14.4) + "%";

      var summary = overnight.querySelector("[data-summary]");
      summary.innerHTML = "";
      var parts = [
        "Our working day in Dhaka (" + fmt(workStart) + " to " + fmt(workEnd) + ") is ",
        ["b", fmt(start) + " to " + fmt(end)],
        " your time. Photos that reach us before " + fmt(start) + " are usually ready by " + fmt(end) + "."
      ];
      parts.forEach(function (p) {
        if (typeof p === "string") summary.appendChild(document.createTextNode(p));
        else { var el = document.createElement(p[0]); el.textContent = p[1]; summary.appendChild(el); }
      });
    }
    citySelect.addEventListener("change", render);
    render();
    setInterval(render, 30000);
  }

  /* ---------- Work page: open a pair larger ---------- */
  var modal = document.getElementById("workModal");
  if (modal) {
    var mCompare = modal.querySelector("[data-modal-compare]");
    initCompare(mCompare);
    modal.addEventListener("show.bs.modal", function (e) {
      var b = e.relatedTarget;
      if (!b) return;
      modal.querySelector(".modal-title").textContent = b.dataset.title;
      modal.querySelector("[data-modal-service]").textContent = b.dataset.service;
      var after = modal.querySelector("[data-modal-after]");
      var before = modal.querySelector("[data-modal-before]");
      after.src = b.dataset.after; after.alt = b.dataset.title + ", after retouching";
      before.src = b.dataset.before; before.alt = b.dataset.title + ", before retouching";
      before.classList.toggle("is-raw", b.dataset.raw === "1");
      var list = modal.querySelector("[data-modal-steps]");
      list.innerHTML = "";
      (b.dataset.steps || "").split("|").filter(Boolean).forEach(function (s) {
        var li = document.createElement("li"); li.textContent = s; list.appendChild(li);
      });
      setPos(mCompare, 50);
    });
  }

  /* ---------- Upload box ---------- */
  document.querySelectorAll("[data-dropzone]").forEach(function (zone) {
    var input = zone.querySelector('input[type="file"]');
    var out = zone.querySelector("[data-dropzone-files]");
    if (!input) return;
    input.addEventListener("change", function () {
      var names = Array.prototype.map.call(input.files, function (f) { return f.name; });
      out.textContent = names.length ? names.join(", ") : "";
    });
    ["dragenter", "dragover"].forEach(function (ev) { zone.addEventListener(ev, function () { zone.classList.add("is-over"); }); });
    ["dragleave", "drop"].forEach(function (ev) { zone.addEventListener(ev, function () { zone.classList.remove("is-over"); }); });
  });
})();
