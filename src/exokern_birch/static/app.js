const $ = (id) => document.getElementById(id)
const el = (tag, text, cls) => {
  const node = document.createElement(tag)
  if (text !== undefined) node.textContent = text
  if (cls) node.className = cls
  return node
}
const copy = {
  edit: ["Customize project display", "Projektanzeige anpassen"],
  by: ["by", "von"],
  lab: ["Simulation lab", "Simulationslabor"],
  workspace: ["Project display", "Projektanzeige"],
  private: [
    "Saved locally for this project only. Leave the name blank to use the project name.",
    "Nur in diesem Projekt gespeichert. Ein leeres Feld übernimmt den Projektnamen.",
  ],
  displayName: ["Display name", "Anzeigename"],
  ownLogo: ["Your logo · PNG, JPEG, WebP · 2 MB", "Eigenes Logo · PNG, JPEG, WebP · 2 MB"],
  removeLogo: ["Remove logo", "Logo entfernen"],
  apply: ["Apply", "Übernehmen"],
  invalidLogo: [
    "Check the file format, size (2 MB, 4 MP) and project permissions.",
    "Dateiformat, Größe (2 MB, 4 MP) und Schreibrechte prüfen.",
  ],
  capture: ["Record", "Aufnahme"],
  library: ["Episodes", "Episoden"],
  coverage: ["Coverage", "Abdeckung"],
  local: ["Local session", "Lokal"],
  robot: ["Robot", "Roboter"],
  episode: ["Episode", "Episode"],
  duration: ["Duration", "Dauer"],
  offset: ["Time offset", "Zeitversatz"],
  free: ["Free storage", "Speicher frei"],
  start: ["Start recording", "Aufnahme starten"],
  stop: ["Stop recording", "Aufnahme stoppen"],
  idle: ["Preview", "Vorschau"],
  recording: ["Recording", "Aufnahme"],
  review: ["Review", "Prüfen"],
  streams: ["Input streams", "Datenströme"],
  telemetry: ["Robot state", "Roboterzustand"],
  discard: ["Discard", "Verwerfen"],
  failed: ["Mark failed", "Als fehlgeschlagen markieren"],
  keep: ["Save episode", "Episode speichern"],
  note: ["Note", "Notiz"],
  cancel: ["Cancel", "Abbrechen"],
  discardQuestion: ["Discard this episode?", "Episode verwerfen?"],
  recoverable: [
    "The original stays in your project. This take will be excluded from export.",
    "Die Originalaufnahme bleibt im Projekt und wird vom Export ausgeschlossen.",
  ],
  simulation: ["Simulation", "Simulation"],
  replay: ["Recording replay", "Wiedergabe"],
  live: ["Observation only", "Nur Beobachtung"],
  overview: ["Overview", "Übersicht"],
  base: ["Base", "Basis"],
  elbow: ["Elbow", "Ellbogen"],
  lift: ["Lift", "Hub"],
  wrist: ["Wrist", "Handgelenk"],
  outside: ["External", "Extern"],
  state: ["State", "Zustand"],
  action: ["Target actions", "Zielaktionen"],
  gripper: ["Gripper", "Greifer"],
  saved: ["Saved", "Gespeichert"],
  discarded: ["Discarded", "Verworfen"],
  negative: ["Failed", "Fehlgeschlagen"],
  integrity: [
    "Evidence changed or missing. Excluded from coverage and training. Check the original with birch audit.",
    "Belege verändert oder unvollständig. Von Abdeckung und Training ausgeschlossen. Original mit birch audit prüfen.",
  ],
  repeat_source: [
    "This source already counts toward coverage.",
    "Diese Quelle zählt bereits zur Abdeckung.",
  ],
  duplicate_content: [
    "Same recording content already counted.",
    "Eine inhaltsgleiche Aufnahme wurde bereits gezählt.",
  ],
  other_profile: [
    "Recorded with a different signal profile.",
    "Mit einem anderen Signalprofil aufgenommen.",
  ],
  unreviewed_derivation: [
    "Derived actions still require review.",
    "Abgeleitete Aktionen müssen noch geprüft werden.",
  ],
  noInput: ["Waiting for data", "Warte auf Daten"],
  notMeasured: ["Unverified", "Ungeprüft"],
  idleHint: [
    "Only this simulation is playing. No hardware connected.",
    "Diese Simulation läuft ohne angeschlossene Hardware.",
  ],
  fileHint: [
    "Local playback of recorded data. No commands are sent.",
    "Lokale Wiedergabe. Es werden keine Befehle gesendet.",
  ],
  liveHint: [
    "Recording only. Control remains on the robot.",
    "Nur Datenerfassung. Die Steuerung bleibt beim Roboter.",
  ],
  noKey: [
    "Open the complete session link from your terminal.",
    "Öffne den vollständigen Sitzungslink aus deinem Terminal.",
  ],
  lost: [
    "Recorder unreachable. Check the running process before continuing.",
    "Recorder nicht erreichbar. Prüfe den laufenden Prozess, bevor du fortfährst.",
  ],
  ready: ["Signal checks passed", "Signalprüfung bestanden"],
  blocked: ["Review needed before export", "Prüfung vor dem Export nötig"],
  outcome_pending: ["Process result pending", "Prozessergebnis offen"],
  outcome_failed: ["Process criterion missed", "Prozesskriterium verfehlt"],
  outcome_met: ["Process criterion met", "Prozesskriterium erfüllt"],
  outcome_changed: ["Measurement changed", "Messnachweis geändert"],
  pairs: ["Unseen combinations to review", "Noch zu prüfende Kombinationen"],
  scope: [
    "Signal checks do not establish task success.",
    "Die Signalprüfung belegt keinen Aufgabenerfolg.",
  ],
  close: ["Gripper closed at ", "Greiferschluss bei "],
  inspect: ["Check", "Prüfen"],
  missing_grip_close: [
    "No gripper closing event. Check the feedback channel and calibration.",
    "Kein Greiferschluss erkannt. Rückmeldung und Kalibrierung prüfen.",
  ],
  action_target_unknown: [
    "No target actions. Define how the policy will learn from this demonstration.",
    "Zielaktionen fehlen. Kläre, wie sie für das Lernverfahren gewonnen werden.",
  ],
  sync_exceeded: [
    "Time offset exceeds the project tolerance.",
    "Der Zeitversatz überschreitet die Toleranz im Projekt.",
  ],
  clock_unverified: [
    "A shared time reference has not been established.",
    "Die gemeinsame Zeitbasis ist ungeprüft.",
  ],
  pilot: ["Record diagnostic", "Diagnose aufnehmen"],
  pilotOnly: ["Diagnostic only", "Nur Diagnose"],
  diagnostic_only: [
    "Diagnostic recording. Excluded from training.",
    "Diagnoseaufnahme. Vom Training ausgeschlossen.",
  ],
  timePending: ["Check time reference", "Zeitbezug prüfen"],
  eventChecked: ["Reference events checked", "Referenzereignisse geprüft"],
  errorBound: ["Estimated clock error up to", "Geschätzter Zeitfehler bis"],
  clock_evidence_missing: [
    "Compare reference events across streams and check when each timestamp is taken.",
    "Vergleiche gemeinsame Referenzereignisse der Datenströme und prüfe, wann die Zeitstempel gesetzt werden.",
  ],
  clock_reset: [
    "Clock moved backwards. Check the source and start a new session.",
    "Uhr zurückgesprungen. Quelle prüfen und eine neue Sitzung beginnen.",
  ],
  timing_budget: [
    "Offset and uncertainty together exceed the tolerance.",
    "Versatz und Unsicherheit überschreiten zusammen die Toleranz.",
  ],
  timing_expired: [
    "The time check does not cover this interval. Repeat it.",
    "Der Zeitnachweis deckt diesen Zeitraum nicht ab. Wiederhole die Prüfung.",
  ],
  reference_ahead: [
    "Reference times are ahead of live samples. Check the session and time base.",
    "Referenzzeiten liegen nach den aktuellen Messwerten. Prüfe Sitzung und Zeitbasis.",
  ],
  timing_window_short: [
    "Timing evidence expires before the shortest take ends. Repeat the check.",
    "Der Zeitnachweis läuft vor Ende der kürzesten Aufnahme ab. Wiederhole die Prüfung.",
  ],
  drift_budget: [
    "Projected clock drift exceeds the timing budget. Check synchronization again.",
    "Die erwartete Uhrenabweichung überschreitet die Toleranz. Prüfe die Synchronisierung erneut.",
  ],
  timing_profile_changed: ["Recheck the changed profile.", "Geändertes Profil erneut prüfen."],
  timing_origin: [
    "Check whether this evidence comes from a simulation.",
    "Prüfe, ob der Zeitnachweis aus einer Simulation stammt.",
  ],
  clock_domains: ["Check the time base of each source.", "Zeitbasis jeder Quelle prüfen."],
  clock_streams: [
    "The reference does not cover these streams.",
    "Der Nachweis passt nicht zu den Datenströmen.",
  ],
  mapping_missing: [
    "Document the clock mapping applied upstream.",
    "Dokumentiere die Umrechnung zwischen den Uhren.",
  ],
  stamp_semantics: ["Check what this timestamp represents", "Bedeutung dieses Zeitstempels prüfen"],
  event_order: [
    "Check the order of reference events.",
    "Reihenfolge der Referenzereignisse prüfen.",
  ],
  event_incomplete: [
    "Reference events incomplete or duplicated.",
    "Referenzereignisse unvollständig oder doppelt.",
  ],
  waiting: ["Waiting for more samples", "Warte auf weitere Messwerte"],
  stream_lag: ["Stream lag", "Verzögerter Datenstrom"],
  no_overlap: ["No time overlap", "Keine zeitliche Überlappung"],
  reserved_for_evaluation: [
    "Reserved for evaluation. Excluded from training.",
    "Für die Auswertung reserviert. Vom Training ausgeschlossen.",
  ],
  too_short: ["The episode is too short.", "Die Aufnahme ist zu kurz."],
  interrupted: ["Recording was interrupted.", "Die Aufnahme wurde unterbrochen."],
  incomplete_capture: [
    "Recording incomplete. Preserve the source file.",
    "Aufnahme unvollständig. Originaldatei sichern.",
  ],
  grip_range: [
    "Gripper feedback outside its declared range.",
    "Greiferwert außerhalb des angegebenen Bereichs.",
  ],
  validate_derived_targets: [
    "Check the derived action labels independently.",
    "Abgeleitete Zielaktionen unabhängig prüfen.",
  ],
  over_limit: [
    "Episode exceeded the configured limit.",
    "Die Episode überschreitet das vorgegebene Zeitlimit.",
  ],
  partial: ["Incomplete time range", "Unvollständiger Zeitraum"],
  missing: ["Missing", "Fehlt"],
  order: ["Check timestamps", "Zeitstempel prüfen"],
  rate: ["Unexpected rate", "Unerwartete Rate"],
  gap: ["Data gap", "Datenlücke"],
  identical_frames: ["Repeated image", "Identische Bilder"],
  noEpisodes: [
    "Record and save a take to inspect it here.",
    "Nimm eine Episode auf und speichere sie, um sie hier zu prüfen.",
  ],
  position: ["Start position", "Startposition"],
  orientation: ["Orientation", "Ausrichtung"],
  center: ["Center", "Mitte"],
  "rear-left": ["Rear left", "Hinten links"],
  "rear-right": ["Rear right", "Hinten rechts"],
  straight: ["Straight", "Gerade"],
  angled: ["Angled", "Verdreht"],
  unknown: ["Not labeled", "Nicht markiert"],
  noCoverage: [
    "This profile has no defined coverage targets.",
    "Für dieses Profil sind keine Abdeckungsziele definiert.",
  ],
  countHint: [
    "Counts use distinct original demonstrations that passed signal checks with the current setup. Labels are supplied at review.",
    "Gezählt werden unterschiedliche Originalaufnahmen mit bestandener Signalprüfung im aktuellen Aufbau. Die Zuordnung erfolgt bei der Sichtprüfung.",
  ],
  next: ["Missing variants", "Fehlende Varianten"],
  changed: [
    "Project configuration changed. Review this take before reuse.",
    "Projektkonfiguration geändert. Vor der Wiederverwendung erneut prüfen.",
  ],
  chart: ["Scale per channel", "Je Kanal skaliert"],
  expand: ["Enlarge", "Vergrößern"],
  frame: ["Preview frame", "Vorschaubild"],
  readyLabel: ["Signal check", "Signalprüfung"],
  source: ["Source", "Quelle"],
  taken: [
    "Take saved. Review the next demonstration.",
    "Episode gespeichert. Prüfe die nächste Demonstration.",
  ],
  demoTask: ["Connector transfer", "Steckverbinder umsetzen"],
  current: ["Current", "Aktuell"],
}
let token = location.hash.startsWith("#key=")
  ? location.hash.slice(5)
  : sessionStorage.getItem("session-key")
