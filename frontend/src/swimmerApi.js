// The swimmer side's own connection to the server (docs/design/swimmer-view.md).
// It keeps its own token, apart from the coach's, so the two never mix on one phone.
const BASE = '/api'
const TOKEN_KEY = 'lanewatch_swimmer_token'
const INVITE_KEY = 'lanewatch_swimmer_invite'
// The coach's read-only preview of one swimmer: this tab only, never kept on the phone.
const PREVIEW_KEY = 'lanewatch_swimmer_preview'

export const isPreview = () => Boolean(sessionStorage.getItem(PREVIEW_KEY))
export const startPreview = token => sessionStorage.setItem(PREVIEW_KEY, token)
export const getSwimmerToken = () => sessionStorage.getItem(PREVIEW_KEY) || localStorage.getItem(TOKEN_KEY)
export const getInvite = () => localStorage.getItem(INVITE_KEY)
export const setInvite = invite => localStorage.setItem(INVITE_KEY, invite)

export function signOut({ forget = false } = {}) {
  if (isPreview()) {
    sessionStorage.removeItem(PREVIEW_KEY)
    return
  }
  localStorage.removeItem(TOKEN_KEY)
  if (forget) localStorage.removeItem(INVITE_KEY)
}

async function request(method, path, body) {
  const headers = { 'Content-Type': 'application/json' }
  const token = getSwimmerToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(`${BASE}/me${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : `Something went wrong (${res.status})`)
    error.status = res.status
    if (res.status === 401 && path !== '/sign-in') signOut()
    throw error
  }
  return data
}

export async function signIn(pin, confirm = null) {
  const data = await request('POST', '/sign-in', { invite: getInvite(), pin, confirm })
  localStorage.setItem(TOKEN_KEY, data.token)
  return data
}

export const me = {
  status: () => request('GET', '/status'),
  brand: () => request('GET', '/brand'),
  brandFor: invite => request('POST', '/brand', { invite }),
  terms: () => request('GET', '/terms'),
  acceptRules: version => request('POST', '/rules/accept', { version }),
  home: () => request('GET', '/home'),
  sessions: day => request('GET', `/sessions${day ? `?day=${day}` : ''}`),
  sessionList: before => request('GET', `/session-list${before ? `?before=${before}` : ''}`),
  session: id => request('GET', `/sessions/${id}`),
  sessionPdf: id => request('GET', `/sessions/${id}/pdf`),
  attendance: () => request('GET', '/attendance'),
  attendanceTimeline: () => request('GET', '/attendance-timeline'),
  meets: () => request('GET', '/meets'),
  setMeetPlan: (meetId, plan) => request('PUT', `/meets/${meetId}/plan`, plan),
  slots: () => request('GET', '/slots'),
  setSlots: ids => request('PUT', '/slots', { slot_ids: ids }),
  sheetStyle: () => request('GET', '/sheet-style'),
  load: weeks => request('GET', `/load?weeks=${weeks}`),
  times: () => request('GET', '/times'),
  plan: () => request('GET', '/plan'),
  goals: () => request('GET', '/goals'),
  addGoal: goal => request('POST', '/goals', goal),
  setGoalStatus: (id, status) => request('PATCH', `/goals/${id}`, { status }),
  addUpdate: (id, update) => request('POST', `/goals/${id}/updates`, update),
  settings: () => request('GET', '/settings'),
  guideSeen: () => request('POST', '/guide/seen'),
  setSharing: (kind, on) => request('POST', `/sharing/${kind}`, { on }),
  notes: (params = {}) => request('GET', `/notes?${new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== ''))}`),
  describe: (kind, ref) => request('POST', '/notes/subject', { kind, ref }),
  addNote: note => request('POST', '/notes', note),
  deleteNote: id => request('DELETE', `/notes/${id}`),
  land: () => request('GET', '/land'),
  landOverview: () => request('GET', '/land/overview'),
  landProgress: () => request('GET', '/land/progress'),
  addLand: session => request('POST', '/land', session),
  changeLand: (id, session) => request('PUT', `/land/${id}`, session),
  deleteLand: id => request('DELETE', `/land/${id}`),
  skipLandSet: id => request('POST', `/land/sets/${id}/skip`),
  landCoaches: () => request('GET', '/land-coaches'),
  askLandCoach: who => request('POST', '/land-coaches', who),
  stopLandCoach: linkId => request('POST', `/land-coaches/${linkId}/stop`),
  newLandCoachLink: linkId => request('POST', `/land-coaches/${linkId}/new-link`),
  saveLandRoutine: (name, sessionId) => request('POST', '/land/routines', { name, session_id: sessionId }),
  deleteLandRoutine: id => request('DELETE', `/land/routines/${id}`),
  trackers: () => request('GET', '/trackers'),
  addTracker: tracker => request('POST', '/trackers', tracker),
  changeTracker: (id, change) => request('PATCH', `/trackers/${id}`, change),
}
