const API_HTTP = "http://127.0.0.1:8010";
const API_WS_KAFKA = "ws://127.0.0.1:8010/ws/kafka";
const ARUBA_CENTER = [12.5211, -69.9683];

const map = L.map("map").setView(ARUBA_CENTER, 12);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap",
}).addTo(map);

const eventsLayer = L.layerGroup().addTo(map);
const weatherLayer = L.layerGroup().addTo(map);
const poiLayer = L.layerGroup().addTo(map);
const vehiclesLayer = L.layerGroup().addTo(map);

L.control.layers(null, {
  "Eventos Kafka": eventsLayer,
  "Clima Kafka": weatherLayer,
  "POIs Aruba": poiLayer,
  "Vehiculos": vehiclesLayer,
}, { collapsed: false, position: "topleft" }).addTo(map);

const eventMarkers = new Map();
const weatherMarkers = new Map();
const stationIndex = new Map();
const activeEvents = new Map();
const vehicleMarkers = new Map();

const incidentsPanel = document.getElementById("incidents-panel");
const incList = document.getElementById("inc-list");
const incCount = document.getElementById("inc-count");
const btnIncidentsToggle = document.getElementById("btn-incidents-toggle");
const infoCard = document.getElementById("info-card");
const infoTitle = document.getElementById("info-card-title");
const infoBody = document.getElementById("info-card-body");
const infoClose = document.getElementById("info-card-close");

const kafkaStatus = document.createElement("div");
kafkaStatus.className = "info-card";
kafkaStatus.style.left = "16px";
kafkaStatus.style.right = "auto";
kafkaStatus.style.bottom = "16px";
kafkaStatus.style.width = "320px";
kafkaStatus.innerHTML = `<div class="info-card-header tipo-camion"><h3>Kafka Aruba</h3></div><div class="info-card-body" id="kafka-status-body"></div>`;
document.body.appendChild(kafkaStatus);
const kafkaStatusBody = document.getElementById("kafka-status-body");

const eventIcon = L.divIcon({ html: `<div class="kafka-marker kafka-event">E</div>`, className: "custom-icon", iconSize: [22, 22], iconAnchor: [11, 11] });
const weatherIcon = L.divIcon({ html: `<div class="kafka-marker kafka-weather">W</div>`, className: "custom-icon", iconSize: [22, 22], iconAnchor: [11, 11] });
const poiIcon = L.divIcon({ html: `<div class="kafka-marker kafka-poi">P</div>`, className: "custom-icon", iconSize: [18, 18], iconAnchor: [9, 9] });
function vehicleIcon(vehicle) {
  const type = String(vehicle.tipo_camion || "").toLowerCase();

  let label = "V";
  if (type.includes("fire")) label = "F";
  if (type.includes("police")) label = "P";
  if (type.includes("ambulance")) label = "A";
  if (type.includes("helicopter")) label = "H";

  return L.divIcon({
    html: `<div class="kafka-marker kafka-vehicle">${label}</div>`,
    className: "custom-icon",
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  });
}

const css = document.createElement("style");
css.textContent = `
  .kafka-marker { display:flex; align-items:center; justify-content:center; border-radius:999px; font-weight:800; font-size:12px; width:22px; height:22px; background:#111827; color:white; box-shadow:0 2px 8px rgba(0,0,0,.35); }
  .kafka-event { background:#b91c1c; }
  .kafka-weather { background:#0369a1; }
  .kafka-poi { background:#166534; width:18px; height:18px; font-size:10px; }
  .kafka-vehicle { background:#7c3aed; width:24px; height:24px; font-size:11px; }
`;
document.head.appendChild(css);

function setStatus(text) {
  kafkaStatusBody.innerHTML = `<p><strong>Estado:</strong> ${escapeHtml(text)}</p><p><strong>Eventos:</strong> ${activeEvents.size}</p><p><strong>Estaciones clima:</strong> ${weatherMarkers.size}</p>`;
}

function fmtNum(n, digits = 5) {
  const x = Number(n);
  return Number.isFinite(x) ? x.toFixed(digits) : "-";
}