if (token) sessionStorage.setItem("session-key", token)
history.replaceState(null, "", location.pathname)
let lang = localStorage.getItem("language"),
  page = "capture",
  snap,
  records,
  editKey,
  detailKey,
  focusedCamera
let busy = false,
  lastState,
  viewSerial = 0,
  imageNodes = {},
  lastTrace = [],
  currentProfile,
  lastStreamSignature,
  loadError = false
const t = (k) => copy[k]?.[lang === "de" ? 1 : 0] ?? k
const title = (str) => str[0].toUpperCase() + str.slice(1).replaceAll("_", " ")
const clock = (sec) =>
  String(Math.floor(sec / 60)).padStart(2, "0") +
  ":" +
  String(Math.floor(sec % 60)).padStart(2, "0") +
  "." +
  Math.floor((sec * 10) % 10)
const idLabel = (id) => String(Number(id)).padStart(3, "0")
const taskName = (profile) =>
  profile.task === "Connector transfer" && profile.method === "simulation"
    ? t("demoTask")
    : profile.task
function error(message) {
  $("notice").textContent = message || ""
  $("notice").hidden = !message
}
async function api(path, body) {
  if (!token) throw Error(t("noKey"))
  const opts = {
    headers: { Authorization: "Bearer " + token },
    cache: "no-store",
    signal: AbortSignal.timeout(12000),
  }
  if (body !== undefined) {
    opts.method = "POST"
    opts.headers["Content-Type"] = "application/json"
    opts.body = JSON.stringify(body)
  }
  const r = await fetch("/api/" + path, opts)
  const data = await r.json()
  if (!r.ok) throw Error(data.error || (r.status === 401 ? t("noKey") : t("lost")))
  return data
}
function translate() {
  document.documentElement.lang = lang
  document.querySelectorAll("[data-copy]").forEach((n) => (n.textContent = t(n.dataset.copy)))
  $("lang").textContent = lang === "de" ? "EN" : "DE"
  $("lang").setAttribute("aria-label", lang === "de" ? "EN · English" : "DE · Deutsch")
  $("closeView").setAttribute("aria-label", lang === "de" ? "Schließen" : "Close")
  $("capture").setAttribute("aria-label", t("capture"))
  $("signals").setAttribute("aria-label", t("telemetry"))
  document
    .querySelector("nav")
    .setAttribute("aria-label", lang === "de" ? "Arbeitsbereich" : "Workspace")
  if (snap) navigate(page)
}
function toggleButtons(flag) {
  busy = flag
  for (const id of ["save", "discard", "failed", "record", "confirmDiscard"]) $(id).disabled = flag
}
async function act(op, body) {
  if (busy) return
  toggleButtons(true)
  try {
    await api(op, body)
    error("")
    await refresh()
    if (op === "decision") {
      await list()
      detailKey = null
      if (page === "capture") display(snap)
    }
  } catch (e) {
    error(e.message)
  } finally {
    toggleButtons(false)
  }
}
function feedTitle(k) {
  return title(t(k.replace(/^camera\./, "")))
}
function createFeeds(parent, profile) {
  const nodes = {}
  parent.replaceChildren()
  for (const name of Object.keys(profile.cameras)) {
    const figure = el("figure"),
      img = el("img"),
      caption = el("figcaption")
    const info = el("span", "—"),
      empty = el("div", t("noInput"), "empty")
    caption.append(el("strong", feedTitle(name)), info)
    img.alt = feedTitle(name)
    img.hidden = true
    const button = el("button")
    button.setAttribute("aria-label", t("expand") + " " + feedTitle(name))
    button.innerHTML =
      '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M7 3H3v4m10-4h4v4M3 13v4h4m6 0h4v-4"/></svg>'
    button.onclick = () => {
      if (img.hidden) return
      focusedCamera = img
      $("view").src = img.src
      $("view").alt = img.alt
      $("enlarge").showModal()
    }
    figure.append(img, empty, caption, button)
    parent.append(figure)
    nodes[name] = { img, empty, info, button }
  }
  return nodes
}
function showImages(nodes, values) {
  for (const [name, { img, empty, button }] of Object.entries(nodes)) {
    const src = values[name]
    img.hidden = !src
    empty.hidden = !!src
    button.disabled = !src
    if (src && src !== img.src) img.src = src
    if (focusedCamera === img && src) $("view").src = src
    if (!src && focusedCamera === img) $("enlarge").close()
  }
}
function issue(c) {
  const [code, stream] = c.split(":")
  return stream
    ? t(code === "coverage" ? "partial" : code) +
        " · " +
        stream.split("/").map(feedTitle).join(" / ") +
        "."
    : t(code)
}
function explain(a) {
  const issues = [...a.blockers, ...a.warnings].map(issue)
  if (a.close_times_s?.length)
    issues.push(
      t("close") +
        a.close_times_s
          .map(
            (x) =>
              x.toLocaleString(lang, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " s",
          )
          .join(", ") +
        ".",
    )
  return [...issues, t("scope")].join("  ")
}
function review(record) {
  $("review").hidden = !record
  if (!record) {
    editKey = null
    return
  }
  const { id, audit, profile } = record
  $("reviewTitle").textContent =
    t("episode") +
    " " +
    idLabel(id) +
    " · " +
    t(audit.eligible ? (profile.criterion ? "outcome_pending" : "ready") : "blocked")
  $("reviewText").textContent =
    explain(audit) +
    (profile.criterion ? " " + t("outcome_pending") + " · " + profile.criterion.signal : "")
  if (editKey === id && $("reviewForm").lang === lang) return
  const same = editKey === id
  const values = new Map(
    [...$("reviewForm").querySelectorAll("select")].map((n) => [n.name, n.value]),
  )
  editKey = id
  $("reviewForm").lang = lang
  if (!same) $("note").value = ""
  $("reviewForm")
    .querySelectorAll("label:has(select)")
    .forEach((n) => n.remove())
  for (const [k, options] of Object.entries(profile.coverage)) {
    const label = el("label"),
      select = el("select")
    select.name = k
    select.add(new Option(t("unknown"), ""))
    for (const value of options) select.add(new Option(t(value), value))
    if (same && values.has(k)) select.value = values.get(k)
    if (Object.hasOwn(profile.reference_tags || {}, k)) {
      select.value = profile.reference_tags[k]
      select.disabled = true
    }
    label.append(el("span", title(t(k))), select)
    $("reviewForm").append(label)
  }
}
let traceTime
let rowNodes = []
function legend(profile) {
  rowNodes = profile.state.names.map((name, i) => {
    const node = el("div", undefined, "signal")
    const canvas = el("canvas")
    canvas.setAttribute("aria-hidden", "true")
    const value = el("span", "—", "reading")
    const label = el("span", title(t(name)))
    label.title = name
    node.append(label, canvas, value)
    return { node, canvas, value, unit: profile.state.units[i] }
  })
  $("signals").replaceChildren(...rowNodes.map((r) => r.node))
}
function updateTrace(points, profile, at) {
  lastTrace = points
  currentProfile = profile
  traceTime = at
  const dpr = window.devicePixelRatio || 1
  const first = points[0]?.[0] ?? 0
  const end = points.at(-1)?.[0] ?? first
  const span = end - first
  const stamp = at ?? end
  const selected = points.length
    ? points.reduce((a, b) => (Math.abs(b[0] - stamp) < Math.abs(a[0] - stamp) ? b : a))
    : null
  $("window").textContent = t("chart") + " · " + span.toFixed(1) + " s"
  for (const [k, row] of rowNodes.entries()) {
    const { canvas, value, unit } = row
    const w = canvas.clientWidth,
      h = canvas.clientHeight
    if (!w || !h) continue
    if (canvas.width !== Math.round(w * dpr)) canvas.width = Math.round(w * dpr)
    if (canvas.height !== Math.round(h * dpr)) canvas.height = Math.round(h * dpr)
    const c = canvas.getContext("2d")
    c.setTransform(dpr, 0, 0, dpr, 0, 0)
    c.clearRect(0, 0, w, h)
    const current = selected?.[1]?.[k]
    const percent = unit === "fraction"
    const numeric = Number.isFinite(current)
      ? (percent ? 100 * current : current).toLocaleString(lang, {
          maximumFractionDigits: percent ? 1 : 4,
          signDisplay: "negative",
        })
      : "—"
    const label = numeric + " " + (percent ? "%" : unit)
    if (value.textContent !== label) value.textContent = label
    if (!span) continue
    const values = points.map((p) => p[1][k])
    const low = Math.min(...values),
      high = Math.max(...values),
      range = Math.max(high - low, 0.0001)
    const x = (t) => 3 + ((w - 6) * (t - first)) / span
    const y = (v) => 4 + (h - 8) * (0.5 - (v - (low + high) / 2) / range)
    c.lineWidth = 1
    c.strokeStyle = "#1717171f"
    c.beginPath()
    for (let j = 0; j <= 4; j++) {
      const col = 3 + Math.round(((w - 6) * j) / 4) + 0.5
      c.moveTo(col, 0)
      c.lineTo(col, h)
    }
    c.stroke()
    c.strokeStyle = "#171717"
    c.lineWidth = 1.45
    c.beginPath()
    points.forEach(([s, v], i) => {
      if (
        i === 0 ||
        (points.length > 2 && s - points[i - 1][0] > (2.5 * span) / (points.length - 1))
      )
        c.moveTo(x(s), y(v[k]))
      else c.lineTo(x(s), y(v[k]))
    })
    c.stroke()
    c.fillStyle = "#a63f18"
    const px = x(selected[0])
    if (at != null) c.fillRect(px - 0.5, 0, 1, h)
    c.fillRect(px - 2.5, y(current) - 2.5, 5, 5)
  }
}
function display(s) {
  const p = s.profile,
    r = s.review
  document.body.classList.toggle("is-recording", s.state === "recording")
  $("context").textContent = t(s.origin) + "   /   " + t("capture")
  $("title").textContent = taskName(p)
  $("stateText").textContent = t(s.state)
  $("record").hidden = !!r
  $("record").disabled =
    busy ||
    !token ||
    !!s.fault ||
    (s.origin === "live" && !s.streams.state.present && s.state !== "recording")
  const check = r ? r.audit.timing : s.preflight
  const diagnostic =
    s.state === "recording" ? s.diagnostic : s.origin === "live" ? check?.pilot_only : s.diagnostic
  $("record").lastElementChild.textContent = t(
    s.state === "recording" ? "stop" : check?.pilot_only ? "pilot" : "start",
  )
  $("clockGate").hidden = !!r || !check
  if (check && !r) {
    const pending = check.issues.length > 0
    $("clockGate").toggleAttribute("data-pending", pending || !!diagnostic)
    $("clockTitle").textContent = t(
      diagnostic ? "pilotOnly" : pending ? "timePending" : "eventChecked",
    )
    $("clockCheck").textContent = [
      ...(diagnostic ? [t("diagnostic_only")] : []),
      ...check.issues.map(issue),
      ...(check.bound_ms != null
        ? [
            t("errorBound") +
              " " +
              check.bound_ms.toLocaleString(lang, { maximumFractionDigits: 3 }) +
              " ms.",
          ]
        : []),
    ].join(" ")
  }
  $("robot").textContent = p.robot
  $("ep").textContent = idLabel(
    r?.id || (s.state === "recording" ? s.id : Number(records?.episodes[0]?.id || 0) + 1),
  )
  $("timer").textContent = clock(r?.audit.duration_s ?? s.elapsed)
  const skew = r ? r.audit.sync_ms : check ? check.observed_skew_ms : s.skew_ms
  $("skew").textContent =
    skew == null ||
    p.clock === "unknown" ||
    (s.origin !== "simulation" && check?.status !== "event_checked")
      ? t("notMeasured")
      : skew.toFixed(1) + " ms"
  $("free").textContent =
    s.storage >= 1e12 ? (s.storage / 1e12).toFixed(2) + " TB" : (s.storage / 1e9).toFixed(1) + " GB"
  const streams = []
  for (const [name, status] of Object.entries(s.streams)) {
    const img = name.startsWith("camera.")
    const hz = r ? r.audit.streams[name]?.hz : status.hz
    const rate = hz == null ? "—" : hz + (img ? " FPS" : " Hz")
    if (img && imageNodes[name.slice(7)]) imageNodes[name.slice(7)].info.textContent = rate
    const row = el("div")
    row.append(el("dt", feedTitle(name)), el("dd", rate))
    streams.push(row)
  }
  if (!p.action) {
    const row = el("div")
    row.append(el("dt", t("action")), el("dd", t("missing")))
    streams.push(row)
  }
  if (p.gripper) {
    const gr = p.gripper,
      v = s.latest.state?.[p.state.names.indexOf(gr.name)]
    const label = el("div")
    label.append(
      el("dt", t("gripper")),
      el("dd", v == null ? "—" : Math.round((100 * (v - gr.open)) / (gr.closed - gr.open)) + " %"),
    )
    streams.push(label)
  }
  const signature = streams.map((el) => el.textContent).join("|")
  if (lastStreamSignature !== signature) {
    $("inputs").replaceChildren(...streams)
    lastStreamSignature = signature
  }
  review(r)
  updateTrace(s.trace, p)
  if (s.fault) error(s.fault)
}
async function list() {
  records = await api("episodes")
  $("count").textContent = records.episodes.length
}
async function detail(rec) {
  const serial = ++viewSerial
  const { id, audit, profile } = rec
  detailKey = id
  document
    .querySelectorAll("#takes button")
    .forEach((b) =>
      b.dataset.id === id
        ? b.setAttribute("aria-current", "true")
        : b.removeAttribute("aria-current"),
    )
  const box = $("detail")
  if (rec.excluded?.includes("integrity")) {
    box.replaceChildren(
      el("h2", t("episode") + " " + idLabel(id)),
      el("p", t("integrity"), "explain"),
    )
    return
  }
  const heading = el("h2", t("episode") + " " + idLabel(id) + " · " + taskName(profile))
  const hint = el("p", t(audit.eligible ? "ready" : "blocked") + " · " + explain(audit), "explain")
  box.replaceChildren(heading, hint)
  for (const code of rec.excluded || []) {
    if (
      ["repeat_source", "duplicate_content", "other_profile", "unreviewed_derivation"].includes(
        code,
      )
    )
      box.append(el("p", t(code), "explain"))
  }
  if (rec.outcome)
    box.append(
      el("p", t("outcome_" + rec.outcome.status) + " · " + profile.criterion.signal, "explain"),
    )
  if (rec.note) box.append(el("p", rec.note, "explain"))
  if (rec.context_changed) box.append(el("p", t("changed"), "explain"))
  if (!rec.sha256 || audit.blockers.includes("incomplete_capture")) return
  const feeds = el("div", undefined, "cameras")
  const nodes = createFeeds(feeds, profile)
  for (const [name, node] of Object.entries(nodes)) {
    const hz = audit.streams["camera." + name]?.hz
    node.info.textContent = hz ? hz + " FPS" : "—"
  }
  const control = el("input")
  control.type = "range"
  control.min = 0
  control.max = audit.duration_s
  control.step = 0.01
  control.value = 0
  control.setAttribute("aria-label", t("frame"))
  const time = el("p", "00:00", "mono")
  const holder = el("div")
  box.append(feeds, control, time, holder)
  holder.append($("plot"))
  const record = await api("episodes/" + id)
  if (serial !== viewSerial) return
  legend(profile)
  updateTrace(record.trace, profile)
  let position = 0
  async function seek() {
    const request = ++position
    const at = Number(control.value)
    time.textContent = clock(at) + " / " + clock(audit.duration_s)
    updateTrace(record.trace, profile, at)
    const values = await api("episodes/" + id + "/frames?at=" + at)
    if (position === request && serial === viewSerial) showImages(nodes, values)
  }
  let due
  control.oninput = () => {
    clearTimeout(due)
    due = setTimeout(() => seek().catch((e) => error(e.message)), 55)
  }
  await seek()
}
function renderLibrary() {
  const takes = $("takes")
  takes.replaceChildren()
  $("parking").append($("plot"))
  $("detail").hidden = !records.episodes.length
  if (!records.episodes.length) {
    takes.append(el("p", t("noEpisodes")))
    return
  }
  for (const item of records.episodes) {
    const b = el("button"),
      row = el("span"),
      label = { keep: "saved", discard: "discarded", failed: "negative" }[item.decision]
    row.append(
      el("span", t("episode") + " " + idLabel(item.id)),
      el("span", item.audit ? clock(item.audit.duration_s) : "—", "mono"),
    )
    b.append(row, el("span", label ? t(label) + " · " + t(item.origin) : t("notMeasured"), "mono"))
    b.dataset.id = item.id
    b.onclick = () => {
      $("parking").append($("plot"))
      detail(item).catch((e) => error(e.message))
    }
    takes.append(b)
  }
  detail(records.episodes.find((r) => r.id === detailKey) || records.episodes[0]).catch((e) =>
    error(e.message),
  )
}
function renderCoverage() {
  const box = $("distribution")
  const { coverage, episodes } = records
  box.replaceChildren(el("h2", taskName(snap.profile)), el("p", t("countHint")))
  if (!Object.keys(coverage).length) box.append(el("p", t("noCoverage")))
  const missing = []
  for (const [name, counts] of Object.entries(coverage)) {
    box.append(el("h3", title(t(name))))
    for (const [value, n] of Object.entries(counts)) {
      const line = el("div", undefined, "group"),
        meter = el("meter")
      meter.max = Math.max(...Object.values(counts), 1)
      meter.value = n
      meter.setAttribute("aria-label", t(value))
      line.append(el("span", t(value)), meter, el("small", n))
      box.append(line)
      if (!n) missing.push(t(value))
    }
  }
  if (missing.length) box.append(el("h3", t("next")), el("p", missing.join(" · ")))
  if (records.missing_pairs?.length) {
    box.append(el("h3", t("pairs")))
    for (const pair of records.missing_pairs.slice(0, 5)) {
      box.append(
        el(
          "p",
          Object.entries(pair)
            .map(([k, v]) => title(t(k)) + " · " + t(v))
            .join("  /  "),
        ),
      )
    }
  }
  if (!episodes.length) box.append(el("p", t("noEpisodes")))
}
function navigate(key) {
  page = key
  viewSerial++
  document.querySelectorAll("[data-page]").forEach((n) => {
    if (n.dataset.page === page) n.setAttribute("aria-current", "page")
    else n.removeAttribute("aria-current")
    $(n.dataset.page).hidden = n.dataset.page !== page
  })
  $("actions").hidden = key !== "capture"
  if (!snap) return
  $("scope").textContent = t(
    { simulation: "idleHint", replay: "fileHint", live: "liveHint" }[snap.origin],
  )
  identity()
  $("title").textContent = t(key)
  $("context").textContent = t(snap.origin) + "   /   " + taskName(snap.profile)
  if (key === "capture") {
    $("parking").append($("plot"))
    legend(snap.profile)
    imageNodes = createFeeds($("cameras"), snap.profile)
    display(snap)
    frames()
  } else if (key === "library") renderLibrary()
  else renderCoverage()
}
async function refresh() {
  const data = await api("state")
  const first = !snap
  snap = data
  if (loadError) {
    error("")
    loadError = false
  }
  if (first) {
    lang = lang || data.lang
    try {
      settings = await api("workspace")
    } catch {
      settingsError = true
    }
    await list()
    translate()
  }
  document
    .querySelectorAll('[data-page]:not([data-page="capture"])')
    .forEach((n) => (n.disabled = snap.state === "recording"))
  if (
    (snap.state === "recording" || (snap.state === "review" && lastState === "recording")) &&
    page !== "capture"
  )
    navigate("capture")
  if (page === "capture") display(snap)
  lastState = snap.state
}
async function frames() {
  if (!snap || page !== "capture" || document.hidden || !Object.keys(imageNodes).length) return
  const target = imageNodes
  try {
    const values = await api("frames")
    showImages(target, values)
  } catch {
    showImages(target, {})
  }
}
async function tick() {
  try {
    await refresh()
  } catch (e) {
    error(e.message === t("noKey") ? e.message : t("lost"))
    loadError = true
    $("record").disabled = true
    $("stateText").textContent = "—"
    showImages(imageNodes, {})
  }
  if (token) setTimeout(tick, document.hidden ? 1500 : 200)
}
async function video() {
  if (!document.hidden) await frames()
  if (token) setTimeout(video, document.hidden ? 1200 : 90)
}
function decide(decision) {
  const tags = Object.fromEntries(
    [...$("reviewForm").querySelectorAll("select")]
      .filter((s) => s.value)
      .map((s) => [s.name, s.value]),
  )
  act("decision", { decision, id: editKey, tags, note: $("note").value })
}
$("lang").onclick = () => {
  lang = lang === "de" ? "en" : "de"
  localStorage.setItem("language", lang)
  translate()
}
$("record").onclick = () =>
  snap.state === "recording"
    ? act("stop", { id: snap.id })
    : act("start", { diagnostic: !!snap.preflight?.pilot_only })
$("save").onclick = () => decide("keep")
$("failed").onclick = () => decide("failed")
$("discard").onclick = () => $("confirm").showModal()
$("cancel").onclick = () => $("confirm").close()
$("confirmDiscard").onclick = () => {
  $("confirm").close()
  decide("discard")
}
$("closeView").onclick = () => $("enlarge").close()
$("enlarge").onclose = () => {
  focusedCamera = null
  $("view").removeAttribute("src")
}
document.querySelectorAll("[data-page]").forEach(
  (n) =>
    (n.onclick = () => {
      if (records) navigate(n.dataset.page)
    }),
)
let settings = { name: "", logo: "" },
  settingsError = false,
  removeLogo = false
function identity() {
  const fallback = snap.origin === "simulation" && snap.project === "demo" ? t("lab") : snap.project
  const name = settings.name || fallback
  $("workspaceName").textContent = name
  document.title = name + " · BIRCH"
  $("identity").disabled = false
  $("identity").title = t("edit")
  $("identity").setAttribute("aria-label", name + " · " + t("edit"))
  $("newName").placeholder = fallback
  $("logo").hidden = !settings.logo
  if (settings.logo) $("logo").src = "data:image/png;base64," + settings.logo
  else $("logo").removeAttribute("src")
  $("tabIcon").href = settings.logo ? $("logo").src : "data:,"
}
$("identity").onclick = () => {
  $("newName").value = settings.name
  $("newLogo").value = ""
  removeLogo = false
  $("noLogo").hidden = !settings.logo
  $("workspaceIssue").textContent = settingsError ? t("invalidLogo") : ""
  $("personalize").showModal()
}
$("closeSettings").onclick = () => $("personalize").close()
$("noLogo").onclick = () => {
  removeLogo = true
  $("newLogo").value = ""
  $("noLogo").hidden = true
}
$("apply").onclick = async () => {
  $("apply").disabled = true
  try {
    let logo = removeLogo ? "" : settings.logo
    const file = $("newLogo").files[0]
    if (file) {
      if (!file.size || file.size > 2000000) throw Error()
      const reader = new FileReader()
      logo = await new Promise((resolve, reject) => {
        reader.onload = () => resolve(reader.result.split(",")[1])
        reader.onerror = reject
        reader.readAsDataURL(file)
      })
    }
    settings = await api("workspace", { name: $("newName").value, logo })
    settingsError = false
    identity()
    $("personalize").close()
  } catch {
    $("workspaceIssue").textContent = t("invalidLogo")
  } finally {
    $("apply").disabled = false
  }
}
window.addEventListener("resize", () => {
  if (currentProfile) updateTrace(lastTrace, currentProfile, traceTime)
})
tick()
video()
