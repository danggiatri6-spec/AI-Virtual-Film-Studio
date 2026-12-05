let currentPid = null;

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

async function loadProjects() {
  const { projects } = await api("/api/projects");
  const ul = document.getElementById("project-list");
  ul.innerHTML = "";
  for (const p of projects) {
    const li = document.createElement("li");
    li.textContent = `${p.id} (${p.kind})`;
    li.onclick = () => selectProject(p);
    ul.appendChild(li);
  }
}

async function selectProject(p) {
  if (p.kind === "series") {
    const { episodes } = await api(`/api/series/${encodeURIComponent(p.id)}/episodes`);
    const ul = document.getElementById("project-list");
    for (const ep of episodes) {
      const li = document.createElement("li");
      li.textContent = `  └ ${ep.project_id}`;
      li.onclick = () => openFilm(ep.project_id);
      ul.appendChild(li);
    }
    return;
  }
  await openFilm(p.id);
}

async function loadMedia() {
  const { assets } = await api("/api/media");
  const ml = document.getElementById("media-list");
  ml.innerHTML = "";
  for (const a of assets) {
    const li = document.createElement("li");
    li.textContent = `${a.asset_id} [${a.media_type}]`;
    li.onclick = () => {
      if (a.media_type === "video") {
        const vid = document.getElementById("final-video");
        vid.src = `/api/media/${encodeURIComponent(a.asset_id)}/file`;
        vid.hidden = false;
      }
    };
    ml.appendChild(li);
  }
}

async function openFilm(pid) {
  currentPid = pid;
  const data = await api(`/api/projects/${pid}/film`);
  const cont = await api(`/api/projects/${pid}/continuity`);
  document.getElementById("rev-label").textContent = `rev: ${data.revision}`;
  document.getElementById("continuity-json").textContent = cont.warnings.length
    ? JSON.stringify(cont.warnings, null, 2)
    : "No continuity warnings.";
  document.getElementById("inspector-json").textContent = JSON.stringify(data.film.scenes[0], null, 2);
  const sl = document.getElementById("shot-list");
  sl.innerHTML = "";
  for (const shot of data.film.scenes[0].shots || []) {
    const mode = shot.production_mode || "deterministic";
    const li = document.createElement("li");
    li.textContent = `${shot.id} [${mode}] (${shot.start}s–${shot.end}s)`;
    sl.appendChild(li);
  }
}

async function pollJob(jid) {
  const pill = document.getElementById("status-pill");
  while (true) {
    const job = await api(`/api/jobs/${jid}`);
    const label = job.job_type || job.kind || "job";
    const pct = Math.round((job.progress || 0) * 100);
    pill.textContent = `${label}: ${job.status} (${pct}%)`;
    if (job.status === "succeeded" || job.status === "completed") {
      return job.result && job.result.result ? job.result.result : (job.result || {});
    }
    if (job.status === "failed") {
      const msg = (job.error && job.error.message) ? job.error.message : (job.error || "Job failed");
      throw new Error(msg);
    }
    if (job.status === "cancelled") throw new Error("Job cancelled");
    await new Promise((r) => setTimeout(r, 500));
  }
}

document.getElementById("btn-preview").onclick = async () => {
  if (!currentPid) return;
  const job = await api(`/api/projects/${currentPid}/preview`, { method: "POST", body: "{}" });
  const res = await pollJob(job.job_id || job.id);
  if (res.frames && res.frames.length) {
    const name = res.frames[0].split(/[\\/]/).pop();
    document.getElementById("preview-img").src = `/api/projects/${currentPid}/renders/preview/${name}?t=${Date.now()}`;
  }
};

document.getElementById("btn-final").onclick = async () => {
  if (!currentPid) return;
  const job = await api(`/api/projects/${currentPid}/final`, { method: "POST", body: "{}" });
  const res = await pollJob(job.job_id || job.id);
  if (res.mp4) {
    const name = res.mp4.split(/[\\/]/).pop();
    const vid = document.getElementById("final-video");
    vid.src = `/api/projects/${currentPid}/renders/final/${name}`;
    vid.hidden = false;
  }
};

loadProjects();
loadMedia();
