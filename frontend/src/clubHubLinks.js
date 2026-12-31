// Pairing the swimmers here with the club hub's list. Nothing is paired until the
// coach confirms it: a Tiref, or a name with the same date of birth, starts ticked;
// anything less certain waits for the coach to tick it.

export const TICKED = new Set(['same Tiref', 'same name and date of birth', 'same name'])

export function defaultSelection(suggestions) {
  return Object.fromEntries((suggestions || []).map(s => [`${s.swimmer_id}:${s.hub_id}`, TICKED.has(s.confidence)]))
}

// The pairs to save: ticked suggestions plus the coach's own picks for swimmers
// nothing was suggested for. Never two pairs for one swimmer, or for one hub ID.
export function pairsToSave(suggestions, selected, manual, freeHub) {
  const pairs = []
  const usedSwimmers = new Set()
  const usedIds = new Set()
  const add = (swimmerId, hubId, name) => {
    const swimmer = Number(swimmerId)
    if (!swimmer || !hubId || usedSwimmers.has(swimmer) || usedIds.has(hubId)) return
    usedSwimmers.add(swimmer)
    usedIds.add(hubId)
    pairs.push({ swimmer_id: swimmer, hub_id: hubId, hub_name: name || null })
  }
  for (const s of suggestions || []) {
    if (selected[`${s.swimmer_id}:${s.hub_id}`]) add(s.swimmer_id, s.hub_id, s.hub_name)
  }
  const names = Object.fromEntries((freeHub || []).map(h => [h.id, h.name]))
  for (const [swimmerId, hubId] of Object.entries(manual || {})) add(swimmerId, hubId, names[hubId])
  return pairs
}

// The hub's swimmers to offer for one swimmer here: not picked for somebody else,
// and grouped by squad so the right one is quick to find in a club-sized list.
export function hubChoices(freeHub, manual, swimmerId) {
  const takenElsewhere = new Set(
    Object.entries(manual || {}).filter(([id, hubId]) => id !== String(swimmerId) && hubId).map(([, hubId]) => hubId),
  )
  const groups = new Map()
  for (const h of freeHub || []) {
    if (takenElsewhere.has(h.id)) continue
    const squad = h.status === 'left' ? 'Left' : h.status === 'paused' ? 'Paused' : (h.squad || 'No squad')
    if (!groups.has(squad)) groups.set(squad, [])
    groups.get(squad).push(h)
  }
  const last = ['No squad', 'Paused', 'Left']
  const rank = squad => last.indexOf(squad) + 1
  return [...groups.entries()]
    .sort(([a], [b]) => (rank(a) - rank(b)) || a.localeCompare(b))
    .map(([squad, swimmers]) => ({ squad, swimmers }))
}

export function confidenceWords(confidence) {
  if (confidence === 'same name, different date of birth') return 'same name, but a different date of birth (check this one)'
  if (confidence.startsWith('close name')) return `${confidence} (check this one)`
  return confidence
}

// One line for a detail the club hub changed on a swimmer here.
export function changeWords(change) {
  const field = { name: 'name', dob: 'date of birth', gender: 'F/M', squad: 'squad', status: 'status' }[change.field]
  if (change.field === 'added') return `new in the hub: added here${change.new ? ` (${change.new})` : ''}`
  if (change.field === 'swimrankings_id') return `Tiref ${change.new}`
  if (change.field === 'club_organiser') return `Club Organiser number ${change.new}${change.old ? ` (was ${change.old})` : ''}`
  if (change.field === 'active') return change.new === 'False' ? 'left the club (off the squad here)' : 'back in the club'
  if (change.field === 'status') {
    const words = { sabbatical: 'on sabbatical (paused in the hub)', active: 'back from sabbatical' }
    return words[change.new] || `status ${change.new}`
  }
  return change.old ? `${field} ${change.old} → ${change.new}` : `${field} ${change.new}`
}

// Read the club hub as a page opens, so a squad move or a pause made there shows here.
// Never in the way: no answer within `waitMs` (or any failure) and the page carries on.
// Resolves to the number of details the hub changed (0 if none, or not read).
export function clubHubCheck(check, waitMs = 3000) {
  const timeout = new Promise(resolve => setTimeout(() => resolve(0), waitMs))
  const read = Promise.resolve().then(check).then(r => r?.changed || 0).catch(() => 0)
  return Promise.race([read, timeout])
}

// The club list filtered for the visitor search: by name, without anyone already on the register.
export function visitorMatches(choices, query, presentIds) {
  const words = String(query || '').toLowerCase().split(/\s+/).filter(Boolean)
  const present = presentIds || new Set()
  return (choices || [])
    .filter(c => !(c.swimmer_id && present.has(c.swimmer_id)))
    .filter(c => words.every(w => String(c.name || '').toLowerCase().includes(w)))
    .slice(0, 40)
}

// A register row for a visitor just added: in, not expected, nothing planned.
export function visitorEntry(swimmer) {
  return {
    swimmer_id: swimmer.swimmer_id, swimmer_name: swimmer.swimmer_name, squad: swimmer.squad, visitor: true,
    expected: false, attended: true, normally_attends: false, exception_reason: null, availability: null,
    group_planned: null, sub_group_planned: null, group_done: null, sub_group_done: null,
    coach_observation: '', response: null, ai_characterisation: null, ai_expected_response: null,
  }
}

// An ask to the hub, in words: "move to Gold from 5 Jan", "left the club on 1 Jan".
export function askWords(ask) {
  const when = ask.effective ? new Date(`${ask.effective}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : ''
  return ask.kind === 'leave' || ask.ask === 'leave'
    ? `left the club${when ? ` on ${when}` : ''}`
    : `move to ${ask.target}${when ? ` from ${when}` : ''}`
}

// One home-page notice from the club hub.
export function noticeWords(n) {
  if (n.type === 'new_swimmer') return { text: `is new in ${n.squad || 'the squad'}: put them in a group.` }
  if (n.type === 'left') return { text: 'has left the club.' }
  if (n.type === 'moved') return { text: `has moved to ${n.squad}.`, detail: 'Their history stays here. Add them as a visitor if they come to a session.' }
  const asked = askWords(n).replace(/^move to/, 'moving to').replace(/^left the club/, 'leaving the club')
  if (n.type === 'approved') return { text: `${asked}: approved in the club hub.`, detail: n.decided_by ? `Approved by ${n.decided_by}` : '' }
  if (n.type === 'declined') return { text: `${asked}: declined in the club hub.`, detail: n.answer ? `${n.decided_by ? `${n.decided_by}: ` : ''}${n.answer}` : '' }
  return { text: '' }
}
