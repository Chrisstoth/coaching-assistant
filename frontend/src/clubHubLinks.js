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
