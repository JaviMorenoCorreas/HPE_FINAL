const API_HTTP = "http://127.0.0.1:8000";

// =========================
// Chart.js modo claro
// =========================
const CHART_TEXT = "#374151";   // texto principal
const CHART_MUTED = "#6b7280";  // ticks/labels secundarios
const CHART_GRID = "#e5e7eb";   // rejilla
let chartResponseTime = null;

if (window.Chart) {
  // Defaults globales (por si en algun chart no defines options)
  Chart.defaults.color = CHART_TEXT;
  Chart.defaults.scale.ticks.color = CHART_MUTED;
  Chart.defaults.scale.grid.color = CHART_GRID;
  Chart.defaults.plugins.legend.labels.color = CHART_TEXT;
  Chart.defaults.plugins.title.color = CHART_TEXT;
}

// DOM
const elTrucks = document.getElementById("metric-trucks");
const elBusy = document.getElementById("metric-busy");
const elFuel = document.getElementById("metric-fuel");
const elWater = document.getElementById("metric-water");
const tbody = document.getElementById("table-trucks");
const elResolved = document.getElementById("metric-resolved");

// Filters
const fSearch = document.getElementById("f-search");
const fBase = document.getElementById("f-base");
const fEstado = document.getElementById("f-estado");
const fTipo = document.getElementById("f-tipo");
const fFuelMin = document.getElementById("f-fuel-min");
const fWaterMin = document.getElementById("f-water-min");
const fFuelMinVal = document.getElementById("f-fuel-min-val");
const fWaterMinVal = document.getElementById("f-water-min-val");
const btnReset = document.getElementById("btn-reset-filters");

// State
let trucksRaw = [];
let incidentsActive = [];
let incidentsAll = [];
let incidentsResolvedToday = [];

let chartTrucks = null;
let chartIncidents = null;
function goMap() {
    window.location.href = "map.html";
}

function goSecurity() {
  window.location.href = "security.html";
}

function norm(s) {
  return String(s ?? "").trim().toLowerCase();
}

function num(v, fallback = 0) {
  const n = Number(String(v ?? "").replace(",", "."));
  return Number.isFinite(n) ? n : fallback;
}

function fmtInt(n) {
  const x = Math.round(num(n, 0));
  return String(x);
}

function fmtFuel(v) {
  // Si en tu proyecto el combustible esta raro (ej: 810),
  // aqui lo dejamos tal cual para no romper nada.
  // Si quieres forzar 0-100, dime y lo ajustamos.
  const x = Math.round(num(v, 0));
  return `${x}%`;
}

function fmtWaterL(v) {
  const x = Math.round(num(v, 0));
  return `${x} L`;
}

function isBusy(estado) {
  return norm(estado) === "ocupado";
}

function buildStateBadge(estado) {
  const e = norm(estado);
  const cls = e === "ocupado" ? "state-ocupado" : "state-libre";
  const label = e === "ocupado" ? "Ocupado" : "Libre";
  return `<span class="badge-state ${cls}"><span class="dot-state"></span>${label}</span>`;
}

// Apply filters
function getFilteredTrucks() {
  const q = norm(fSearch.value);
  const base = norm(fBase.value);
  const est = norm(fEstado.value);
  const tipo = norm(fTipo.value);
  const fuelMin = num(fFuelMin.value, 0);
  const waterMin = num(fWaterMin.value, 0);

  return trucksRaw.filter(t => {
    const idOk = !q || norm(t.camion_id).includes(q);
    const baseOk = !base || norm(t.base_id) === base;
    const estOk = !est || norm(t.estado_vehiculo) === est;
    const tipoOk = !tipo || norm(t.tipo_camion) === tipo;

    const fuelOk = num(t.combustible_pct, 0) >= fuelMin;
    const waterOk = num(t.agua_pct, 0) >= waterMin;

    return idOk && baseOk && estOk && tipoOk && fuelOk && waterOk;
  });
}

function updateKPIs(filtered) {
  const total = filtered.length;
  const busy = filtered.filter(t => isBusy(t.estado_vehiculo)).length;

  const fuels = filtered.map(t => num(t.combustible_pct, 0));
  const fuelAvg = fuels.length ? (fuels.reduce((a, b) => a + b, 0) / fuels.length) : 0;

  const waterTotal = filtered.reduce((acc, t) => acc + num(t.agua_pct, 0), 0);

  const resolved = incidentsAll.filter(i => {
    const e = norm(i.estado);
    return e === "resuelta" || e === "resuelto" || e === "cerrada" || e === "finalizada";
  }).length;

  elTrucks.textContent = fmtInt(total);
  elBusy.textContent = fmtInt(busy);
  elFuel.textContent = `${Math.round(fuelAvg)}%`;
  elWater.textContent = `${Math.round(waterTotal)} L`;

  if (elResolved) {
    elResolved.textContent = fmtInt(resolved);
  }
}

