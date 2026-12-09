/* Client portal and HQ: project chat, file uploads, campaign sending. */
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
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || "Something went wrong."); return d; }); });
  }

  function sizeText(n) {
    var units = ["bytes", "KB", "MB", "GB"], i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i ? n.toFixed(1) : n) + " " + units[i];
  }

  // Confirm before important actions (e.g. sending a campaign).
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  /* ---------- Project chat ---------- */
  var thread = document.querySelector("[data-thread]");
  if (thread) {
    var url = thread.dataset.url;
    var startUrl = thread.dataset.startUrl;
    var maxBytes = parseInt(thread.dataset.maxMb, 10) * 1024 * 1024;
    var lastId = parseInt(thread.dataset.lastId, 10) || 0;
    var log = thread.querySelector("[data-log]");
    var form = thread.querySelector("[data-composer]");
    var body = form.querySelector("[data-body]");
    var pendingList = form.querySelector("[data-pending]");
    var fileInput = form.querySelector("[data-file-input]");
    var sendBtn = form.querySelector("[data-send]");
    var errorEl = form.querySelector("[data-error]");
    var filesBox = document.querySelector("[data-files]");
    var busy = false;
    var uploading = 0;

    function scrollDown() { log.scrollTop = log.scrollHeight; }
    scrollDown();

    function showError(text) {
      errorEl.textContent = text || "";
      errorEl.hidden = !text;
    }

    function append(data) {
      if (data.html) {
        var empty = log.querySelector("[data-empty]");
        if (empty) empty.remove();
        var holder = document.createElement("div");
        holder.innerHTML = data.html;
        Array.prototype.slice.call(holder.children).forEach(function (el) {
          if (!log.querySelector('[data-id="' + el.dataset.id + '"]')) log.appendChild(el);
        });
        scrollDown();
      }
      if (data.files_html && filesBox) filesBox.innerHTML = data.files_html;
      if (data.last_id) lastId = Math.max(lastId, data.last_id);
    }

    function refreshSend() { sendBtn.disabled = busy || uploading > 0; }

    // Check for new messages every few seconds while the page is visible.
    function poll() {
      if (busy || document.visibilityState !== "visible") return;
      fetch(url + "?after=" + lastId, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) { if (d) append(d); })
        .catch(function () {});
    }
    setInterval(poll, 6000);
    document.addEventListener("visibilitychange", poll);

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (busy || uploading) return;
      var ids = Array.prototype.map.call(pendingList.querySelectorAll("li.is-ready"), function (li) { return li.dataset.id; });
      if (!body.value.trim() && !ids.length) { showError("Write a message or add a file."); return; }
      var data = new FormData();
      data.append("body", body.value);
      data.append("after", lastId);
      ids.forEach(function (id) { data.append("files", id); });
      busy = true; refreshSend(); showError("");
      postForm(url, data)
        .then(function (d) {
          body.value = "";
          var sent = pendingList.querySelectorAll("li.is-ready").length;
          pendingList.querySelectorAll("li.is-ready").forEach(function (li) { li.remove(); });
          if (freeTest && sent) {
            thread.dataset.clientFiles = (parseInt(thread.dataset.clientFiles, 10) || 0) + sent;
            var note = thread.querySelector("[data-free-notice]");
            if (note) { note.classList.add("is-done"); note.innerHTML = "<b>We've got your photo.</b> You'll get it back here, retouched, usually within 24 hours."; }
          }
          append(d);
        })
        .catch(function (err) { showError(err.message); })
        .then(function () { busy = false; refreshSend(); body.focus(); });
    });

    body.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) form.requestSubmit();
    });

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

    var freeTest = thread.dataset.freeTest === "1";

    function upload(file) {
      if (freeTest) {
        var have = parseInt(thread.dataset.clientFiles, 10) || 0;
        var queued = pendingList.querySelectorAll("li:not(.is-failed)").length;
        if (have + queued >= 1) { showError("The free test is for 1 photo. Start a project for the rest."); return; }
      }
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
        li.querySelector(".upload__size").textContent = "Too large (max " + thread.dataset.maxMb + " MB)";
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
            xhr.onload = function () { xhr.status < 300 ? resolve(d) : reject(new Error("Upload failed (" + xhr.status + ").")); };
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
          // The free test photo is sent as soon as it's uploaded, so it can't be forgotten.
          if (freeTest && !uploading) form.requestSubmit();
        })
        .catch(function (err) {
          if (err.message === "abort") return;
          li.classList.add("is-failed");
          li.querySelector(".upload__size").textContent = err.message || "Upload failed.";
          uploading--; refreshSend();
        });
    }

    fileInput.addEventListener("change", function () {
      Array.prototype.forEach.call(fileInput.files, upload);
      fileInput.value = "";
    });
    ["dragenter", "dragover"].forEach(function (ev) {
      thread.addEventListener(ev, function (e) { e.preventDefault(); thread.classList.add("is-over"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      thread.addEventListener(ev, function (e) {
        if (ev === "dragleave" && thread.contains(e.relatedTarget)) return;
        thread.classList.remove("is-over");
      });
    });
    thread.addEventListener("drop", function (e) {
      e.preventDefault();
      Array.prototype.forEach.call(e.dataTransfer.files, upload);
    });
    window.addEventListener("beforeunload", function (e) {
      if (uploading > 0) { e.preventDefault(); e.returnValue = ""; }
    });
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
