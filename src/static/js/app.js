/* Client portal and HQ: project chat, file uploads, quotes, campaign sending. */
(function () {
  "use strict";

  function csrf() {
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    if (m) return decodeURIComponent(m[1]);
    var input = document.querySelector("input[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  function postForm(url, data) {
    return fetch(url, { method: "POST", body: data, headers: { "X-CSRFToken": csrf() }, credentials: "same-origin" })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (!r.ok) throw new Error(d.error || "Something went wrong. Please try again.");
          return d;
        });
      });
  }

  function sizeText(n) {
    var units = ["bytes", "KB", "MB", "GB"], i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i ? n.toFixed(1) : n) + " " + units[i];
  }

  /* New-message alerts, shared by the chat and HQ: a soft two-note sound and a desktop notice. */
  var lastAlert = 0;
  function alertsEnabled() { try { return localStorage.getItem("ze-alerts") === "1"; } catch (e) { return false; } }
  function setAlertsEnabled(on) { try { localStorage.setItem("ze-alerts", on ? "1" : "0"); } catch (e) {} }
  function beepSound() {
    try {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      var ctx = new Ctx(), now = ctx.currentTime;
      [660, 880].forEach(function (freq, i) {
        var osc = ctx.createOscillator(), gain = ctx.createGain();
        osc.type = "sine"; osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.0001, now + i * 0.14);
        gain.gain.exponentialRampToValueAtTime(0.18, now + i * 0.14 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.14 + 0.22);
        osc.connect(gain).connect(ctx.destination);
        osc.start(now + i * 0.14); osc.stop(now + i * 0.14 + 0.25);
      });
      setTimeout(function () { ctx.close(); }, 800);
    } catch (e) {}
  }
  function raiseAlert(title, text, tag, link) {
    if (!alertsEnabled() || Date.now() - lastAlert < 15000) return;
    lastAlert = Date.now();
    beepSound();
    if (window.Notification && Notification.permission === "granted") {
      try {
        var note = new Notification(title, { body: text || "", tag: tag });
        note.onclick = function () { window.focus(); if (link) window.location.href = link; note.close(); };
      } catch (e) {}
    }
  }
  function wireAlertButton(btn, onChange) {
    var render = function () {
      var on = alertsEnabled();
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.title = on ? "Alerts are on: a sound and a desktop notice for new messages. Click to turn off." : "Turn on a sound and a desktop notice for new messages";
      var label = btn.querySelector("[data-alerts-label]");
      if (label) label.textContent = on ? "Alerts on" : "Alerts off";
    };
    render();
    btn.addEventListener("click", function () {
      var on = !alertsEnabled();
      setAlertsEnabled(on);
      if (on) {
        beepSound();
        if (window.Notification && Notification.permission === "default") Notification.requestPermission();
      }
      document.querySelectorAll("[data-alerts]").forEach(function (b) { if (b._renderAlerts) b._renderAlerts(); });
      if (onChange) onChange(on);
    });
    btn._renderAlerts = render;
  }

  // Delegated, so forms that are re-rendered later (the chat's side panel) keep asking too.
  document.addEventListener("submit", function (e) {
    var form = e.target.closest("form[data-confirm]");
    if (form && !window.confirm(form.dataset.confirm)) e.preventDefault();
  });

  /* ---------- Project chat ---------- */
  var chat = document.querySelector("[data-thread]");
  if (chat) initChat(chat);

  function initChat(chat) {
    var url = chat.dataset.url;
    var startUrl = chat.dataset.startUrl;
    var maxBytes = parseInt(chat.dataset.maxMb, 10) * 1024 * 1024;
    var lastId = parseInt(chat.dataset.lastId, 10) || 0;
    var firstId = parseInt(chat.dataset.firstId, 10) || 0;
    var stamp = chat.dataset.stamp || "";
    var seenAt = chat.dataset.seenAt ? new Date(chat.dataset.seenAt) : null;
    var log = chat.querySelector("[data-log]");
    var form = chat.querySelector("[data-composer]");
    var body = form.querySelector("[data-body]");
    var pendingList = form.querySelector("[data-pending]");
    var fileInput = form.querySelector("[data-file-input]");
    var attach = form.querySelector("[data-attach]");
    var sendBtn = form.querySelector("[data-send]");
    var errorEl = form.querySelector("[data-error]");
    var hint = form.querySelector("[data-hint]");
    var lockBox = form.querySelector("[data-lock]");
    var lockChip = form.querySelector("[data-lock-chip]");
    var lockChoice = null; // null: follow the project (locked once a quote is approved and it isn't paid)
    function lockOn() { return lockChoice === null ? chat.dataset.autoLock === "1" : lockChoice; }
    function renderLock() {
      if (!lockChip) return;
      var on = lockOn();
      lockChip.hidden = !pendingList.querySelector("li:not(.is-failed)") && lockChoice === null;
      lockChip.classList.toggle("is-free", !on);
      lockChip.querySelector("[data-lock-text]").textContent = on ? "Final files: locked until the client pays" : "Not locked: the client can open and download these";
      lockChip.querySelector("[data-lock-toggle]").textContent = on ? "Send unlocked" : "Lock until paid";
      if (lockBox) lockBox.checked = on;
    }
    if (lockChip) {
      lockChip.querySelector("[data-lock-toggle]").addEventListener("click", function () { lockChoice = !lockOn(); renderLock(); });
      if (window.MutationObserver) new MutationObserver(renderLock).observe(pendingList, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
    }
    var jump = chat.querySelector("[data-jump]");
    var jumpText = chat.querySelector("[data-jump-text]");
    var freeTest = chat.dataset.freeTest === "1";
    var busy = false, uploading = 0, unseen = 0, newBelow = 0;
    var readOnOpen = chat.dataset.readOnOpen === "1";
    var timer = null, lastActivity = Date.now();
    var baseTitle = document.title;
    var draftKey = "kp-draft:" + url;

    var timeFmt = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
    var dayFmt = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" });

    function dayLabel(d) {
      var today = new Date(); today.setHours(0, 0, 0, 0);
      var that = new Date(d); that.setHours(0, 0, 0, 0);
      var diff = Math.round((today - that) / 86400000);
      if (diff === 0) return "Today";
      if (diff === 1) return "Yesterday";
      return dayFmt.format(d);
    }

    // Local times, day separators, grouping of consecutive messages, and "Seen".
    function decorate() {
      log.querySelectorAll(".chat-day").forEach(function (el) { el.remove(); });
      var prev = null;
      log.querySelectorAll("[data-ts]").forEach(function (el) {
        var d = new Date(el.dataset.ts);
        if (!prev || new Date(prev.dataset.ts).toDateString() !== d.toDateString()) {
          var sep = document.createElement("div");
          sep.className = "chat-day";
          sep.textContent = dayLabel(d);
          el.parentNode.insertBefore(sep, el);
        }
        if (!el.classList.contains("is-sending")) {
          var t = el.querySelector("time");
          if (el.classList.contains("chat-event") && !t) { t = document.createElement("time"); el.appendChild(t); }
          if (t && !t.dataset.done) { t.textContent = timeFmt.format(d); t.dataset.done = "1"; }
        }
        if (el.classList.contains("chat-msg")) {
          var cont = prev && prev.classList.contains("chat-msg") && prev.dataset.sender === el.dataset.sender &&
            !el.classList.contains("is-card") && !prev.classList.contains("is-card") &&
            (d - new Date(prev.dataset.ts)) < 5 * 60000 && new Date(prev.dataset.ts).toDateString() === d.toDateString();
          el.classList.toggle("is-cont", !!cont);
        }
        prev = el;
      });
      markSeen();
    }

    function markSeen() {
      log.querySelectorAll(".seen").forEach(function (el) { el.remove(); });
      if (!seenAt) return;
      var mine = log.querySelectorAll(".chat-msg.is-mine:not(.is-sending)");
      for (var i = mine.length - 1; i >= 0; i--) {
        if (new Date(mine[i].dataset.ts) <= seenAt) {
          var s = document.createElement("span");
          s.className = "seen";
          s.textContent = "Seen";
          mine[i].querySelector(".chat-msg__time").appendChild(s);
          break;
        }
      }
    }

    function nearBottom() { return log.scrollHeight - log.scrollTop - log.clientHeight < 160; }
    function scrollDown(smooth) {
      if (smooth && log.scrollTo) log.scrollTo({ top: log.scrollHeight, behavior: "smooth" });
      else log.scrollTop = log.scrollHeight;
      hideJump();
    }
    function showError(text) { errorEl.textContent = text || ""; errorEl.hidden = !text; }
    function hideJump() { newBelow = 0; if (jump) jump.hidden = true; }
    function showJump(n) {
      if (!jump) return;
      newBelow += n;
      jumpText.textContent = newBelow === 1 ? "1 new message" : newBelow + " new messages";
      jump.hidden = false;
    }
    if (jump) jump.addEventListener("click", function () { scrollDown(true); });
    log.addEventListener("scroll", function () { if (newBelow && nearBottom()) hideJump(); }, { passive: true });

    function fromHtml(html) {
      var holder = document.createElement("div");
      holder.innerHTML = html;
      return Array.prototype.slice.call(holder.children);
    }

    function apply(data, forceScroll) {
      var stick = forceScroll || nearBottom();
      var added = 0;
      if (data.html) {
        var empty = log.querySelector("[data-empty]");
        if (empty) empty.remove();
        fromHtml(data.html).forEach(function (el) {
          if (!el.dataset.id || log.querySelector('[data-id="' + el.dataset.id + '"]')) return;
          var sending = log.querySelector(".is-sending");
          log.insertBefore(el, sending && !el.classList.contains("is-mine") ? sending : null);
          added++;
        });
      }
      if (data.updates) {
        Object.keys(data.updates).forEach(function (id) {
          var old = log.querySelector('[data-id="' + id + '"]');
          var fresh = fromHtml(data.updates[id])[0];
          if (old && fresh) old.replaceWith(fresh);
        });
      }
      if (data.cards) refreshCards(data.cards);
      if (data.last_id) lastId = Math.max(lastId, data.last_id);
      if (typeof data.stamp === "string") stamp = data.stamp;
      if (data.seen_at) seenAt = new Date(data.seen_at);
      if (data.side_html) document.querySelectorAll("[data-side]").forEach(function (el) { el.innerHTML = data.side_html; });
      if (data.tracker_html) document.querySelectorAll("[data-tracker]").forEach(function (el) { el.innerHTML = data.tracker_html; });
      if (typeof data.upload_locked === "boolean") setLocked(data.upload_locked);
      if (typeof data.auto_lock === "boolean") { chat.dataset.autoLock = data.auto_lock ? "1" : "0"; renderLock(); }
      decorate();
      if (added) {
        lastActivity = Date.now();
        if (stick) scrollDown(!forceScroll); else showJump(added);
      }
      if (data.from_other && document.visibilityState !== "visible") {
        unseen += data.from_other;
        document.title = "(" + unseen + ") " + baseTitle;
        readOnOpen = true; // read in the background: mark it read once the tab is looked at
        alertNew(data.from_other);
      }
    }

    /* Alerts: a sound and a desktop notice for new messages while this tab is in the background. */
    var alertsBtn = chat.querySelector("[data-alerts]");
    function alertNew(n) {
      var who = chat.querySelector(".chat__who b");
      raiseAlert(n === 1 ? "New message" : n + " new messages", who ? who.textContent : "", url, null);
    }
    if (alertsBtn) wireAlertButton(alertsBtn, function () { schedule(); });

    // Quote and payment cards come back from the server whenever something changes,
    // so a card higher up the chat always shows its current state.
    function refreshCards(cards) {
      Object.keys(cards).forEach(function (key) {
        log.querySelectorAll('[data-card="' + key + '"]').forEach(function (el) {
          if (el._src === cards[key]) return;
          var busyHere = el.contains(document.activeElement) || el.querySelector("form:not([hidden])") || el.classList.contains("is-busy");
          if (busyHere) return;
          var fresh = fromHtml(cards[key])[0];
          if (!fresh) return;
          fresh._src = cards[key];
          var bank = el.querySelector("details[open]");
          if (bank && fresh.querySelector("details")) fresh.querySelector("details").open = true;
          el.replaceWith(fresh);
        });
      });
    }

    function setLocked(locked) {
      if (!attach) return;
      var was = chat.dataset.uploadLocked === "1";
      attach.hidden = locked;
      if (locked && hint) { hint.textContent = "Your free photo is in. Approve a quote to send the rest."; hint.classList.remove("is-keys"); }
      if (!locked && was) {
        if (hint) { hint.textContent = "Quote approved. Send the rest of your photos here, at full quality."; hint.classList.remove("is-keys"); }
        freeTest = false;
      }
      chat.dataset.uploadLocked = locked ? "1" : "0";
    }

    decorate();
    scrollDown();
    /* When the visible area shrinks (a phone keyboard opens, a file is queued), keep the newest message in view. */
    if (window.ResizeObserver) {
      var wasNear = true;
      log.addEventListener("scroll", function () { wasNear = nearBottom(); }, { passive: true });
      new ResizeObserver(function () { if (wasNear) scrollDown(); }).observe(log);
    }

    /* Polling: often while a conversation is active, less when it's quiet, never in a hidden tab.
       When nothing changed the server answers from the project row alone. */
    function schedule() {
      clearTimeout(timer);
      if (document.visibilityState !== "visible") {
        if (alertsEnabled()) timer = setTimeout(poll, 20000); // only to sound an alert; nothing is marked read
        return;
      }
      var idle = Date.now() - lastActivity;
      timer = setTimeout(poll, idle < 60000 ? 3000 : idle < 300000 ? 7000 : 15000);
    }
    /* A page Chrome fetched ahead of the click (see app_base.html) wasn't marked as read then:
       the first check after it's shown does that, and runs at once. */
    function poll() {
      clearTimeout(timer);
      var hidden = document.visibilityState !== "visible";
      if (busy || (hidden && !alertsEnabled())) { schedule(); return; }
      var read = "";
      if (hidden) read = "&hidden=1";
      else if (readOnOpen) { read = "&read=1"; readOnOpen = false; }
      fetch(url + "?after=" + lastId + "&stamp=" + encodeURIComponent(stamp) + read, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) { if (d) apply(d); })
        .catch(function () {})
        .then(schedule);
    }
    if (readOnOpen) poll(); else schedule();
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") {
        unseen = 0; document.title = baseTitle; lastActivity = Date.now(); poll();
      } else {
        clearTimeout(timer);
      }
    });
    ["keydown", "pointerdown", "focusin"].forEach(function (ev) {
      chat.addEventListener(ev, function () { lastActivity = Date.now(); }, { passive: true });
    });

    /* Older messages load when the reader reaches the top. */
    var more = log.querySelector("[data-more]");
    var loadingOlder = false;
    function loadOlder() {
      if (!more || loadingOlder || !firstId) return;
      loadingOlder = true;
      more.textContent = "Loading...";
      fetch(url + "?before=" + firstId, { credentials: "same-origin" })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          var before = log.scrollHeight, top = log.scrollTop;
          var anchor = more.nextSibling;
          fromHtml(d.html || "").forEach(function (el) {
            if (!log.querySelector('[data-id="' + el.dataset.id + '"]')) log.insertBefore(el, anchor);
          });
          if (d.first_id) firstId = d.first_id;
          decorate();
          log.scrollTop = log.scrollHeight - before + top;
          if (!d.more) { more.remove(); more = null; } else { more.textContent = "Show earlier messages"; }
        })
        .catch(function () { if (more) more.textContent = "Show earlier messages"; })
        .then(function () { loadingOlder = false; });
    }
    if (more) {
      more.addEventListener("click", loadOlder);
      if ("IntersectionObserver" in window) {
        new IntersectionObserver(function (entries) {
          if (entries[0].isIntersecting) loadOlder();
        }, { root: log, rootMargin: "200px 0px 0px 0px" }).observe(more);
      }
    }

    /* Composer */
    function refreshSend() { sendBtn.disabled = busy; sendBtn.classList.toggle("is-waiting", uploading > 0); }

    function autoGrow() {
      body.style.height = "auto";
      body.style.height = Math.min(body.scrollHeight + 2, 180) + "px";
    }
    var draftTimer = null;
    function saveDraft() {
      clearTimeout(draftTimer);
      draftTimer = setTimeout(function () {
        try { if (body.value.trim()) localStorage.setItem(draftKey, body.value); else localStorage.removeItem(draftKey); } catch (e) {}
      }, 300);
    }
    try { var saved = localStorage.getItem(draftKey); if (saved && !body.value) { body.value = saved; autoGrow(); } } catch (e) {}
    body.addEventListener("input", function () { autoGrow(); saveDraft(); });
    body.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    });
    body.addEventListener("paste", function (e) {
      var files = e.clipboardData && e.clipboardData.files;
      if (files && files.length) { e.preventDefault(); Array.prototype.forEach.call(files, upload); }
    });

    function escapeHtml(text) {
      var div = document.createElement("div");
      div.textContent = text;
      return div.innerHTML;
    }

    // The message appears at once; it's swapped for the real one when the server answers.
    function placeholder(text, names) {
      var el = document.createElement("div");
      el.className = "chat-msg is-mine is-sending" + (chat.dataset.staff ? " is-studio" : "");
      el.dataset.ts = new Date().toISOString();
      el.dataset.sender = "me";
      var files = names.length ? '<div class="chat-msg__files">' + names.map(function (n) {
        return '<div class="file-row file-row--sending"><span class="file-row__ext">' + escapeHtml((n.split(".").pop() || "FILE").slice(0, 5).toUpperCase()) +
          '</span><span class="file-row__main"><span class="file-row__name">' + escapeHtml(n) + '</span></span></div>';
      }).join("") + "</div>" : "";
      el.innerHTML = '<div class="chat-msg__main"><div class="chat-msg__bubble">' +
        (text ? '<div class="chat-msg__text">' + escapeHtml(text).replace(/\n/g, "<br>") + "</div>" : "") + files +
        '</div><time class="chat-msg__time">Sending...</time></div>';
      return el;
    }

    function send(data, temp) {
      busy = true; refreshSend();
      data.set("after", lastId);
      postForm(url, data)
        .then(function (d) { temp.remove(); apply(d, true); })
        .catch(function (err) {
          temp.classList.add("is-failed");
          var t = temp.querySelector(".chat-msg__time");
          t.innerHTML = "";
          t.appendChild(document.createTextNode((err.message || "Not sent.") + " "));
          var retry = document.createElement("button");
          retry.type = "button"; retry.className = "chat-retry"; retry.textContent = "Try again";
          retry.addEventListener("click", function () {
            temp.classList.remove("is-failed"); t.textContent = "Sending..."; send(data, temp);
          });
          t.appendChild(retry);
        })
        .then(function () { busy = false; refreshSend(); schedule(); });
    }

    /* Replying to a message, asking for a change on a delivered photo, or editing your own message. */
    var ctxBar = form.querySelector("[data-context]");
    var ctxState = null;
    var basePlaceholder = body.placeholder;
    function setContext(state) {
      ctxState = state;
      ctxBar.hidden = !state;
      var thumb = ctxBar.querySelector("[data-context-thumb]");
      thumb.hidden = true; thumb.innerHTML = "";
      ctxBar.className = "compose__context" + (state ? " is-" + state.mode : "");
      if (!state) { body.placeholder = basePlaceholder; return; }
      ctxBar.querySelector("[data-context-title]").textContent = state.title;
      ctxBar.querySelector("[data-context-snippet]").textContent = state.snippet || "";
      if (state.thumb) {
        var img = document.createElement("img"); img.src = state.thumb; img.alt = "";
        thumb.appendChild(img); thumb.hidden = false;
      }
      body.placeholder = state.mode === "change" ? "What should we change on this photo?" : state.mode === "edit" ? "Edit your message" : basePlaceholder;
      body.focus();
    }
    ctxBar.querySelector("[data-context-cancel]").addEventListener("click", function () {
      if (ctxState && ctxState.mode === "edit") { body.value = ""; autoGrow(); }
      setContext(null);
    });
    body.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && ctxState) { if (ctxState.mode === "edit") { body.value = ""; autoGrow(); } setContext(null); }
    });
    function askChange(el) {
      setContext({ mode: "change", fileId: el.dataset.askChange || el.dataset.fileId, title: "Change on " + el.dataset.name,
        snippet: "", thumb: el.dataset.preview || "" });
    }

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (busy) return;
      if (ctxState && ctxState.mode === "edit") {
        var edited = body.value.trim();
        busy = true; refreshSend(); showError("");
        var ed = new FormData(); ed.append("body", edited);
        chatAction(ctxState.url, ed)
          .then(function () { body.value = ""; autoGrow(); setContext(null); })
          .catch(function (err) { showError(err.message); })
          .then(function () { busy = false; refreshSend(); });
        return;
      }
      if (uploading) { showError("Wait a moment, files are still uploading."); return; }
      var ready = pendingList.querySelectorAll("li.is-ready");
      var ids = Array.prototype.map.call(ready, function (li) { return li.dataset.id; });
      var names = Array.prototype.map.call(ready, function (li) { return li.querySelector(".upload__name").textContent; });
      var text = body.value.trim();
      if (!text && !ids.length) { showError("Write a message or add a file."); return; }
      if (ctxState && ctxState.mode === "change" && !text) { showError("Say what you'd like us to change."); return; }
      var data = new FormData();
      data.append("body", body.value);
      if (ctxState && ctxState.mode === "reply") data.append("reply_to", ctxState.id);
      if (ctxState && ctxState.mode === "change") { data.append("about_file", ctxState.fileId); data.append("change", "1"); }
      if (lockChip) data.append("lock", lockOn() ? "1" : "0");
      ids.forEach(function (id) { data.append("files", id); });
      showError("");
      var temp = placeholder(text, names);
      var empty = log.querySelector("[data-empty]");
      if (empty) empty.remove();
      log.appendChild(temp);
      scrollDown();
      body.value = ""; autoGrow();
      try { localStorage.removeItem(draftKey); } catch (err) {}
      ready.forEach(function (li) { li.remove(); });
      setContext(null);
      lockChoice = null;
      renderLock();
      if (freeTest && ids.length) {
        chat.dataset.clientFiles = (parseInt(chat.dataset.clientFiles, 10) || 0) + ids.length;
        var note = chat.querySelector("[data-free-notice]");
        if (note) { note.classList.add("is-done"); note.innerHTML = "<b>We've got your photo.</b> You'll get it back here, retouched, usually within 24 hours."; }
      }
      lastActivity = Date.now();
      send(data, temp);
      body.focus();
    });

    function chatAction(actionUrl, data) {
      data = data || new FormData();
      data.append("after", lastId);
      data.append("stamp", stamp);
      return postForm(actionUrl, data).then(function (d) { lastActivity = Date.now(); apply(d, true); return d; });
    }

    function gotoMessage(id) {
      var target = log.querySelector('[data-id="' + id + '"]');
      if (!target) return false;
      document.body.classList.remove("details-open");
      target.scrollIntoView({ behavior: "smooth", block: "center" });
      target.classList.remove("is-flash"); void target.offsetWidth; target.classList.add("is-flash");
      return true;
    }
    document.addEventListener("click", function (e) {
      var go = e.target.closest("[data-goto-msg]");
      if (go && gotoMessage(go.dataset.gotoMsg)) e.preventDefault();
    });

    /* Clicks inside the chat: replies and edits, change requests, quotes, payments, bank details. */
    log.addEventListener("click", function (e) {
      var msgEl = e.target.closest(".chat-msg");
      if (e.target.closest("[data-reply]") && msgEl) {
        setContext({ mode: "reply", id: msgEl.dataset.id, title: "Replying to " + msgEl.dataset.who, snippet: msgEl.dataset.snippet });
        return;
      }
      if (e.target.closest("[data-edit]") && msgEl) {
        body.value = msgEl.dataset.body || ""; autoGrow();
        setContext({ mode: "edit", url: msgEl.dataset.editUrl, title: "Editing your message", snippet: "" });
        body.setSelectionRange(body.value.length, body.value.length);
        return;
      }
      if (e.target.closest("[data-delete]") && msgEl) {
        if (!window.confirm("Delete this message? It can't be brought back.")) return;
        chatAction(msgEl.dataset.deleteUrl).catch(function (err) { showError(err.message); });
        return;
      }
      var resolve = e.target.closest("[data-resolve-url]");
      if (resolve) {
        resolve.disabled = true;
        chatAction(resolve.dataset.resolveUrl).catch(function (err) { resolve.disabled = false; showError(err.message); });
        return;
      }
      var ask = e.target.closest("[data-ask-change]");
      if (ask) { askChange(ask); return; }
      var approve = e.target.closest("[data-approve-url]");
      if (approve) {
        approve.disabled = true; approve.textContent = "Approving...";
        chatAction(approve.dataset.approveUrl).catch(function (err) {
          approve.disabled = false; approve.textContent = "Approve quote"; showError(err.message);
        });
        return;
      }
      var open = e.target.closest("[data-report-open]");
      if (open) {
        var card = open.closest("[data-card]");
        card.querySelector("form").hidden = false;
        open.hidden = true;
        var first = card.querySelector("input:checked") || card.querySelector("input[type=radio]");
        if (first) first.focus();
        return;
      }
      var close = e.target.closest("[data-report-close]");
      if (close) {
        var c = close.closest("[data-card]");
        c.querySelector("form").hidden = true;
        c.querySelector("[data-report-open]").hidden = false;
        return;
      }
      var action = e.target.closest("[data-pay-action]");
      if (action) {
        if (action.dataset.ask && !window.confirm(action.dataset.ask)) return;
        var holder = action.closest("[data-card]");
        holder.classList.add("is-busy");
        action.disabled = true;
        chatAction(action.dataset.payAction)
          .catch(function (err) { showError(err.message); action.disabled = false; })
          .then(function () { holder.classList.remove("is-busy"); });
        return;
      }
      var copy = e.target.closest("[data-copy]");
      if (copy) {
        var src = copy.closest("[data-card]").querySelector("[data-copy-src]");
        var done = function () { copy.textContent = "Copied"; setTimeout(function () { copy.textContent = "Copy bank details"; }, 1800); };
        if (navigator.clipboard) navigator.clipboard.writeText(src.textContent).then(done, function () {});
        return;
      }
    });

    log.addEventListener("submit", function (e) {
      var reportForm = e.target.closest("form[data-report-url]");
      if (!reportForm) return;
      e.preventDefault();
      var card = reportForm.closest("[data-card]");
      var btn = reportForm.querySelector("button[type=submit]");
      btn.disabled = true;
      chatAction(reportForm.dataset.reportUrl, new FormData(reportForm))
        .then(function () { reportForm.hidden = true; card._src = null; })
        .catch(function (err) { showError(err.message); })
        .then(function () { btn.disabled = false; });
    });

    /* Download every file in a list, one after the other (the browser may ask once to allow several downloads). */
    document.addEventListener("click", function (e) {
      var all = e.target.closest("[data-download-all]");
      if (!all) return;
      var urls = all.dataset.downloadAll.split(" ").filter(Boolean);
      all.disabled = true;
      var label = all.textContent;
      urls.forEach(function (href, i) {
        setTimeout(function () {
          var a = document.createElement("a");
          a.href = href; a.download = ""; a.style.display = "none";
          document.body.appendChild(a); a.click(); a.remove();
          all.textContent = "Downloading " + (i + 1) + " of " + urls.length;
          if (i === urls.length - 1) setTimeout(function () { all.disabled = false; all.textContent = label; }, 1500);
        }, i * 900);
      });
    });

    /* Side panel links to a card in the chat */
    document.addEventListener("click", function (e) {
      var link = e.target.closest("[data-goto-card]");
      if (!link) return;
      var card = log.querySelector('[data-card="' + link.dataset.gotoCard + '"]');
      if (!card) return;
      e.preventDefault();
      document.body.classList.remove("details-open");
      card.scrollIntoView({ behavior: "smooth", block: "center" });
      card.classList.remove("is-flash"); void card.offsetWidth; card.classList.add("is-flash");
    });

    /* Uploads: straight to storage, byte for byte, three at a time. Photos the browser can
       read get a small preview for the chat; the original file is never changed. */
    var queue = [], active = 0, MAX_PARALLEL = 3;

    function makePreview(file) {
      return new Promise(function (resolve) {
        if (!/^image\/(jpeg|png|webp|gif|avif|bmp)$/i.test(file.type) || file.size < 400 * 1024 || file.size > 80 * 1024 * 1024) return resolve(null);
        var finished = false, src = URL.createObjectURL(file), img = new Image();
        var finish = function (blob) { if (finished) return; finished = true; URL.revokeObjectURL(src); resolve(blob); };
        setTimeout(function () { finish(null); }, 12000);
        img.onload = function () {
          try {
            var w = img.naturalWidth, h = img.naturalHeight, scale = Math.min(1, 720 / Math.max(w, h));
            var c = document.createElement("canvas");
            c.width = Math.max(1, Math.round(w * scale)); c.height = Math.max(1, Math.round(h * scale));
            var ctx = c.getContext("2d");
            ctx.drawImage(img, 0, 0, c.width, c.height);
            c.toBlob(function (blob) {
              if (blob && blob.type === "image/webp") return finish(blob);
              ctx.globalCompositeOperation = "destination-over";
              ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
              c.toBlob(function (jpeg) { finish(jpeg); }, "image/jpeg", 0.82);
            }, "image/webp", 0.8);
          } catch (err) { finish(null); }
        };
        img.onerror = function () { finish(null); };
        img.src = src;
      });
    }

    function sendBlob(target, blob, field) {
      return new Promise(function (resolve) {
        var xhr = new XMLHttpRequest();
        xhr.open(target.method, target.url);
        var payload = blob;
        if (target.method === "PUT") {
          xhr.setRequestHeader("Content-Type", blob.type);
        } else {
          xhr.setRequestHeader("X-CSRFToken", csrf());
          payload = new FormData();
          payload.append(field, blob, field + (blob.type === "image/webp" ? ".webp" : ".jpg"));
        }
        xhr.onload = xhr.onerror = function () { resolve(); };
        xhr.send(payload);
      });
    }

    function chipFor(file) {
      var li = document.createElement("li");
      li.className = "upload is-queued";
      li.innerHTML = '<span class="upload__thumb" aria-hidden="true"></span><span class="upload__name"></span><span class="upload__size"></span>' +
        '<span class="upload__bar"><i></i></span><button type="button" class="upload__x" aria-label="Remove">&times;</button>';
      li.querySelector(".upload__name").textContent = file.name;
      li.querySelector(".upload__size").textContent = sizeText(file.size);
      pendingList.appendChild(li);
      return li;
    }

    function upload(file) {
      if (chat.dataset.uploadLocked === "1") { showError("Your free photo is in. Approve a quote to send the rest."); return; }
      if (freeTest) {
        var have = parseInt(chat.dataset.clientFiles, 10) || 0;
        var queued = pendingList.querySelectorAll("li:not(.is-failed)").length;
        if (have + queued >= 1) { showError("The free test is for 1 photo. Once you approve a quote, you can send the rest."); return; }
      }
      showError("");
      var li = chipFor(file);
      var job = { file: file, li: li, xhr: null, cancelled: false };
      li.querySelector(".upload__x").addEventListener("click", function () {
        job.cancelled = true;
        if (job.xhr) job.xhr.abort();
        if (li.dataset.id) postForm("/portal/files/" + li.dataset.id + "/discard/", new FormData()).catch(function () {});
        if (li.classList.contains("is-active")) { uploading--; active--; pump(); }
        else if (li.classList.contains("is-queued")) { uploading--; queue = queue.filter(function (j) { return j !== job; }); }
        refreshSend();
        li.remove();
      });
      if (file.size > maxBytes) {
        li.classList.remove("is-queued"); li.classList.add("is-failed");
        li.querySelector(".upload__size").textContent = "Too large (max " + chat.dataset.maxMb + " MB)";
        return;
      }
      li.querySelector(".upload__size").textContent = sizeText(file.size) + ", waiting";
      uploading++; refreshSend();
      queue.push(job);
      pump();
    }

    function pump() {
      while (active < MAX_PARALLEL && queue.length) run(queue.shift());
    }

    function run(job) {
      var file = job.file, li = job.li, bar = li.querySelector(".upload__bar i");
      var sizeEl = li.querySelector(".upload__size");
      active++;
      li.classList.remove("is-queued"); li.classList.add("is-active");
      sizeEl.textContent = sizeText(file.size);
      var preview = null;
      makePreview(file)
        .then(function (blob) {
          preview = blob;
          if (blob) {
            var t = li.querySelector(".upload__thumb");
            t.style.backgroundImage = "url(" + URL.createObjectURL(blob) + ")";
            li.classList.add("has-thumb");
          }
          if (job.cancelled) throw new Error("abort");
          return fetch(startUrl, {
            method: "POST", credentials: "same-origin",
            headers: { "X-CSRFToken": csrf(), "Content-Type": "application/json" },
            body: JSON.stringify({ name: file.name, size: file.size, type: file.type, thumb: blob ? (blob.type === "image/webp" ? "webp" : "jpg") : "" })
          });
        })
        .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error); return d; }); })
        .then(function (d) {
          li.dataset.id = d.id;
          if (job.cancelled) throw new Error("abort");
          return (d.thumb_upload && preview ? sendBlob(d.thumb_upload, preview, "thumb") : Promise.resolve()).then(function () { return d; });
        })
        .then(function (d) {
          return new Promise(function (resolve, reject) {
            var xhr = job.xhr = new XMLHttpRequest();
            xhr.open(d.upload.method, d.upload.url);
            var payload = file;
            if (d.upload.method === "PUT") {
              if (file.type) xhr.setRequestHeader("Content-Type", file.type);
            } else {
              xhr.setRequestHeader("X-CSRFToken", csrf());
              payload = new FormData();
              payload.append("file", file);
            }
            xhr.upload.addEventListener("progress", function (e) {
              if (!e.lengthComputable) return;
              var pct = Math.round((e.loaded / e.total) * 100);
              bar.style.width = pct + "%";
              sizeEl.textContent = pct + "% of " + sizeText(file.size);
            });
            xhr.onload = function () {
              if (xhr.status < 300) return resolve(d);
              var msg = "Upload failed (" + xhr.status + ").";
              try { msg = JSON.parse(xhr.responseText).error || msg; } catch (err) {}
              reject(new Error(msg));
            };
            xhr.onerror = function () { reject(new Error("Upload failed. Check your connection.")); };
            xhr.onabort = function () { reject(new Error("abort")); };
            xhr.send(payload);
          });
        })
        .then(function (d) { return postForm(d.done_url, new FormData()); })
        .then(function () {
          li.classList.remove("is-active"); li.classList.add("is-ready");
          bar.style.width = "100%";
          sizeEl.textContent = sizeText(file.size) + ", ready";
          active--; uploading--; refreshSend(); pump();
          // The free-test photo is sent as soon as it's uploaded, so it can't be forgotten.
          if (freeTest && !uploading) form.requestSubmit();
        })
        .catch(function (err) {
          if (err.message === "abort") return;
          li.classList.remove("is-active"); li.classList.add("is-failed");
          sizeEl.textContent = err.message || "Upload failed.";
          active--; uploading--; refreshSend(); pump();
        });
    }

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        Array.prototype.forEach.call(fileInput.files, upload);
        fileInput.value = "";
      });
    }

    var pickPhoto = chat.querySelector("[data-pick-photo]");
    if (pickPhoto && fileInput) pickPhoto.addEventListener("click", function () { fileInput.click(); });

    /* HQ: one "+" button for files, final files, a quote or a payment request. */
    var tools = form.querySelector("[data-tools]");
    if (tools) {
      var toolsBtn = tools.querySelector("[data-tools-btn]");
      var menu = tools.querySelector("[data-tools-menu]");
      var setMenu = function (open) {
        menu.hidden = !open;
        toolsBtn.setAttribute("aria-expanded", open ? "true" : "false");
        toolsBtn.classList.toggle("is-open", open);
      };
      toolsBtn.addEventListener("click", function () { setMenu(menu.hidden); });
      document.addEventListener("click", function (e) { if (!menu.hidden && !tools.contains(e.target)) setMenu(false); });
      tools.addEventListener("keydown", function (e) { if (e.key === "Escape" && !menu.hidden) { setMenu(false); toolsBtn.focus(); } });
      menu.addEventListener("click", function (e) { if (e.target.closest("button")) setMenu(false); });
      menu.querySelector("[data-pick-files]").addEventListener("click", function () { lockChoice = null; renderLock(); fileInput.click(); });
      menu.querySelector("[data-pick-finals]").addEventListener("click", function () { lockChoice = true; renderLock(); fileInput.click(); });
    }
    var dragDepth = 0;
    chat.addEventListener("dragenter", function (e) {
      if (!e.dataTransfer || Array.prototype.indexOf.call(e.dataTransfer.types, "Files") < 0) return;
      e.preventDefault(); dragDepth++; chat.classList.add("is-over");
    });
    chat.addEventListener("dragover", function (e) { if (chat.classList.contains("is-over")) e.preventDefault(); });
    chat.addEventListener("dragleave", function () { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) chat.classList.remove("is-over"); });
    chat.addEventListener("drop", function (e) {
      e.preventDefault(); dragDepth = 0; chat.classList.remove("is-over");
      Array.prototype.forEach.call(e.dataTransfer.files, upload);
    });
    window.addEventListener("beforeunload", function (e) {
      if (uploading > 0) { e.preventDefault(); e.returnValue = ""; }
    });

    /* Photo viewer: the preview shows at once, the original replaces it when it has loaded. */
    var box = document.querySelector("[data-lightbox-dialog]");
    if (box && box.showModal) {
      var boxImg = box.querySelector("[data-lb-img]");
      var current = null;
      var frame = box.querySelector("[data-lb-frame]");
      var beforeImg = box.querySelector("[data-lb-before]");
      var divider = box.querySelector("[data-lb-divider]");
      var compareBtn = box.querySelector("[data-lb-compare]");
      var askBtn = box.querySelector("[data-lb-ask]");
      var rangeWrap = box.querySelector("[data-lb-range-wrap]");
      var range = box.querySelector("[data-lb-range]");
      var setSplit = function (pct) {
        pct = Math.max(0, Math.min(100, pct));
        frame.style.setProperty("--split", pct + "%");
        // The line sits on the photo itself, which can be narrower than the viewer.
        var r = boxImg.getBoundingClientRect(), f = frame.getBoundingClientRect();
        if (r.width) {
          frame.style.setProperty("--split-px", (r.left - f.left + r.width * pct / 100) + "px");
          frame.style.setProperty("--img-top", (r.top - f.top) + "px");
          frame.style.setProperty("--img-h", r.height + "px");
        }
        range.value = Math.round(pct);
      };
      var setCompare = function (on) {
        var can = current && current.dataset.original;
        on = !!(on && can);
        frame.classList.toggle("is-compare", on);
        beforeImg.hidden = divider.hidden = rangeWrap.hidden = !on;
        compareBtn.setAttribute("aria-pressed", on ? "true" : "false");
        if (on) { beforeImg.src = current.dataset.original; setSplit(50); requestAnimationFrame(function () { setSplit(parseFloat(range.value)); }); }
        else beforeImg.removeAttribute("src");
      };
      compareBtn.addEventListener("click", function () { setCompare(compareBtn.getAttribute("aria-pressed") !== "true"); });
      range.addEventListener("input", function () { setSplit(parseFloat(range.value)); });
      var dragging = false;
      var dragTo = function (e) {
        var r = boxImg.getBoundingClientRect();
        if (r.width) setSplit((e.clientX - r.left) / r.width * 100);
      };
      frame.addEventListener("pointerdown", function (e) {
        if (!frame.classList.contains("is-compare")) return;
        dragging = true; frame.setPointerCapture(e.pointerId); dragTo(e);
      });
      frame.addEventListener("pointermove", function (e) { if (dragging) dragTo(e); });
      frame.addEventListener("pointerup", function () { dragging = false; });
      if (askBtn) askBtn.addEventListener("click", function () {
        var link = current;
        box.close();
        if (link) askChange(link);
      });
      var show = function (link) {
        current = link;
        setCompare(false);
        compareBtn.hidden = !link.dataset.original;
        if (askBtn) askBtn.hidden = !link.dataset.fileId;
        box.querySelector("[data-lb-name]").textContent = link.dataset.name;
        box.querySelector("[data-lb-size]").textContent = link.dataset.size;
        box.querySelector("[data-lb-download]").href = link.dataset.download;
        box.querySelector("[data-lb-note]").hidden = !!link.dataset.full;
        boxImg.alt = link.dataset.name;
        boxImg.src = link.dataset.preview;
        if (link.dataset.full && link.dataset.full !== link.dataset.preview) {
          var full = new Image();
          full.onload = function () { if (current === link) boxImg.src = link.dataset.full; };
          full.src = link.dataset.full;
        }
        var all = Array.prototype.slice.call(log.querySelectorAll("[data-lightbox]"));
        var i = all.indexOf(link);
        box.querySelector("[data-lb-prev]").hidden = i <= 0;
        box.querySelector("[data-lb-next]").hidden = i < 0 || i >= all.length - 1;
      };
      var step = function (n) {
        var all = Array.prototype.slice.call(log.querySelectorAll("[data-lightbox]"));
        var next = all[all.indexOf(current) + n];
        if (next) show(next);
      };
      log.addEventListener("click", function (e) {
        var link = e.target.closest("[data-lightbox]");
        if (!link || e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        show(link);
        box.showModal();
      });
      box.querySelector("[data-lb-close]").addEventListener("click", function () { box.close(); });
      box.querySelector("[data-lb-prev]").addEventListener("click", function () { step(-1); });
      box.querySelector("[data-lb-next]").addEventListener("click", function () { step(1); });
      box.addEventListener("click", function (e) { if (!dragging && (e.target === box || e.target.classList.contains("lightbox__stage"))) box.close(); });
      box.addEventListener("keydown", function (e) {
        if (e.target === range) return;
        if (e.key === "ArrowLeft") step(-1);
        if (e.key === "ArrowRight") step(1);
      });
      box.addEventListener("close", function () { setCompare(false); boxImg.removeAttribute("src"); current = null; });
    }

    /* Quote form (HQ) */
    var qForm = chat.querySelector("[data-quote-form]");
    var pForm = chat.querySelector("[data-pay-form]");
    var backdrop = chat.querySelector("[data-sheet-backdrop]");
    function closeForms() { if (qForm) qForm.hidden = true; if (pForm) pForm.hidden = true; if (backdrop) backdrop.hidden = true; }
    function openForm(f) { closeForms(); f.hidden = false; if (backdrop) backdrop.hidden = false; }
    if (backdrop) backdrop.addEventListener("click", closeForms);
    chat.addEventListener("keydown", function (e) { if (e.key === "Escape" && backdrop && !backdrop.hidden) closeForms(); });
    var money = function (cents) { return "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
    if (qForm) {
      var qTotal = qForm.querySelector("[data-q-total]");
      var qSplit = qForm.querySelector("[data-q-split]");
      var total = function () {
        var n = parseInt(qForm.querySelector("[data-q-photos]").value, 10) || 0;
        var p = parseFloat(qForm.querySelector("[data-q-price]").value) || 0;
        var x = parseFloat(qForm.querySelector("[data-q-extras]").value) || 0;
        var cents = n * Math.round(p * 100) + Math.round(x * 100);
        var pct = parseInt(qForm.querySelector("[data-q-advance]").value, 10) || 0;
        qTotal.textContent = money(cents);
        qSplit.textContent = pct && pct < 100 && cents ? money(Math.floor((cents * pct + 50) / 100)) + " advance, the rest on delivery" : (pct >= 100 && cents ? "all before work starts" : "");
      };
      qForm.addEventListener("input", total);
      qForm.addEventListener("change", total);
      chat.querySelector("[data-open-quote]").addEventListener("click", function () {
        openForm(qForm); qForm.querySelector("[data-q-photos]").focus();
      });
      qForm.querySelector("[data-close-quote]").addEventListener("click", closeForms);
      qForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var btn = qForm.querySelector("button[type=submit]");
        btn.disabled = true; showError("");
        chatAction(qForm.action, new FormData(qForm))
          .then(function () { qForm.reset(); total(); closeForms(); })
          .catch(function (err) { showError(err.message); })
          .then(function () { btn.disabled = false; });
      });
    }

    /* Payment request form (HQ). Opened from the composer or the side panel. */
    if (pForm) {
      var openPay = function (due) {
        openForm(pForm);
        var amount = pForm.querySelector("[data-p-amount]");
        if (due && !amount.value) amount.value = (parseInt(due, 10) / 100).toFixed(2);
        document.body.classList.remove("details-open");
        amount.focus();
      };
      document.addEventListener("click", function (e) {
        var btn = e.target.closest("[data-open-pay]");
        if (!btn) return;
        var sideBtn = document.querySelector("[data-side] [data-open-pay][data-due]");
        openPay(btn.dataset.due || (sideBtn && sideBtn.dataset.due));
      });
      pForm.querySelector("[data-close-pay]").addEventListener("click", closeForms);
      pForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var btn = pForm.querySelector("button[type=submit]");
        btn.disabled = true; showError("");
        chatAction(pForm.action, new FormData(pForm))
          .then(function () { pForm.reset(); closeForms(); })
          .catch(function (err) { showError(err.message); })
          .then(function () { btn.disabled = false; });
      });
    }

    /* Studio clock in the client chat header */
    var clock = chat.querySelector("[data-studio-clock]");
    if (clock) {
      var dhaka = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Dhaka" });
      var tick = function () { clock.textContent = dhaka.format(new Date()).toLowerCase(); };
      tick(); setInterval(tick, 30000);
    }
  }

  /* Deadlines: "5 h 20 m left", kept up to date while the page is open. */
  var deadlines = document.querySelectorAll("[data-deadline]");
  if (deadlines.length) {
    var leftText = function (ms) {
      var minutes = Math.floor(Math.abs(ms) / 60000);
      var d = Math.floor(minutes / 1440), h = Math.floor((minutes % 1440) / 60), m = minutes % 60;
      var text = d ? d + " d " + h + " h" : h ? h + " h " + m + " m" : m + " m";
      return ms < 0 ? "Overdue " + text : text + " left";
    };
    var tick = function () {
      deadlines.forEach(function (el) {
        if (!el.dataset.deadline) return;
        var ms = new Date(el.dataset.deadline) - Date.now();
        el.textContent = leftText(ms);
        el.classList.toggle("is-overdue", ms < 0);
        el.classList.toggle("is-soon", ms >= 0 && ms < 6 * 3600000);
        el.classList.toggle("is-today", ms >= 6 * 3600000 && ms < 86400000);
      });
    };
    tick();
    setInterval(tick, 30000);
  }

  /* HQ, every page: keep the sidebar counts current and alert about new client messages and email. */
  var hq = document.querySelector("[data-hq-pulse]");
  if (hq) {
    document.querySelectorAll("[data-alerts-global]").forEach(function (btn) { wireAlertButton(btn); });
    var seen = { chat: hq.dataset.chatLatest || "", mail: hq.dataset.mailLatest || "" };
    var setBadge = function (sel, n) {
      var b = document.querySelector(sel);
      if (b) { b.textContent = n; b.hidden = !n; }
    };
    var pulse = function () {
      if (document.visibilityState !== "visible" && !alertsEnabled()) return;
      fetch(hq.dataset.hqPulse, { credentials: "same-origin", cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (!d) return;
          setBadge("[data-unread-badge]", d.chats);
          setBadge("[data-mail-badge]", d.mail);
          if (d.chat_latest && d.chat_latest > seen.chat && seen.chat !== null) raiseAlert("New client message", d.chat_who || "", "hq-chat", d.chat_link);
          else if (d.mail_latest && d.mail_latest > seen.mail) raiseAlert("New email", d.mail_who || "", "hq-mail", d.mail_link);
          seen.chat = d.chat_latest || seen.chat;
          seen.mail = d.mail_latest || seen.mail;
        })
        .catch(function () {});
    };
    setInterval(pulse, 30000);
  }

  /* HQ conversation list: refreshed every 20 seconds while the tab is open. */
  var convos = document.querySelector("[data-convos]");
  if (convos) {
    var list = convos.querySelector("[data-convos-list]");
    var badge = document.querySelector("[data-unread-badge]");
    var convoTimer = null;
    var refreshConvos = function () {
      clearTimeout(convoTimer);
      if (document.visibilityState !== "visible") return;
      fetch(convos.dataset.url, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (!d) return;
          var top = list.scrollTop;
          list.innerHTML = d.html;
          list.scrollTop = top;
          if (badge) { badge.textContent = d.unread; badge.hidden = !d.unread; }
        })
        .catch(function () {})
        .then(function () { convoTimer = setTimeout(refreshConvos, 20000); });
    };
    convoTimer = setTimeout(refreshConvos, 20000);
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") refreshConvos(); else clearTimeout(convoTimer);
    });
  }

  /* Details panel: a drawer on narrower screens. Closed by its x, Escape, or a tap outside it. */
  var toggles = document.querySelectorAll("[data-details-toggle]");
  var setDetails = function (open) {
    document.body.classList.toggle("details-open", open);
    toggles.forEach(function (b) { b.setAttribute("aria-expanded", open ? "true" : "false"); });
  };
  toggles.forEach(function (btn) {
    btn.addEventListener("click", function () { setDetails(!document.body.classList.contains("details-open")); });
  });
  document.querySelectorAll("[data-details-close]").forEach(function (btn) {
    btn.addEventListener("click", function () { setDetails(false); });
  });
  document.addEventListener("click", function (e) {
    if (document.body.classList.contains("details-open") && !e.target.closest("[data-details], [data-details-toggle]")) setDetails(false);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") setDetails(false);
  });

  /* Phones: the chat fills exactly the part of the screen the keyboard leaves free. */
  if (document.body.classList.contains("is-chat-open") && window.visualViewport) {
    var fitScreen = function () { document.documentElement.style.setProperty("--app-h", Math.round(window.visualViewport.height) + "px"); };
    window.visualViewport.addEventListener("resize", fitScreen);
    fitScreen();
  }

  /* ---------- Campaign sending: one batch at a time until done ---------- */
  var sender = document.querySelector("[data-sender]");
  if (sender && sender.dataset.status === "sending") {
    var meter = sender.querySelector("[data-meter]");
    var progress = sender.querySelector("[data-progress]");
    var err = sender.querySelector("[data-error]");
    (function next() {
      postForm(sender.dataset.url, new FormData())
        .then(function (d) {
          var pct = d.total ? Math.round((d.sent / d.total) * 100) : 100;
          meter.style.width = pct + "%";
          progress.textContent = d.sent + " of " + d.total + " sent.";
          if (d.done) setTimeout(function () { window.location.reload(); }, 600);
          else setTimeout(next, 400);
        })
        .catch(function (e) {
          err.textContent = e.message + " Reload the page to try again from where it stopped.";
          err.hidden = false;
        });
    })();
  }
})();