function updateTable(filtered) {
  if (!tbody) return;

  // Orden: ocupados arriba, luego por id
  const rows = [...filtered].sort((a, b) => {
    const ab = isBusy(a.estado_vehiculo) ? 0 : 1;
    const bb = isBusy(b.estado_vehiculo) ? 0 : 1;
    if (ab !== bb) return ab - bb;
    return String(a.camion_id).localeCompare(String(b.camion_id));
  });

  tbody.innerHTML = rows.map(t => {
    return `
      <tr>
        <td>${t.camion_id ?? "-"}</td>
        <td>${t.base_id ?? "-"}</td>
        <td>${t.tipo_camion ?? "-"}</td>
        <td>${buildStateBadge(t.estado_vehiculo)}</td>
        <td>${fmtFuel(t.combustible_pct)}</td>
        <td>${fmtWaterL(t.agua_pct)}</td>
      </tr>
    `;
  }).join("");
}

function ensureCharts() {
  const ctxT = document.getElementById("chart-trucks");
  const ctxI = document.getElementById("chart-incidents");

  if (!chartTrucks) {
    chartTrucks = new Chart(ctxT, {
      type: "doughnut",
      data: {
        labels: ["Ocupados", "Libres"],
        datasets: [{ data: [0, 0] }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: CHART_TEXT } },
          tooltip: {
            titleColor: "#111827",
            bodyColor: "#111827"
          }
        }
      }
    });
  }

  if (!chartIncidents) {
    chartIncidents = new Chart(ctxI, {
      type: "bar",
      data: {
        labels: ["Abiertas", "En progreso"],
        datasets: [{ data: [0, 0] }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: {
            ticks: { color: CHART_MUTED },
            grid: { color: CHART_GRID }
          },
          y: {
            ticks: { color: CHART_MUTED },
            grid: { color: CHART_GRID },
            beginAtZero: true
          }
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            titleColor: "#111827",
            bodyColor: "#111827"
          }
        }
      }
    });
  }
}

function updateCharts(filtered) {
  ensureCharts();

  const busy = filtered.filter(t => isBusy(t.estado_vehiculo)).length;
  const free = Math.max(0, filtered.length - busy);

  chartTrucks.data.datasets[0].data = [busy, free];
  chartTrucks.update();

  // Incidents: solo activas; separa abierta vs en_proceso
  const abiertas = incidentsActive.filter(i => norm(i.estado) === "abierta").length;
  const progreso = incidentsActive.filter(i => norm(i.estado) === "en_proceso" || norm(i.estado) === "en_progreso").length;

  chartIncidents.data.datasets[0].data = [abiertas, progreso];
  chartIncidents.update();
}

function refreshUI() {
  // refresca valores de rangos
  fFuelMinVal.textContent = String(fFuelMin.value);
  fWaterMinVal.textContent = String(fWaterMin.value);

  const filtered = getFilteredTrucks();
  updateKPIs(filtered);
  updateCharts(filtered);
  updateResponseTimeChart(incidentsResolvedToday);
  updateTable(filtered);
}

function fillFilterOptionsFromData() {
  // Bases
  const bases = Array.from(new Set(trucksRaw.map(t => String(t.base_id ?? "").trim()).filter(Boolean))).sort();
  const tipos = Array.from(new Set(trucksRaw.map(t => String(t.tipo_camion ?? "").trim()).filter(Boolean))).sort();

  // Mantener seleccion actual si existe
  const baseSel = fBase.value;
  const tipoSel = fTipo.value;

  fBase.innerHTML = `<option value="">Todas</option>` + bases.map(b => `<option value="${b}">${b}</option>`).join("");
  fTipo.innerHTML = `<option value="">Todos</option>` + tipos.map(tp => `<option value="${tp}">${tp}</option>`).join("");

  if (bases.includes(baseSel)) fBase.value = baseSel;
  if (tipos.includes(tipoSel)) fTipo.value = tipoSel;
}

async function fetchState() {
  const r = await fetch(`${API_HTTP}/state`, { cache: "no-store" });
  const j = await r.json();
  if (!j.ok) return [];
  return j.data || [];
}

async function fetchIncidentsActive() {
  const r = await fetch(`${API_HTTP}/incidents?active_only=true&limit=500`, { cache: "no-store" });
  const j = await r.json();
  if (!j.ok) return [];
  return j.data || [];
}

async function fetchIncidentsAll() {
  const r = await fetch(`${API_HTTP}/incidents?limit=500`, { cache: "no-store" });
  const j = await r.json();
  if (!j.ok) return [];
  return j.data || [];
}

