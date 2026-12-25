// Pairing Club Organiser's swimmers with the squad. Nothing is paired until the
// coach confirms it: a same-name suggestion starts ticked, a close name (a middle
// name left out, a slipped letter) waits for the coach to tick it.

export function defaultSelection(suggestions) {
  return Object.fromEntries((suggestions || []).map(s => [
    `${s.swimmer_id}:${s.co_user_id}`, s.confidence === 'same name',
  ]))
}

// The pairs to save: ticked suggestions plus the coach's own picks for the people
// no name matched. Never two pairs for one swimmer, or for one Club Organiser number.
export function pairsToSave(suggestions, selected, manual, unmatched) {
  const pairs = []
  const usedSwimmers = new Set()
  const usedNumbers = new Set()
  const add = (swimmerId, number, name) => {
    const swimmer = Number(swimmerId)
    if (!swimmer || !number || usedSwimmers.has(swimmer) || usedNumbers.has(number)) return
    usedSwimmers.add(swimmer)
    usedNumbers.add(number)
    pairs.push({ swimmer_id: swimmer, co_user_id: number, co_name: name || null })
  }
  for (const s of suggestions || []) {
    if (selected[`${s.swimmer_id}:${s.co_user_id}`]) add(s.swimmer_id, s.co_user_id, s.co_name)
  }
  const names = Object.fromEntries((unmatched || []).map(u => [u.co_user_id, u.co_name]))
  for (const [number, swimmerId] of Object.entries(manual || {})) add(swimmerId, number, names[number])
  return pairs
}

// Swimmers still free to pick for someone Club Organiser knows: not already
// paired, not suggested, and not already chosen for somebody else just now.
export function freeFor(freeSwimmers, manual, number) {
  const takenElsewhere = new Set(
    Object.entries(manual || {}).filter(([n, id]) => n !== number && id).map(([, id]) => String(id)),
  )
  return (freeSwimmers || []).filter(s => !takenElsewhere.has(String(s.id)))
}
