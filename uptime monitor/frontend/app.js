

const API_BASE = "/api";
const POLL_INTERVAL_MS = 5000;

const els = {
  form: document.getElementById("add-form"),
  urlInput: document.getElementById("url-input"),
  nameInput: document.getElementById("name-input"),
  addButton: document.getElementById("add-button"),
  formError: document.getElementById("form-error"),
  list: document.getElementById("url-list"),
  emptyState: document.getElementById("empty-state"),
  countBadge: document.getElementById("count-badge"),
  intervalNote: document.getElementById("interval-note"),
};

els.intervalNote.textContent = `Polling every ${POLL_INTERVAL_MS / 1000}s`;

function relativeTime(isoString) {
  if (!isoString) return "—";
  const then = new Date(isoString).getTime();
  const seconds = Math.max(0, Math.round((Date.now() - then) / 1000));
  if (seconds < 5) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  return `${hours}h ago`;
}

function statusInfo(entry) {
  const latest = entry.latest_check;
  if (!latest) return { label: "PENDING", cls: "pending" };
  return latest.is_up ? { label: "UP", cls: "up" } : { label: "DOWN", cls: "down" };
}

function renderRow(entry) {
  const li = document.createElement("li");
  li.className = "url-row";

  const { label, cls } = statusInfo(entry);
  const latest = entry.latest_check;
  const displayName = entry.name || new URL(entry.url).hostname;

  li.innerHTML = `
    <div class="target">
      <span class="dot ${cls}" aria-hidden="true"></span>
      <div class="target-text">
        <span class="target-name">${escapeHtml(displayName)}</span>
        <a class="target-url" href="${escapeAttr(entry.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(entry.url)}</a>
      </div>
    </div>
    <span class="status-pill ${cls}">${label}</span>
    <span class="response-time">${latest && latest.response_time_ms != null ? latest.response_time_ms + " ms" : "—"}</span>
    <span class="http-code">${latest && latest.status_code != null ? latest.status_code : "—"}</span>
    <span class="last-checked">
      ${latest ? relativeTime(latest.checked_at) : "never"}
      ${latest && !latest.is_up && latest.error_message ? `<span class="error-detail">${escapeHtml(latest.error_message)}</span>` : ""}
    </span>
    <div class="row-actions">
      <button class="delete-button" title="Stop watching" data-id="${entry.id}" aria-label="Remove ${escapeAttr(entry.url)}">&times;</button>
    </div>
  `;

  li.querySelector(".delete-button").addEventListener("click", () => removeUrl(entry.id));
  return li;
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function escapeAttr(str) {
  return escapeHtml(str).replace(/"/g, "&quot;");
}

async function refresh() {
  let data;
  try {
    const res = await fetch(`${API_BASE}/urls`);
    if (!res.ok) throw new Error(`Request failed: ${res.status}`);
    data = await res.json();
  } catch (err) {
    console.error("Failed to load URLs", err);
    return;
  }

  els.countBadge.textContent = data.length;
  els.emptyState.hidden = data.length > 0;
  els.list.innerHTML = "";
  data.forEach((entry) => els.list.appendChild(renderRow(entry)));
}

async function addUrl(event) {
  event.preventDefault();
  els.formError.textContent = "";

  const url = els.urlInput.value.trim();
  const name = els.nameInput.value.trim();

  els.addButton.disabled = true;
  els.addButton.textContent = "Checking…";

  try {
    const res = await fetch(`${API_BASE}/urls`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, name: name || null }),
    });

    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || `Couldn't add that URL (HTTP ${res.status})`);
    }

    els.urlInput.value = "";
    els.nameInput.value = "";
    await refresh();
  } catch (err) {
    els.formError.textContent = err.message;
  } finally {
    els.addButton.disabled = false;
    els.addButton.textContent = "Watch this URL";
  }
}

async function removeUrl(id) {
  try {
    const res = await fetch(`${API_BASE}/urls/${id}`, { method: "DELETE" });
    if (!res.ok && res.status !== 404) throw new Error(`Delete failed: ${res.status}`);
    await refresh();
  } catch (err) {
    console.error("Failed to remove URL", err);
  }
}

els.form.addEventListener("submit", addUrl);

refresh();
setInterval(refresh, POLL_INTERVAL_MS);