/* HQ: send every page to Bing (IndexNow), one address at a time, from this browser.
   Bing turns down requests from the site's own server, so the server doesn't send them. */
(function () {
  var btn = document.querySelector("[data-indexnow]");
  var data = document.getElementById("indexnow-data");
  if (!btn || !data) return;
  var cfg = JSON.parse(data.textContent);
  var note = document.querySelector("[data-indexnow-note]");
  btn.addEventListener("click", function () {
    var sent = 0;
    btn.disabled = true;
    note.textContent = "Sending...";
    cfg.urls.reduce(function (chain, url) {
      return chain.then(function () {
        var address = cfg.endpoint + "?url=" + encodeURIComponent(url) + "&key=" + cfg.key;
        return fetch(address, { mode: "no-cors", credentials: "omit" }).then(function () { sent++; }, function () {});
      });
    }, Promise.resolve()).then(function () {
      btn.disabled = false;
      note.textContent = sent
        ? "Sent " + sent + " pages. They show under IndexNow in Bing Webmaster Tools within a few minutes."
        : "Couldn't reach Bing. Check the internet connection and try again.";
    });
  });
})();

/* HQ email: show the names of files picked for a reply. */
document.querySelectorAll("[data-mail-files]").forEach(function (input) {
  var list = input.closest("form").querySelector("[data-mail-files-list]");
  input.addEventListener("change", function () {
    var names = Array.prototype.map.call(input.files, function (f) { return f.name; });
    if (list) list.textContent = names.length ? names.join(", ") : "No files";
  });
});