function parseLatLon(obj) {
  const lat = Number(obj?.lat ?? obj?.latitude);
  const lon = Number(obj?.lon ?? obj?.longitude ?? obj?.lng);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  return [lat, lon];
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function closeInfo() {
  if (infoCard) infoCard.classList.add("hidden");
}

function showInfo(title, html) {
  if (!infoCard || !infoTitle || !infoBody) return;
  infoTitle.textContent = title;
  infoBody.innerHTML = html;
  infoCard.classList.remove("hidden");
}

if (infoClose) infoClose.addEventListener("click", (e) => { e.preventDefault(); closeInfo(); });
map.on("click", closeInfo);

function severityClass(severity) {
  const s = String(severity ?? "").toLowerCase();
  if (s === "low") return "pr-baja";
  if (s === "high" || s === "critical") return "pr-alta";
  return "pr-media";
}

function normalizeEvent(e) {
  return {
    id: String(e.id ?? e.event_id ?? crypto.randomUUID()),
    type: e.type ?? "event",
    severity: e.severity ?? "medium",
    title: e.title ?? e.type ?? "Evento Kafka",
    description: e.description ?? "",
    latitude: e.latitude,
    longitude: e.longitude,
    radius_m: e.radius_m,
    road_id: e.road_id,
    started_at: e.started_at ?? e.timestamp,
    resolved_at: e.resolved_at,
  };
}

function eventHtml(rawEvent) {
  const e = normalizeEvent(rawEvent);
  return `<div class="kv">
    <p><strong>ID:</strong> ${escapeHtml(e.id)}</p>
    <p><strong>Tipo:</strong> ${escapeHtml(e.type)}</p>
    <p><strong>Severidad:</strong> ${escapeHtml(e.severity)}</p>
    <p><strong>Titulo:</strong> ${escapeHtml(e.title)}</p>
    <p><strong>Descripcion:</strong> ${escapeHtml(e.description)}</p>
    <p><strong>Radio:</strong> ${escapeHtml(e.radius_m ?? "-")} m</p>
    <p><strong>Road ID:</strong> ${escapeHtml(e.road_id ?? "-")}</p>
    <p><strong>Inicio:</strong> ${escapeHtml(e.started_at ?? "-")}</p>
    <p><strong>Resuelto:</strong> ${escapeHtml(e.resolved_at ?? "-")}</p>
    <p><strong>Coordenadas:</strong> ${fmtNum(e.latitude)}, ${fmtNum(e.longitude)}</p>
  </div>`;
}

function weatherHtml(w, station) {
  return `<div class="kv">
    <p><strong>Station ID:</strong> ${escapeHtml(w.station_id)}</p>
    <p><strong>Temperatura:</strong> ${escapeHtml(w.temperature_c)} C</p>
    <p><strong>Humedad:</strong> ${escapeHtml(w.humidity_pct)}%</p>
    <p><strong>Viento:</strong> ${escapeHtml(w.wind_speed_kmh)} km/h</p>
    <p><strong>Direccion viento:</strong> ${escapeHtml(w.wind_direction_deg)} grados</p>
    <p><strong>Presion:</strong> ${escapeHtml(w.pressure_hpa)} hPa</p>
    <p><strong>Precipitacion:</strong> ${escapeHtml(w.precipitation_mm)} mm</p>
    <p><strong>Visibilidad:</strong> ${escapeHtml(w.visibility_km)} km</p>
    <p><strong>UV:</strong> ${escapeHtml(w.uv_index)}</p>
    <p><strong>Timestamp:</strong> ${escapeHtml(w.timestamp)}</p>
    <p><strong>Estacion:</strong> ${escapeHtml(station?.name ?? station?.nombre ?? "-")}</p>
  </div>`;
}

function upsertKafkaEvent(rawEvent) {
  const e = normalizeEvent(rawEvent);
  const ll = parseLatLon(e);
  if (!ll) return;

  activeEvents.set(e.id, e);

  let marker = eventMarkers.get(e.id);
  if (!marker) {
    marker = L.marker(ll, { icon: eventIcon }).addTo(eventsLayer);
    eventMarkers.set(e.id, marker);
  } else {
    marker.setLatLng(ll);
  }

  marker.bindPopup(`<b>${escapeHtml(e.type)}</b><br>${escapeHtml(e.title)}`);
  marker.off("click");
  marker.on("click", (ev) => {
    L.DomEvent.stopPropagation(ev);
    showInfo("Evento Kafka", eventHtml(e));
  });

  if (Number(e.radius_m) > 0) {
    if (marker._radiusCircle) eventsLayer.removeLayer(marker._radiusCircle);
    marker._radiusCircle = L.circle(ll, { radius: Number(e.radius_m) }).addTo(eventsLayer);
  }

  renderEventsPanel();
  setStatus("conectado");
}

function upsertKafkaWeather(w) {
  const stationId = String(w.station_id ?? "unknown");
  const station = stationIndex.get(stationId) ?? w;
  const ll = parseLatLon(station);
  if (!ll) return;

  let marker = weatherMarkers.get(stationId);
  if (!marker) {
    marker = L.marker(ll, { icon: weatherIcon }).addTo(weatherLayer);
    weatherMarkers.set(stationId, marker);
  }

  marker.bindPopup(`<b>Clima</b><br>${escapeHtml(w.temperature_c)} C - viento ${escapeHtml(w.wind_speed_kmh)} km/h`);
  marker.off("click");
  marker.on("click", (ev) => {
    L.DomEvent.stopPropagation(ev);
    showInfo("Clima Kafka", weatherHtml(w, station));
  });

  setStatus("conectado");
}

function renderEventsPanel() {
  if (!incList || !incCount) return;

  const events = Array.from(activeEvents.values()).sort((a, b) => new Date(b.started_at ?? 0).getTime() - new Date(a.started_at ?? 0).getTime());
  incCount.textContent = String(events.length);

  if (!events.length) {
    incList.innerHTML = `<div class="inc-empty">No hay eventos Kafka activos.</div>`;
    return;
  }

  incList.innerHTML = events.map((e) => `
    <div class="inc-item" data-id="${escapeHtml(e.id)}">
      <div class="inc-top">
        <div class="inc-title-row">${escapeHtml(e.type)}</div>
        <div class="inc-pill ${severityClass(e.severity)}">${escapeHtml(e.severity)}</div>
      </div>
      <div class="inc-meta">
        <div><strong>Titulo:</strong> ${escapeHtml(e.title)}</div>
        <div><strong>Hora:</strong> ${escapeHtml(e.started_at ?? "-")}</div>
        <div><strong>Descripcion:</strong> ${escapeHtml(e.description)}</div>
      </div>
    </div>
  `).join("");

  incList.querySelectorAll(".inc-item").forEach((el) => {
    el.addEventListener("click", () => {
      const id = el.getAttribute("data-id");
      const eventData = activeEvents.get(id);
      const marker = eventMarkers.get(id);
      if (eventData) showInfo("Evento Kafka", eventHtml(eventData));
      if (marker) map.setView(marker.getLatLng(), Math.max(map.getZoom(), 14));
    });
  });
}

function setIncidentsPanelCollapsed(collapsed) {
  if (!incidentsPanel) return;
  incidentsPanel.classList.toggle("collapsed", !!collapsed);
}

if (btnIncidentsToggle) {
  btnIncidentsToggle.addEventListener("click", (e) => {
    e.preventDefault();
    setIncidentsPanelCollapsed(!incidentsPanel.classList.contains("collapsed"));
  });
}

async function loadStations() {
  try {
    const response = await fetch(`${API_HTTP}/inventory/stations`, { cache: "no-store" });
    const payload = await response.json();
    const stations = payload.items || [];

    stations.forEach((s) => {
      const id = String(s.station_id ?? s.id ?? "");
      const ll = parseLatLon(s);
      if (!id || !ll) return;
      stationIndex.set(id, s);
    });
  } catch (e) {
    console.warn("No se pudo cargar estaciones", e);
  }
}

async function loadPois() {
  try {
    const response = await fetch(`${API_HTTP}/inventory/pois`, { cache: "no-store" });
    const payload = await response.json();
    const pois = payload.items || [];

    pois.forEach((p) => {
      const ll = parseLatLon(p);
      if (!ll) return;
      const marker = L.marker(ll, { icon: poiIcon }).addTo(poiLayer);
      marker.on("click", (ev) => {
        L.DomEvent.stopPropagation(ev);
        showInfo("POI Aruba", `<div class="kv"><p><strong>ID:</strong> ${escapeHtml(p.poi_id ?? p.id ?? "-")}</p><p><strong>Nombre:</strong> ${escapeHtml(p.name ?? p.nombre ?? "-")}</p><p><strong>Tipo:</strong> ${escapeHtml(p.type ?? p.tipo ?? "-")}</p><p><strong>Coordenadas:</strong> ${fmtNum(ll[0])}, ${fmtNum(ll[1])}</p></div>`);
      });
    });
  } catch (e) {
    console.warn("No se pudo cargar POIs", e);
  }
}

function vehicleHtml(vehicle) {
  return `<div class="kv">
    <p><strong>ID:</strong> ${escapeHtml(vehicle.camion_id)}</p>
    <p><strong>Tipo:</strong> ${escapeHtml(vehicle.tipo_camion ?? "-")}</p>
    <p><strong>Estado:</strong> ${escapeHtml(vehicle.estado_vehiculo ?? "-")}</p>
    <p><strong>Base:</strong> ${escapeHtml(vehicle.base_id ?? "-")}</p>
    <p><strong>Velocidad:</strong> ${escapeHtml(vehicle.velocidad_kmh ?? 0)} km/h</p>
    <p><strong>Coordenadas:</strong> ${fmtNum(vehicle.lat)}, ${fmtNum(vehicle.lon)}</p>
  </div>`;
}

function upsertVehicle(vehicle) {
  const lat = Number(vehicle.lat);
  const lon = Number(vehicle.lon);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;

  const id = String(vehicle.camion_id);
  const ll = [lat, lon];

  let marker = vehicleMarkers.get(id);

  if (!marker) {
    marker = L.marker(ll, { icon: vehicleIcon(vehicle) }).addTo(vehiclesLayer);
    vehicleMarkers.set(id, marker);
  } else {
    marker.setLatLng(ll);
  }

  marker.bindPopup(`<b>${escapeHtml(id)}</b><br>${escapeHtml(vehicle.tipo_camion ?? "-")}`);

  marker.off("click");
  marker.on("click", (ev) => {
    L.DomEvent.stopPropagation(ev);
    showInfo("Vehiculo", vehicleHtml(vehicle));
  });
}

async function loadVehicles() {
  try {
    const response = await fetch(`${API_HTTP}/kafka/vehicles`, { cache: "no-store" });
    const payload = await response.json();
    (payload.data || []).forEach(upsertVehicle);
  } catch (e) {
    console.warn("No se pudieron cargar vehiculos", e);
  }
}

function connectKafkaWS() {
  const ws = new WebSocket(API_WS_KAFKA);

  const pingTimer = setInterval(() => {
    if (ws.readyState === WebSocket.OPEN) ws.send("ping");
  }, 20000);

  ws.onopen = () => setStatus("conectado");
  ws.onclose = () => {
    clearInterval(pingTimer);
    setStatus("reconectando...");
    setTimeout(connectKafkaWS, 1500);
  };
  ws.onerror = () => {
    try { ws.close(); } catch (e) { }
  };
  ws.onmessage = (event) => {
    try {
      const msg = JSON.parse(event.data);
      if (msg.type === "snapshot") {
        (msg.events || []).forEach(upsertKafkaEvent);
        (msg.weather || []).forEach(upsertKafkaWeather);
      }
      if (msg.type === "event") upsertKafkaEvent(msg.data);
      if (msg.type === "weather") upsertKafkaWeather(msg.data);
    } catch (e) {
      console.warn("Mensaje Kafka invalido", e);
    }
  };
}

(async function initKafkaMap() {
  setIncidentsPanelCollapsed(false);
  renderEventsPanel();
  setStatus("cargando inventario...");
  await loadStations();
  await loadPois();
  await loadVehicles();
  setInterval(loadVehicles, 5000);
  connectKafkaWS();
  setTimeout(() => map.invalidateSize(true), 0);
})();
