const API_HTTP = "http://127.0.0.1:8000";
const API_WS = "ws://127.0.0.1:8000/ws";

const map = L.map("map").setView([40.4168, -3.7038], 14);


L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap",
}).addTo(map);

/* Layers */
const trucksLayer = L.layerGroup().addTo(map);
const basesLayer = L.layerGroup().addTo(map);
const hydrantsLayer = L.layerGroup().addTo(map);
const incidentsLayer = L.layerGroup().addTo(map);
incidentsLayer.addTo(map);

/* Gas stations layer */
const gasStationsLayer = L.layerGroup().addTo(map);

/* State */
const truckMarkers = new Map();
const incidentMarkers = new Map();
const incidentsState = new Map();
const basesIndex = new Map();
const gasStationMarkers = new Map();
const truckLastTs = new Map();

let followTrucks = true;

/* Create incident state */
let incCreateMode = false;
let incLatLng = null;
let incPickMarker = null;

/* Constants */
const BASE_RADIUS_M = 35;
const VISUAL_SPREAD_M = 12;
const TRUCK_INC_COLLIDE_M = 8;
const TRUCK_INC_SPREAD_M = 12;

/* Topbar */
const btnInc = document.getElementById("btn-inc");
const btnClear = document.getElementById("btn-clear");
const chkFollow = document.getElementById("chk-follow");
const btnAutoIncidents = document.getElementById("btn-auto-incidents");
const btnExtremeIncident = document.getElementById("btn-extreme-incident");

/* Create incident panel */
const incPanel = document.getElementById("inc-panel");
const incClose = document.getElementById("inc-close");
const incCancel = document.getElementById("inc-cancel");
const incContinue = document.getElementById("inc-continue");
const incHint = document.getElementById("inc-hint");

const incTipo = document.getElementById("inc-tipo");
const incPrioridad = document.getElementById("inc-prioridad");
const incEstado = document.getElementById("inc-estado");
const incDesc = document.getElementById("inc-desc");

/* Incidents right panel */
const incidentsPanel = document.getElementById("incidents-panel");
const btnIncidentsToggle = document.getElementById("btn-incidents-toggle");
const btnAddIncident = document.getElementById("btn-add-incident");
const incList = document.getElementById("inc-list");
const incCount = document.getElementById("inc-count");
const incTopCount = document.getElementById("inc-top-count");

/* Resize */
const resizeHandle = document.getElementById("inc-resize-handle");
let resizing = false;

/* Info card */
const infoCard = document.getElementById("info-card");
const infoTitle = document.getElementById("info-card-title");
const infoBody = document.getElementById("info-card-body");
const infoClose = document.getElementById("info-card-close");
const btnDeleteIncident = document.getElementById("btn-delete-incident");
let currentInfo = { tipo: null, id: null };

function applyOperatorPermissions() {
  if (typeof isOperator !== "function") return;

  const operatorOnlyElements = [
    btnAutoIncidents,
    btnExtremeIncident,
    btnAddIncident,
    btnClear,
    btnDeleteIncident
  ];

  operatorOnlyElements.forEach((el) => {
    if (!el) return;

    if (!isOperator()) {
      el.style.display = "none";
    }
  });
}

/* Layer control */
L.control.layers(
  null,
  {
    "Camiones": trucksLayer,
    "Bases": basesLayer,
    "Bocas incendio": hydrantsLayer,
    "Incidencias": incidentsLayer,
    "Gasolineras": gasStationsLayer,
  },
  { collapsed: false, position: "topleft" }
).addTo(map);

