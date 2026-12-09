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

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) { if (!window.confirm(form.dataset.confirm)) e.preventDefault(); });
  });

  /* ---------- Project chat ---------- */
  var chat = document.querySelector("[data-thread]");
  if (chat) {
    var url = chat.dataset.url;
    var startUrl = chat.dataset.startUrl;
    var maxBytes = parseInt(chat.dataset.maxMb, 10) * 1024 * 1024;
    var lastId = parseInt(chat.dataset.lastId, 10) || 0;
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
    var freeTest = chat.dataset.freeTest === "1";
    var busy = false, uploading = 0;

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
        var t = el.querySelector("time");
        if (el.classList.contains("chat-event") && !t) {
          t = document.createElement("time");
          el.appendChild(t);
        }
        if (t) t.textContent = timeFmt.format(d);
        if (el.classList.contains("chat-msg")) {
          var cont = prev && prev.classList.contains("chat-msg") && prev.dataset.sender === el.dataset.sender &&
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
      var mine = log.querySelectorAll(".chat-msg.is-mine");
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
    function scrollDown() { log.scrollTop = log.scrollHeight; }
    function showError(text) { errorEl.textContent = text || ""; errorEl.hidden = !text; }

    function apply(data, forceScroll) {
      var stick = forceScroll || nearBottom();
      if (data.html) {
        var empty = log.querySelector("[data-empty]");
        if (empty) empty.remove();
        var holder = document.createElement("div");
        holder.innerHTML = data.html;
        Array.prototype.slice.call(holder.children).forEach(function (el) {
          if (!log.querySelector('[data-id="' + el.dataset.id + '"]')) log.appendChild(el);
        });
      }
      if (data.last_id) lastId = Math.max(lastId, data.last_id);
      if (data.seen_at) seenAt = new Date(data.seen_at);
      if (data.side_html) document.querySelectorAll("[data-side]").forEach(function (el) { el.innerHTML = data.side_html; });
      if (data.tracker_html) document.querySelectorAll("[data-tracker]").forEach(function (el) { el.innerHTML = data.tracker_html; });
      if (typeof data.upload_locked === "boolean") setLocked(data.upload_locked);
      if (data.html) refreshQuotes(data.quotes || {});
      decorate();
      if (data.html && stick) scrollDown();
    }

    // Keep quote cards in step with their status; only the newest open quote keeps its Approve button.
    function refreshQuotes(states) {
      var cards = log.querySelectorAll("[data-quote]");
      cards.forEach(function (c) {
        if (states[c.dataset.quote] === "approved" && !c.classList.contains("is-approved")) {
          c.classList.remove("is-sent"); c.classList.add("is-approved");
          ["quote-card__approve", "quote-card__fine", "quote-card__status"].forEach(function (cls) {
            var el = c.querySelector("." + cls); if (el) el.remove();
          });
          var ok = document.createElement("p");
          ok.className = "quote-card__status is-ok";
          ok.textContent = "Approved";
          c.appendChild(ok);
        }
      });
      var latestOpen = null;
      cards.forEach(function (c) { if (c.classList.contains("is-sent")) latestOpen = c; });
      cards.forEach(function (c) {
        if (c !== latestOpen && c.classList.contains("is-sent")) {
          c.classList.remove("is-sent"); c.classList.add("is-replaced");
          ["quote-card__approve", "quote-card__fine", "quote-card__status"].forEach(function (cls) {
            var el = c.querySelector("." + cls); if (el) el.remove();
          });
          var old = document.createElement("p");
          old.className = "quote-card__status is-old";
          old.textContent = "Replaced by a newer quote";
          c.appendChild(old);
        }
      });
    }

    function setLocked(locked) {
      if (!attach) return;
      var was = chat.dataset.uploadLocked === "1";
      attach.hidden = locked;
      if (locked && hint) hint.textContent = "Your free photo is in. Approve a quote to send the rest.";
      if (!locked && was) {
        if (hint) hint.textContent = "Quote approved. Send the rest of your photos here, at full quality.";
        freeTest = false;
      }
      chat.dataset.uploadLocked = locked ? "1" : "0";
    }

    decorate();
    scrollDown();

    function poll() {
      if (busy || document.visibilityState !== "visible") return;
      fetch(url + "?after=" + lastId, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) { if (d) apply(d); })
        .catch(function () {});
    }
    setInterval(poll, 5000);
    document.addEventListener("visibilitychange", poll);

    function refreshSend() { sendBtn.disabled = busy || uploading > 0; }

    function autoGrow() {
      body.style.height = "auto";
      body.style.height = Math.min(body.scrollHeight + 2, 180) + "px";
    }
    body.addEventListener("input", autoGrow);
    body.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    });

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (busy || uploading) return;
      var ids = Array.prototype.map.call(pendingList.querySelectorAll("li.is-ready"), function (li) { return li.dataset.id; });
      if (!body.value.trim() && !ids.length) { showError("Write a message or add a file."); return; }
      var data = new FormData();
      data.append("body", body.value);
      data.append("after", lastId);
      if (lockBox && lockBox.checked) data.append("lock", "1");
      ids.forEach(function (id) { data.append("files", id); });
      busy = true; refreshSend(); showError("");
      postForm(url, data)
        .then(function (d) {
          body.value = ""; autoGrow();
          var sent = pendingList.querySelectorAll("li.is-ready").length;
          pendingList.querySelectorAll("li.is-ready").forEach(function (li) { li.remove(); });
          if (lockBox) lockBox.checked = false;
          if (freeTest && sent) {
            chat.dataset.clientFiles = (parseInt(chat.dataset.clientFiles, 10) || 0) + sent;
            var note = chat.querySelector("[data-free-notice]");
            if (note) { note.classList.add("is-done"); note.innerHTML = "<b>We've got your photo.</b> You'll get it back here, retouched, usually within 24 hours."; }
          }
          apply(d, true);
        })
        .catch(function (err) { showError(err.message); })
        .then(function () { busy = false; refreshSend(); body.focus(); });
    });

    // Approve a quote (client).
    log.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-approve-url]");
      if (!btn) return;
      btn.disabled = true; btn.textContent = "Approving...";
      var data = new FormData(); data.append("after", lastId);
      postForm(btn.dataset.approveUrl, data)
        .then(function (d) {
          var card = btn.closest("[data-quote]");
          card.classList.remove("is-sent"); card.classList.add("is-approved");
          var fine = card.querySelector(".quote-card__fine"); if (fine) fine.remove();
          var ok = document.createElement("p");
          ok.className = "quote-card__status is-ok";
          ok.textContent = "Approved just now";
          btn.replaceWith(ok);
          apply(d, true);
        })
        .catch(function (err) { btn.disabled = false; btn.textContent = "Approve quote"; showError(err.message); });
    });

    /* Uploads: straight to storage, byte for byte */
    function chipFor(file) {
      var li = document.createElement("li");
      li.className = "upload";
      li.innerHTML = '<span class="upload__name"></span><span class="upload__size"></span>' +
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
      var bar = li.querySelector(".upload__bar i");
      var xhr = null;
      li.querySelector(".upload__x").addEventListener("click", function () {
        if (xhr) xhr.abort();
        if (li.dataset.id) postForm("/portal/files/" + li.dataset.id + "/discard/", new FormData()).catch(function () {});
        if (!li.classList.contains("is-ready") && !li.classList.contains("is-failed")) { uploading--; refreshSend(); }
        li.remove();
      });
      if (file.size > maxBytes) {
        li.classList.add("is-failed");
        li.querySelector(".upload__size").textContent = "Too large (max " + chat.dataset.maxMb + " MB)";
        return;
      }
      uploading++; refreshSend();
      fetch(startUrl, {
        method: "POST", credentials: "same-origin",
        headers: { "X-CSRFToken": csrf(), "Content-Type": "application/json" },
        body: JSON.stringify({ name: file.name, size: file.size, type: file.type })
      })
        .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error); return d; }); })
        .then(function (d) {
          li.dataset.id = d.id;
          return new Promise(function (resolve, reject) {
            xhr = new XMLHttpRequest();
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
              if (e.lengthComputable) bar.style.width = Math.round((e.loaded / e.total) * 100) + "%";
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
          li.classList.add("is-ready");
          bar.style.width = "100%";
          uploading--; refreshSend();
          // The free-test photo is sent as soon as it's uploaded, so it can't be forgotten.
          if (freeTest && !uploading) form.requestSubmit();
        })
        .catch(function (err) {
          if (err.message === "abort") return;
          li.classList.add("is-failed");
          li.querySelector(".upload__size").textContent = err.message || "Upload failed.";
          uploading--; refreshSend();
        });
    }

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        Array.prototype.forEach.call(fileInput.files, upload);
        fileInput.value = "";
      });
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

    /* Quote form (HQ) */
    var qForm = chat.querySelector("[data-quote-form]");
    var qOpen = chat.querySelector("[data-open-quote]");
    if (qForm && qOpen) {
      var qTotal = qForm.querySelector("[data-q-total]");
      var total = function () {
        var n = parseInt(qForm.querySelector("[data-q-photos]").value, 10) || 0;
        var p = parseFloat(qForm.querySelector("[data-q-price]").value) || 0;
        var x = parseFloat(qForm.querySelector("[data-q-extras]").value) || 0;
        var cents = n * Math.round(p * 100) + Math.round(x * 100);
        qTotal.textContent = "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      };
      qForm.addEventListener("input", total);
      qOpen.addEventListener("click", function () { qForm.hidden = false; qForm.querySelector("[data-q-photos]").focus(); });
      qForm.querySelector("[data-close-quote]").addEventListener("click", function () { qForm.hidden = true; });
      qForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var data = new FormData(qForm);
        data.append("after", lastId);
        var btn = qForm.querySelector("button[type=submit]");
        btn.disabled = true; showError("");
        postForm(qForm.action, data)
          .then(function (d) { qForm.reset(); total(); qForm.hidden = true; apply(d, true); })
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

  /* Details panel toggle (HQ, narrower screens) */
  document.querySelectorAll("[data-details-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var open = document.body.classList.toggle("details-open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") document.body.classList.remove("details-open");
  });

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
