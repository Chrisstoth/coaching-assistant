import { localDateIso } from './calendarDates.js'

/* The written sessions table (pages/WrittenSessions.jsx): what it shows, and the
   moves the coach has picked. A pick is { date, pool_slot_id, with_register? } by
   session id; what a move would do is worked out by the server. */

export const PERIODS = [
  { key: 'near', label: 'Last 4 weeks and ahead' },
  { key: 'ahead', label: 'Today and ahead' },
  { key: 'year', label: 'Last 12 months' },
  { key: 'all', label: 'Everything' },
]

export function periodRange(key, now = new Date()) {
  const back = { near: 28, ahead: 0, year: 365 }[key]
  if (back === undefined) return {}
  return { date_from: localDateIso(new Date(now.getFullYear(), now.getMonth(), now.getDate() - back)) }
}

const SORTS = {
  when: r => `${r.date} ${r.slot_time || r.start_time || ''}`,
  plan: r => (r.title || '').toLowerCase(),
  time: r => `${r.start_time || ''}`,
  squad: r => (r.squad || '').toLowerCase(),
  metres: r => r.metres || 0,
}

export function sortRows(rows, { key = 'when', dir = 1 } = {}) {
  const of = SORTS[key] || SORTS.when
  return [...rows].sort((a, b) => {
    const x = of(a), y = of(b)
    if (x < y) return -dir
    if (x > y) return dir
    return SORTS.when(a).localeCompare(SORTS.when(b)) || a.id - b.id
  })
}

export function filterRows(rows, { find = '', squad = '', check = false } = {}) {
  const words = find.trim().toLowerCase().split(/\s+/).filter(Boolean)
  return rows.filter(r => {
    if (squad && r.squad !== squad) return false
    if (check && !needsChecking(r)) return false
    const text = [r.title, r.aims, r.place, r.squad, ...(r.groups || [])].join(' ').toLowerCase()
    return words.every(w => text.includes(w))
  })
}

// Its date or time doesn't fit the session it's on.
export const needsChecking = r => Boolean(r.suggestion || r.lost)

export const squadsOf = rows => [...new Set(rows.map(r => r.squad).filter(Boolean))].sort()

// Picks that really are somewhere else, ready to send.
export function movesFor(rows, picks) {
  return rows.filter(r => isMoved(r, picks[r.id])).map(r => {
    const p = picks[r.id]
    return {
      session_id: r.id, from_date: r.date, from_slot_id: r.pool_slot_id ?? null,
      date: p.date, pool_slot_id: p.pool_slot_id,
      ...(p.with_register === undefined ? {} : { with_register: p.with_register }),
    }
  })
}

export function isMoved(row, pick) {
  return Boolean(pick && pick.date && pick.pool_slot_id && (pick.date !== row.date || pick.pool_slot_id !== row.pool_slot_id))
}

// A new date is picked but not yet which of its sessions.
export const isUnfinished = pick => Boolean(pick && !pick.pool_slot_id)

// Every suggestion, without touching anything the coach has already picked.
export function withSuggestions(rows, picks) {
  const next = { ...picks }
  for (const r of rows) if (r.suggestion && !next[r.id]) next[r.id] = { date: r.suggestion.date, pool_slot_id: r.suggestion.pool_slot_id }
  return next
}

// What is on a timetable session once the other picks have been made.
export function slotNote(option, row, rows, picks, date) {
  if (option.cancelled) return 'cancelled'
  const coming = rows.find(r => r.id !== row.id && isMoved(r, picks[r.id])
    && picks[r.id].date === date && picks[r.id].pool_slot_id === option.pool_slot_id)
  if (coming) return `“${coming.title || 'Untitled plan'}” is going here`
  if (option.session_id === row.id) return 'where it is now'
  if (!option.plan) return 'nothing written'
  const there = rows.find(r => r.id === option.session_id)
  if (there && isMoved(there, picks[there.id])) return `“${option.plan}” is moving off`
  return `swaps with “${option.plan}”`
}

export function dayLabel(iso) {
  return new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
}