async function tick() {
  try {
    const [st, incActive, incAll] = await Promise.all([
      fetchState(),
      fetchIncidentsActive(),
      fetchIncidentsAll()
    ]);

    trucksRaw = st;
    incidentsActive = incActive;
    incidentsAll = incAll;

    incidentsResolvedToday = incidentsAll.filter(i => {

      const estado = norm(i.estado);

      const resolvedDate =
        i.resolved_at ??
        i.fecha_resolucion ??
        i.finished_at ??
        i.closed_at;

      return (
        (estado === "resuelta" ||
         estado === "resuelto" ||
         estado === "cerrada" ||
         estado === "finalizada") &&
        isTodayDate(resolvedDate)
      );
    });

    fillFilterOptionsFromData();
    refreshUI();

  } catch (e) {
    console.error(e);
  }
}

function hookFilters() {
  const onAny = () => refreshUI();

  fSearch.addEventListener("input", onAny);
  fBase.addEventListener("change", onAny);
  fEstado.addEventListener("change", onAny);
  fTipo.addEventListener("change", onAny);

  fFuelMin.addEventListener("input", onAny);
  fWaterMin.addEventListener("input", onAny);

  btnReset.addEventListener("click", () => {
    fSearch.value = "";
    fBase.value = "";
    fEstado.value = "";
    fTipo.value = "";
    fFuelMin.value = "0";
    fWaterMin.value = "0";
    refreshUI();
  });
}

(function init() {
  hookFilters();
  tick();
  setInterval(tick, 2000);
})();

function updateResponseTimeChart(incidents) {
  const ctx = document.getElementById("chart-response-time");
  if (!ctx) return;

  const ordered = [...incidents].sort((a, b) => {
      const ra = new Date(
        a.resolved_at ??
        a.fecha_resolucion ??
        a.finished_at ??
        a.closed_at
      ).getTime();

      const rb = new Date(
        b.resolved_at ??
        b.fecha_resolucion ??
        b.finished_at ??
        b.closed_at
      ).getTime();

      return ra - rb;
    }).slice(-50)
    .filter(i => {
      const created =
        i.created_at ??
        i.timestamp ??
        i.fecha_creacion ??
        i.createdAt;

      const resolved =
        i.resolved_at ??
        i.fecha_resolucion ??
        i.finished_at ??
        i.closed_at;

      return created && resolved;
    })
    .sort((a, b) => {
      const ra = new Date(
        a.resolved_at ??
        a.fecha_resolucion ??
        a.finished_at ??
        a.closed_at
      ).getTime();

      const rb = new Date(
        b.resolved_at ??
        b.fecha_resolucion ??
        b.finished_at ??
        b.closed_at
      ).getTime();

      return ra - rb;
    });

  const labels = [];
  const data = [];

  ordered.forEach(i => {
    const created =
      i.created_at ??
      i.timestamp ??
      i.fecha_creacion ??
      i.createdAt;

    const resolved =
      i.resolved_at ??
      i.fecha_resolucion ??
      i.finished_at ??
      i.closed_at;

    if (!created || !resolved) return;

    const createdMs = new Date(created).getTime();
    const resolvedMs = new Date(resolved).getTime();

    if (!Number.isFinite(createdMs) || !Number.isFinite(resolvedMs)) return;

    const seconds = Math.max(0, Math.round((resolvedMs - createdMs) / 1000));

    const hour = new Date(resolved).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit"
    });

    labels.push(hour);
    data.push(seconds);
  });

  const finalLabels = labels.length ? labels : ["Sin datos"];
  const finalData = data.length ? data : [0];

  if (!chartResponseTime) {
    chartResponseTime = new Chart(ctx, {
      type: "line",
      data: {
        labels: finalLabels,
        datasets: [{
          label: "Tiempo de resolucion (seg)",
          data: finalData,
          tension: 0.35,
          fill: true,
          borderWidth: 3,
          pointRadius: 4,
          pointHoverRadius: 6
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            titleColor: "#111827",
            bodyColor: "#111827"
          }
        },
        scales: {
          x: {
            ticks: { color: CHART_MUTED },
            grid: { color: CHART_GRID },
            title: {
              display: true,
              text: "Hora de resolucion",
              color: CHART_TEXT
            }
          },
          y: {
            beginAtZero: true,
            ticks: { color: CHART_MUTED },
            grid: { color: CHART_GRID },
            title: {
              display: true,
              text: "Tiempo en segundos",
              color: CHART_TEXT
            }
          }
        }
      }
    });
  } else {
    chartResponseTime.data.labels = finalLabels;
    chartResponseTime.data.datasets[0].data = finalData;
    chartResponseTime.update("none");
  }
}

function isTodayDate(value) {
  if (!value) return false;

  const d = new Date(value);
  if (!Number.isFinite(d.getTime())) return false;

  const now = new Date();

  return (
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  );
}