/* HQ email: fill the form from a saved template, then select the first [blank] so it can be typed over. */
(function () {
  var data = document.getElementById("mail-templates");
  if (!data) return;
  var templates = JSON.parse(data.textContent);
  function find(id) {
    for (var i = 0; i < templates.length; i++) if (String(templates[i].id) === String(id)) return templates[i];
    return null;
  }
  function apply(form, tpl) {
    ["subject", "body", "button_text", "button_url"].forEach(function (name) {
      var field = form.querySelector('[name="' + name + '"]');
      if (field && !(name === "subject" && field.type === "hidden")) field.value = tpl[name] || "";
    });
    var more = form.querySelector("[data-mail-button]");
    if (more) more.open = !!(tpl.button_text && tpl.button_url);
    // Which template the mail starts from: in a set, sending it moves the set on to its next version.
    var used = form.querySelector('[name="template"]');
    if (used) used.value = tpl.id;
    var note = form.querySelector("[data-tpl-note]");
    if (note) {
      note.hidden = !tpl.versions || tpl.versions < 2;
      if (!note.hidden) note.textContent = "Version " + tpl.version + " of " + tpl.versions + ". The next mail you write gets another version, so the same text never goes out twice in a row.";
    }
    var body = form.querySelector('[name="body"]');
    if (!body) return;
    body.focus();
    var match = /\[[^\]\n]{1,40}\]/.exec(body.value);
    if (match) body.setSelectionRange(match.index, match.index + match[0].length);
    else body.setSelectionRange(0, 0);
  }
  document.querySelectorAll("[data-tpl]").forEach(function (button) {
    button.addEventListener("click", function () {
      var tpl = find(button.dataset.tpl);
      if (!tpl) return;
      apply(button.closest("form"), tpl);
      button.closest("[data-tpl-list]").querySelectorAll("[data-tpl]").forEach(function (b) {
        b.setAttribute("aria-pressed", b === button ? "true" : "false");
      });
    });
  });
  document.querySelectorAll("[data-tpl-select]").forEach(function (select) {
    select.addEventListener("change", function () {
      var tpl = find(select.value);
      if (tpl) apply(select.closest("form"), tpl);
    });
  });
})();

