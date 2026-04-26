const API = "http://127.0.0.1:8000"

let currentSecurityFilter = "all"
let refreshHandle = null

function goMap() {
  window.location.href = "map.html"
}

function goDashboard() {
  window.location.href = "dashboard.html"
}

async function fetchJSON(url, options = {}) {
  try {
    const res = await fetch(url, options)

    if (!res.ok) {
      console.error("Error API:", url, res.status)
      return null
    }

    return await res.json()
  } catch (err) {
    console.error("Error de red:", url, err)
    return null
  }
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;")
}

function severityBadge(level) {
  const normalized = String(level || "INFO").toUpperCase()

  const map = {
    HIGH: "badge-high",
    MEDIUM: "badge-medium",
    LOW: "badge-low",
    INFO: "badge-info",
    WARNING: "badge-medium",
    ERROR: "badge-high",
    CRITICAL: "badge-high"
  }

  const css = map[normalized] || "badge-info"
  return `<span class="badge ${css}">${escapeHtml(normalized)}</span>`
}

function statusBadge(status) {
  const normalized = String(status || "active").toLowerCase()

  const map = {
    active: "badge-high",
    reviewed: "badge-medium",
    resolved: "badge-info",
    archived: "badge-low"
  }

  const css = map[normalized] || "badge-info"
  return `<span class="badge ${css}">${escapeHtml(normalized)}</span>`
}

function formatDate(value) {
  if (!value) return "-"

  try {
    const d = new Date(value)
    if (Number.isNaN(d.getTime())) return value
    return d.toLocaleString()
  } catch {
    return value
  }
}

function shortText(value, max = 140) {
  const text = String(value || "")
  if (text.length <= max) return text
  return `${text.slice(0, max)}...`
}

