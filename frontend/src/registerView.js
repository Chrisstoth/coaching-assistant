// Who the register shows. The register still knows every active swimmer, but when some are
// expected (usual for the slot, planned into a group, or picked for an extra session) the
// rest are tucked away behind "Someone else turned up", so the list at the pool is short.
// When nobody is expected there is nothing to narrow by, so everyone shows as before.

const clean = (text) => (text || '').toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim()

// expected: shown first. alsoHere: not expected but turned up (marked in, or tapped this visit,
// so a row doesn't vanish the moment it is tapped Out). others: the swimmers still tucked away.
export function splitRegister(entries, touched = new Set()) {
  const list = entries || []
  const collapsible = list.some(e => e.expected) && list.some(e => !e.expected)
  if (!collapsible) return { collapsible: false, expected: list, alsoHere: [], others: [] }
  const rest = list.filter(e => !e.expected)
  const here = e => Boolean(e.attended) || touched.has(e.swimmer_id)
  return {
    collapsible: true,
    expected: list.filter(e => e.expected),
    alsoHere: rest.filter(here),
    others: rest.filter(e => !here(e)),
  }
}

// The swimmers actually showing.
export function visibleEntries(entries, touched = new Set()) {
  const view = splitRegister(entries, touched)
  return [...view.expected, ...view.alsoHere]
}

// The tucked-away swimmers matching what was typed, alphabetically. Nothing typed lists them all.
export function searchOthers(others, query) {
  const q = clean(query)
  return (others || [])
    .filter(e => !q || clean(e.swimmer_name).includes(q))
    .slice()
    .sort((a, b) => (a.swimmer_name || '').localeCompare(b.swimmer_name || ''))
}

// What is saved. A hidden swimmer who was never marked and has no saved entry is left out, so
// the register (and Club Organiser) is not told "absent" about someone who was never expected.
export function entriesToSave(entries, touched = new Set()) {
  const view = splitRegister(entries, touched)
  if (!view.collapsible) return entries || []
  return (entries || []).filter(e => e.expected || e.attended || e.saved || touched.has(e.swimmer_id))
}
