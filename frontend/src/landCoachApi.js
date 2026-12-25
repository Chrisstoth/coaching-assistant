// The land coach side's own connection to the server (docs/design/swimmer-view.md, Land
// coaches). Its own token, apart from the coach's and the swimmer's.
const BASE = '/api/land-coach'
const TOKEN_KEY = 'lanewatch_land_coach_token'
const INVITE_KEY = 'lanewatch_land_coach_invite'
const NEW_KEY = 'lanewatch_land_coach_new_invite'      // a link just opened, until they say what to do with it

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const getInvite = () => localStorage.getItem(INVITE_KEY)
export const getNewInvite = () => sessionStorage.getItem(NEW_KEY)
export const setNewInvite = invite => (invite ? sessionStorage.setItem(NEW_KEY, invite) : sessionStorage.removeItem(NEW_KEY))
export const signOut = () => localStorage.removeItem(TOKEN_KEY)

export function takeInvite(invite) {
  localStorage.setItem(INVITE_KEY, invite)
  signOut()
  setNewInvite(null)
}

async function request(method, path, body) {
  const headers = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(`${BASE}${path}`, { method, headers, cache: 'no-store', body: body ? JSON.stringify(body) : undefined })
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

export const land = {
  status: () => request('GET', '/status'),
  brand: () => request('GET', '/status').then(s => s.brand),
  brandFor: invite => request('POST', '/brand', { invite }),
  terms: () => request('GET', '/terms'),
  acceptTerms: version => request('POST', '/terms/accept', { version }),
  join: invite => request('POST', '/join', { invite }),
  swimmers: () => request('GET', '/swimmers'),
  swimmer: id => request('GET', `/swimmers/${id}`),
  week: (id, start) => request('GET', `/swimmers/${id}/week${start ? `?start=${start}` : ''}`),
  plan: id => request('GET', `/swimmers/${id}/plan`),
  swim: (id, sessionId) => request('GET', `/swimmers/${id}/sessions/${sessionId}`),
  addSets: set => request('POST', '/sets', set),
  changeSet: (id, set) => request('PUT', `/sets/${id}`, set),
  deleteSet: id => request('DELETE', `/sets/${id}`),
  suggestGoal: (id, goal) => request('POST', `/swimmers/${id}/goals`, goal),
  withdrawGoal: (id, goalId) => request('DELETE', `/swimmers/${id}/goals/${goalId}`),
}