function prettyJson(value) {
  if (!value) return ""

  try {
    if (typeof value === "string") {
      const parsed = JSON.parse(value)
      return JSON.stringify(parsed, null, 2)
    }
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function getSecurityActions(item) {
  const status = String(item.status || "").toLowerCase()

  if (status === "active") {
    return `
      <button class="sec-action-btn" data-action="review" data-id="${item.id}">Revisar</button>
      <button class="sec-action-btn" data-action="resolve" data-id="${item.id}">Resolver</button>
    `
  }

  if (status === "reviewed") {
    return `
      <button class="sec-action-btn" data-action="resolve" data-id="${item.id}">Resolver</button>
    `
  }

  if (status === "resolved") {
    return `
      <button class="sec-action-btn" data-action="archive" data-id="${item.id}">Archivar</button>
    `
  }

  return ``
}

function renderSecurity(items) {
  const container = document.getElementById("security-events")
  if (!container) return

  container.innerHTML = ""

  if (!items || items.length === 0) {
    container.innerHTML = "No hay eventos."
    return
  }

  items.forEach(e => {
    const row = document.createElement("div")
    row.className = "security-item"

    const rawPayload = prettyJson(e.raw_payload)

    row.innerHTML = `
      <div class="security-row">
        <div class="security-type">${escapeHtml(e.event_type || "-")}</div>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          ${severityBadge(e.severity)}
          ${statusBadge(e.status)}
        </div>
      </div>

      <div class="security-desc">
        ${escapeHtml(e.description || "")}
      </div>

      <div class="security-meta">
        <strong>ID:</strong> ${escapeHtml(e.id)} |
        <strong>Camion:</strong> ${escapeHtml(e.camion_id || "-")} |
        <strong>Incidencia:</strong> ${escapeHtml(e.incidencia_id || "-")} |
        <strong>Origen:</strong> ${escapeHtml(e.source || "-")}
      </div>

      <div class="security-meta">
        <strong>Detectado:</strong> ${escapeHtml(formatDate(e.detected_at || e.ts))} |
        <strong>Revisado:</strong> ${escapeHtml(formatDate(e.reviewed_at))} |
        <strong>Resuelto:</strong> ${escapeHtml(formatDate(e.resolved_at))} |
        <strong>Archivado:</strong> ${escapeHtml(formatDate(e.archived_at))}
      </div>

      <div class="security-meta">
        <strong>Reviewed by:</strong> ${escapeHtml(e.reviewed_by || "-")} |
        <strong>Resolved by:</strong> ${escapeHtml(e.resolved_by || "-")} |
        <strong>Resolution code:</strong> ${escapeHtml(e.resolution_code || "-")}
      </div>

      ${
        e.resolution_notes
          ? `
            <div class="security-desc">
              <strong>Notas:</strong> ${escapeHtml(e.resolution_notes)}
            </div>
          `
          : ""
      }

      ${
        rawPayload
          ? `
            <details style="margin-top:8px;">
              <summary>Detalles tecnicos</summary>
              <pre style="white-space:pre-wrap; overflow:auto;">${escapeHtml(rawPayload)}</pre>
            </details>
          `
          : ""
      }

      <div class="security-actions" style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap;">
        ${getSecurityActions(e)}
        <button class="sec-action-btn" data-action="audit" data-id="${e.id}">Ver auditoria</button>
      </div>

      <div id="security-audit-${e.id}" class="security-audit-inline" style="display:none; margin-top:10px;"></div>
    `

    container.appendChild(row)
  })

  bindSecurityActionButtons()
}

function renderAudit(items) {
  const container = document.getElementById("audit-events")
  if (!container) return

  container.innerHTML = ""

  if (!items || items.length === 0) {
    container.innerHTML = "No hay logs."
    return
  }

  items.forEach(e => {
    const row = document.createElement("div")
    row.className = "security-item"

    row.innerHTML = `
      <div class="security-row">
        <div class="security-type">${escapeHtml(e.action || "-")}</div>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          ${severityBadge(e.status || "INFO")}
          ${e.sealed ? `<span class="badge badge-info">sealed</span>` : ""}
        </div>
      </div>

      <div class="security-desc">
        ${escapeHtml(e.entity_type || "-")} ${escapeHtml(e.entity_id || "")}
      </div>

      <div class="security-meta">
        <strong>TS:</strong> ${escapeHtml(formatDate(e.ts))} |
        <strong>Origen:</strong> ${escapeHtml(e.origin || "-")} |
        <strong>Incidencia:</strong> ${escapeHtml(e.incidencia_id || "-")} |
        <strong>Camion:</strong> ${escapeHtml(e.camion_id || "-")}
      </div>

      <div class="security-meta">
        <strong>Chain:</strong> ${escapeHtml(e.chain_index ?? "-")} |
        <strong>Hash:</strong> ${escapeHtml(shortText(e.hash, 28) || "-")} |
        <strong>Prev:</strong> ${escapeHtml(shortText(e.prev_hash, 28) || "-")}
      </div>

      ${
        e.details
          ? `
            <details style="margin-top:8px;">
              <summary>Detalles</summary>
              <pre style="white-space:pre-wrap; overflow:auto;">${escapeHtml(prettyJson(e.details))}</pre>
            </details>
          `
          : ""
      }

      ${
        e.event_data
          ? `
            <details style="margin-top:8px;">
              <summary>Event data</summary>
              <pre style="white-space:pre-wrap; overflow:auto;">${escapeHtml(prettyJson(e.event_data))}</pre>
            </details>
          `
          : ""
      }
    `

    container.appendChild(row)
  })
}

function renderInlineAudit(eventId, items) {
  const container = document.getElementById(`security-audit-${eventId}`)
  if (!container) return

  if (!items || items.length === 0) {
    container.style.display = "block"
    container.innerHTML = `<div class="security-meta">No hay trazabilidad para este evento.</div>`
    return
  }

  const html = items.map(item => `
    <div class="security-item" style="margin-top:8px;">
      <div class="security-row">
        <div class="security-type">${escapeHtml(item.action || "-")}</div>
        ${severityBadge(item.status || "INFO")}
      </div>
      <div class="security-meta">
        <strong>TS:</strong> ${escapeHtml(formatDate(item.ts))} |
        <strong>Chain:</strong> ${escapeHtml(item.chain_index ?? "-")} |
        <strong>Origen:</strong> ${escapeHtml(item.origin || "-")}
      </div>
      ${
        item.details
          ? `<div class="security-desc">${escapeHtml(shortText(prettyJson(item.details), 220))}</div>`
          : ""
      }
    </div>
  `).join("")

  container.style.display = "block"
  container.innerHTML = html
}

async function loadSummary() {
  const data = await fetchJSON(`${API}/security/summary`)
  if (!data) return

  const active = document.getElementById("metric-active")
  const high = document.getElementById("metric-high")
  const medium = document.getElementById("metric-medium")
  const total = document.getElementById("metric-total")

  if (active) active.innerText = data.active_events ?? 0
  if (high) high.innerText = data.high_events ?? 0
  if (medium) medium.innerText = data.medium_events ?? 0
  if (total) total.innerText = data.total_events ?? 0
}

async function loadSecurity() {
  let url = `${API}/security/events?limit=50`

  const data = await fetchJSON(url)
  if (!data) return

  let items = data.items || []

  if (currentSecurityFilter === "all") {
    items = items.filter(item => String(item.status || "").toLowerCase() !== "archived")
  } else {
    items = items.filter(
      item => String(item.status || "").toLowerCase() === currentSecurityFilter
    )
  }

  renderSecurity(items)
}

async function loadAudit() {
  const data = await fetchJSON(`${API}/audit/logs?limit=50`)
  if (!data) return

  renderAudit(data.items)
}

async function loadAuditVerification() {
  const target = document.getElementById("audit-verify-status")
  if (!target) return

  const data = await fetchJSON(`${API}/audit/verify`)

  if (!data || !data.ok) {
    target.innerHTML = `<span class="badge badge-high">chain invalid</span>`
    return
  }

  const verification = data.verification || {}

  target.innerHTML = `
    <span class="badge badge-info">chain ok</span>
    <span style="margin-left:8px;">${escapeHtml(verification.checked_records ?? 0)} registros verificados</span>
  `
}

async function simulateQuick(kind) {
  await fetchJSON(`${API}/security/simulate?kind=${encodeURIComponent(kind)}`, {
    method: "POST"
  })

  await loadAll()
}

async function loadAll() {
  await Promise.all([
    loadSummary(),
    loadSecurity(),
    loadAudit(),
    loadAuditVerification()
  ])
}

function openSimulationPanel() {
  const panel = document.getElementById("sec-sim-panel")
  if (panel) panel.classList.remove("hidden")
}

function closeSimulationPanel() {
  const panel = document.getElementById("sec-sim-panel")
  if (panel) panel.classList.add("hidden")
}

function buildDefaultDescription(eventType, camionId) {
  const truck = camionId || "camion no especificado"

  const map = {
    telemetry_gps_anomaly: `Salto GPS imposible detectado para ${truck}`,
    rate_limit_alert: `Rafaga anomala de peticiones detectada sobre /telemetry para ${truck}`,
    unknown_device_alert: `Recepcion de telemetria desde dispositivo no registrado: ${truck}`,
    timestamp_anomaly: `Timestamp fuera de orden detectado para ${truck}`,
    resource_integrity_alert: `Cambio incoherente en recursos detectado para ${truck}`,
    invalid_geospatial_point: `Punto geoespacial invalido detectado para ${truck}`,
    external_telemetry_blocked: `Telemetria externa bloqueada para ${truck}`,
    generic_security_event: `Evento generico de seguridad simulado para ${truck}`
  }

  return map[eventType] || `Evento de seguridad simulado para ${truck}`
}

async function submitSimulationForm() {
  const eventType = document.getElementById("sec-event-type").value
  const severity = document.getElementById("sec-severity").value
  const camionId = document.getElementById("sec-camion-id").value.trim()
  const source = document.getElementById("sec-source").value
  const incidenciaId = document.getElementById("sec-incidencia-id").value.trim()
  const rawPayloadText = document.getElementById("sec-raw-payload").value.trim()

  let description = document.getElementById("sec-description").value.trim()
  if (!description) {
    description = buildDefaultDescription(eventType, camionId)
  }

  let rawPayload = null
  if (rawPayloadText) {
    try {
      rawPayload = JSON.parse(rawPayloadText)
    } catch (e) {
      alert("El campo de detalles tecnicos debe ser un JSON valido")
      return
    }
  }

  const payload = {
    event_type: eventType,
    severity: severity,
    source: source,
    camion_id: camionId || null,
    incidencia_id: incidenciaId || null,
    description: description,
    raw_payload: rawPayload,
    status: "active"
  }

  const result = await fetchJSON(`${API}/security/simulate/custom`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(payload)
  })

  if (!result || !result.ok) {
    alert("No se pudo crear el evento de seguridad")
    return
  }

  closeSimulationPanel()
  clearSimulationForm()
  await loadAll()
}

function clearSimulationForm() {
  document.getElementById("sec-event-type").value = "telemetry_gps_anomaly"
  document.getElementById("sec-severity").value = "MEDIUM"
  document.getElementById("sec-camion-id").value = ""
  document.getElementById("sec-source").value = "simulation"
  document.getElementById("sec-incidencia-id").value = ""
  document.getElementById("sec-description").value = ""
  document.getElementById("sec-raw-payload").value = ""
}

async function reviewSecurityEvent(eventId) {
  const reviewedBy = prompt("Introduce reviewed_by", "operator")
  if (reviewedBy === null) return

  const notes = prompt("Notas de revision", "") ?? ""

  const result = await fetchJSON(`${API}/security/events/${eventId}/review`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      reviewed_by: reviewedBy.trim() || "operator",
      notes: notes.trim() || null
    })
  })

  if (!result || !result.ok) {
    alert("No se pudo revisar el evento")
    return
  }

  await loadAll()
}

