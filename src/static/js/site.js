/* Kroma Post: small interactive pieces. No build step, no dependencies. */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- Header: mobile menu and the Services menu ---------- */
  var nav = document.querySelector("[data-nav]");
  if (nav) {
    var menuBtn = nav.querySelector("[data-menu-btn]");
    menuBtn.addEventListener("click", function () {
      var open = !nav.classList.contains("is-open");
      nav.classList.toggle("is-open", open);
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
      menuBtn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    });
    nav.querySelectorAll("[data-drop]").forEach(function (drop) {
      var btn = drop.querySelector("button");
      var menu = drop.querySelector("ul");
      function set(open) { btn.setAttribute("aria-expanded", open ? "true" : "false"); menu.hidden = !open; }
      btn.addEventListener("click", function (e) { e.stopPropagation(); set(menu.hidden); });
      document.addEventListener("click", function (e) { if (!drop.contains(e.target)) set(false); });
      drop.addEventListener("keydown", function (e) { if (e.key === "Escape" && !menu.hidden) { set(false); btn.focus(); } });
    });
  }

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

  // Slide a comparer's line from one position to another, once.
  function sweep(compare, from, to, dur, done) {
    if (reduceMotion) { setPos(compare, to); if (done) done(); return; }
    var start = null;
    compare.dataset.sweeping = "1";
    function step(t) {
      if (compare.dataset.sweeping !== "1") return;
      if (start === null) start = t;
      var p = Math.min((t - start) / dur, 1);
      var eased = p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
      setPos(compare, Math.round((from + (to - from) * eased) * 10) / 10);
      if (p < 1) requestAnimationFrame(step);
      else { delete compare.dataset.sweeping; if (done) done(); }
    }
    requestAnimationFrame(step);
  }
  // Any touch by the visitor stops a sweep in progress.
  document.querySelectorAll("[data-compare]").forEach(function (c) {
    ["pointerdown", "keydown", "touchstart"].forEach(function (ev) {
      c.addEventListener(ev, function () { delete c.dataset.sweeping; }, { passive: true });
    });
  });

  /* ---------- Home hero: an editor window that cycles through finished photos ---------- */
  var ed = document.querySelector("[data-ed]");
  if (ed) {
    var slides = Array.prototype.slice.call(ed.querySelectorAll("[data-slide]"));
    var dots = Array.prototype.slice.call(ed.querySelectorAll("[data-dot]"));
    var stage = ed.querySelector("[data-ed-stage]");
    var loupe = ed.querySelector(".loupe");
    var loupeImg = ed.querySelector(".loupe__img");
    var statusEl = ed.querySelector("[data-viewport-status]");
    var fileEl = ed.querySelector("[data-ed-file]");
    var layersEl = ed.querySelector("[data-layers]");
    var pathBtn = ed.querySelector('[data-tool="path"]');
    var state = { loupe: false, path: false };
    var LOUPE = 144, ZOOM = 2.2, SLIDE_MS = 6500;
    var HUES = ["var(--blue)", "var(--cyan)", "var(--magenta)", "var(--green)"];
    var defaultStatus = statusEl ? statusEl.textContent : "";
    var dotsBox = ed.querySelector(".ed__dots") || ed;
    var current = 0, timer = null, preTimer = null, paused = false;
    ed.style.setProperty("--slide-ms", SLIDE_MS + "ms");

    function active() { return slides[current]; }
    function compareOf(slide) { return slide.querySelector("[data-compare]"); }
    function say(text) { if (statusEl) statusEl.textContent = text; }

    // Photos after the first only start loading once the page has finished loading.
    function load(slide) {
      slide.querySelectorAll("img[data-src]").forEach(function (img) {
        if (img.dataset.srcset) { img.srcset = img.dataset.srcset; img.removeAttribute("data-srcset"); }
        img.src = img.dataset.src; img.removeAttribute("data-src");
      });
    }

    // Draw anchor points and handles along each pen path, like Photoshop shows them.
    ed.querySelectorAll("[data-pen-path]").forEach(function (svg) {
      var d = svg.querySelector("path").getAttribute("d") || "";
      var NS = "http://www.w3.org/2000/svg";
      var re = /([MLC])\s*([-\d.,\s]+)/gi, m;
      function add(tag, attrs) {
        var el = document.createElementNS(NS, tag);
        Object.keys(attrs).forEach(function (k) { el.setAttribute(k, attrs[k]); });
        svg.appendChild(el);
      }
      var anchors = [];
      while ((m = re.exec(d))) {
        var nums = m[2].trim().split(/[\s,]+/).map(Number);
        if (m[1].toUpperCase() === "C" && nums.length >= 6) {
          var prev = anchors[anchors.length - 1];
          if (prev) add("line", { x1: prev[0], y1: prev[1], x2: nums[0], y2: nums[1], "class": "handle" });
          add("line", { x1: nums[2], y1: nums[3], x2: nums[4], y2: nums[5], "class": "handle" });
          [[nums[0], nums[1]], [nums[2], nums[3]]].forEach(function (h) { add("circle", { cx: h[0], cy: h[1], r: 3.5, "class": "handle-end" }); });
          anchors.push([nums[4], nums[5]]);
        } else if (nums.length >= 2) {
          anchors.push([nums[nums.length - 2], nums[nums.length - 1]]);
        }
      }
      anchors.forEach(function (a) { add("rect", { x: a[0] - 4, y: a[1] - 4, width: 8, height: 8, "class": "anchor" }); });
    });

    // The layers panel lists what was done to the photo on screen; each layer lights up in turn.
    function showLayers(slide, animate) {
      if (!layersEl) return;
      var steps = (slide.dataset.steps || "").split("|").filter(Boolean);
      layersEl.innerHTML = "";
      steps.concat(["Original photo"]).forEach(function (text, i) {
        var li = document.createElement("li");
        var sw = document.createElement("i");
        if (i < steps.length) sw.style.setProperty("--hue", HUES[i % HUES.length]);
        li.appendChild(sw); li.appendChild(document.createTextNode(text));
        if (!animate && i < steps.length) li.className = "is-done";
        layersEl.appendChild(li);
      });
      if (!animate) return;
      var items = layersEl.querySelectorAll("li");
      steps.forEach(function (_, i) {
        setTimeout(function () {
          if (items[i - 1]) items[i - 1].classList.remove("is-now");
          items[i].classList.add("is-done", "is-now");
          if (i === steps.length - 1) setTimeout(function () { items[i].classList.remove("is-now"); }, 700);
        }, 350 + i * 380);
      });
    }

    function show(index, animate) {
      if (index === current && animate !== "first") return;
      var prev = active();
      current = (index + slides.length) % slides.length;
      var slide = active();
      load(slide);
      if (animate !== "first") slides.forEach(function (s) {
        var on = s === slide;
        s.classList.toggle("is-active", on);
        if (on) s.removeAttribute("aria-hidden"); else s.setAttribute("aria-hidden", "true");
      });
      dots.forEach(function (d, i) { d.setAttribute("aria-current", i === current ? "true" : "false"); });
      if (fileEl) fileEl.textContent = slide.dataset.file || "";
      var hasPath = !!slide.querySelector("[data-pen-path]");
      if (pathBtn) {
        pathBtn.hidden = !hasPath;
        if (!hasPath && state.path) { state.path = false; pathBtn.setAttribute("aria-pressed", "false"); ed.classList.remove("show-path"); }
      }
      requestAnimationFrame(function () { showLayers(slide, !reduceMotion); });
      var c = compareOf(slide);
      if (prev && prev !== slide) delete compareOf(prev).dataset.sweeping;
      if (reduceMotion) { setPos(c, 50); return; }
      if (animate === "first") return;
      setPos(c, 100);
      var img = c.querySelector(".compare__img");
      function go() { setTimeout(function () { sweep(c, 100, 50, 1400); }, 450); }
      if (img.complete && img.naturalWidth) go(); else img.addEventListener("load", go, { once: true });
    }

    // Moves on by itself every few seconds, and stops as soon as the visitor takes over.
    function schedule() {
      clearTimeout(timer); clearTimeout(preTimer);
      if (paused || reduceMotion || slides.length < 2 || document.hidden) { dotsBox.classList.remove("is-playing"); return; }
      // Restart the progress bar on the dots without forcing a layout.
      dotsBox.classList.remove("is-playing");
      requestAnimationFrame(function () { requestAnimationFrame(function () { if (!paused) dotsBox.classList.add("is-playing"); }); });
      // Fetch the next photo a little before it's needed.
      preTimer = setTimeout(function () { load(slides[(current + 1) % slides.length]); }, SLIDE_MS - 2500);
      timer = setTimeout(function () { show(current + 1, true); schedule(); }, SLIDE_MS);
    }
    function stop() { paused = true; schedule(); }
    ed.addEventListener("pointerenter", function () { if (!state.loupe && !state.path) { clearTimeout(timer); clearTimeout(preTimer); dotsBox.classList.remove("is-playing"); } });
    ed.addEventListener("pointerleave", function () { if (!paused) schedule(); });
    ed.addEventListener("focusin", stop);
    ["pointerdown", "keydown"].forEach(function (ev) { stage.addEventListener(ev, stop, { passive: true }); });
    document.addEventListener("visibilitychange", schedule);
    dots.forEach(function (d, i) { d.addEventListener("click", function () { stop(); show(i, true); }); });

    ed.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-tool]");
      if (!btn) return;
      stop();
      var key = btn.dataset.tool;
      state[key] = !state[key];
      btn.setAttribute("aria-pressed", state[key] ? "true" : "false");
      ed.classList.toggle("loupe-on", state.loupe);
      ed.classList.toggle("show-path", state.path);
      var c = compareOf(active());
      if (key === "path") {
        delete c.dataset.sweeping;
        setPos(c, state.path ? 24 : 50);
        say(state.path ? "The outline we drew by hand with the pen tool." : defaultStatus);
      }
      if (key === "loupe") say(state.loupe ? "Move over the photo to see it at 200%." : defaultStatus);
    });

    // The loupe shows whichever side of the line the pointer is on, zoomed in.
    function moveLoupe(e) {
      if (!state.loupe) return;
      var c = compareOf(active());
      var afterImg = c.querySelector(".compare__img");
      var beforeImg = c.querySelector(".compare__before .compare__img");
      var r = c.getBoundingClientRect();
      var k = stage.getBoundingClientRect();
      var x = e.clientX - r.left, y = e.clientY - r.top;
      if (x < 0 || y < 0 || x > r.width || y > r.height) { loupe.classList.remove("is-visible"); return; }
      loupe.classList.add("is-visible");
      loupe.style.left = (e.clientX - k.left) + "px";
      loupe.style.top = (e.clientY - k.top) + "px";
      var pos = parseFloat(getComputedStyle(c).getPropertyValue("--pos")) || 50;
      var onBefore = (x / r.width) * 100 < pos;
      var img = onBefore ? beforeImg : afterImg;
      var nw = img.naturalWidth || r.width, nh = img.naturalHeight || r.height;
      var s = Math.max(r.width / nw, r.height / nh);
      var rw = nw * s, rh = nh * s, ox = (r.width - rw) / 2, oy = (r.height - rh) / 2;
      loupeImg.style.backgroundImage = 'url("' + img.currentSrc + '")';
      loupeImg.style.filter = onBefore && img.classList.contains("is-raw") ? getComputedStyle(img).filter : "none";
      loupeImg.style.backgroundSize = (rw * ZOOM) + "px " + (rh * ZOOM) + "px";
      loupeImg.style.backgroundPosition = (-((x - ox) * ZOOM - LOUPE / 2)) + "px " + (-((y - oy) * ZOOM - LOUPE / 2)) + "px";
    }
    stage.addEventListener("pointermove", moveLoupe);
    stage.addEventListener("pointerleave", function () { loupe.classList.remove("is-visible"); });

    // The hero sits still while the page loads. The rotation starts once the visitor does
    // something (moves the mouse, scrolls, touches the screen) or after a while of watching,
    // so nothing on screen keeps changing during the first seconds of the visit.
    var started = false;
    var WAKE = ["pointermove", "pointerdown", "touchstart", "wheel", "scroll", "keydown"];
    function begin() {
      if (started) return;
      started = true;
      WAKE.forEach(function (ev) { window.removeEventListener(ev, begin); });
      show(0, "first");
      // A small sweep on the first photo shows the line can be dragged.
      var first = compareOf(active());
      if (!reduceMotion) sweep(first, 50, 70, 550, function () { sweep(first, 70, 50, 650); });
      schedule();
    }
    function arm() {
      WAKE.forEach(function (ev) { window.addEventListener(ev, begin, { passive: true }); });
      setTimeout(begin, 12000);
    }
    if (document.readyState === "complete") arm();
    else window.addEventListener("load", arm, { once: true });
  }

  /* ---------- Photo strips: photos load when the strips come near the screen, after the page itself ---------- */
  var reel = document.querySelector("[data-reel]");
  if (reel) {
    var loadReel = function () {
      reel.querySelectorAll("img[data-src]").forEach(function (img) {
        if (img.dataset.srcset) { img.srcset = img.dataset.srcset; img.removeAttribute("data-srcset"); }
        img.src = img.dataset.src; img.removeAttribute("data-src");
      });
    };
    var watchReel = function () {
      if (!("IntersectionObserver" in window)) return loadReel();
      var rio = new IntersectionObserver(function (entries) {
        if (entries.some(function (e) { return e.isIntersecting; })) { rio.disconnect(); loadReel(); }
      }, { rootMargin: "400px 0px" });
      rio.observe(reel);
    };
    if (document.readyState === "complete") watchReel();
    else window.addEventListener("load", watchReel, { once: true });
  }

  /* ---------- Photo strips: the original appears on hover (added on first hover, to keep the page light) ---------- */
  document.querySelectorAll(".reel__item[data-before]").forEach(function (item) {
    function add() {
      if (item.querySelector(".reel__before")) return;
      var img = document.createElement("img");
      img.className = "reel__before" + (item.hasAttribute("data-raw") ? " is-raw" : "");
      img.alt = ""; img.decoding = "async"; img.src = item.dataset.before;
      item.querySelector(".reel__img").insertBefore(img, item.querySelector(".compare__tag"));
    }
    item.addEventListener("pointerenter", add, { once: true });
    item.addEventListener("focus", add, { once: true });
  });

  /* ---------- Tabs (home page lab and services) ---------- */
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
      box.dispatchEvent(new CustomEvent("tabs:change", { detail: document.getElementById(tab.getAttribute("aria-controls")) }));
    }
    tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function () { if (tab.getAttribute("aria-selected") !== "true") select(tab); });
      tab.addEventListener("keydown", function (e) {
        var next = null;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") next = tabs[(i + 1) % tabs.length];
        if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = tabs[(i - 1 + tabs.length) % tabs.length];
        if (next) { e.preventDefault(); select(next, true); }
      });
    });
  });

  /* ---------- Lab: split readout, reset, and a sweep when you switch photos ---------- */
  var lab = document.querySelector("[data-lab]");
  if (lab) {
    lab.querySelectorAll(".lab__pane").forEach(function (pane) {
      var c = pane.querySelector("[data-compare]");
      var out = pane.querySelector("[data-readout]");
      c.addEventListener("compare:move", function (e) { out.textContent = Math.round(e.detail) + "%"; });
      pane.querySelector("[data-reset]").addEventListener("click", function () { delete c.dataset.sweeping; setPos(c, 50); });
    });
    lab.addEventListener("tabs:change", function (e) {
      var c = e.detail && e.detail.querySelector("[data-compare]");
      if (c) sweep(c, 100, 50, 900);
    });
  }

  /* ---------- Grid of sliders: each nudges once when it scrolls into view ---------- */
  if (!reduceMotion && "IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        io.unobserve(entry.target);
        var c = entry.target.querySelector("[data-compare]");
        var delay = Array.prototype.indexOf.call(entry.target.parentNode.children, entry.target) % 3 * 140;
        setTimeout(function () { sweep(c, 50, 68, 600, function () { sweep(c, 68, 50, 700); }); }, 250 + delay);
      });
    }, { threshold: 0.6 });
    document.querySelectorAll("[data-nudge]").forEach(function (el) { io.observe(el); });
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
  if (modal && modal.showModal) {
    var mCompare = modal.querySelector("[data-modal-compare]");
    initCompare(mCompare);
    document.addEventListener("click", function (e) {
      var b = e.target.closest("[data-open-work]");
      if (!b) return;
      modal.querySelector("[data-modal-title]").textContent = b.dataset.title;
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
      modal.showModal();
    });
    modal.addEventListener("click", function (e) { if (e.target === modal || e.target.closest("[data-close]")) modal.close(); });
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
