// Pairing Club Organiser's weekly slots (5805 = every Thursday 05:30) with the
// pool slots in the timetable. A suggestion is the same weekday and start time,
// so it starts ticked; the coach can untick it, and picks for the rest.

export function defaultSelection(suggestions) {
  return Object.fromEntries((suggestions || []).map(s => [`${s.pool_slot_id}:${s.co_slot_id}`, true]))
}

// Ticked suggestions plus the coach's picks for Club Organiser slots nothing
// matched. Never two pairs for one pool slot or one Club Organiser slot.
export function pairsToSave(suggestions, selected, manual, unmatched) {
  const pairs = []
  const usedPool = new Set()
  const usedCo = new Set()
  const add = (poolSlotId, coSlotId, label) => {
    const pool = Number(poolSlotId)
    if (!pool || !coSlotId || usedPool.has(pool) || usedCo.has(coSlotId)) return
    usedPool.add(pool)
    usedCo.add(coSlotId)
    pairs.push({ pool_slot_id: pool, co_slot_id: coSlotId, co_label: label || null })
  }
  for (const s of suggestions || []) {
    if (selected[`${s.pool_slot_id}:${s.co_slot_id}`]) add(s.pool_slot_id, s.co_slot_id, s.co_label)
  }
  const labels = Object.fromEntries((unmatched || []).map(u => [u.co_slot_id, u.co_label]))
  for (const [coSlotId, poolSlotId] of Object.entries(manual || {})) add(poolSlotId, coSlotId, labels[coSlotId])
  return pairs
}

// Timetable slots still free to pick for a Club Organiser slot: not already
// chosen for a different one just now.
export function freePoolFor(freePoolSlots, manual, coSlotId) {
  const taken = new Set(
    Object.entries(manual || {}).filter(([n, id]) => n !== coSlotId && id).map(([, id]) => String(id)),
  )
  return (freePoolSlots || []).filter(p => !taken.has(String(p.pool_slot_id)))
}