async function resolveSecurityEvent(eventId) {
  const resolvedBy = prompt("Introduce resolved_by", "operator")
  if (resolvedBy === null) return

  const resolutionCode = prompt("Resolution code", "operator_confirmed")
  if (resolutionCode === null) return

  const resolutionNotes = prompt("Notas de resolucion", "") ?? ""

  const result = await fetchJSON(`${API}/security/events/${eventId}/resolve`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      resolved_by: resolvedBy.trim() || "operator",
      resolution_code: resolutionCode.trim() || "operator_confirmed",
      resolution_notes: resolutionNotes.trim() || null
    })
  })

  if (!result || !result.ok) {
    alert("No se pudo resolver el evento")
    return
  }

  await loadAll()
}

async function archiveSecurityEvent(eventId) {
  const actorId = prompt("Actor ID", "system")
  if (actorId === null) return

  const result = await fetchJSON(`${API}/security/events/${eventId}/archive`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      actor_id: actorId.trim() || "system",
      actor_type: "human"
    })
  })

  if (!result || !result.ok) {
    alert("No se pudo archivar el evento")
    return
  }

  await loadAll()
}

async function toggleEventAudit(eventId) {
  const container = document.getElementById(`security-audit-${eventId}`)
  if (!container) return

  if (container.style.display === "block") {
    container.style.display = "none"
    container.innerHTML = ""
    return
  }

  container.style.display = "block"
  container.innerHTML = "Cargando auditoria..."

  const data = await fetchJSON(`${API}/audit/security-events/${eventId}?limit=100`)

  if (!data) {
    container.innerHTML = "No se pudo cargar la auditoria."
    return
  }

  renderInlineAudit(eventId, data.items || [])
}

