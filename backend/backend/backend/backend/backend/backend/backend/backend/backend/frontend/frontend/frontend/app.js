const $ = (id) => document.getElementById(id);
let timer = null;

const show = (id, visible = true) => $(id).classList.toggle("hidden", !visible);

const storage = {
  get() { try { return localStorage.getItem("jobId"); } catch { return null; } },
  set(v) { try { localStorage.setItem("jobId", v); } catch {} },
  clear() { try { localStorage.removeItem("jobId"); } catch {} },
};

function setProgress(stage, percent) {
  show("progress");
  $("stage").textContent = stage;
  $("percent").textContent = `${percent}%`;
  $("bar").style.width = `${percent}%`;
}

function fail(message) {
  clearTimeout(timer);
  $("error").textContent = message;
  show("error");
  show("progress", false);
  $("submit").disabled = false;
}

function addClip(jobId, clip, index) {
  const base = `/api/jobs/${jobId}/clips/${clip.name}`;
  const card = document.createElement("article");
  card.className = "card";

  const video = document.createElement("video");
  video.src = base;
  video.controls = true;
  video.playsInline = true;
  video.preload = "metadata";

  const title = document.createElement("h3");
  title.textContent = `Short ${index + 1} · ${clip.category}`;

  const meta = document.createElement("p");
  meta.textContent = `${clip.duration}s · Score ${clip.score}/100`;

  const text = document.createElement("p");
  text.textContent = clip.preview;

  const link = document.createElement("a");
  link.className = "btn";
  link.href = `${base}?download=true`;
  link.download = clip.name;
  link.textContent = "Download MP4";

  card.append(video, title, meta, text, link);
  $("grid").append(card);
}

function render(job) {
  if (job.warnings.length) {
    $("warnings").textContent = job.warnings.join(" | ");
    show("warnings");
  }
  if (job.clips.length) show("results");
  // Append only new clips so playing previews are not reset.
  job.clips.slice($("grid").children.length)
    .forEach((clip) => addClip(job.id, clip, $("grid").children.length));
}

async function poll(jobId, retries = 0) {
  try {
    const response = await fetch(`/api/jobs/${jobId}`, { cache: "no-store" });
    if (response.status === 404) {
      storage.clear();
      return fail("Job expire ho gaya ya server restart hua. Dobara try karein.");
    }
    if (!response.ok) throw new Error("Server error");
    const job = await response.json();
    setProgress(job.stage, job.progress);
    render(job);

    if (job.status === "error") {
      storage.clear();
      return fail(job.error);
    }
    if (job.status === "done") {
      $("downloadAll").href = `/api/jobs/${jobId}/download-all`;
      show("downloadAll");
      $("submit").disabled = false;
      return;
    }
    timer = setTimeout(() => poll(jobId), 2000);
  } catch {
    if (retries >= 15) return fail("Server se connection toot gaya. Page reload karein.");
    timer = setTimeout(() => poll(jobId, retries + 1), 4000);
  }
}

function reset() {
  clearTimeout(timer);
  $("grid").replaceChildren();
  ["error", "warnings", "results", "downloadAll"].forEach((id) => show(id, false));
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  const url = $("url").value.trim();
  const file = $("file").files[0];
  reset();

  if (Boolean(url) === Boolean(file)) {
    return fail("YouTube URL ya video file, dono mein se sirf ek dein.");
  }

  const data = new FormData();
  data.append("count", $("count").value);
  if (url) data.append("url", url);
  else data.append("file", file);

  $("submit").disabled = true;
  setProgress(file ? "Uploading video" : "Sending request", 0);

  const request = new XMLHttpRequest();
  request.open("POST", "/api/jobs");
  request.upload.onprogress = (e) => {
    if (file && e.lengthComputable) {
      setProgress("Uploading video", Math.round((e.loaded / e.total) * 100));
    }
  };
  request.onerror = () => fail("Network error. Dobara try karein.");
  request.onload = () => {
    let body = {};
    try { body = JSON.parse(request.responseText); } catch {}
    if (request.status !== 202) {
      const detail = typeof body.detail === "string" ? body.detail : null;
      return fail(detail || `Request failed (${request.status})`);
    }
    storage.set(body.id);
    poll(body.id);
  };
  request.send(data);
});

const saved = storage.get();
if (saved) {
  $("submit").disabled = true;
  poll(saved);
}
