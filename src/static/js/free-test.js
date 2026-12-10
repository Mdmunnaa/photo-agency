/* Free test page: sign up, describe the job and send 1 photo in one go.
   The form is sent first (without the file); then the photo goes straight to storage at full
   quality, the same way the project chat uploads it, and is posted to the new project. */
(function () {
  "use strict";
  var form = document.querySelector("[data-free-test]");
  if (!form) return;

  var input = form.querySelector("[data-photo]");
  var drop = form.querySelector("[data-ft-drop]");
  var empty = drop.querySelector(".drop__empty");
  var chosen = drop.querySelector(".drop__chosen");
  var submit = form.querySelector("[data-submit]");
  var alertBox = form.querySelector("[data-alert]");
  var progress = form.querySelector("[data-progress]");
  var bar = form.querySelector("[data-bar]");
  var progressText = form.querySelector("[data-progress-text]");
  var maxMb = parseInt(form.dataset.maxMb, 10) || 8;
  var file = null;
  var thumbUrl = null;

  function sizeText(bytes) {
    if (bytes < 1024 * 1024) return Math.max(1, Math.round(bytes / 1024)) + " KB";
    if (bytes < 1024 * 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + " MB";
    return (bytes / 1024 / 1024 / 1024).toFixed(2) + " GB";
  }

  function choose(f) {
    if (!f) return;
    file = f;
    clearError("photo");
    if (thumbUrl) URL.revokeObjectURL(thumbUrl);
    var thumb = drop.querySelector("[data-thumb]");
    thumb.textContent = "";
    thumb.style.backgroundImage = "";
    if (/^image\/(jpeg|png|webp|gif|avif)$/i.test(f.type)) {
      thumbUrl = URL.createObjectURL(f);
      thumb.style.backgroundImage = "url(" + thumbUrl + ")";
    } else {
      thumb.textContent = (f.name.split(".").pop() || "FILE").slice(0, 4).toUpperCase();
    }
    drop.querySelector("[data-name]").textContent = f.name;
    drop.querySelector("[data-size]").textContent = sizeText(f.size);
    empty.hidden = true;
    chosen.hidden = false;
    drop.classList.add("has-file");
    if (f.size > maxMb * 1024 * 1024) {
      setError("photo", "This file is larger than " + maxMb + " MB. Choose a smaller version (a JPG is fine), or paste a Drive or WeTransfer link in the notes.");
    }
  }

  input.addEventListener("change", function () { choose(input.files[0]); });
  ["dragenter", "dragover"].forEach(function (ev) {
    drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("is-over"); });
  });
  ["dragleave", "drop"].forEach(function (ev) {
    drop.addEventListener(ev, function () { drop.classList.remove("is-over"); });
  });
  drop.addEventListener("drop", function (e) {
    e.preventDefault();
    if (e.dataTransfer && e.dataTransfer.files.length) choose(e.dataTransfer.files[0]);
  });

  /* Errors next to their fields */
  function fieldBox(name) {
    var el = form.querySelector('[name="' + name + '"]');
    return el ? el.closest("[class*='col-']") : null;
  }
  function clearError(name) {
    if (name === "photo") {
      var p = form.querySelector('[data-error-for="photo"]');
      p.hidden = true;
      return;
    }
    var box = fieldBox(name);
    if (box) box.querySelectorAll(".field-error").forEach(function (e) { e.remove(); });
  }
  function setError(name, text) {
    if (name === "photo") {
      var p = form.querySelector('[data-error-for="photo"]');
      p.textContent = text;
      p.hidden = false;
      return p;
    }
    var box = fieldBox(name);
    if (!box) { alertBox.textContent = text; alertBox.hidden = false; return alertBox; }
    clearError(name);
    var err = document.createElement("p");
    err.className = "field-error";
    err.textContent = text;
    box.appendChild(err);
    return err;
  }
  function clearAll() {
    alertBox.hidden = true;
    alertBox.textContent = "Please check the fields marked below.";
    form.querySelectorAll(".field-error").forEach(function (e) {
      if (e.dataset.errorFor) e.hidden = true; else e.remove();
    });
  }
  form.addEventListener("input", function (e) { if (e.target.name) clearError(e.target.name); });

  function busy(on, text) {
    submit.disabled = on;
    submit.textContent = on ? (text || "Sending...") : "Send my free photo";
    progress.hidden = !on;
    if (on) { bar.style.width = "4%"; progressText.textContent = text || "Creating your free test..."; }
  }

  /* A small preview for the chat; the original is sent untouched. */
  function makePreview(f) {
    return new Promise(function (resolve) {
      if (!/^image\/(jpeg|png|webp|gif|avif)$/i.test(f.type) || f.size < 400 * 1024 || f.size > 80 * 1024 * 1024) return resolve(null);
      var finished = false, src = URL.createObjectURL(f), img = new Image();
      var finish = function (blob) { if (finished) return; finished = true; URL.revokeObjectURL(src); resolve(blob); };
      setTimeout(function () { finish(null); }, 12000);
      img.onload = function () {
        try {
          var scale = Math.min(1, 720 / Math.max(img.naturalWidth, img.naturalHeight));
          var c = document.createElement("canvas");
          c.width = Math.max(1, Math.round(img.naturalWidth * scale));
          c.height = Math.max(1, Math.round(img.naturalHeight * scale));
          var ctx = c.getContext("2d");
          ctx.drawImage(img, 0, 0, c.width, c.height);
          c.toBlob(function (blob) {
            if (blob && blob.type === "image/webp") return finish(blob);
            ctx.globalCompositeOperation = "destination-over";
            ctx.fillStyle = "#fff";
            ctx.fillRect(0, 0, c.width, c.height);
            c.toBlob(function (jpeg) { finish(jpeg); }, "image/jpeg", 0.82);
          }, "image/webp", 0.8);
        } catch (err) { finish(null); }
      };
      img.onerror = function () { finish(null); };
      img.src = src;
    });
  }

  function send(target, body, token, onProgress) {
    return new Promise(function (resolve, reject) {
      var xhr = new XMLHttpRequest();
      xhr.open(target.method, target.url);
      if (target.method === "PUT") {
        if (body.type) xhr.setRequestHeader("Content-Type", body.type);
      } else {
        xhr.setRequestHeader("X-CSRFToken", token);
      }
      if (onProgress) {
        xhr.upload.addEventListener("progress", function (e) { if (e.lengthComputable) onProgress(e.loaded / e.total); });
      }
      xhr.onload = function () {
        if (xhr.status < 300) return resolve();
        var msg = "Upload failed (" + xhr.status + ").";
        try { msg = JSON.parse(xhr.responseText).error || msg; } catch (err) {}
        reject(new Error(msg));
      };
      xhr.onerror = function () { reject(new Error("The upload stopped. Check your connection.")); };
      xhr.send(body);
    });
  }

  function post(url, data, token) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": token }, body: data })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || "Something went wrong."); return d; }); });
  }

  function uploadPhoto(d) {
    var preview = null, id = null;
    progressText.textContent = "Uploading your photo...";
    bar.style.width = "8%";
    return makePreview(file)
      .then(function (blob) {
        preview = blob;
        return fetch(d.start_url, {
          method: "POST", credentials: "same-origin",
          headers: { "X-CSRFToken": d.csrf, "Content-Type": "application/json" },
          body: JSON.stringify({ name: file.name, size: file.size, type: file.type, thumb: blob ? (blob.type === "image/webp" ? "webp" : "jpg") : "" })
        }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error); return j; }); });
      })
      .then(function (start) {
        id = start.id;
        var thumbStep = Promise.resolve();
        if (start.thumb_upload && preview) {
          var thumbBody = preview;
          if (start.thumb_upload.method !== "PUT") {
            thumbBody = new FormData();
            thumbBody.append("thumb", preview, preview.type === "image/webp" ? "thumb.webp" : "thumb.jpg");
          }
          thumbStep = send(start.thumb_upload, thumbBody, d.csrf).catch(function () {});
        }
        return thumbStep.then(function () {
          var body = file;
          if (start.upload.method !== "PUT") { body = new FormData(); body.append("file", file); }
          return send(start.upload, body, d.csrf, function (part) {
            var pct = Math.round(part * 100);
            bar.style.width = Math.max(8, pct) + "%";
            progressText.textContent = "Uploading your photo, " + pct + "% of " + sizeText(file.size);
          });
        }).then(function () { return post(start.done_url, new FormData(), d.csrf); });
      })
      .then(function () {
        progressText.textContent = "Sending it to the studio...";
        var msg = new FormData();
        msg.append("files", id);
        msg.append("body", "");
        return post(d.thread_url, msg, d.csrf);
      });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    clearAll();
    var notes = (form.querySelector('[name="notes"]') || {}).value || "";
    var hasLink = /https?:\/\//i.test(notes);
    if (!file && !hasLink) {
      setError("photo", "Add your photo, or paste a link to it in the notes.");
      drop.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    if (file && file.size > maxMb * 1024 * 1024) {
      setError("photo", "This file is larger than " + maxMb + " MB. Choose a smaller version, or paste a Drive or WeTransfer link in the notes and remove the file.");
      drop.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    var data = new FormData(form);
    data.delete("photo");
    data.set("has_photo", file ? "1" : "0");
    busy(true, "Creating your free test...");
    fetch(window.location.pathname + window.location.search, {
      method: "POST", credentials: "same-origin", headers: { "X-Requested-With": "fetch" }, body: data
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) {
          busy(false);
          var first = null;
          Object.keys(res.d.errors || {}).forEach(function (name) {
            var el = setError(name === "__all__" ? "" : name, res.d.errors[name][0]);
            first = first || el;
          });
          alertBox.hidden = false;
          (first || alertBox).scrollIntoView({ behavior: "smooth", block: "center" });
          return;
        }
        var d = res.d;
        if (!file) { window.location.href = d.project_url; return; }
        return uploadPhoto(d)
          .then(function () {
            bar.style.width = "100%";
            progressText.textContent = "Done. Opening your free test...";
            window.location.href = d.project_url;
          })
          .catch(function (err) {
            submit.hidden = true;
            progress.classList.add("is-failed");
            progressText.innerHTML = "";
            progressText.appendChild(document.createTextNode("Your free test is ready, but the photo didn't upload: " + (err.message || "unknown error") + " "));
            var link = document.createElement("a");
            link.href = d.project_url;
            link.textContent = "Open your free test and add it there.";
            progressText.appendChild(link);
          });
      })
      .catch(function () {
        busy(false);
        alertBox.textContent = "We couldn't reach the site. Check your connection and try again.";
        alertBox.hidden = false;
      });
  });
})();
