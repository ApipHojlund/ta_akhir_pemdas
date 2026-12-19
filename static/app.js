const statusLabels = {
  bersih: "Bersih",
  perlu_diperiksa: "Perlu diperiksa",
};

const escapeHtml = (value) =>
  String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);

async function requestJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Permintaan gagal (${response.status}).`);
  }
  return response.json();
}

function renderMap(layout, zones) {
  const svg = document.querySelector("#city-map");
  const width = layout.canvas.width;
  const height = layout.canvas.height;
  const byId = new Map(zones.map((zone) => [zone.id, zone]));
  const components = layout.components.map((component) => {
    if (component.type === "esp32cam") {
      return `<g class="camera-marker" transform="translate(${component.x} ${component.y})">
        <rect x="-55" y="0" width="110" height="32" rx="16" fill="#294b3a"/>
        <circle cx="-37" cy="16" r="5" fill="#8bd3a5"/>
        <text x="5" y="20" text-anchor="middle" fill="#fff" font-size="12" font-weight="600">${escapeHtml(component.value)}</text>
        <path d="M0 37 L-36 108 M0 37 L0 108 M0 37 L36 108" stroke="#91b89a" stroke-dasharray="4 5" opacity=".65"/>
      </g>`;
    }
    if (component.type !== "zone") return "";
    const [zoneId, zoneName] = component.value.split("|");
    const zone = byId.get(zoneId);
    const color = !zone || !zone.has_baseline
      ? "#a7b0aa"
      : zone.status === "perlu_diperiksa" ? "#dc9450" : "#4aa876";
    const background = !zone || !zone.has_baseline ? "#f0f2ef"
      : zone.status === "perlu_diperiksa" ? "#fff2e4" : "#edf6ef";
    const detail = zone?.has_baseline
      ? `${statusLabels[zone.status] || "Bersih"} · ${Number(zone.latest_change_percent).toFixed(1)}% berubah`
      : "Menunggu baseline";
    return `<g>
      <rect x="${component.x}" y="${component.y}" width="${component.width}" height="${component.height}" rx="16" fill="${background}" stroke="${color}" stroke-width="2"/>
      <rect x="${component.x + 16}" y="${component.y + 16}" width="31" height="31" rx="10" fill="${color}"/>
      <text x="${component.x + 31.5}" y="${component.y + 37}" text-anchor="middle" fill="#fff" font-size="14" font-weight="700">${escapeHtml(zoneId)}</text>
      <text x="${component.x + 16}" y="${component.y + 76}" fill="#34433a" font-size="17" font-weight="700">${escapeHtml(zoneName)}</text>
      <text x="${component.x + 16}" y="${component.y + 99}" fill="#7f8a82" font-size="12">${escapeHtml(detail)}</text>
      <path d="${component.x + 22} ${component.y + 135} h${component.width - 44}" stroke="#dce5dc" stroke-width="2" stroke-dasharray="5 7"/>
      <circle cx="${component.x + 58}" cy="${component.y + 164}" r="8" fill="#8fb49a"/>
      <circle cx="${component.x + 90}" cy="${component.y + 164}" r="8" fill="#a5bba4"/>
      <rect x="${component.x + component.width - 97}" y="${component.y + 132}" width="55" height="40" rx="5" fill="#d5ddcf"/>
      <path d="M${component.x + component.width - 103} ${component.y + 132} l34 -20 34 20" fill="#a7b9a2"/>
    </g>`;
  }).join("");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.innerHTML = `<rect width="${width}" height="${height}" fill="#f3f6f1"/>
    <path d="M0 400 H1200 M400 160 V700 M800 160 V700" stroke="#e1e8df" stroke-width="24" opacity=".7"/>
    ${components}`;
}

function renderZones(zones) {
  document.querySelector("#zone-grid").innerHTML = zones.map((zone) => {
    const missing = !zone.has_baseline;
    const alert = zone.status === "perlu_diperiksa";
    const statusClass = missing ? "missing" : alert ? "alert" : "";
    const status = missing ? "Belum ada baseline" : statusLabels[zone.status] || "Bersih";
    const image = zone.latest_image_url
      ? `<img class="zone-image" src="${zone.latest_image_url}" alt="Gambar terbaru Zona ${escapeHtml(zone.id)}">`
      : `<div class="zone-image empty-image">Belum ada gambar</div>`;
    return `<article class="zone-card">
      <div class="zone-card-top"><span class="zone-code">${escapeHtml(zone.id)}</span><span class="zone-status ${statusClass}">${status}</span></div>
      <h3>${escapeHtml(zone.name)}</h3>
      <span class="zone-change">${missing ? "Belum dipantau" : `${Number(zone.latest_change_percent).toFixed(1)}% perubahan`}</span>
      ${image}
    </article>`;
  }).join("");
}

function formatTime(value) {
  return new Intl.DateTimeFormat("id-ID", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function renderHistory(events) {
  const list = document.querySelector("#history-list");
  if (!events.length) {
    list.innerHTML = '<p class="empty-history">Belum ada aktivitas. Kirim gambar atau simpan baseline untuk memulai.</p>';
    return;
  }
  list.innerHTML = events.map((event) => {
    const className = event.event_type === "perubahan" ? "alert"
      : event.event_type === "baseline" ? "baseline" : "normal";
    const symbol = event.event_type === "perubahan" ? "!" : event.event_type === "baseline" ? "B" : "✓";
    return `<article class="history-row">
      <span class="history-symbol ${className}">${symbol}</span>
      <span class="history-copy"><strong>${escapeHtml(event.message)}</strong>
        <small>${escapeHtml(event.zone_name)} · ${Number(event.change_percent).toFixed(1)}% perubahan</small></span>
      <time class="history-time">${formatTime(event.created_at)}</time>
    </article>`;
  }).join("");
}

function renderZoneOptions(zones) {
  const select = document.querySelector("#zone-select");
  const currentValue = select.value;
  select.innerHTML = zones.map((zone) =>
    `<option value="${escapeHtml(zone.id)}">Zona ${escapeHtml(zone.id)} — ${escapeHtml(zone.name)}</option>`
  ).join("");
  if (zones.some((zone) => zone.id === currentValue)) select.value = currentValue;
}

async function refreshDashboard() {
  try {
    const [dashboard, layout] = await Promise.all([
      requestJson("/api/dashboard"),
      requestJson("/api/layout"),
    ]);
    document.querySelector("#total-zones").textContent = dashboard.summary.total_zones;
    document.querySelector("#clean-zones").textContent = dashboard.summary.clean_zones;
    document.querySelector("#alert-zones").textContent = dashboard.summary.alert_zones;
    document.querySelector("#no-baseline").textContent = dashboard.summary.without_baseline;
    document.querySelector("#threshold-note").textContent =
      `Ambang perubahan: ${dashboard.threshold_percent}% dari area gambar`;
    document.querySelector("#last-updated").textContent =
      `Diperbarui ${new Intl.DateTimeFormat("id-ID", { hour: "2-digit", minute: "2-digit" }).format(new Date())}`;
    renderMap(layout, dashboard.zones);
    renderZones(dashboard.zones);
    renderHistory(dashboard.events);
    renderZoneOptions(dashboard.zones);
    const indicator = document.querySelector(".connection-indicator");
    indicator.classList.add("connected");
    document.querySelector("#connection-label").textContent = "Server terhubung";
  } catch (error) {
    const indicator = document.querySelector(".connection-indicator");
    indicator.classList.remove("connected");
    document.querySelector("#connection-label").textContent = "Server tidak terhubung";
    document.querySelector("#form-feedback").textContent = error.message;
    document.querySelector("#form-feedback").classList.add("error");
  }
}

async function uploadImage(endpoint) {
  const file = document.querySelector("#image-input").files[0];
  if (!file) throw new Error("Pilih file gambar terlebih dahulu.");
  const form = new FormData();
  form.append("image", file);
  return requestJson(endpoint, { method: "POST", body: form });
}

async function handleUpload(endpoint) {
  const feedback = document.querySelector("#form-feedback");
  const buttons = [...document.querySelectorAll(".form-actions button")];
  feedback.classList.remove("error");
  feedback.textContent = "Mengunggah dan menganalisis gambar...";
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const result = await uploadImage(endpoint);
    feedback.textContent = result.message;
    document.querySelector("#image-input").value = "";
    document.querySelector("#file-label").textContent = "Pilih gambar untuk diunggah";
    await refreshDashboard();
  } catch (error) {
    feedback.textContent = error.message;
    feedback.classList.add("error");
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

document.querySelector("#capture-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const zoneId = document.querySelector("#zone-select").value;
  void handleUpload(`/api/captures/${encodeURIComponent(zoneId)}`);
});

document.querySelector("#baseline-button").addEventListener("click", () => {
  const zoneId = document.querySelector("#zone-select").value;
  void handleUpload(`/api/zones/${encodeURIComponent(zoneId)}/baseline`);
});

document.querySelector("#image-input").addEventListener("change", (event) => {
  document.querySelector("#file-label").textContent =
    event.target.files[0]?.name || "Pilih gambar untuk diunggah";
});

document.querySelector("#refresh-button").addEventListener("click", () => {
  void refreshDashboard();
});

void refreshDashboard();
window.setInterval(() => { void refreshDashboard(); }, 15000);