function bindSecurityActionButtons() {
  document.querySelectorAll(".sec-action-btn").forEach(btn => {
    btn.onclick = async () => {
      const action = btn.dataset.action
      const eventId = Number(btn.dataset.id)

      if (!eventId) return

      if (action === "review") {
        await reviewSecurityEvent(eventId)
        return
      }

      if (action === "resolve") {
        await resolveSecurityEvent(eventId)
        return
      }

      if (action === "archive") {
        await archiveSecurityEvent(eventId)
        return
      }

      if (action === "audit") {
        await toggleEventAudit(eventId)
      }
    }
  })
}

function bindFilterButtons() {
  const buttons = document.querySelectorAll("[data-security-filter]")

  buttons.forEach(btn => {
    btn.onclick = async () => {
      currentSecurityFilter = btn.dataset.securityFilter || "all"

      buttons.forEach(b => b.classList.remove("is-active"))
      btn.classList.add("is-active")

      await loadSecurity()
    }
  })
}

document.addEventListener("DOMContentLoaded", () => {
  const openBtn = document.getElementById("btn-open-security-sim")
  const closeBtn = document.getElementById("sec-sim-close")
  const cancelBtn = document.getElementById("sec-sim-cancel")
  const submitBtn = document.getElementById("sec-sim-submit")

  if (openBtn) openBtn.addEventListener("click", openSimulationPanel)
  if (closeBtn) closeBtn.addEventListener("click", closeSimulationPanel)
  if (cancelBtn) cancelBtn.addEventListener("click", closeSimulationPanel)
  if (submitBtn) submitBtn.addEventListener("click", submitSimulationForm)

  bindFilterButtons()

  loadAll()

  if (refreshHandle) {
    clearInterval(refreshHandle)
  }

  refreshHandle = setInterval(loadAll, 4000)
})