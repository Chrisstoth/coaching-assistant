import { flushOfflineSaves, queueRegisterSave, queueSessionNote } from './offlineQueue'

const BASE = '/api'
const TOKEN_KEY = 'lanewatch_ai_token'
const LEGACY_TOKEN_KEY = 'dx_token'

export function getToken() {
  const token = localStorage.getItem(TOKEN_KEY) || localStorage.getItem(LEGACY_TOKEN_KEY)
  if (token && !localStorage.getItem(TOKEN_KEY)) {
    localStorage.setItem(TOKEN_KEY, token)
    localStorage.removeItem(LEGACY_TOKEN_KEY)
  }
  return token
}
export function setToken(t) {
  localStorage.setItem(TOKEN_KEY, t)
  localStorage.removeItem(LEGACY_TOKEN_KEY)
}
export function clearToken() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(LEGACY_TOKEN_KEY)
}

// The season plan as a spreadsheet (season calendar, macros, mesos, micro
// layout), saved straight to the device so it can be shared.
export async function downloadPlanExport(params = {}) {
  const qs = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ''),
  ).toString()
  const token = getToken()
  const res = await fetch(`${BASE}/season/export${qs ? '?' + qs : ''}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (!res.ok) throw new Error(`Export failed (${res.status})`)
  const match = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '')
  const url = URL.createObjectURL(await res.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = match ? match[1] : 'season-plan.xlsx'
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}

async function request(method, path, body = null, isFormData = false, options = {}) {
  const token = getToken()
  const headers = isFormData ? {} : { 'Content-Type': 'application/json' }
  if (token) headers['Authorization'] = `Bearer ${token}`
  const { base = BASE, ...fetchOptions } = options
  const opts = { method, headers, ...fetchOptions }
  if (body) opts.body = isFormData ? body : JSON.stringify(body)
  const res = await fetch(`${base}${path}`, opts)
  if (res.status === 401) {
    clearToken()
    window.location.href = '/login'
    const error = new Error('Session expired. Sign in again to sync saved changes.')
    error.status = 401
    throw error
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    const detail = err.detail
    const msg = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(d => d.msg || JSON.stringify(d)).join(', ') : JSON.stringify(detail) || `HTTP ${res.status}`
    const error = new Error(msg)
    error.status = res.status
    throw error
  }
  if (res.status === 204) return null
  return res.json()
}

function timeoutSignal(ms) {
  return typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? { signal: AbortSignal.timeout(ms) } : {}
}

function isOffline() {
  return typeof navigator !== 'undefined' && navigator.onLine === false
}

// No answer, or the proxy in front of the API gave up waiting for one.
function isServerUnreachable(error) {
  return error instanceof TypeError
    || error?.name === 'AbortError'
    || error?.name === 'TimeoutError'
    || [408, 425, 429].includes(error?.status)
    || error?.status >= 500
}

// The API sleeps after a quiet spell and can take up to a minute to wake. The
// proxy in front of it gives up sooner than that, so a tap made while it is
// asleep fails even though the server is on its way up. This keeps asking
// until it answers (or `timeoutMs` passes); callers share one wait.
let waking = null
export function wakeServer(timeoutMs = 90000) {
  if (!waking) {
    waking = (async () => {
      const deadline = Date.now() + timeoutMs
      while (Date.now() < deadline) {
        if (!isOffline()) {
          try {
            const res = await fetch(`${BASE}/health`, { cache: 'no-store', ...timeoutSignal(15000) })
            if (res.ok) return true
          } catch {
            // Still asleep.
          }
        }
        await new Promise(resolve => setTimeout(resolve, 2000))
      }
      return false
    })().finally(() => { waking = null })
  }
  return waking
}

// Runs a call that is safe to repeat. If the server is asleep it waits for it
// to wake and tries again, instead of failing on the first tap. `onWaking`
// hears when it starts waiting, so the screen can say so.
export async function whenAwake(call, { onWaking, attempts = 3 } = {}) {
  for (let attempt = 1; ; attempt++) {
    try {
      return await call()
    } catch (error) {
      if (attempt >= attempts || isOffline() || !isServerUnreachable(error)) throw error
      onWaking?.()
      if (!(await wakeServer())) throw error
    }
  }
}

// Live conversation (replies streamed as they are written, and the staff's
// voices) goes straight to the API server when its address is set at build
// time: a proxy in between can hold a streamed reply back until it is
// complete, which would undo the point of streaming it. Anything that fails
// that way is retried through the usual /api route.
export const LIVE_BASE = import.meta.env.VITE_LIVE_API || BASE

// Reading a document with AI can take over a minute (a gala schedule over three
// weekends took 75s), longer than the Netlify relay waits (~26s), so these go
// straight to the API server, falling back to the relay if it can't be reached.
async function slowRequest(method, path, body = null, isFormData = false) {
  if (LIVE_BASE !== BASE) {
    try {
      return await request(method, path, body, isFormData, { base: LIVE_BASE })
    } catch (error) {
      if (error.status) throw error
      // Couldn't reach the server directly; try through the relay.
    }
  }
  return request(method, path, body, isFormData)
}

export async function liveFetch(path, init) {
  const token = getToken()
  const headers = { 'Content-Type': 'application/json', ...(init.headers || {}) }
  if (token) headers.Authorization = `Bearer ${token}`
  const options = { ...init, headers }
  if (LIVE_BASE !== BASE) {
    try {
      return await fetch(`${LIVE_BASE}${path}`, options)
    } catch {
      // Unreachable directly; fall through to the proxy.
    }
  }
  return fetch(`${BASE}${path}`, options)
}

// A chat reply in Talk mode, as it is written: `onEvent` hears each sentence
// ({type: 'sentence', text, speaker}); the promise resolves with what the
// ordinary route returns. Errors carry the server's status, so a server
// without the live route (404/405) can be asked the ordinary way.
async function chatLive(path, body, onEvent = () => {}) {
  const res = await liveFetch(path, { method: 'POST', body: JSON.stringify(body) })
  if (res.status === 401) {
    clearToken()
    window.location.href = '/login'
    throw Object.assign(new Error('Session expired. Sign in again.'), { status: 401 })
  }
  if (!res.ok || !res.body) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw Object.assign(new Error(typeof err.detail === 'string' ? err.detail : `HTTP ${res.status}`),
      { status: res.status })
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (value) buffer += decoder.decode(value, { stream: true })
    let newline
    while ((newline = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, newline).trim()
      buffer = buffer.slice(newline + 1)
      if (!line) continue
      const event = JSON.parse(line)
      if (event.type === 'done') return event.result
      if (event.type === 'error') {
        throw Object.assign(new Error(typeof event.detail === 'string' ? event.detail : 'The reply did not complete.'),
          { status: event.status || 502 })
      }
      onEvent(event)
    }
    if (done) break
  }
  throw Object.assign(new Error('The reply was cut off.'), { status: 502 })
}

// One interview turn, as it happens. `onEvent` hears each event (a staff note,
// each sentence of the reply); the promise resolves with the final one.
async function profileWizardChatLive(swimmerId, messages, { retry = false, spoken = false } = {}, onEvent = () => {}) {
  const res = await liveFetch(`/swimmers/${swimmerId}/profile-wizard/chat-live`, {
    method: 'POST',
    body: JSON.stringify({ messages, retry, spoken }),
  })
  if (res.status === 401) {
    clearToken()
    window.location.href = '/login'
    throw Object.assign(new Error('Session expired. Sign in again.'), { status: 401 })
  }
  if (!res.ok || !res.body) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw Object.assign(new Error(typeof err.detail === 'string' ? err.detail : `HTTP ${res.status}`),
      { status: res.status })
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let last = null
  for (;;) {
    const { value, done } = await reader.read()
    if (value) buffer += decoder.decode(value, { stream: true })
    let newline
    while ((newline = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, newline).trim()
      buffer = buffer.slice(newline + 1)
      if (!line) continue
      const event = JSON.parse(line)
      if (event.type === 'error') throw Object.assign(new Error(event.detail), { status: 502 })
      if (event.type === 'done' || event.type === 'pending') last = event
      else onEvent(event)
    }
    if (done) break
  }
  if (!last) throw new Error('The reply was cut off. Your answer is saved; try the reply again.')
  return last.type === 'pending' ? { pending: true } : last
}

function isRetryableRegisterFailure(error) {
  return isOffline() || isServerUnreachable(error)
}

async function saveRegisterWithOfflineFallback(sessionId, data) {
  if (typeof navigator !== 'undefined' && !navigator.onLine) {
    return queueRegisterSave(sessionId, data)
  }
  try {
    const options = typeof AbortSignal !== 'undefined' && AbortSignal.timeout
      ? { signal: AbortSignal.timeout(15000) }
      : {}
    return await request('PUT', `/sessions/${sessionId}/register`, data, false, options)
  } catch (error) {
    if (isRetryableRegisterFailure(error)) return queueRegisterSave(sessionId, data)
    throw error
  }
}

// A note made poolside: saved now if there's signal, otherwise kept on the phone
// and sent when there is. The note's client_id makes a repeat harmless.
async function saveSessionNoteWithOfflineFallback(sessionId, note) {
  if (isOffline()) return { ...queueSessionNote(sessionId, note), note }
  try {
    return await request('POST', `/sessions/${sessionId}/notes`, note, false, timeoutSignal(15000))
  } catch (error) {
    if (isRetryableRegisterFailure(error)) return { ...queueSessionNote(sessionId, note), note }
    throw error
  }
}

export const api = {
  // Swimmers
  getSwimmers: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request('GET', `/swimmers${qs ? '?' + qs : ''}`)
  },
  getSwimmer: (id) => request('GET', `/swimmers/${id}`),
  createSwimmer: (data) => request('POST', '/swimmers', data),
  updateSwimmer: (id, data) => request('PUT', `/swimmers/${id}`, data),
  deleteSwimmer: (id) => request('DELETE', `/swimmers/${id}`),
  previewFoundationProfileImport: (data) => request('POST', '/swimmers/profile-foundations/import/preview', data),
  confirmFoundationProfileImport: (data) => request('POST', '/swimmers/profile-foundations/import/confirm', data),
  getSwimmerTimes: (id, params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request('GET', `/swimmers/${id}/times${qs ? '?' + qs : ''}`)
  },

  // Observations
  getObservations: (id, type) => {
    const qs = type && type !== 'all' ? `?obs_type=${type}` : ''
    return request('GET', `/swimmers/${id}/observations${qs}`)
  },
  addObservation: (id, data) => request('POST', `/swimmers/${id}/observations`, data),
  deleteObservation: (id, obsId) => request('DELETE', `/swimmers/${id}/observations/${obsId}`),

  // Unified profile — one synthesis across race, training, biological and
  // technical. The four single-domain calls below remain for older profiles.
  synthesiseUnifiedProfile: (id, { mode = 'auto', conversationContext } = {}) =>
    request('POST', `/swimmers/${id}/profile/synthesise-unified`, {
      mode,
      ...(conversationContext ? { conversation_context: conversationContext } : {}),
    }),
  getUnifiedProfile: (id) => request('GET', `/swimmers/${id}/profile/unified`),

  // Versioned profiles
  synthesiseRaceProfile: (id, conversationContext) => request('POST', `/swimmers/${id}/profile/race/synthesise`, conversationContext ? { conversation_context: conversationContext } : {}),
  synthesiseTrainingProfile: (id, conversationContext) => request('POST', `/swimmers/${id}/profile/training/synthesise`, conversationContext ? { conversation_context: conversationContext } : {}),
  synthesiseBiologicalProfile: (id, conversationContext) => request('POST', `/swimmers/${id}/profile/biological/synthesise`, conversationContext ? { conversation_context: conversationContext } : {}),
  synthesiseTechnicalProfile: (id, conversationContext) => request('POST', `/swimmers/${id}/profile/technical/synthesise`, conversationContext ? { conversation_context: conversationContext } : {}),
  getTechnicalProfiles: (id) => request('GET', `/swimmers/${id}/profile/technical`),
  synthesisePerformanceAnalysis: (id) => request('POST', `/swimmers/${id}/profile/performance/synthesise`),
  debugPerformancePrompt: (id) => request('GET', `/swimmers/${id}/profile/performance/debug-prompt`),
  getRaceProfiles: (id) => request('GET', `/swimmers/${id}/profile/race`),
  getTrainingProfiles: (id) => request('GET', `/swimmers/${id}/profile/training`),
  getBiologicalProfiles: (id) => request('GET', `/swimmers/${id}/profile/biological`),
  getPerformanceAnalyses: (id) => request('GET', `/swimmers/${id}/profile/performance`),
  deleteProfileVersions: (id, profileType) => request('DELETE', `/swimmers/${id}/profile/${profileType}`),
  getSwimmerContext: (id) => request('GET', `/swimmers/${id}/context`),
  getAttendanceStats: (id) => request('GET', `/swimmers/${id}/attendance-stats`),
  getBlockStatus: (id) => request('GET', `/swimmers/${id}/block-status`),

  // Load events
  getLoadEvents: (id) => request('GET', `/swimmers/${id}/load-events`),
  addLoadEvent: (id, data) => request('POST', `/swimmers/${id}/load-events`, data),
  updateLoadEvent: (id, eventId, data) => request('PATCH', `/swimmers/${id}/load-events/${eventId}`, data),
  deleteLoadEvent: (id, eventId) => request('DELETE', `/swimmers/${id}/load-events/${eventId}`),

  // Readiness
  generateReadiness: (id) => request('POST', `/swimmers/${id}/readiness`),

  // Profile conversation
  profileChat: (id, message) => request('POST', `/swimmers/${id}/profile/chat`, { message }),
  getConversation: (id) => request('GET', `/swimmers/${id}/profile/conversation`),

  // Session planner
  planSession: (data, options = {}) => request('POST', '/sessions/plan', data, false, options),
  extractSessionPhoto: (file, options = {}) => {
    const fd = new FormData()
    fd.append('file', file)
    return request('POST', '/sessions/plan/photo/extract', fd, true, options)
  },

  // Sessions
  getSessions: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request('GET', `/sessions${qs ? '?' + qs : ''}`)
  },
  getSession: (id) => request('GET', `/sessions/${id}`),
  // Sessions filtered by what they are: written, a regular day and time, group, swimmer, tags
  findSessions: (filters = {}) => {
    const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== '' && v != null)).toString()
    return request('GET', `/sessions/find${qs ? '?' + qs : ''}`)
  },
  getSessionFilterOptions: () => request('GET', '/sessions/find/options'),
  setSessionTags: (id, tags) => request('PUT', `/sessions/${id}/tags`, { tags }),

  // Session Builder (sessions written in the shared notation)
  newBuilderSession: (data) => request('POST', '/session-builder/sessions', data),
  getBuilderSession: (id) => request('GET', `/session-builder/sessions/${id}`),
  saveBuilderSession: (id, session, audience) => request('PUT', `/session-builder/sessions/${id}`, audience === undefined ? { session } : { session, audience }),
  getBuilderLastWeek: (id, pick) => request('GET', `/session-builder/sessions/${id}/last-week${pick ? `?pick=${pick}` : ''}`),
  copyBuilderSessionToNextWeek: (id) => request('POST', `/session-builder/sessions/${id}/copy-next-week`),
  // Written sessions, and moving a plan to another session
  getWrittenSessions: (range = {}) => {
    const qs = new URLSearchParams(range).toString()
    return request('GET', `/session-moves${qs ? '?' + qs : ''}`)
  },
  getMoveDay: (on) => request('GET', `/session-moves/day?on=${on}`),
  reviewSessionMoves: (moves) => request('POST', '/session-moves/review', { moves }),
  applySessionMoves: (moves, reviewed) => request('POST', '/session-moves', { moves, reviewed }),
  getBuilderSwimmers: (id) => request('GET', `/session-builder/sessions/${id}/swimmers`),
  saveBuilderGroupSwimmers: (id, session) => request('PUT', `/session-builder/sessions/${id}/group-swimmers`, { session }),
  setBuilderAudience: (id, audience) => request('PUT', `/session-builder/sessions/${id}/audience`, audience),
  getPlanGroups: (on, squad, sessionId) => request('GET', `/session-builder/plan-groups?on=${on}${squad ? `&squad=${encodeURIComponent(squad)}` : ''}${sessionId ? `&session_id=${sessionId}` : ''}`),
  getBuilderSettings: () => request('GET', '/session-builder/settings'),
  reviewBuilderSession: (id, session) => request('POST', `/session-builder/sessions/${id}/review`, { session }),
  getBuilderComments: (id) => request('GET', `/session-builder/sessions/${id}/comments`),
  decideBuilderComment: (noteId, data) => request('POST', `/session-builder/comments/${noteId}`, data),
  draftBuilderSession: (id, session, brief) => request('POST', `/session-builder/sessions/${id}/draft`, { session, brief }),

  // Maggie's desk: old sessions into the app, and the style review
  getHistoryImport: () => request('GET', '/history-import'),
  setHistoryImportRoots: (roots) => request('PUT', '/history-import/roots', { roots }),
  scanHistoryImport: () => request('POST', '/history-import/scan'),
  runHistoryImport: (data) => request('POST', '/history-import/run', data),
  // Session files picked on the phone or computer: each session's sheets go in together.
  uploadHistoryImport: (files, camp = '', squad = '') => {
    const fd = new FormData()
    for (const f of files) fd.append('files', f)
    if (camp) fd.append('camp', camp)
    if (squad) fd.append('squad', squad)
    return request('POST', '/history-import/upload', fd, true)
  },
  getHistoryImportItems: (status = 'pending') => request('GET', `/history-import/items?status=${status}`),
  decideHistoryImportItem: (id, action) => request('POST', `/history-import/items/${id}`, { action: action === 'open' ? 'import' : action }),
  getHistoryImportQuestions: () => request('GET', '/history-import/questions'),
  answerHistoryImportQuestion: (term, meaning) => request('POST', '/history-import/questions', { term, meaning }),
  getStyleCandidates: () => request('POST', '/history-import/style/candidates'),
  answerStyle: (statement, choice, reason) => request('POST', '/history-import/style/answer', { statement, choice, reason }),

  // The coach's Season Planner (its documents and versions)
  getPlannerSquads: () => request('GET', '/season-planner/squads'),
  getPlannerDocs: (squad) => request('GET', `/season-planner/${encodeURIComponent(squad)}/docs`),
  // What happened (registers, cancelled and extra sessions), usual sessions, time away and Right now notes, for the Weeks tab
  getPlannerActuals: (squad, from, to) => request('GET', `/season-planner/${encodeURIComponent(squad)}/actuals?date_from=${from}&date_to=${to}`),
  putPlannerDoc: (squad, key, data) => request('PUT', `/season-planner/${encodeURIComponent(squad)}/docs/${key}`, { data }),
  getPlannerVersions: (squad, limit = 40) => request('GET', `/season-planner/${encodeURIComponent(squad)}/versions?limit=${limit}`),
  getPlannerVersion: (squad, id) => request('GET', `/season-planner/${encodeURIComponent(squad)}/versions/${id}`),
  deletePlannerVersion: (squad, id) => request('DELETE', `/season-planner/${encodeURIComponent(squad)}/versions/${id}`),
  addPlannerVersion: (squad, v) => request('POST', `/season-planner/${encodeURIComponent(squad)}/versions`, v),
  getPlanGroups: (squad) => request('GET', `/season-planner/${encodeURIComponent(squad)}/groups`),
  placeSwimmerInPlan: (squad, swimmerId, group) => request('POST', `/season-planner/${encodeURIComponent(squad)}/swimmers`, { swimmer_id: swimmerId, group }),
  getSwimmerPlanWeek: (swimmerId) => request('GET', `/season-planner/for-swimmer/${swimmerId}`),
  getPlanWeek: (squad) => request('GET', `/season-planner/${encodeURIComponent(squad)}/week`),
  getStaffAsks: () => request('GET', '/workbooks/review/asks'),
  getRoundUp: () => request('GET', '/jobs/round-up'),
  addJob: (data) => request('POST', '/jobs', data),
  updateJob: (id, status, note) => request('PATCH', `/jobs/${id}`, { status, note }),
  getSetupChecklist: () => request('GET', '/setup/checklist'),

  // Staff workbooks
  getWorkbooks: () => request('GET', '/workbooks'),
  getWorkbook: (role) => request('GET', `/workbooks/${role}`),
  getWorkbookPage: (role, path) => request('GET', `/workbooks/${role}/page?path=${encodeURIComponent(path)}`),
  saveWorkbookPage: (role, data) => request('PUT', `/workbooks/${role}/page`, data),
  getWorkbookHistory: (role, path) => request('GET', `/workbooks/${role}/history?path=${encodeURIComponent(path)}`),
  getWorkbookRevision: (role, path, version) => request('GET', `/workbooks/${role}/revision?path=${encodeURIComponent(path)}&version=${version}`),
  restoreWorkbookPage: (role, path, version) => request('POST', `/workbooks/${role}/restore`, { path, version }),
  lockWorkbookSections: (role, path, headings) => request('PUT', `/workbooks/${role}/lock`, { path, headings }),
  searchWorkbooks: (q) => request('GET', `/workbooks/search?q=${encodeURIComponent(q)}`),
  getWorkbookSnapshots: () => request('GET', '/workbooks/snapshots'),
  takeWorkbookSnapshot: (name) => request('POST', '/workbooks/snapshots', { name }),
  restoreWorkbookSnapshot: (id) => request('POST', `/workbooks/snapshots/${id}/restore`),
  undoWorkbookChanges: (trigger) => request('POST', '/workbooks/undo', { trigger }),
  getWeeklyReview: () => request('GET', '/workbooks/review/week'),
  tickWorkbookPage: (role, path) => request('POST', '/workbooks/review/tick', { role, path }),
  runWeeklyReview: () => request('POST', '/workbooks/review/run'),
  markPrediction: (id, outcome) => request('POST', `/workbooks/predictions/${id}`, { outcome }),
  setBuilderScale: (effortScale) => request('PUT', '/session-builder/settings', { effort_scale: effortScale }),
  saveIntensityScales: (body) => request('PUT', '/session-builder/settings', body),
  createSession: (data) => request('POST', '/sessions', data),
  deleteSession: (id) => request('DELETE', `/sessions/${id}`),
  deleteTimes: (swimmerId = null) => request('DELETE', `/times${swimmerId ? `?swimmer_id=${swimmerId}` : ''}`),
  bulkDeleteSwimmers: (ids) => request('POST', '/swimmers/bulk-delete', { ids }),
  parseObservations: (sessionId, text) => request('POST', `/sessions/${sessionId}/parse-observations`, { text }),
  getRacingNarrative: (id) => request('GET', `/swimmers/${id}/racing-narrative`),
  saveRacingNarrative: (id, narrative) => request('POST', `/swimmers/${id}/racing-narrative`, { narrative }),
  getRaceObservations: (id) => request('GET', `/swimmers/${id}/observations?obs_type=race&limit=100`),
  updateSession: (id, data) => request('PUT', `/sessions/${id}`, data),

  // Calendar
  getCalendar: (weekStart) => {
    const qs = weekStart ? `?week_start=${weekStart}` : ''
    return request('GET', `/sessions/calendar${qs}`)
  },
  // Safe to repeat: it returns the session if an earlier try already made it.
  startCalendarSession: (data, { onWaking } = {}) =>
    whenAwake(() => request('POST', '/sessions/calendar/start', data), { onWaking }),
  cancelCalendarSession: (data) => request('POST', '/sessions/calendar/cancel', data),
  dismissCalendarSession: (data) => request('POST', '/sessions/calendar/dismiss', data),

  // Register
  getRegister: (sessionId) => request('GET', `/sessions/${sessionId}/register`),
  submitRegister: saveRegisterWithOfflineFallback,
  flushOfflineSaves: () => flushOfflineSaves((method, path, body) => {
    const options = typeof AbortSignal !== 'undefined' && AbortSignal.timeout
      ? { signal: AbortSignal.timeout(15000) }
      : {}
    return request(method, path, body, false, options)
  }),
  recommendGroups: (sessionId) => request('POST', `/sessions/${sessionId}/recommend-groups`),

  // Running a session: the plan marked ready, and notes taken poolside
  setSessionReady: (sessionId, ready = true) => request('PUT', `/sessions/${sessionId}/ready`, { ready }),
  setSessionTakenBy: (sessionId, other, name = null) => request('PUT', `/sessions/${sessionId}/taken-by`, { other, name }),
  getSessionNotes: (sessionId) => request('GET', `/sessions/${sessionId}/notes`),
  addSessionNote: saveSessionNoteWithOfflineFallback,
  editSessionNote: (sessionId, noteId, data) => request('PUT', `/sessions/${sessionId}/notes/${noteId}`, data),
  finishSession: (sessionId, debrief = false) => request('POST', `/sessions/${sessionId}/finish`, { debrief }),
  deleteSessionNote: (sessionId, noteId) => request('DELETE', `/sessions/${sessionId}/notes/${noteId}`),

  // Import
  importCombinedSwims: (file, trackerFile = null, squad = 'Silver 1', replaceExisting = true, reconcileRoster = true) => {
    const fd = new FormData()
    fd.append('file', file)
    if (trackerFile) fd.append('tracker_file', trackerFile)
    fd.append('squad', squad)
    fd.append('replace_existing', String(replaceExisting))
    fd.append('reconcile_roster', String(reconcileRoster))
    return request('POST', '/times/import/combined', fd, true)
  },
  importClubResults: async (file) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('mode', 'club')
    // A whole-club file can take longer to work through than the Netlify
    // relay will wait, so send it straight to the API server when we can.
    if (LIVE_BASE !== BASE) {
      try {
        return await request('POST', '/times/import/combined', fd, true, { base: LIVE_BASE })
      } catch (error) {
        if (error.status) throw error
        // Couldn't reach the server directly; try through the relay.
      }
    }
    return request('POST', '/times/import/combined', fd, true)
  },
  importRoster: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return request('POST', '/swimmers/import/roster', fd, true)
  },
  importCsv: (file, eventName) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('event_name', eventName || '')
    return request('POST', '/times/import/csv', fd, true)
  },
  importCsvBulk: (filesWithEvents) => {
    // filesWithEvents: [{file, eventName}, ...]
    const fd = new FormData()
    filesWithEvents.forEach(({ file }) => fd.append('files', file))
    fd.append('event_names', JSON.stringify(filesWithEvents.map(f => f.eventName || '')))
    return request('POST', '/times/import/csv/bulk', fd, true)
  },
  importExcel: (file, aiCheck = false, context = null) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('ai_check', aiCheck ? 'true' : 'false')
    if (context?.date) fd.append('expected_date', context.date)
    if (context?.slotId) fd.append('expected_pool_slot_id', context.slotId)
    if (context?.sessionId) fd.append('expected_session_id', context.sessionId)
    return request('POST', '/sessions/import/excel', fd, true)
  },
  confirmExcelImport: (draft, targetSessionId = null, generatePredictions = false) => request('POST', '/sessions/import/excel/confirm', {
    draft,
    target_session_id: targetSessionId,
    generate_predictions: generatePredictions,
  }),
  generateSessionIntelligence: (sessionId, data = {}) => request('POST', `/sessions/${sessionId}/intelligence`, data),
  importExcelBulk: (files) => {
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f))
    return request('POST', '/sessions/import/excel/bulk', fd, true)
  },
  importPhoto: (file, sessionDate, squad) => {
    const fd = new FormData()
    fd.append('file', file)
    if (sessionDate) fd.append('session_date', sessionDate)
    if (squad) fd.append('squad', squad)
    return request('POST', '/sessions/import/photo', fd, true)
  },

  // Meets
  getMeets: (includeHidden = false) => request('GET', `/meets${includeHidden ? '?include_hidden=true' : ''}`),
  hideMeet: (id, hidden) => request('POST', `/meets/${id}/hide`, { hidden }),
  createMeet: (data) => request('POST', '/meets', data),
  previewMeetExcelImport: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return request('POST', '/meets/import/excel', fd, true)
  },
  confirmMeetExcelImport: (rows) => request('POST', '/meets/import/excel/confirm', { rows }),
  getMeet: (id) => request('GET', `/meets/${id}`),
  getMeetDaySheet: (id) => request('GET', `/meets/${id}/day-sheet`),
  updateMeet: (id, data) => request('PUT', `/meets/${id}`, data),
  deleteMeet: (id) => request('DELETE', `/meets/${id}`),
  addMeetTarget: (meetId, data) => request('POST', `/meets/${meetId}/targets`, data),
  updateMeetTarget: (meetId, targetId, data) => request('PUT', `/meets/${meetId}/targets/${targetId}`, data),
  deleteMeetTarget: (meetId, targetId) => request('DELETE', `/meets/${meetId}/targets/${targetId}`),
  extractSchedule: (meetId, scheduleFile) => {
    const fd = new FormData()
    fd.append('schedule_file', scheduleFile)
    return slowRequest('POST', `/meets/${meetId}/extract-schedule`, fd, true)
  },
  extractEntries: (meetId, entriesFile) => {
    const fd = new FormData()
    fd.append('entries_file', entriesFile)
    return slowRequest('POST', `/meets/${meetId}/extract-entries`, fd, true)
  },
  // { html, text } as copied from the entries page in the coach's own browser
  extractEntriesFromPaste: (meetId, pasted) =>
    slowRequest('POST', `/meets/${meetId}/extract-entries-paste`, pasted),
  combineExtractions: (meetId, data) => {
    return slowRequest('POST', `/meets/${meetId}/combine-extractions`, data)
  },
  getMeetTimetable: (meetId) => request('GET', `/meets/${meetId}/timetable`),
  createMeetSession: (meetId, data) => request('POST', `/meets/${meetId}/timetable`, data),
  updateMeetSession: (meetId, sessionId, data) => request('PUT', `/meets/${meetId}/timetable/${sessionId}`, data),
  deleteMeetSession: (meetId, sessionId) => request('DELETE', `/meets/${meetId}/timetable/${sessionId}`),
  importMeetTimetable: (meetId, data) => request('POST', `/meets/${meetId}/timetable/import`, data),
  getMeetResults: (meetId) => request('GET', `/meets/${meetId}/results`),
  saveMeetResults: (meetId, results, course = null) => request('POST', `/meets/${meetId}/results`, { results, course }),
  getMeetRelays: (meetId) => request('GET', `/meets/${meetId}/relays`),
  saveMeetRelay: (meetId, team) => request('POST', `/meets/${meetId}/relays`, team),
  deleteMeetRelay: (meetId, relayGroup) => request('DELETE', `/meets/${meetId}/relays/${relayGroup}`),
  getSwimmerRelays: (swimmerId) => request('GET', `/swimmers/${swimmerId}/relays`),
  getUntiedSwims: (meetId, far = false) => request('GET', `/meets/${meetId}/results/untied${far ? '?far=true' : ''}`),
  tieSwimsToMeet: (meetId, resultsNames, far = false) =>
    request('POST', `/meets/${meetId}/results/tie`, { results_names: resultsNames, far }),
  importPastedResults: (meetId, pages, course) =>
    request('POST', `/meets/${meetId}/results/paste`, { pages, course: course || null }),
  removePastedResults: (meetId) => request('DELETE', `/meets/${meetId}/results/pasted`),
  dismissMeetResultsPrompt: (meetId) => request('POST', `/meets/${meetId}/dismiss-results-prompt`),

  // Qualification standards and deterministic comparisons
  getQualificationSets: (meetId = null) => request('GET', `/qualification-standards${meetId ? `?meet_id=${meetId}` : ''}`),
  getQualificationSet: (id) => request('GET', `/qualification-standards/${id}`),
  getQualificationOwnership: () => request('GET', '/qualification-standards/ownership'),
  extractQualificationStandards: (document, meetId = null) => {
    const fd = new FormData()
    fd.append('document', document)
    if (meetId) fd.append('meet_id', String(meetId))
    return slowRequest('POST', '/qualification-standards/extract', fd, true)
  },
  updateQualificationSet: (id, data) => request('PATCH', `/qualification-standards/${id}`, data),
  replaceQualificationStandards: (id, rows) => request('PUT', `/qualification-standards/${id}/standards`, rows),
  confirmQualificationSet: (id) => request('POST', `/qualification-standards/${id}/confirm`),
  recalculateQualifications: (id) => request('POST', `/qualification-standards/${id}/recalculate`),
  getQualificationAssessments: (id) => request('GET', `/qualification-standards/${id}/assessments`),
  deleteQualificationSet: (id) => request('DELETE', `/qualification-standards/${id}`),

  // Voice
  // `prompt`: optional spelling help, e.g. the squad's names for a spoken register.
  transcribeAudio: (audioBlob, prompt = '') => {
    const fd = new FormData()
    fd.append('audio', audioBlob, audioBlob.type?.includes('mp4') ? 'audio.mp4' : 'audio.webm')
    if (prompt) fd.append('prompt', prompt)
    return request('POST', '/ai-chat/transcribe', fd, true)
  },

  // Dashboard
  getSquadPulse: () => request('GET', '/dashboard/squad-pulse'),
  getSquadAvailability: (days = 42) => request('GET', `/dashboard/availability?days=${days}`),
  getMeetCountdowns: () => request('GET', '/dashboard/meet-countdowns'),
  getUpcomingGalas: () => request('GET', '/dashboard/galas'),
  getUnwellSwimmers: () => request('GET', '/dashboard/unwell'),

  // Skills
  planSessionSkill: (data) => request('POST', '/skills/plan-session', data),
  reviewSwimmerSkill: (data) => request('POST', '/skills/review-swimmer', data),
  reviewBlockSkill: (data) => request('POST', '/skills/review-block', data),
  analyseMeetSkill: (data) => request('POST', '/skills/analyse-meet', data),
  planMesoSkill: (data) => request('POST', '/skills/plan-meso', data),
  planMicroSkill: (data) => request('POST', '/skills/plan-micro', data),
  planMacroSkill: (data) => request('POST', '/skills/plan-macro', data),
  planTaperSkill: (data) => request('POST', '/skills/plan-taper', data),
  suggestGroupsSkill: (data) => request('POST', '/skills/suggest-groups', data),
  getSkillHistory: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request('GET', `/skills/history${qs ? '?' + qs : ''}`)
  },
  getSwimmerSkillHistory: (swimmerId) => request('GET', `/skills/history/${swimmerId}`),

  // AI Chat threads
  getAIChatThreads: () => request('GET', '/ai-chat/threads'),
  createAIChatThread: (data) => request('POST', '/ai-chat/threads', typeof data === 'string' ? { name: data } : data),
  renameAIChatThread: (id, name) => request('PATCH', `/ai-chat/threads/${id}`, { name }),
  deleteAIChatThread: (id) => request('DELETE', `/ai-chat/threads/${id}`),
  getOrCreateSeasonPlanThread: (macroId) => request('POST', '/ai-chat/threads/season-plan', macroId ? { macro_id: macroId } : {}),
  getOrCreateAthletePlanThread: () => request('POST', '/ai-chat/threads/athlete-planning', {}),

  // AI Chat messages (thread-aware)
  getAIChatMessages: (threadId) => request('GET', `/ai-chat/messages${threadId != null ? `?thread_id=${threadId}` : ''}`),
  // `spoken`: Talk mode - the reply is read out, so it comes short and said.
  sendAIChatMessage: (message, threadId, brief = false, macroId = null, staff = [], spoken = false) => request('POST', '/ai-chat/messages', { message, thread_id: threadId, brief, ...(macroId ? { macro_id: macroId } : {}), ...(staff.length ? { staff } : {}), ...(spoken ? { spoken } : {}) }),
  // The next person the coach ticked answers the same message.
  joinAIChat: (threadId, role, staff, brief = false, spoken = false) => request('POST', '/ai-chat/messages/join', { thread_id: threadId, role, staff, brief, ...(spoken ? { spoken } : {}) }),
  // Talk mode: the same two, read out as they are written.
  sendAIChatMessageLive: (message, threadId, brief, staff, onEvent) => chatLive('/ai-chat/messages-live',
    { message, thread_id: threadId, brief, spoken: true, ...(staff.length ? { staff } : {}) }, onEvent),
  joinAIChatLive: (threadId, role, staff, brief, onEvent) => chatLive('/ai-chat/messages/join-live',
    { thread_id: threadId, role, staff, brief, spoken: true }, onEvent),
  clearAIChat: (threadId) => request('DELETE', `/ai-chat/messages${threadId != null ? `?thread_id=${threadId}` : ''}`),
  getAIContextStatus: () => request('GET', '/ai-chat/context-status'),

  // Coaching notes (temporary session plans)
  getCoachingNotes: (includeExpired = false) => request('GET', `/coaching-notes${includeExpired ? '?include_expired=true' : ''}`),
  createCoachingNote: (data) => request('POST', '/coaching-notes', data),
  updateCoachingNote: (id, data) => request('PATCH', `/coaching-notes/${id}`, data),
  deleteCoachingNote: (id) => request('DELETE', `/coaching-notes/${id}`),
  pinToSessions: (threadId) => request('POST', '/ai-chat/pin-to-sessions', threadId != null ? { thread_id: threadId } : {}),
  createSessionFromChat: (draft) => request('POST', '/ai-chat/create-session', draft),
  createMeetFromChat: (threadId) => request('POST', '/ai-chat/create-meet', threadId != null ? { thread_id: threadId } : {}),
  extractSessionDraft: (threadId) => request('POST', '/ai-chat/extract-session', threadId != null ? { thread_id: threadId } : {}),
  saveBenchmarkFromChat: (swimmerId, conversation) => request('POST', '/ai-chat/actions/save-benchmark', { swimmer_id: swimmerId, conversation }),
  previewTargetFromChat: (swimmerId, conversation) => request('POST', '/ai-chat/actions/preview-target', { swimmer_id: swimmerId, conversation }),
  saveCoachingIntentFromChat: (swimmerId, conversation) => request('POST', '/ai-chat/actions/save-coaching-intent', { swimmer_id: swimmerId, conversation }),
  updateAthleteProfileFromChat: (swimmerId, messages) => request('POST', '/ai-chat/actions/update-athlete-profile', { swimmer_id: swimmerId, messages }),
  startRegister: (message, threadId) => request('POST', '/ai-chat/start-register', { message, thread_id: threadId }),
  parseRegister: (data) => request('POST', '/ai-chat/parse-register', data),
  submitChatRegister: (data) => request('POST', '/ai-chat/submit-register', data),
  // The spoken register: names the coach has taught it, and the quick model's
  // suggestions for words it couldn't place.
  getRegisterAliases: () => request('GET', '/ai-chat/register-aliases'),
  saveRegisterAlias: (heard, swimmerId) => request('POST', '/ai-chat/register-aliases', { heard, swimmer_id: swimmerId }),
  tidyRegisterTalk: (data) => request('POST', '/ai-chat/register-tidy', data),
  sendAIChatMessageWithImage: (message, imageFile, threadId, brief = false, staff = [], spoken = false) => {
    const fd = new FormData()
    fd.append('message', message || '')
    fd.append('image', imageFile)
    if (threadId != null) fd.append('thread_id', String(threadId))
    if (brief) fd.append('brief', 'true')
    if (staff.length) fd.append('staff', staff.join(','))
    if (spoken) fd.append('spoken', 'true')
    return request('POST', '/ai-chat/messages-with-image', fd, true)
  },

  // Benchmarks & targets
  logBenchmark: (data) => request('POST', '/benchmarks/benchmarks', data),
  getBenchmarks: (swimmerId) => request('GET', `/benchmarks/benchmarks/${swimmerId}`),
  getCurrentBenchmarks: (swimmerId) => request('GET', `/benchmarks/benchmarks/${swimmerId}/current`),
  deleteBenchmark: (id) => request('DELETE', `/benchmarks/benchmarks/${id}`),
  createTarget: (data) => request('POST', '/benchmarks/targets', data),
  getTargets: (swimmerId) => request('GET', `/benchmarks/targets/${swimmerId}`),
  updateTarget: (id, data) => request('PATCH', `/benchmarks/targets/${id}`, data),
  deleteTarget: (id) => request('DELETE', `/benchmarks/targets/${id}`),

  // A swimmer's goals: the same list the Season Planner shows and the athlete plan prints
  getGoals: (swimmerId) => request('GET', `/goals?swimmer_id=${swimmerId}`),
  createGoal: (data) => request('POST', '/goals', data),
  updateGoal: (id, data) => request('PATCH', `/goals/${id}`, data),
  deleteGoal: (id) => request('DELETE', `/goals/${id}`),
  addGoalUpdate: (id, data) => request('POST', `/goals/${id}/updates`, data),
  deleteGoalUpdate: (id) => request('DELETE', `/goals/updates/${id}`),

  // Target sets: training target times worked out from PBs
  getTargetSets: () => request('GET', '/target-sets'),
  createTargetSet: (data) => request('POST', '/target-sets', data),
  updateTargetSet: (id, data) => request('PUT', `/target-sets/${id}`, data),
  deleteTargetSet: (id) => request('DELETE', `/target-sets/${id}`),
  previewTargetSet: (data) => request('POST', '/target-sets/preview', data),
  getTargetSetTable: (id, squad) => request('GET', `/target-sets/${id}/table${squad != null ? '?squad=' + encodeURIComponent(squad) : ''}`),
  getSwimmerTargetTimes: (swimmerId) => request('GET', `/target-sets/swimmer/${swimmerId}`),
  getSessionTargets: (sessionId) => request('GET', `/target-sets/session/${sessionId}`),
  setSessionTargets: (sessionId, data) => request('PUT', `/target-sets/session/${sessionId}`, data),
  getTargetSetSessions: (id) => request('GET', `/target-sets/${id}/sessions`),
  addTargetSetToSession: (id, sessionId, data = {}) => request('POST', `/target-sets/${id}/sessions/${sessionId}`, data),
  removeTargetSetFromSession: (id, sessionId) => request('DELETE', `/target-sets/${id}/sessions/${sessionId}`),

  // Coaching context
  getCoachingProfiles: () => request('GET', '/coaching-context/profiles'),
  getCurrentCoachingProfile: () => request('GET', '/coaching-context/current'),
  getCoachingProfile: (id) => request('GET', `/coaching-context/profiles/${id}`),
  getCoachingConversation: () => request('GET', '/coaching-context/conversation'),
  clearCoachingConversation: () => request('DELETE', '/coaching-context/conversation'),
  coachingChat: (message) => request('POST', '/coaching-context/chat', { message }),
  finaliseCoachingProfile: (title) => request('POST', '/coaching-context/finalise', { title }),

  // Reflective coach check-ins
  getCoachCheckInSettings: () => request('GET', '/coach-checkins/settings'),
  updateCoachCheckInSettings: (mode) => request('PUT', '/coach-checkins/settings', { mode }),
  getDueCoachCheckIns: () => request('GET', '/coach-checkins/due'),
  getCoachCheckIns: (limit = 30) => request('GET', `/coach-checkins?limit=${limit}`),
  startCoachCheckIn: (data) => request('POST', '/coach-checkins/start', data),
  getCoachCheckIn: (id) => request('GET', `/coach-checkins/${id}`),
  chatCoachCheckIn: (id, message) => request('POST', `/coach-checkins/${id}/chat`, { message }),
  completeCoachCheckIn: (id) => request('POST', `/coach-checkins/${id}/complete`),
  skipCoachCheckIn: (id) => request('POST', `/coach-checkins/${id}/skip`),
  applyCheckInProposals: (id, acceptedIds) =>
    request('POST', `/coach-checkins/${id}/proposals/apply`, { accepted_ids: acceptedIds }),

  // Session print, club branding and coach terminology
  getSessionPresentation: () => request('GET', '/session-presentation'),
  updateSessionPresentation: (data) => request('PUT', '/session-presentation', data),
  updateLevelNames: (names) => request('PUT', '/session-presentation/level-names', names),
  checkEnergyEquivalencies: (data) => request('POST', '/session-presentation/check-equivalencies', data),

  // AI
  askPhysiology: (swimmerId, question) =>
    request('POST', `/ai/physiology/${swimmerId}`, { question }),
  getAnalyses: (swimmerId, type) => {
    const qs = type ? `?analysis_type=${type}` : ''
    return request('GET', `/ai/analyses/${swimmerId}${qs}`)
  },
  getAIUsage: (days = 30) => request('GET', `/ai-chat/usage?days=${days}`),
  getAIOperations: (limit = 100) => request('GET', `/ai-operations?limit=${limit}`),

  // Session debriefs
  getSessionDebriefs: (sessionId) => request('GET', `/session-debriefs${sessionId ? `?session_id=${sessionId}` : ''}`),
  startSessionDebrief: (data) => request('POST', '/session-debriefs', data),
  getSessionDebrief: (id) => request('GET', `/session-debriefs/${id}`),
  sendDebriefMessage: (id, message) => request('POST', `/session-debriefs/${id}/chat`, { message }),
  completeSessionDebrief: (id) => request('POST', `/session-debriefs/${id}/complete`),
  commitSessionDebrief: (id, decisions) => request('POST', `/session-debriefs/${id}/commit`, { decisions }),
  // Injuries, illness and other notes that hold right now ("Right now" on the Session Builder).
  getCurrentNotesForSession: (sessionId) => request('GET', `/current-notes/session/${sessionId}`),
  getCurrentNotes: (swimmerId, includeCleared = false) => request('GET', `/current-notes${swimmerId ? `?swimmer_id=${swimmerId}${includeCleared ? '&include_cleared=true' : ''}` : ''}`),
  addCurrentNote: (data) => request('POST', '/current-notes', data),
  updateCurrentNote: (id, data) => request('PATCH', `/current-notes/${id}`, data),
  clearCurrentNote: (id, why) => request('POST', `/current-notes/${id}/clear`, { why: why || null }),
  reopenCurrentNote: (id) => request('POST', `/current-notes/${id}/reopen`),
  getDebriefHistory: (days = 7) => request('GET', `/dashboard/debrief-history?days=${days}`),
  getSquadLoad: (weeks = 8) => request('GET', `/swimmers/load-overview?weeks=${weeks}`),
  getSwimmerLoad: (id, weeks = 8) => request('GET', `/swimmers/${id}/load?weeks=${weeks}`),
  getSwimmerOverview: id => request('GET', `/swimmers/${id}/overview`),
  // The swimmer side pilot: their sign-in, and the goals they set themselves (read-only)
  getSquadAccess: () => request('GET', '/swimmer-access'),
  inviteAllSwimmers: (ids = null) => request('POST', '/swimmer-access/invite-all', { swimmer_ids: ids }),
  getSwimmerAccess: (id) => request('GET', `/swimmer-access/${id}`),
  inviteSwimmer: (id) => request('POST', `/swimmer-access/${id}/invite`),
  revokeSwimmerAccess: (id) => request('POST', `/swimmer-access/${id}/revoke`),
  previewSwimmer: (id) => request('POST', `/swimmer-access/${id}/preview`),
  getSwimmerLand: (id) => request('GET', `/swimmer-access/${id}/land`),
  getAttendanceTimeline: (id) => request('GET', `/swimmer-access/${id}/attendance-timeline`),
  getLandCoaches: () => request('GET', '/land-coaches'),
  addLandCoach: (name) => request('POST', '/land-coaches', { name }),
  newLandCoachLink: (id) => request('POST', `/land-coaches/${id}/new-link`),
  revokeLandCoach: (id) => request('POST', `/land-coaches/${id}/revoke`),
  getCoachTerms: () => request('GET', '/land-coaches/terms'),
  acceptCoachTerms: (version) => request('POST', '/land-coaches/terms/accept', { version }),
  getSwimmerLandCoaches: (id) => request('GET', `/land-coaches/swimmer/${id}`),
  acceptLandCoach: (linkId) => request('POST', `/land-coaches/links/${linkId}/accept`),
  stopLandCoach: (linkId) => request('POST', `/land-coaches/links/${linkId}/stop`),
  showLandCoachNotes: (linkId, noteIds) => request('PUT', `/land-coaches/links/${linkId}/notes`, { note_ids: noteIds }),
  pauseLandSet: (setId, on) => request('POST', `/land-coaches/sets/${setId}/pause`, { on }),
  getSwimmerMeetPlans: (id) => request('GET', `/swimmer-access/${id}/meet-plans`),
  setSwimmerSharing: (id, kind, on) => request('POST', `/swimmer-access/${id}/sharing/${kind}`, { on }),
  getSessionsAwaitingDebrief: () => request('GET', '/dashboard/sessions-awaiting-debrief'),
  skipSessionDebrief: (sessionId) => request('POST', `/dashboard/sessions-awaiting-debrief/${sessionId}/skip`),
  retryAIOperation: (id) => request('POST', `/ai-operations/${id}/retry`),

  // Periodization
  generateMicro: (swimmerId) => request('POST', `/periodization/${swimmerId}/micro`),
  getPlans: (swimmerId) => request('GET', `/periodization/${swimmerId}`),

  // Season plan
  getMacros: () => request('GET', '/season/macros'),
  createMacro: (data) => request('POST', '/season/macros', data),
  updateMacro: (id, data) => request('PATCH', `/season/macros/${id}`, data),
  deleteMacro: (id) => request('DELETE', `/season/macros/${id}`),
  getSeasonBlocks: () => request('GET', '/season/blocks'),
  createSeasonBlock: (data) => request('POST', '/season/blocks', data),
  updateSeasonBlock: (id, data) => request('PATCH', `/season/blocks/${id}`, data),
  deleteSeasonBlock: (id) => request('DELETE', `/season/blocks/${id}`),
  getSeasonSummary: () => request('GET', '/season/summary'),
  getBlockProgress: (id) => request('GET', `/season/blocks/${id}/progress`),
  getSeasonTimeline: (params = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ''),
    ).toString()
    return request('GET', `/season/timeline${qs ? '?' + qs : ''}`)
  },
  putSeasonLoadProfile: (data) => request('PUT', '/season/load-profile', data),
  putSeasonLoadWeek: (data) => request('PUT', '/season/load-profile/week', data),
  getSeasonLoadEdits: (macroId) => request('GET', `/season/load-profile/edits?macro_id=${macroId}`),
  // Coaching staff - specialists who raise points about a plan, swimmer or session
  getStaffRoster: () => request('GET', '/staff/roster'),
  conveneStaff: (data) => request('POST', '/staff/convene', data),
  getStaffNotes: (params = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ''),
    ).toString()
    return request('GET', `/staff/notes${qs ? '?' + qs : ''}`)
  },
  replyToStaffNote: (id, text) => request('POST', `/staff/notes/${id}/reply`, { text }),
  updateStaffNote: (id, status) => request('PATCH', `/staff/notes/${id}`, { status }),
  applyStaffAction: (id) => request('POST', `/staff/notes/${id}/apply`, {}),
  getSessionCardPreview: (id) => request('GET', `/staff/notes/${id}/session-preview`),
  declineStaffAction: (id) => request('POST', `/staff/notes/${id}/decline`, {}),
  undoStaffAction: (id) => request('POST', `/staff/notes/${id}/undo`, {}),
  decideStaffNote: (id, { choice = null, text = null } = {}) =>
    request('POST', `/staff/notes/${id}/decide`, { choice, text }),
  getSeasonGrid: (macroId) => request('GET', `/season/grid?macro_id=${macroId}`),
  // A session written with the staff, live
  startSessionWorkshop: (data) => request('POST', '/session-workshops', data),
  getSessionWorkshop: (id) => request('GET', `/session-workshops/${id}`),
  decideWorkshopSuggestion: (id, suggestionId, accept) =>
    request('POST', `/session-workshops/${id}/suggestions/${suggestionId}`, { accept }),
  editWorkshopLine: (id, lineId, text) => request('PATCH', `/session-workshops/${id}/lines/${lineId}`, { text }),
  finishSessionWorkshop: (id) => request('POST', `/session-workshops/${id}/finish`, {}),
  replyToWorkshopSuggestion: (id, suggestionId, text) =>
    request('POST', `/session-workshops/${id}/suggestions/${suggestionId}/reply`, { text }),
  rememberWorkshopRule: (id, suggestionId, text) =>
    request('POST', `/session-workshops/${id}/suggestions/${suggestionId}/remember`, { text }),
  // How the coach works - rules every member of staff follows
  getCoachGuidance: () => request('GET', '/coach-guidance'),
  addCoachGuidance: (data) => request('POST', '/coach-guidance', data),
  updateCoachGuidance: (id, data) => request('PATCH', `/coach-guidance/${id}`, data),
  deleteCoachGuidance: (id) => request('DELETE', `/coach-guidance/${id}`),
  // Training groups - who trains together, and since when
  getGroups: () => request('GET', '/groups'),
  createGroup: (data) => request('POST', '/groups', data),
  updateGroup: (id, data) => request('PATCH', `/groups/${id}`, data),
  closeGroup: (id) => request('DELETE', `/groups/${id}`),
  orderGroups: (ids) => request('POST', '/groups/order', { ids }),
  moveToGroup: (data) => request('POST', '/groups/move', data),
  getGroupHistory: (swimmerId) => request('GET', `/groups/history/${swimmerId}`),
  getSwimmerPlans: (swimmerId) => request('GET', `/swimmer-plans?swimmer_id=${swimmerId}`),
  createSwimmerPlan: (data) => request('POST', '/swimmer-plans', data),
  getSwimmerPlan: (id) => request('GET', `/swimmer-plans/${id}`),
  updateSwimmerPlan: (id, data) => request('PATCH', `/swimmer-plans/${id}`, data),
  redraftPlanSection: (id, key, instruction = null) =>
    request('POST', `/swimmer-plans/${id}/sections/${key}/redraft`, { instruction }),
  redraftSwimmerPlan: (id) => request('POST', `/swimmer-plans/${id}/redraft`, {}),
  finaliseSwimmerPlan: (id) => request('POST', `/swimmer-plans/${id}/finalise`, {}),
  copySwimmerPlan: (id) => request('POST', `/swimmer-plans/${id}/copy`, {}),
  deleteSwimmerPlan: (id) => request('DELETE', `/swimmer-plans/${id}`),
  // Read-only check that the server can sign in to Club Organiser. Goes direct to the API
  // (several requests to another site can outlast the relay's wait).
  checkClubOrganiser: (body) => slowRequest('POST', '/club-organiser/check', body),
  getClubOrganiserConnection: () => request('GET', '/club-organiser/connection'),
  connectClubOrganiser: (body) => slowRequest('PUT', '/club-organiser/connection', body),
  disconnectClubOrganiser: () => request('DELETE', '/club-organiser/connection'),
  getClubOrganiserSends: () => request('GET', '/club-organiser/sends'),
  getClubOrganiserSend: (sessionId) => request('GET', `/club-organiser/sends/${sessionId}`),
  retryClubOrganiserSend: (sessionId) => request('POST', `/club-organiser/sends/${sessionId}/retry`, {}),
  // Who is ticked there for a past session. Reads only; the register page fills itself in from it.
  // auto: the register reading by itself as it opens (refused, quietly, while the club hub keeps registers in step)
  readClubOrganiserRegister: (sessionId, auto = false) => slowRequest('POST', `/club-organiser/register/${sessionId}/read${auto ? '?auto=1' : ''}`, {}),
  getClubOrganiserLinks: () => request('GET', '/club-organiser/links'),
  readClubOrganiserRoster: (body) => slowRequest('POST', '/club-organiser/roster', body),
  saveClubOrganiserLinks: (links) => request('POST', '/club-organiser/links', { links }),
  unlinkClubOrganiser: (swimmerId) => request('DELETE', `/club-organiser/links/${swimmerId}`),
  // Writes one box on Club Organiser and puts it back. Straight to the API and never retried
  // through the relay, so a dropped connection can't start a second run alongside the first.
  proveClubOrganiserTick: (body) => request('POST', '/club-organiser/prove', body, false, { base: LIVE_BASE }),
  getClubOrganiserSlots: () => request('GET', '/club-organiser/slots'),
  readClubOrganiserSlots: (body) => slowRequest('POST', '/club-organiser/slots/read', body),
  saveClubOrganiserSlots: (slots) => request('POST', '/club-organiser/slots', { slots }),
  unlinkClubOrganiserSlot: (poolSlotId) => request('DELETE', `/club-organiser/slots/${poolSlotId}`),
  getClubHubStatus: () => request('GET', '/club-hub/status'),
  readClubHub: () => slowRequest('POST', '/club-hub/read', {}),
  refreshClubHub: () => slowRequest('POST', '/club-hub/refresh', {}),
  checkClubHub: () => request('POST', '/club-hub/check', {}),
  getClubHubVisitors: () => request('GET', '/club-hub/visitors'),
  addClubHubVisitor: (hubId) => request('POST', '/club-hub/visitors', { hub_id: hubId }),
  getClubHubSquads: () => request('GET', '/club-hub/squads'),
  askClubHub: (body) => request('POST', '/club-hub/requests', body),
  withdrawClubHubAsk: (id) => request('POST', `/club-hub/requests/${id}/withdraw`, {}),
  getClubHubNotices: () => request('GET', '/club-hub/notices'),
  dismissClubHubNotice: (kind, id) => request('POST', '/club-hub/notices/dismiss', { kind, id }),
  saveClubHubLinks: (links) => request('POST', '/club-hub/links', { links }),
  unlinkClubHub: (swimmerId) => request('DELETE', `/club-hub/links/${swimmerId}`),
  getLaneWatchStatus: () => request('GET', '/lanewatch/status'),
  startLaneWatchConnect: (redirectUri) => request('POST', '/lanewatch/connect/start', { redirect_uri: redirectUri }),
  finishLaneWatchConnect: (result) => request('POST', '/lanewatch-connect/finish', result),
  disconnectLaneWatch: () => request('POST', '/lanewatch/disconnect', {}),
  getLaneWatchLinks: () => request('GET', '/lanewatch/links'),
  saveLaneWatchLinks: (links) => request('POST', '/lanewatch/links', { links }),
  unlinkLaneWatch: (swimmerId) => request('DELETE', `/lanewatch/links/${swimmerId}`),
  pairLaneWatchRaces: () => request('POST', '/lanewatch/races/pair', {}),
  chooseLaneWatchRace: (swimTimeId, lanewatchLogId) =>
    request('POST', '/lanewatch/races/choose', { swim_time_id: swimTimeId, lanewatch_log_id: lanewatchLogId }),
  unpairLaneWatchRace: (swimTimeId) => request('POST', '/lanewatch/races/unpair', { swim_time_id: swimTimeId }),
  analyseBlock: (id) => request('POST', `/season/blocks/${id}/ai-analysis`),
  getMicrocycles: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request('GET', `/season/microcycles${qs ? '?' + qs : ''}`)
  },
  createMicrocycle: (data) => request('POST', '/season/microcycles', data),
  updateMicrocycle: (id, data) => request('PATCH', `/season/microcycles/${id}`, data),
  deleteMicrocycle: (id) => request('DELETE', `/season/microcycles/${id}`),

  // Persisted planning intelligence
  getPlanningSeasons: () => request('GET', '/planning-agent/seasons'),
  getCurrentPlanningSeason: () => request('GET', '/planning-agent/seasons/current'),
  startPlanningSeason: (data) => request('POST', '/planning-agent/seasons/start', data),
  createPlanningSeason: (data) => request('POST', '/planning-agent/seasons', data),
  getPlanningPathways: (macroId) => request('GET', `/planning-agent/pathways${macroId ? `?macro_id=${macroId}` : ''}`),
  createPlanningPathway: (data) => request('POST', '/planning-agent/pathways', data),
  updatePlanningPathway: (id, data) => request('PATCH', `/planning-agent/pathways/${id}`, data),
  deletePlanningPathway: (id) => request('DELETE', `/planning-agent/pathways/${id}`),
  setPlanningPathwayMembers: (id, members) => request('PUT', `/planning-agent/pathways/${id}/members`, members),
  refreshPlanningAgent: (macroId, asOfDate = null) => request('POST', '/planning-agent/refresh', { macro_id: macroId, as_of_date: asOfDate }),
  getPlanningAgentStatus: (macroId) => request('GET', `/planning-agent/status${macroId ? `?macro_id=${macroId}` : ''}`),
  getAssistantInbox: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request('GET', `/planning-agent/inbox${qs ? `?${qs}` : ''}`)
  },
  refreshAssistantInbox: () => request('POST', '/planning-agent/inbox/refresh', {}),
  updatePlanningRecommendation: (id, statusOrData) => request(
    'PATCH',
    `/planning-agent/recommendations/${id}`,
    typeof statusOrData === 'string' ? { status: statusOrData } : statusOrData,
  ),
  startPlanningRecommendation: (id) => request('POST', `/planning-agent/recommendations/${id}/start`, {}),
  discussPlanningRecommendation: (id) => request('POST', `/planning-agent/recommendations/${id}/discuss`, {}),

  // Schedule / timetable
  getSlots: () => request('GET', '/schedule/slots'),
  createSlot: (data) => request('POST', '/schedule/slots', data),
  updateSlot: (id, data) => request('PATCH', `/schedule/slots/${id}`, data),
  deleteSlot: (id) => request('DELETE', `/schedule/slots/${id}`),
  getSlotSwimmers: (slotId) => request('GET', `/schedule/slots/${slotId}/swimmers`),
  getSwimmerSlots: (swimmerId) => request('GET', `/schedule/swimmers/${swimmerId}`),
  setSwimmerSlots: (swimmerId, slotIds) => request('PUT', `/schedule/swimmers/${swimmerId}`, slotIds),
  getSwimmerExceptions: (swimmerId) => request('GET', `/schedule/swimmers/${swimmerId}/exceptions`),
  addException: (swimmerId, data) => request('POST', `/schedule/swimmers/${swimmerId}/exceptions`, data),
  updateException: (swimmerId, excId, data) => request('PUT', `/schedule/swimmers/${swimmerId}/exceptions/${excId}`, data),
  deleteException: (swimmerId, excId) => request('DELETE', `/schedule/swimmers/${swimmerId}/exceptions/${excId}`),
  getExpectedAttendance: (date, squad) => {
    const qs = squad ? `?squad=${squad}` : ''
    return request('GET', `/schedule/expected/${date}${qs}`)
  },

  // Profile Wizard
  profileWizardChat: (swimmerId, messages, retry = false) => request(
    'POST',
    `/swimmers/${swimmerId}/profile-wizard/chat`,
    { messages, retry },
    false,
    typeof AbortSignal !== 'undefined' && AbortSignal.timeout
      ? { signal: AbortSignal.timeout(60000) }
      : {},
  ),
  profileWizardChatLive,
  profileWizardSave: (swimmerId, messages) => request('POST', `/swimmers/${swimmerId}/profile-wizard/save`, { messages }),
  getProfileWizardDraft: (swimmerId) => request('GET', `/swimmers/${swimmerId}/profile-wizard/draft`),
  discardProfileWizardDraft: (swimmerId) => request('DELETE', `/swimmers/${swimmerId}/profile-wizard/draft`),
  previewFoundationFromEvidence: (swimmerId) => request('POST', `/swimmers/${swimmerId}/profile-wizard/draft-existing`, {}),
  saveReviewedFoundation: (swimmerId, data) => request('POST', `/swimmers/${swimmerId}/profile-wizard/save-draft`, data),

  // Planning cohorts
  getCohorts: () => request('GET', '/cohorts'),
  createCohort: (data) => request('POST', '/cohorts', data),
  updateCohort: (id, data) => request('PATCH', `/cohorts/${id}`, data),
  deleteCohort: (id) => request('DELETE', `/cohorts/${id}`),
  setCohortSwimmers: (cohortId, swimmerIds) => request('PUT', `/cohorts/${cohortId}/swimmers`, { swimmer_ids: swimmerIds }),
  assignSwimmerCohort: (swimmerId, cohortId) => request('PATCH', `/swimmers/${swimmerId}`, { planning_cohort_id: cohortId }),
}