/* Helpers */
function haversineM(lat1, lon1, lat2, lon2) {
  const R = 6371000;
  const toRad = (x) => (x * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

function hashString(s) {
  const str = String(s ?? "");
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function spreadAroundPoint(lat, lon, id, meters) {
  const h = hashString(id);
  const angle = (h % 360) * (Math.PI / 180);

  const dLat = (meters / 111320) * Math.cos(angle);
  const dLon = (meters / (111320 * Math.cos(lat * Math.PI / 180))) * Math.sin(angle);

  return [lat + dLat, lon + dLon];
}

function spreadAroundBase(baseLat, baseLon, camionId) {
  const h = hashString(camionId);
  const angle = (h % 360) * (Math.PI / 180);

  const dLat = (VISUAL_SPREAD_M / 111320) * Math.cos(angle);
  const dLon = (VISUAL_SPREAD_M / (111320 * Math.cos(baseLat * Math.PI / 180))) * Math.sin(angle);

  return [baseLat + dLat, baseLon + dLon];
}

function parseTimeMs(ts) {
  const s = String(ts ?? "").trim();
  if (!s) return 0;
  const n = Number(s);
  if (Number.isFinite(n)) return n;
  const d = new Date(s);
  const t = d.getTime();
  return Number.isFinite(t) ? t : 0;
}

function isSolved(estado) {
  const e = String(estado ?? "").toLowerCase().trim();
  return e === "resuelta" || e === "solucionada" || e === "cerrada" || e === "cerrado";
}

function fmtNum(n, digits) {
  const x = Number(n);
  if (Number.isNaN(x)) return "-";
  return x.toFixed(digits ?? 5);
}

function fmtFire(rem, tot) {
  const r = Number(rem);
  const t = Number(tot);

  const rr = Number.isFinite(r) ? Math.max(0, Math.round(r)) : null;
  const tt = Number.isFinite(t) ? Math.max(0, Math.round(t)) : null;

  if (rr == null) return "-";
  if (tt == null || tt <= 0) return `${rr} L de agua necesaria`;
  return `${rr} / ${tt} L de agua necesaria `;
}

function fmtWork(rem, tot) {
  const r = Number(rem);
  const t = Number(tot);

  const rr = Number.isFinite(r) ? Math.max(0, Math.round(r)) : null;
  const tt = Number.isFinite(t) ? Math.max(0, Math.round(t)) : null;

  if (rr == null) return "-";
  if (tt == null || tt <= 0) return `${rr} s`;
  return `${rr} / ${tt} s`;
}

function getIncidentProgressPercent(i) {
  const tipo = String(i?.tipo ?? "").toLowerCase().trim();

  if (tipo === "incendio") {
    const total = Number(i?.fire_total);
    const remaining = Number(i?.fire_remaining);
    if (!Number.isFinite(total) || total <= 0 || !Number.isFinite(remaining)) return null;
    return Math.max(0, Math.min(100, Math.round(((total - remaining) / total) * 100)));
  }

  const total = Number(i?.work_total);
  const remaining = Number(i?.work_remaining);
  if (!Number.isFinite(total) || total <= 0 || !Number.isFinite(remaining)) return null;
  return Math.max(0, Math.min(100, Math.round(((total - remaining) / total) * 100)));
}

function getIncidentProgressText(i) {
  const tipo = String(i?.tipo ?? "").toLowerCase().trim();

  if (tipo === "incendio") {
    return fmtFire(i?.fire_remaining, i?.fire_total);
  }

  return fmtWork(i?.work_remaining, i?.work_total);
}

function getIncidentProgressLabel(i) {
  const tipo = String(i?.tipo ?? "").toLowerCase().trim();
  return tipo === "incendio" ? "Fuego" : "Trabajo";
}

function toInt(v, fallback) {
  const n = parseInt(String(v ?? ""), 10);
  return Number.isFinite(n) ? n : (fallback ?? 0);
}

function getPriorityClass(pr) {
  const p = String(pr ?? "").toLowerCase().trim();
  if (p === "baja") return "pr-baja";
  if (p === "alta" || p === "extrema") return "pr-alta";
  return "pr-media";
}

/* auto-incidents helpers */
function setAutoIncidentsButton(enabled) {
  if (!btnAutoIncidents) return;
  btnAutoIncidents.textContent = `Auto incidencias: ${enabled ? "ON" : "OFF"}`;
  btnAutoIncidents.classList.toggle("btn-primary", !!enabled);
  btnAutoIncidents.classList.toggle("btn-ghost", !enabled);
}

async function fetchAutoIncidentsStatus() {
  const resp = await fetch(`${API_HTTP}/auto-incidents/status`, { cache: "no-store" });
  const j = await resp.json();
  if (!resp.ok || !j.ok) throw new Error("No se pudo consultar el estado");
  return j.data || {};
}

async function startAutoIncidents() {
  const resp = await fetch(`${API_HTTP}/auto-incidents/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      interval_s: 20,
      jitter_s: 8,
      max_active: 6,
    }),
  });
  const j = await resp.json();
  if (!resp.ok || !j.ok) throw new Error(j.error || "No se pudo activar");
  return j.status || {};
}

async function stopAutoIncidents() {
  const resp = await fetch(`${API_HTTP}/auto-incidents/stop`, {
    method: "POST",
  });
  const j = await resp.json();
  if (!resp.ok || !j.ok) throw new Error(j.error || "No se pudo desactivar");
  return j.status || {};
}

async function initAutoIncidentsButton() {
  if (!btnAutoIncidents) return;

  try {
    const status = await fetchAutoIncidentsStatus();
    setAutoIncidentsButton(!!status.running);
  } catch (e) {
    setAutoIncidentsButton(false);
  }

  btnAutoIncidents.addEventListener("click", async (e) => {
    if (!isOperator()) return;
    e.preventDefault();
    e.stopPropagation();

    const currentlyOn = btnAutoIncidents.textContent.includes("ON");

    btnAutoIncidents.disabled = true;
    try {
      if (currentlyOn) {
        const st = await stopAutoIncidents();
        setAutoIncidentsButton(!!st.running);
      } else {
        const st = await startAutoIncidents();
        setAutoIncidentsButton(!!st.running);
      }
    } catch (err) {
      alert("No se pudo cambiar el estado de las auto incidencias.");
    } finally {
      btnAutoIncidents.disabled = false;
    }
  });
}

/* random helpers */
function randBetween(min, max) {
  return min + Math.random() * (max - min);
}

function randomPointCentroMadrid() {
  const lat = randBetween(40.4040, 40.4245);
  const lon = randBetween(-3.7175, -3.6870);
  return { lat, lon };
}

function jitterLatLonMeters(lat, lon, meters) {
  const angle = Math.random() * 2 * Math.PI;
  const dist = Math.random() * meters;

  const dLat = (dist / 111320) * Math.cos(angle);
  const dLon = (dist / (111320 * Math.cos(lat * Math.PI / 180))) * Math.sin(angle);

  return { lat: lat + dLat, lon: lon + dLon };
}

/* CSV parser */
function splitCsvLine(line) {
  const out = [];
  let cur = "";
  let inQuotes = false;

  for (let i = 0; i < line.length; i++) {
    const ch = line[i];

    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
      continue;
    }

    if (ch === "," && !inQuotes) {
      out.push(cur);
      cur = "";
      continue;
    }

    cur += ch;
  }

  out.push(cur);
  return out;
}

function parseCSV(text) {
  const rows = [];
  const lines = text.trim().split(/\r?\n/);
  if (lines.length <= 1) return rows;

  const headers = splitCsvLine(lines[0]).map((h) => h.trim());

  for (let i = 1; i < lines.length; i++) {
    const line = lines[i];
    if (!line.trim()) continue;

    const cols = splitCsvLine(line);
    const obj = {};
    headers.forEach((h, idx) => (obj[h] = (cols[idx] ?? "").trim()));
    rows.push(obj);
  }
  return rows;
}

/* Icons */
const fireTruckIcon = L.divIcon({
  html: `<div style="font-size:18px;">🚒</div>`,
  className: "custom-icon",
  iconSize: [10, 10],
  iconAnchor: [5, 5],
});

const baseIcon = L.divIcon({
  html: `<div style="font-size:12px;">📍</div>`,
  className: "custom-icon",
  iconSize: [10, 10],
  iconAnchor: [5, 5],
});

const hydrantIcon = L.divIcon({
  html: `
    <svg width="12" height="12" viewBox="0 0 64 64">
      <path fill="#d40000" d="M32 6c-6 0-10 4-10 10v6h20v-6c0-6-4-10-10-10zm-14 16v10h28v-10H18zm4 10v20h8V32h4v20h8V32H22zm-6 20h32v6H16z"/>
      <path fill="#9b0000" d="M22 22h20v3H22z"/>
    </svg>
  `,
  className: "custom-icon",
  iconSize: [10, 10],
  iconAnchor: [5, 5],
});

const incidentIcon = L.divIcon({
  html: `<div style="font-size:13px;">🚨</div>`,
  className: "custom-icon",
  iconSize: [10, 10],
  iconAnchor: [5, 5],
});

const gasStationIcon = L.divIcon({
  html: `<div style="font-size:12px;">⛽</div>`,
  className: "custom-icon",
  iconSize: [10, 10],
  iconAnchor: [5, 5],
});

/* Incidents panel open/close + persistence */
function setIncidentsPanelCollapsed(collapsed) {
  if (!incidentsPanel) return;
  incidentsPanel.classList.toggle("collapsed", !!collapsed);
  try {
    localStorage.setItem("incidents_panel_collapsed", collapsed ? "1" : "0");
  } catch (e) { }
}

function toggleIncidentsPanel() {
  if (!incidentsPanel) return;
  setIncidentsPanelCollapsed(!incidentsPanel.classList.contains("collapsed"));
}

let initialCollapsed = false;
try {
  initialCollapsed = localStorage.getItem("incidents_panel_collapsed") === "1";
} catch (e) { }
setIncidentsPanelCollapsed(initialCollapsed);

if (btnIncidentsToggle) {
  btnIncidentsToggle.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    toggleIncidentsPanel();
  });
}

/* Resizable width + persistence */
function setIncPanelWidth(px) {
  const clamped = Math.max(260, Math.min(620, px));
  document.documentElement.style.setProperty("--inc-panel-w", `${clamped}px`);
  try {
    localStorage.setItem("inc_panel_w", String(clamped));
  } catch (e) { }
}

try {
  const savedW = parseInt(localStorage.getItem("inc_panel_w") || "", 10);
  if (Number.isFinite(savedW)) setIncPanelWidth(savedW);
} catch (e) { }

if (resizeHandle) {
  resizeHandle.addEventListener("mousedown", (e) => {
    e.preventDefault();
    resizing = true;
    document.body.style.userSelect = "none";
  });

  window.addEventListener("mousemove", (e) => {
    if (!resizing) return;
    const newW = window.innerWidth - e.clientX;
    setIncPanelWidth(newW);
  });

  window.addEventListener("mouseup", () => {
    if (!resizing) return;
    resizing = false;
    document.body.style.userSelect = "";
  });
}

/* Info card */
function cerrarInfoCard() {
  if (!infoCard) return;
  infoCard.classList.add("hidden");
}

function setHeaderTipo(tipo) {
  currentInfo = { tipo: tipo, id: null };

  if (btnDeleteIncident) btnDeleteIncident.style.display = "none";

  const header = infoCard.querySelector(".info-card-header");
  header.classList.remove("tipo-camion", "tipo-base", "tipo-boca", "tipo-incidencia", "tipo-gasolinera");

  if (tipo === "camion") {
    header.classList.add("tipo-camion");
    infoTitle.textContent = "Camión";
  } else if (tipo === "base") {
    header.classList.add("tipo-base");
    infoTitle.textContent = "Base";
  } else if (tipo === "boca") {
    header.classList.add("tipo-boca");
    infoTitle.textContent = "Boca de incendios";
  } else if (tipo === "incidencia") {
    header.classList.add("tipo-incidencia");
    infoTitle.textContent = "Incidencia";
  } else if (tipo === "gasolinera") {
    header.classList.add("tipo-gasolinera");
    infoTitle.textContent = "Gasolinera";
  } else {
    infoTitle.textContent = "Info";
  }
}

function pillHtml(tipo, datos) {
  if (tipo === "camion") {
    const estado = String(datos?.estado_vehiculo ?? "libre").toLowerCase().trim();
    const ocupado = estado === "ocupado";
    const estadoTxt = ocupado ? "Ocupado" : "Libre";
    const estadoClass = ocupado ? "estado-ocupado" : "estado-libre";

    return `
      <div class="pill-row">
        <div class="pill tipo-camion">Camión</div>
        <div class="pill-estado ${estadoClass}">${estadoTxt}</div>
      </div>
    `;
  }

  if (tipo === "base") return `<div class="pill tipo-base">Base</div>`;
  if (tipo === "boca") return `<div class="pill tipo-boca">Hidrante</div>`;
  if (tipo === "incidencia") return `<div class="pill tipo-incidencia">Incidencia</div>`;
  if (tipo === "gasolinera") return `<div class="pill tipo-gasolinera">Gasolinera</div>`;
  return "";
}

function mostrarInfoCard(tipo, datos) {
  setHeaderTipo(tipo);

  let html = pillHtml(tipo, datos);

  if (tipo === "camion") {
    const estado = String(datos.estado_vehiculo ?? "libre").toLowerCase().trim();
    const estadoTxt =
      estado === "ocupado" ? "Ocupado" :
      estado === "libre" ? "Libre" :
      (datos.estado_vehiculo ?? "-");

    html += `
      <div class="kv">
        <p><strong>ID:</strong> ${datos.camion_id ?? "-"}</p>
        <p><strong>Tipo:</strong> ${datos.tipo_camion ?? "-"}</p>
        <p><strong>Estado:</strong> ${estadoTxt}</p>
        <p><strong>Base:</strong> ${datos.base_id ?? "-"}</p>
        <p><strong>Agua:</strong> ${datos.agua_pct ?? "-"} L</p>
        <p><strong>Combustible:</strong> ${datos.combustible_pct ?? "-"}%</p>
        <p><strong>Velocidad:</strong> ${datos.velocidad_kmh ?? "-"} km/h</p>
        <p><strong>Timestamp:</strong> ${datos.timestamp ?? "-"}</p>
        <p><strong>Coordenadas:</strong> ${fmtNum(datos.lat)}, ${fmtNum(datos.lon)}</p>
      </div>
    `;
    currentInfo.tipo = "camion";
    currentInfo.id = String(datos.camion_id ?? "").trim();
  }

  if (tipo === "base") {
    const cap = Number.isFinite(Number(datos.capacidad_camiones))
      ? Number(datos.capacidad_camiones)
      : toInt(datos.capacidad_camiones, 0);

    const occ = Number.isFinite(Number(datos.ocupacion_camiones))
      ? Number(datos.ocupacion_camiones)
      : toInt(datos.ocupacion_camiones, 0);

    const libres = Number.isFinite(Number(datos.camiones_disponibles))
      ? Number(datos.camiones_disponibles)
      : Math.max(0, cap - occ);

    const pct = cap > 0 ? Math.round((occ / cap) * 100) : 0;

    html += `
      <div class="kv">
        <p><strong>ID:</strong> ${datos.base_id ?? "-"}</p>
        <p><strong>Capacidad camiones:</strong> ${cap}</p>
        <p><strong>Ocupación:</strong> ${occ}/${cap} (${pct}%)</p>
        <p><strong>Disponibles:</strong> ${libres}</p>
        <p><strong>Coordenadas:</strong> ${fmtNum(datos.lat)}, ${fmtNum(datos.lon)}</p>
      </div>
    `;
  }

  if (tipo === "boca") {
    html += `
      <div class="kv">
        <p><strong>ID:</strong> ${datos.hidrante_id ?? "-"}</p>
        <p><strong>Caudal:</strong> ${datos.caudal_l_min ?? "-"} L/min</p>
        <p><strong>Coordenadas:</strong> ${fmtNum(datos.lat)}, ${fmtNum(datos.lon)}</p>
      </div>
    `;
  }

  if (tipo === "incidencia") {
    const progressLabel = getIncidentProgressLabel(datos);
    const progressText = getIncidentProgressText(datos);
    const progressPct = getIncidentProgressPercent(datos);
    const extreme = isExtremeIncident(datos);

    html += `
      <div class="kv">
        <p><strong>ID:</strong> ${datos.incidencia_id ?? "-"}</p>
        <p><strong>Tipo:</strong> ${datos.tipo ?? "-"}</p>
        <p><strong>Prioridad:</strong> ${getIncidentPriorityLabel(datos)}</p>
        <p><strong>Estado:</strong> ${datos.estado ?? "-"}</p>
        <p><strong>Descripción:</strong> ${datos.descripcion ?? "-"}</p>
        <p><strong>Timestamp:</strong> ${datos.timestamp ?? "-"}</p>
        <p><strong>Coordenadas:</strong> ${fmtNum(datos.lat)}, ${fmtNum(datos.lon)}</p>
        <p><strong>${progressLabel}:</strong> ${progressText}</p>
        ${extreme ? `<p><strong>Trabajo:</strong> ${fmtWork(datos.work_remaining, datos.work_total)}</p>` : ""}
        <p><strong>Progreso:</strong> ${progressPct == null ? "-" : `${progressPct}%`}</p>
      </div>
    `;

    currentInfo.tipo = "incidencia";
    currentInfo.id = String(datos.incidencia_id ?? "").trim();

    if (btnDeleteIncident && currentInfo.id) {
      btnDeleteIncident.style.display = "block";
    }
  }

  if (tipo === "gasolinera") {
    html += `
      <div class="kv">
        <p><strong>ID:</strong> ${datos.gasolinera_id ?? "-"}</p>
        <p><strong>Nombre:</strong> ${datos.nombre ?? "-"}</p>
        <p><strong>Coordenadas:</strong> ${fmtNum(datos.lat)}, ${fmtNum(datos.lon)}</p>
      </div>
    `;
  }

  infoBody.innerHTML = html;
  infoCard.classList.remove("hidden");
}

function refreshOpenInfoCard() {
  if (!infoCard || infoCard.classList.contains("hidden")) return;
  if (!currentInfo.tipo || !currentInfo.id) return;

  if (currentInfo.tipo === "incidencia") {
    const data = incidentsState.get(currentInfo.id);
    if (!data) return;

    mostrarInfoCard("incidencia", data);
    return;
  }

  if (currentInfo.tipo === "camion") {
    const marker = truckMarkers.get(currentInfo.id);
    if (!marker || !marker._infoData) return;

    mostrarInfoCard("camion", marker._infoData);
    return;
  }
}

if (infoClose) infoClose.addEventListener("click", (e) => {
  e.preventDefault();
  e.stopPropagation();
  cerrarInfoCard();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") cerrarInfoCard();
});

/* Follow checkbox */
if (chkFollow) {
  chkFollow.addEventListener("change", () => {
    followTrucks = chkFollow.checked;
  });
}

/* Create panel helpers */
function openCreatePanel() {
  incCreateMode = true;
  incLatLng = null;

  if (incPickMarker) {
    try { incidentsLayer.removeLayer(incPickMarker); } catch (e) { }
    incPickMarker = null;
  }

  if (incHint) incHint.textContent = "Haz click en el mapa para elegir la ubicación.";
  map.getContainer().style.cursor = "crosshair";
  incPanel.classList.remove("hidden");
}

function closeCreatePanel() {
  incCreateMode = false;
  incLatLng = null;

  if (incPickMarker) {
    try { incidentsLayer.removeLayer(incPickMarker); } catch (e) { }
    incPickMarker = null;
  }

  map.getContainer().style.cursor = "";
  incPanel.classList.add("hidden");
}

/* Open create panel */
if (btnInc) btnInc.addEventListener("click", (e) => {
  e.preventDefault();
  e.stopPropagation();
  openCreatePanel();
});

if (btnAddIncident) btnAddIncident.addEventListener("click", (e) => {
  if (!isOperator()) return;
  e.preventDefault();
  e.stopPropagation();
  setIncidentsPanelCollapsed(false);
  openCreatePanel();
});

if (incClose) incClose.addEventListener("click", (e) => {
  e.preventDefault();
  e.stopPropagation();
  closeCreatePanel();
});

if (incCancel) incCancel.addEventListener("click", (e) => {
  e.preventDefault();
  e.stopPropagation();
  closeCreatePanel();
});

/* Pick location on map - immediate */
map.on("click", (e) => {
  if (!incCreateMode) return;

  incLatLng = e.latlng;

  requestAnimationFrame(() => {
    if (incPickMarker) {
      try { incidentsLayer.removeLayer(incPickMarker); } catch (err) { }
      incPickMarker = null;
    }
    incPickMarker = L.marker([incLatLng.lat, incLatLng.lng], { icon: incidentIcon }).addTo(incidentsLayer);
  });

  if (incHint) incHint.textContent = "Ubicación seleccionada. Pulsa Continuar para crear la incidencia.";
});

/* Create incident submit */
if (incContinue) {
  incContinue.addEventListener("click", async (e) => {
    e.preventDefault();
    e.stopPropagation();

    if (!incLatLng) {
      alert("Selecciona una ubicación en el mapa.");
      return;
    }

    const payload = {
      tipo: incTipo?.value ?? "incendio",
      prioridad: incPrioridad?.value ?? "media",
      estado: "abierta",
      descripcion: incDesc?.value ?? "",
      lat: incLatLng.lat,
      lon: incLatLng.lng,
      source: "ui",
      timestamp: new Date().toISOString().slice(0, 19).replace("T", " "),
    };

    try {
      const r = await fetch(`${API_HTTP}/incidents`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const j = await r.json();
      if (!r.ok || !j.ok) {
        alert(j.error || "Error creando incidencia");
        return;
      }

      if (incPickMarker) {
        try { incidentsLayer.removeLayer(incPickMarker); } catch (err) { }
        incPickMarker = null;
      }

      upsertIncidentRow(j.data);
      renderIncidentsPanel();

      map.setView([payload.lat, payload.lon], Math.max(map.getZoom(), 16));
      closeCreatePanel();
      setIncidentsPanelCollapsed(false);
    } catch (err) {
      alert("Error de red creando incidencia");
    }
  });
}

/* Render incidents list */
function renderIncidentsPanel() {
  if (!incList || !incCount) return;

  const all = Array.from(incidentsState.values())
    .filter((i) => !isSolved(i.estado))
    .sort((a, b) => parseTimeMs(b.timestamp) - parseTimeMs(a.timestamp));

  incCount.textContent = String(all.length);
  if (incTopCount) incTopCount.textContent = String(all.length);

  if (all.length === 0) {
    incList.innerHTML = `<div class="inc-empty">No hay incidencias activas.</div>`;
    return;
  }

  incList.innerHTML = all.map((i) => {
    const ts = i.timestamp ?? "-";
    const tipo = i.tipo ?? "-";
    const pr = getIncidentPriorityLabel(i);
    const est = i.estado ?? "-";
    const desc = i.descripcion ?? "-";
    const progressLabel = getIncidentProgressLabel(i);
    const progressText = getIncidentProgressText(i);
    const progressPct = getIncidentProgressPercent(i);
    const elapsedText = formatDuration(getIncidentElapsedSeconds(i));

    return `
      <div class="inc-item" data-id="${i.incidencia_id}">
        <div class="inc-top">
          <div class="inc-title-row">ID ${i.incidencia_id}</div>
          <div class="inc-pill ${getPriorityClass(pr)}">${pr}</div>
        </div>
        <div class="inc-meta">
          <div><strong>Tipo:</strong> ${tipo}</div>
          <div><strong>Estado:</strong> ${est}</div>
          <div><strong>${progressLabel}:</strong> ${progressText}</div>
          ${isExtremeIncident(i) ? `<div><strong>Trabajo:</strong> ${fmtWork(i.work_remaining, i.work_total)}</div>` : ""}
          <div><strong>Progreso:</strong> ${progressPct == null ? "-" : `${progressPct}%`}</div>
          <div><strong>Tiempo:</strong> ${elapsedText}</div>
          <div><strong>Hora:</strong> ${ts}</div>
          <div><strong>Descripción:</strong> ${desc}</div>
        </div>
      </div>
    `;
  }).join("");

  incList.querySelectorAll(".inc-item").forEach((el) => {
    el.addEventListener("click", () => {
      const id = el.getAttribute("data-id");
      const data = incidentsState.get(id);
      const marker = incidentMarkers.get(id);

      if (data) mostrarInfoCard("incidencia", data);
      if (marker) map.setView(marker.getLatLng(), Math.max(map.getZoom(), 16));
    });
  });
}

/* Incidents upsert */
function upsertIncidentRow(i) {
  const lat = parseFloat(String(i.lat ?? "").replace(",", "."));
  const lon = parseFloat(String(i.lon ?? "").replace(",", "."));

  const id = String(i.incidencia_id ?? "").trim();
  if (!id) return;
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;

  const data = {
    incidencia_id: id,
    tipo: i.tipo,
    prioridad: i.prioridad,
    estado: i.estado,
    descripcion: i.descripcion,
    timestamp: i.timestamp ?? i.ts ?? "-",
    lat: lat,
    lon: lon,
    source: i.source ?? null,
    assigned_camion_id: i.assigned_camion_id ?? null,
    eta_s: i.eta_s ?? null,
    assigned_ts: i.assigned_ts ?? null,
    fire_total: i.fire_total ?? null,
    fire_remaining: i.fire_remaining ?? null,
    work_total: i.work_total ?? null,
    work_remaining: i.work_remaining ?? null,
    created_at: i.created_at ?? i.timestamp ?? i.ts ?? null,
    resolved_at: i.resolved_at ?? null,
    resolution_seconds: i.resolution_seconds ?? null,
  };

  if (isSolved(data.estado)) {
    incidentsState.delete(id);

    const mk = incidentMarkers.get(id);
    if (mk) {
      incidentsLayer.removeLayer(mk);
      incidentMarkers.delete(id);
    }

    if (currentInfo.tipo === "incidencia" && currentInfo.id === id) {
      cerrarInfoCard();
    }

    return;
  }

  incidentsState.set(id, data);

  if (!incidentMarkers.has(id)) {
    const marker = L.marker([lat, lon], { icon: incidentIcon }).addTo(incidentsLayer);
    marker._infoData = data;

    marker.on("click", (ev) => {
      L.DomEvent.stopPropagation(ev);
      mostrarInfoCard("incidencia", marker._infoData);
    });

    incidentMarkers.set(id, marker);
  } else {
    const marker = incidentMarkers.get(id);
    marker.setLatLng([lat, lon]);
    marker._infoData = data;
  }

  refreshOpenInfoCard();
  refreshAllTruckPositions();
}

/* Remove incident from UI (no backend) */
function removeIncidentFromUI(incidenciaId) {
  const id = String(incidenciaId ?? "").trim();
  if (!id) return;

  incidentsState.delete(id);

  const mk = incidentMarkers.get(id);
  if (mk) {
    incidentsLayer.removeLayer(mk);
    incidentMarkers.delete(id);
  }

  renderIncidentsPanel();
  refreshAllTruckPositions();

  if (currentInfo.tipo === "incidencia" && currentInfo.id === id) {
    cerrarInfoCard();
  }
}

/* Delete incident button */
if (btnDeleteIncident) {
  btnDeleteIncident.addEventListener("click", async (e) => {
    if (!isOperator()) return;
    e.preventDefault();
    e.stopPropagation();

    if (currentInfo.tipo !== "incidencia" || !currentInfo.id) return;

    const ok = confirm(`Eliminar la incidencia ${currentInfo.id}?`);
    if (!ok) return;

    try {
      const resp = await fetch(`${API_HTTP}/incidents/${encodeURIComponent(currentInfo.id)}`, {
        method: "DELETE",
      });

      const j = await resp.json().catch(() => ({}));

      if (!resp.ok || !j.ok) {
        alert(`No se pudo eliminar: ${j.detail ?? j.error ?? resp.status}`);
        return;
      }

      removeIncidentFromUI(currentInfo.id);
    } catch (err) {
      alert("Error de red eliminando incidencia");
    }
  });
}

/* Compute truck visual position */
function computeTruckVisualLatLon(rawLat, rawLon, camionId, baseId) {
  let showLat = rawLat;
  let showLon = rawLon;

  if (baseId && basesIndex.has(baseId)) {
    const b = basesIndex.get(baseId);
    const distBase = haversineM(rawLat, rawLon, b.lat, b.lon);
    if (distBase <= BASE_RADIUS_M) {
      const p = spreadAroundBase(b.lat, b.lon, camionId);
      showLat = p[0];
      showLon = p[1];
    }
  }

  for (const inc of incidentsState.values()) {
    const d = haversineM(rawLat, rawLon, inc.lat, inc.lon);
    if (d <= TRUCK_INC_COLLIDE_M) {
      const p = spreadAroundPoint(rawLat, rawLon, camionId, TRUCK_INC_SPREAD_M);
      showLat = p[0];
      showLon = p[1];
      break;
    }
  }

  return [showLat, showLon];
}

/* Upsert truck */
function upsertTruck(d) {
  const id = d.camion_id;
  if (!id) return;

  const ts = d.timestamp ?? d.ts ?? "-";

  const rawLat = parseFloat(d.lat);
  const rawLon = parseFloat(d.lon);
  if (!Number.isFinite(rawLat) || !Number.isFinite(rawLon)) return;

  const baseId = String(d.base_id ?? "").trim();

  const p = computeTruckVisualLatLon(rawLat, rawLon, id, baseId);
  const showLat = p[0];
  const showLon = p[1];

  const datos = {
    camion_id: id,
    tipo_camion: d.tipo_camion ?? "-",
    estado_vehiculo: d.estado_vehiculo ?? "libre",
    base_id: baseId || "-",
    lat: rawLat,
    lon: rawLon,
    agua_pct: d.agua_pct ?? "-",
    velocidad_kmh: d.velocidad_kmh ?? "-",
    combustible_pct: d.combustible_pct ?? "-",
    timestamp: ts,
    assigned_camion_id: d.assigned_camion_id ?? null,
    eta_s: d.eta_s ?? null,
  };

  let marker = truckMarkers.get(id);
  if (!marker) {
    marker = L.marker([showLat, showLon], { icon: fireTruckIcon }).addTo(trucksLayer);
    marker._infoData = datos;

    marker.on("click", (ev) => {
      L.DomEvent.stopPropagation(ev);
      mostrarInfoCard("camion", marker._infoData);
    });

    truckMarkers.set(id, marker);
  } else {
    marker.setLatLng([showLat, showLon]);
    marker._infoData = datos;
  }

  refreshOpenInfoCard();
}

function refreshAllTruckPositions() {
  for (const [id, marker] of truckMarkers.entries()) {
    const data = marker._infoData;
    if (!data) continue;

    const rawLat = parseFloat(data.lat);
    const rawLon = parseFloat(data.lon);
    if (!Number.isFinite(rawLat) || !Number.isFinite(rawLon)) continue;

    const baseId = String(data.base_id ?? "").trim();
    const p = computeTruckVisualLatLon(rawLat, rawLon, id, baseId);
    marker.setLatLng([p[0], p[1]]);
  }
}

/* Reset trucks to their base position (no deletion) */
function resetTrucksToBases() {
  for (const [id, marker] of truckMarkers.entries()) {
    const data = marker._infoData;
    if (!data) continue;

    const baseId = String(data.base_id ?? "").trim();
    if (!baseId || !basesIndex.has(baseId)) continue;

    const b = basesIndex.get(baseId);
    const p = spreadAroundBase(b.lat, b.lon, id);

    marker.setLatLng([p[0], p[1]]);
  }
}

/* Bases */
async function loadBases() {
  basesLayer.clearLayers();
  basesIndex.clear();

  const text = await fetch("data/bases.csv", { cache: "no-store" }).then((r) => r.text());
  const bases = parseCSV(text);

  const stateJson = await fetch(`${API_HTTP}/state`, { cache: "no-store" }).then((r) => r.json());
  const trucks = stateJson.data || [];

  for (const b of bases) {
    const baseId = String(b.base_id ?? "").trim();
    const lat = parseFloat(b.lat);
    const lon = parseFloat(b.lon);
    const capacidad = Math.max(1, toInt(b.capacidad, 2));

    if (!baseId || !Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    basesIndex.set(baseId, { lat, lon, capacidad });
  }

  const insideCount = new Map();
  for (const t of trucks) {
    const baseId = String(t.base_id ?? "").trim();
    if (!baseId || !basesIndex.has(baseId)) continue;

    const b = basesIndex.get(baseId);
    const lat = parseFloat(t.lat);
    const lon = parseFloat(t.lon);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;

    const dist = haversineM(lat, lon, b.lat, b.lon);
    if (dist <= BASE_RADIUS_M) {
      insideCount.set(baseId, (insideCount.get(baseId) || 0) + 1);
    }
  }

  basesIndex.forEach((b, baseId) => {
    const capacidad = b.capacidad;
    const ocupacion = insideCount.get(baseId) || 0;
    const disponibles = Math.max(0, capacidad - ocupacion);

    const marker = L.marker([b.lat, b.lon], { icon: baseIcon }).addTo(basesLayer);
    marker._infoData = {
      base_id: baseId,
      capacidad_camiones: capacidad,
      ocupacion_camiones: ocupacion,
      camiones_disponibles: disponibles,
      lat: b.lat,
      lon: b.lon,
    };

    marker.on("click", (ev) => {
      L.DomEvent.stopPropagation(ev);
      mostrarInfoCard("base", marker._infoData);
    });
  });
}

/* Hydrants */
async function loadHydrants() {
  hydrantsLayer.clearLayers();

  const text = await fetch("data/hidrantes.csv", { cache: "no-store" }).then((r) => r.text());
  const rows = parseCSV(text);

  rows.forEach((h) => {
    const lat = parseFloat(h.lat);
    const lon = parseFloat(h.lon);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;

    const marker = L.marker([lat, lon], { icon: hydrantIcon }).addTo(hydrantsLayer);
    marker._infoData = {
      hidrante_id: h.hidrante_id,
      caudal_l_min: h.caudal_l_min,
      lat: lat,
      lon: lon,
    };

    marker.on("click", (ev) => {
      L.DomEvent.stopPropagation(ev);
      mostrarInfoCard("boca", marker._infoData);
    });
  });
}

/* Gas stations */
async function loadGasStations() {
  gasStationsLayer.clearLayers();
  gasStationMarkers.clear();

  const text = await fetch("data/gasolineras.csv", { cache: "no-store" }).then((r) => r.text());
  const rows = parseCSV(text);

  rows.forEach((g) => {
    const id = String(g.gasolinera_id ?? "").trim();
    const nombre = String(g.nombre ?? "").trim();

    const lat = parseFloat(String(g.lat ?? "").replace(",", "."));
    const lon = parseFloat(String(g.lon ?? "").replace(",", "."));

    if (!id) return;
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;

    const marker = L.marker([lat, lon], { icon: gasStationIcon }).addTo(gasStationsLayer);
    const data = {
      gasolinera_id: id,
      nombre: nombre || "-",
      lat: lat,
      lon: lon,
    };
    marker._infoData = data;

    marker.on("click", (ev) => {
      L.DomEvent.stopPropagation(ev);
      mostrarInfoCard("gasolinera", marker._infoData);
    });

    gasStationMarkers.set(id, marker);
  });
}

/* Incidents load polling */
async function loadIncidentsOnce() {
  try {
    const resp = await fetch(`${API_HTTP}/incidents?active_only=true&limit=500`, { cache: "no-store" });
    const j = await resp.json();
    if (!resp.ok || !j.ok) return;

    const rows = j.data || [];
    rows.forEach(upsertIncidentRow);
    renderIncidentsPanel();
  } catch (e) { }
}

function startIncidentsPolling(intervalMs) {
  loadIncidentsOnce();
  setInterval(loadIncidentsOnce, intervalMs);
}

/* Trucks snapshot */
async function loadTrucksSnapshot() {
  const j = await fetch(`${API_HTTP}/state`, { cache: "no-store" }).then((r) => r.json());
  (j.data || []).forEach(upsertTruck);
}

function showResourceAlert(alertMsg) {
  const issues = alertMsg.issues || {};
  const fuel = issues.fuel || {};
  const water = issues.water || {};
  const sug = alertMsg.suggestions || {};

  const parts = [];
  parts.push(`<div class="kv"><b>Alerta de recursos</b></div>`);
  parts.push(`<div class="kv">Camión: <b>${alertMsg.camion_id}</b></div>`);
  if (alertMsg.incidencia_id) parts.push(`<div class="kv">Incidencia: <b>${alertMsg.incidencia_id}</b></div>`);

  if (fuel.ok === false) {
    parts.push(
      `<div class="kv"><b>Combustible insuficiente</b> (tiene ${fmtNum(fuel.fuel_pct, 0)}%, necesita ${fmtNum(fuel.need_pct, 1)}% para ${fmtNum(fuel.distance_km, 2)} km)</div>`
    );
  }
  if (water.ok === false) {
    parts.push(
      `<div class="kv"><b>Agua insuficiente</b> (tiene ${fmtNum(water.water_now_l, 0)} L, necesita ${fmtNum(water.water_need_l, 0)} L)</div>`
    );
  }

  const btnRow = document.createElement("div");
  btnRow.style.display = "flex";
  btnRow.style.gap = "8px";
  btnRow.style.marginTop = "10px";

  const btnHyd = document.createElement("button");
  btnHyd.className = "btn-primary";
  btnHyd.type = "button";
  btnHyd.textContent = "Boca más cercana";
  btnHyd.onclick = () => {
    const h = sug.nearest_hydrant;
    if (!h || !h.lat || !h.lon) return alert("No hay hidrantes cargados");
    const ll = [Number(h.lat), Number(h.lon)];
    map.setView(ll, 17);
    L.circleMarker(ll, { radius: 10 })
      .addTo(map)
      .bindPopup(`Boca ${h.hidrante_id} (${Math.round(Number(h.dist_m || 0))} m)`)
      .openPopup();
  };

  const btnBase = document.createElement("button");
  btnBase.className = "btn-ghost";
  btnBase.type = "button";
  btnBase.textContent = "Volver a base";
  btnBase.onclick = () => {
    const b = sug.return_base || {};
    if (!b.lat || !b.lon) return alert("Base no disponible");
    map.setView([Number(b.lat), Number(b.lon)], 16);
  };

  const btnChange = document.createElement("button");
  btnChange.className = "btn-ghost";
  btnChange.type = "button";
  btnChange.textContent = "Cambiar de unidad";
  btnChange.onclick = () => {
    alert("Sugerencia: reasignar otra unidad libre mas cercana (no implementado en esta POC)");
  };

  btnRow.appendChild(btnHyd);
  btnRow.appendChild(btnBase);
  btnRow.appendChild(btnChange);

  infoTitle.textContent = "Recomendación";
  infoBody.innerHTML = parts.join("");
  infoBody.appendChild(btnRow);
  infoCard.classList.remove("hidden");
}

/* Clear button behavior */
if (btnClear) {
  btnClear.addEventListener("click", async (e) => {
    if (!isOperator()) return;
    e.preventDefault();
    e.stopPropagation();

    const ids = Array.from(incidentsState.keys());
    if (ids.length === 0) return;

    const ok = confirm(`Eliminar ${ids.length} incidencias?`);
    if (!ok) return;

    try {
      const results = await Promise.allSettled(
        ids.map((id) =>
          fetch(`${API_HTTP}/incidents/${encodeURIComponent(id)}`, { method: "DELETE" })
            .then(async (r) => {
              const j = await r.json().catch(() => ({}));
              if (!r.ok || !j.ok) throw new Error(j.detail ?? j.error ?? String(r.status));
              return true;
            })
        )
      );

      let failed = 0;
      results.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          removeIncidentFromUI(ids[idx]);
        } else {
          failed += 1;
        }
      });

      if (incPickMarker) {
        try { incidentsLayer.removeLayer(incPickMarker); } catch (err) { }
        incPickMarker = null;
      }

      cerrarInfoCard();
      renderIncidentsPanel();

      if (failed > 0) {
        alert(`Se han podido eliminar ${ids.length - failed} incidencias. ${failed} fallaron (se mantienen).`);
      }
    } catch (err) {
      alert("Error eliminando incidencias");
    }
  });
}

/* Close info card on map click if not creating */
map.on("click", () => {
  if (!incCreateMode) cerrarInfoCard();
});

/* Extreme incident creator */
async function createExtremeIncident() {
  const center = randomPointCentroMadrid();

  const payload = {
    tipo: "incendio",
    prioridad: "alta",
    estado: "abierta",
    descripcion: "¡ATAQUE DE LA SOMBRA!: La sombra ha realizado un ataque terrorista.",
    lat: center.lat,
    lon: center.lon,
    source: "ui_extreme",
    timestamp: new Date().toISOString().slice(0, 19).replace("T", " "),
  };

  try {
    const r = await fetch(`${API_HTTP}/incidents`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.ok) {
      throw new Error(j.error || j.detail || "Error creando incidencia extrema");
    }

    upsertIncidentRow(j.data);
    renderIncidentsPanel();
    refreshAllTruckPositions();
    setIncidentsPanelCollapsed(false);

    map.setView([center.lat, center.lon], Math.max(map.getZoom(), 16));
  } catch (err) {
    alert("Error creando incidencia extrema");
  }
}

/* Hook button */
if (btnExtremeIncident) {
  btnExtremeIncident.addEventListener("click", async (e) => {
    if (!isOperator()) return;
    e.preventDefault();
    e.stopPropagation();

    const ok = confirm("Esto creara una unica incidencia extrema de incendio en un punto aleatorio del centro de Madrid. Continuar?");
    if (!ok) return;

    await createExtremeIncident();
  });
}

/* WebSocket */
function connectWS() {
  const ws = new WebSocket(API_WS);

  const pingTimer = setInterval(() => {
    if (ws.readyState === WebSocket.OPEN) ws.send("ping");
  }, 20000);

  ws.onclose = () => {
    clearInterval(pingTimer);
    setTimeout(connectWS, 1000);
  };

  ws.onerror = () => {
    try { ws.close(); } catch (e) { }
  };

  ws.onmessage = (event) => {
    try {
      const msg = JSON.parse(event.data);

      if (msg.type === "snapshot") (msg.data || []).forEach(upsertTruck);
      if (msg.type === "telemetry") upsertTruck(msg.data);

      if (msg.type === "incidents_snapshot") {
        (msg.data || []).forEach(upsertIncidentRow);
        renderIncidentsPanel();
        refreshAllTruckPositions();
      }

      if (msg.type === "incident" || msg.type === "incident_assigned") {
        upsertIncidentRow(msg.data);
        renderIncidentsPanel();
        refreshAllTruckPositions();
      }

      if (msg.type === "incident_deleted" && msg.data) {
        removeIncidentFromUI(msg.data.incidencia_id);
      }

      if (msg.type === "resource_alert" && msg.camion_id) {
        showResourceAlert(msg);
      }
    } catch (e) { }
  };
}

/* Create panel open/close */
if (btnInc) {
  btnInc.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    openCreatePanel();
  });
}

if (btnAddIncident) {
  btnAddIncident.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIncidentsPanelCollapsed(false);
    openCreatePanel();
  });
}

if (incClose) {
  incClose.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    closeCreatePanel();
  });
}

if (incCancel) {
  incCancel.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    closeCreatePanel();
  });
}

/* Init */
(async function init() {
  restoreMapUiState();
  
  await loadBases();
  await loadHydrants();
  await loadGasStations();
  await loadTrucksSnapshot();
  await loadIncidentsOnce();

  connectWS();
  await initAutoIncidentsButton();

  setInterval(loadBases, 15000);
  setInterval(() => {
  if (incidentsState.size > 0) {
    renderIncidentsPanel();
    refreshOpenInfoCard();
  }
}, 1000);
  setTimeout(() => map.invalidateSize(true), 0);

  renderIncidentsPanel();
  
})();



function goDashboard() {
    saveMapUiState();
    window.location.href = "dashboard.html";
}

function goSecurity() {
  window.location.href = "security.html";
}

function saveMapUiState() {
    try {

        const center = map.getCenter();

        const state = {
            lat: center.lat,
            lng: center.lng,
            zoom: map.getZoom()
        };

        localStorage.setItem("map_state", JSON.stringify(state));

    } catch (e) {}
}

function restoreMapUiState() {

    try {

        const saved = localStorage.getItem("map_state");
        if (!saved) return;

        const state = JSON.parse(saved);

        map.setView(
            [state.lat, state.lng],
            state.zoom
        );

    } catch (e) {}

}

function isExtremeIncident(i) {
  return String(i?.source ?? "").toLowerCase().trim() === "ui_extreme";
}

function getIncidentPriorityLabel(i) {
  return isExtremeIncident(i) ? "extrema" : (i?.prioridad ?? "-");
}

function formatDuration(totalSeconds) {
  const s = Math.max(0, Math.floor(Number(totalSeconds) || 0));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const seconds = s % 60;

  return [
    String(hours).padStart(2, "0"),
    String(minutes).padStart(2, "0"),
    String(seconds).padStart(2, "0"),
  ].join(":");
}

function getIncidentElapsedSeconds(incident) {
  if (!incident) return 0;

  if (incident.resolution_seconds != null && incident.resolution_seconds !== "") {
    return Math.max(0, Math.floor(Number(incident.resolution_seconds) || 0));
  }

  const createdRaw = incident.created_at ?? incident.timestamp ?? incident.ts ?? null;
  if (!createdRaw) return 0;

  const createdMs = new Date(createdRaw).getTime();
  if (!Number.isFinite(createdMs)) return 0;

  if (isSolved(incident.estado) && incident.resolved_at) {
    const resolvedMs = new Date(incident.resolved_at).getTime();
    if (Number.isFinite(resolvedMs)) {
      return Math.max(0, Math.floor((resolvedMs - createdMs) / 1000));
    }
  }

  return Math.max(0, Math.floor((Date.now() - createdMs) / 1000));
  
  function applyOperatorPermissions() {
    if (typeof isOperator !== "function") return;

    const operatorOnlyIds = [
      "btn-auto-incidents",
      "btn-extreme-incident",
      "btn-add-incident",
      "btn-clear",
      "btn-delete-incident"
    ];

    operatorOnlyIds.forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;

      if (!isOperator()) {
        el.style.display = "none";
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    applyOperatorPermissions();
  });
  
}