/* HQ email: a designed email is shown in a locked-down frame (no scripts run in it); size the frame to the email. */
(function () {
  var frames = document.querySelectorAll("[data-mail-frame]");
  if (!frames.length) return;
  function fit(frame) {
    try {
      var doc = frame.contentDocument;
      if (!doc || !doc.documentElement || !frame.offsetParent) return;
      frame.style.height = "1px";
      frame.style.height = Math.max(doc.documentElement.scrollHeight, doc.body ? doc.body.scrollHeight : 0, 40) + "px";
    } catch (e) { /* not ours to read: keep the default height */ }
  }
  // The earlier mail quoted under a reply is folded away, like in Gmail, with a button to show it.
  var QUOTES = "div.gmail_quote, blockquote[type=cite], #divRplyFwdMsg, #appendonsend, .yahoo_quoted, .moz-cite-prefix";
  function foldQuote(frame) {
    try {
      var doc = frame.contentDocument;
      if (!doc || frame.dataset.folded) return;
      var parts = Array.prototype.filter.call(doc.querySelectorAll(QUOTES), function (el) {
        return !el.parentElement || !el.parentElement.closest(QUOTES);
      });
      if (!parts.length) return;
      // Outlook puts the quote after a marker: fold everything from the marker on.
      var marker = doc.querySelector("#divRplyFwdMsg, #appendonsend");
      if (marker) { for (var n = marker.nextElementSibling; n; n = n.nextElementSibling) parts.push(n); }
      frame.dataset.folded = "1";
      parts.forEach(function (el) { el.setAttribute("data-hq-fold", ""); el.style.display = "none"; });
      var button = document.createElement("button");
      button.type = "button";
      button.className = "mail-fold";
      button.textContent = "Show the earlier message";
      button.setAttribute("aria-expanded", "false");
      button.addEventListener("click", function () {
        var open = button.getAttribute("aria-expanded") !== "true";
        doc.querySelectorAll("[data-hq-fold]").forEach(function (el) { el.style.display = open ? "" : "none"; });
        button.setAttribute("aria-expanded", open ? "true" : "false");
        button.textContent = open ? "Hide the earlier message" : "Show the earlier message";
        fit(frame);
      });
      frame.insertAdjacentElement("afterend", button);
    } catch (e) { /* not readable: leave it as it is */ }
  }
  frames.forEach(function (frame) {
    function ready() {
      foldQuote(frame);
      fit(frame);
      setTimeout(function () { fit(frame); }, 500);
      var doc = frame.contentDocument;
      if (doc && doc.body && window.ResizeObserver) {
        var width = 0;
        new ResizeObserver(function () {
          if (frame.clientWidth !== width) { width = frame.clientWidth; fit(frame); }
        }).observe(frame);
        doc.querySelectorAll("img").forEach(function (img) { img.addEventListener("load", function () { fit(frame); }); });
      }
    }
    frame.addEventListener("load", ready);
    if (frame.contentDocument && frame.contentDocument.readyState === "complete" && frame.contentDocument.body && frame.contentDocument.body.childNodes.length) ready();
    var box = frame.closest("details");
    if (box) box.addEventListener("toggle", function () { if (box.open) fit(frame); });
  });
})();

/* HQ email inbox: tick conversations for bulk actions, star without reloading, and notice new mail. */
(function () {
  var box = document.querySelector("[data-mail-box]");
  document.querySelectorAll("select[data-autosubmit]").forEach(function (select) {
    select.addEventListener("change", function () { select.form.submit(); });
  });
  if (!box) return;
  var all = box.querySelector("[data-check-all]");
  var count = box.querySelector("[data-bulk-count]");
  var actions = box.querySelector("[data-bulk-actions]");
  var ask = box.querySelector("[data-delete-ask]");
  var confirmBox = box.querySelector("[data-delete-confirm]");
  function ticks() { return box.querySelectorAll('input[name="ids"]'); }
  function update() {
    var list = ticks(), n = 0;
    list.forEach(function (c) { if (c.checked) n++; });
    count.textContent = n ? n + " selected" : "Select conversations";
    actions.hidden = !n;
    if (!n) { confirmBox.hidden = true; ask.hidden = false; }
    if (all) {
      all.checked = n > 0 && n === list.length;
      all.indeterminate = n > 0 && n < list.length;
    }
  }
  if (all) all.addEventListener("change", function () {
    ticks().forEach(function (c) { c.checked = all.checked; });
    update();
  });
  box.addEventListener("change", function (e) { if (e.target.name === "ids") update(); });
  ask.addEventListener("click", function () { ask.hidden = true; confirmBox.hidden = false; });
  box.querySelector("[data-delete-cancel]").addEventListener("click", function () { confirmBox.hidden = true; ask.hidden = false; });
  update();

  box.querySelectorAll("[data-star]").forEach(function (star) {
    star.addEventListener("click", function (e) {
      e.preventDefault();
      var data = new FormData();
      data.append("csrfmiddlewaretoken", box.querySelector('[name="csrfmiddlewaretoken"]').value);
      data.append("toggle_star", star.value);
      fetch(box.action, { method: "POST", body: data, headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
        .then(function (res) {
          star.classList.toggle("is-on", res.starred);
          star.setAttribute("aria-pressed", res.starred ? "true" : "false");
        })
        .catch(function () { star.form.requestSubmit(star); });
    });
  });

  // Look for new mail every minute while the page is open and visible.
  var latest = box.dataset.latest, fresh = box.querySelector("[data-mail-fresh]");
  function check() {
    if (document.hidden) return;
    fetch(box.dataset.updates, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (res) {
        if (!res) return;
        if (res.latest && res.latest !== latest) fresh.hidden = false;
        document.title = (res.unread ? "(" + res.unread + ") " : "") + "Email | HQ";
      })
      .catch(function () {});
  }
  setInterval(check, 60000);
  document.addEventListener("visibilitychange", check);
})();

/* HQ Email, one conversation: show when a colleague is writing a reply or a new message came in,
   and tell the others while you write. Your text is kept if you reload to read the new message. */
(function () {
  var live = document.querySelector("[data-mail-live]");
  var form = document.querySelector("[data-mail-reply]");
  if (!live || !form) return;
  var url = live.dataset.url, seen = live.dataset.seen;
  var text = live.querySelector("[data-mail-live-text]"), show = live.querySelector("[data-mail-live-show]");
  var box = form.querySelector("textarea[name=body]");
  var token = (form.querySelector("[name=csrfmiddlewaretoken]") || {}).value || "";
  var key = "hq-reply-" + form.dataset.mailThread;
  try {
    var kept = sessionStorage.getItem(key);
    if (kept && box && !box.value) box.value = kept;
    sessionStorage.removeItem(key);
  } catch (e) { /* storage can be off */ }

  function render(data) {
    var parts = [];
    if (data.writing) parts.push(data.writing + " is writing a reply right now.");
    if (data.new) parts.push(data.new_out ? data.new_who + " just replied." : "New mail from " + data.new_who + ".");
    live.hidden = !parts.length;
    live.classList.toggle("is-new", !!data.new);
    text.textContent = parts.join(" ");
    show.hidden = !data.new;
  }
  function check() {
    if (document.hidden) return;
    fetch(url + "?seen=" + encodeURIComponent(seen), { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (data) render(data); })
      .catch(function () {});
  }
  function ping(stop) {
    var body = new FormData();
    body.append("csrfmiddlewaretoken", token);
    if (stop) body.append("stop", "1");
    fetch(url, { method: "POST", body: body, credentials: "same-origin" }).catch(function () {});
  }
  var lastPing = 0;
  if (box) {
    box.addEventListener("input", function () {
      var now = Date.now();
      if (box.value.trim() && now - lastPing > 15000) { lastPing = now; ping(false); }
      if (!box.value.trim() && lastPing) { lastPing = 0; ping(true); }
    });
  }
  form.addEventListener("submit", function (event) {
    if (event.submitter && event.submitter.getAttribute("formaction")) return;  // the preview button
    try { sessionStorage.removeItem(key); } catch (e) { /* ignore */ }
  });
  show.addEventListener("click", function () {
    try { if (box && box.value.trim()) sessionStorage.setItem(key, box.value); } catch (e) { /* ignore */ }
    location.reload();
  });
  check();
  setInterval(check, 8000);
  document.addEventListener("visibilitychange", check);
})();

/* HQ email: the reply box grows with the text, Ctrl+Enter sends, and a sent form can't be sent twice. */
(function () {
  document.querySelectorAll(".mail-reply textarea[name=body], .mail-compose textarea[name=body]").forEach(function (box) {
    function grow() {
      box.style.height = "auto";
      box.style.height = Math.min(Math.max(box.scrollHeight + 2, 180), Math.round(window.innerHeight * 0.7)) + "px";
    }
    box.addEventListener("input", grow);
    grow();
    box.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && box.form) {
        e.preventDefault();
        var send = box.form.querySelector('button[type=submit]:not([formaction])');
        if (send) send.click();
      }
    });
  });
  document.querySelectorAll("form.mail-reply, form.mail-compose").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var by = e.submitter;
      if (by && by.hasAttribute("formaction")) return; // Preview opens a new tab; the form stays usable
      if (form.dataset.sending) { e.preventDefault(); return; }
      form.dataset.sending = "1";
      form.querySelectorAll('button[type=submit]:not([formaction])').forEach(function (b) {
        b.disabled = true;
        b.dataset.label = b.textContent;
        b.textContent = "Sending…";
      });
    });
  });
  // Coming back to the page with the browser's Back button: the buttons work again.
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-sending]").forEach(function (form) {
      delete form.dataset.sending;
      form.querySelectorAll("button[data-label]").forEach(function (b) { b.disabled = false; b.textContent = b.dataset.label; });
    });
  });
  // Expand or fold every message of a long conversation at once.
  var toggle = document.querySelector("[data-mail-expand]");
  if (toggle) toggle.addEventListener("click", function () {
    var boxes = document.querySelectorAll(".mail-thread > details.mail-msg");
    var openAll = Array.prototype.some.call(boxes, function (d) { return !d.open; });
    boxes.forEach(function (d) { d.open = openAll; });
    toggle.textContent = openAll ? "Fold older messages" : "Open all messages";
  });
})();

