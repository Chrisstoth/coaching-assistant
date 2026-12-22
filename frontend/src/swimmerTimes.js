// A swimmer's times, event by event: which events are the targets, the swims
// for one event, and the sums behind the chart and the sortable table.

const COURSE_AT_END = /\s+(SCM|LCM)\s*$/i

export function eventBase(name) {
  return String(name || '').replace(COURSE_AT_END, '').trim()
}

// The event a swim belongs to, e.g. "100 Freestyle SCM". The server works the
// race and pool length out from however the import spelled them.
// A swim with no pool length can't sit in either pool's history or count as a PB:
// it gets an event of its own that says so, until the gala's course is set.
export const NO_COURSE = 'pool length not set'

export function eventKey(row) {
  const race = row?.race || eventBase(row?.event)
  const course = eventCourse(row)
  return course ? `${race} ${course}` : `${race} · ${NO_COURSE}`
}

export function eventCourse(row) {
  if (row?.race_course) return row.race_course
  const m = String(row?.event || '').match(COURSE_AT_END)
  return (m ? m[1] : row?.course || '').toUpperCase() || null
}

function targetList(targets) {
  return (targets || []).map(t => (typeof t === 'string' ? { event: t, course: 'Both' } : t)).filter(t => t && t.event)
}

export function isTargetEvent(key, course, targets) {
  const base = eventBase(key).toLowerCase()
  return targetList(targets).some(t =>
    eventBase(t.event).toLowerCase() === base
    && (!t.course || t.course === 'Both' || !course || t.course.toUpperCase() === course))
}

// One entry per event the swimmer has swum. Targets come first (in the order
// they are listed on the swimmer), then the rest, most swum first.
export function eventOptions(times, targets) {
  const byKey = new Map()
  for (const t of times || []) {
    const key = eventKey(t)
    const entry = byKey.get(key) || { key, count: 0, course: eventCourse(t) }
    entry.count += 1
    byKey.set(key, entry)
  }
  const order = targetList(targets).map(t => `${eventBase(t.event).toLowerCase()}|${(t.course || '').toUpperCase()}`)
  const rows = [...byKey.values()].map(e => ({ ...e, target: isTargetEvent(e.key, e.course, targets) }))
  const rank = e => {
    const i = order.findIndex(o => o.startsWith(`${eventBase(e.key).toLowerCase()}|`))
    return i < 0 ? 999 : i
  }
  return [
    ...rows.filter(e => e.target).sort((a, b) => rank(a) - rank(b) || a.key.localeCompare(b.key)),
    ...rows.filter(e => !e.target).sort((a, b) => b.count - a.count || a.key.localeCompare(b.key)),
  ]
}

/** Heats before semis before finals, for swims on the same day. */
export function roundRank(round) {
  const r = String(round || '').trim().toUpperCase()
  if (['S', 'SF', 'SEMI', 'SEMIS', 'SEMI-FINAL', 'SEMI FINAL'].includes(r)) return 1
  if (r.startsWith('F') || ['A', 'B', 'C'].includes(r)) return 2
  return 0
}

export const dayMs = iso => new Date(`${String(iso).slice(0, 10)}T12:00:00`).getTime()

// The swims for one event with a date, oldest first. `pb` marks each swim that
// was the fastest so far when it was swum.
export function swimsFor(times, key) {
  const rows = (times || [])
    .filter(t => eventKey(t) === key && t.date && Number.isFinite(t.time_seconds))
    .map(t => ({ ...t, at: dayMs(t.date) }))
    .sort((a, b) => a.at - b.at || roundRank(a.round) - roundRank(b.round) || a.id - b.id)
  let best = Infinity
  return rows.map(r => {
    const pb = Boolean(eventCourse(r)) && r.time_seconds < best
    if (pb) best = r.time_seconds
    return { ...r, pb }
  })
}

export function formatSeconds(s) {
  const mins = Math.floor(s / 60)
  const rest = s - mins * 60
  return mins > 0 ? `${mins}:${rest.toFixed(2).padStart(5, '0')}` : rest.toFixed(2)
}

export function sortSwims(rows, column, direction) {
  const sign = direction === 'asc' ? 1 : -1
  return [...rows].sort((a, b) => {
    const d = column === 'time' ? a.time_seconds - b.time_seconds : a.at - b.at
    return sign * (d || a.at - b.at)
  })
}

// The window the chart opens on: the last two years up to the latest swim (or today).
export const TWO_YEARS_MS = 2 * 365 * 86400000
export function openingWindow(rows, now = Date.now()) {
  // Two years back from the latest swim; a swimmer who has not raced for a
  // while still opens on swims, not on an empty chart.
  const latest = rows.length ? rows[rows.length - 1].at : now
  const to = Math.max(latest, Math.min(now, latest + 30 * 86400000))
  return { from: to - TWO_YEARS_MS, to }
}

export function clampWindow(win, rows, minSpan = 30 * 86400000) {
  const first = rows.length ? rows[0].at : win.from
  const last = Math.max(Date.now(), rows.length ? rows[rows.length - 1].at : win.to)
  let span = Math.max(minSpan, Math.min(win.to - win.from, (last - first) * 1.1 + 2 * 86400000 * 30))
  let from = win.from
  let to = from + span
  const lo = first - span * 0.05
  const hi = last + span * 0.05
  if (from < lo) { from = lo; to = from + span }
  if (to > hi) { to = hi; from = to - span }
  return { from, to }
}

// Y range for the swims in view, with a little room either side.
export function timeRange(rows, win, value = r => r.time_seconds) {
  const inView = rows.filter(r => r.at >= win.from && r.at <= win.to)
  const use = inView.length ? inView : rows
  if (!use.length) return { lo: 0, hi: 1 }
  let lo = Math.min(...use.map(value))
  let hi = Math.max(...use.map(value))
  const pad = Math.max((hi - lo) * 0.12, hi * 0.004)
  lo -= pad
  hi += pad
  return { lo, hi }
}

// ---------------------------------------------------------------- splits

/** A race's distance and stroke from its event: (100, 'Freestyle'). */
export function raceParts(row) {
  const m = String(row?.race || eventBase(row?.event) || '').match(/^(\d+)\s+(.+)$/)
  return m ? { distance: Number(m[1]), stroke: m[2].trim() } : { distance: null, stroke: null }
}

/** Each length's time, however the import stored the splits (each lap, or the
 * running total), or null when they don't add up to the swim. */
export function lapSplits(row) {
  const vals = (row?.splits || []).filter(v => Number.isFinite(v) && v > 0)
  const total = row?.time_seconds
  if (vals.length < 2 || !Number.isFinite(total)) return null
  const rising = vals.every((v, i) => i === 0 || v > vals[i - 1])
  if (rising && Math.abs(vals[vals.length - 1] - total) <= 0.6) {
    return vals.map((v, i) => +(i ? v - vals[i - 1] : v).toFixed(2))
  }
  const sum = vals.reduce((a, b) => a + b, 0)
  return Math.abs(sum - total) <= 1.0 ? vals : null
}

/** Front half against back half: how much slower (+) or faster (-) the second half was. */
export function halves(laps) {
  if (!laps || laps.length < 2 || laps.length % 2) return null
  const mid = laps.length / 2
  const front = laps.slice(0, mid).reduce((a, b) => a + b, 0)
  const back = laps.slice(mid).reduce((a, b) => a + b, 0)
  return { front: +front.toFixed(2), back: +back.toFixed(2), diff: +(back - front).toFixed(2) }
}

/** Every distance and stroke they have splits for, most swum first. */
export function splitChoices(times) {
  const counts = new Map()
  for (const t of times || []) {
    if (!lapSplits(t)) continue
    const { distance, stroke } = raceParts(t)
    if (!distance || !stroke) continue
    const key = `${distance}|${stroke}`
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  return [...counts.entries()].map(([key, n]) => {
    const [distance, stroke] = key.split('|')
    return { distance: Number(distance), stroke, n }
  }).sort((a, b) => b.n - a.n)
}

/** How they split one distance and stroke: each race's halves (oldest first), the
 * average back-half difference, and the average share of the time each length took. */
export function splitBias(times, distance, stroke, course = null) {
  const races = (times || []).filter(t => {
    const p = raceParts(t)
    return p.distance === distance && p.stroke === stroke && (!course || eventCourse(t) === course)
  }).map(t => ({ ...t, laps: lapSplits(t) })).filter(t => t.laps)
    .map(t => ({ ...t, half: halves(t.laps) }))
    .sort((a, b) => String(a.date).localeCompare(String(b.date)))
  const withHalves = races.filter(r => r.half)
  const avg = withHalves.length ? +(withHalves.reduce((a, r) => a + r.half.diff, 0) / withHalves.length).toFixed(2) : null
  const n = races.length ? Math.max(...races.map(r => r.laps.length)) : 0
  const same = races.filter(r => r.laps.length === n)
  const shape = n ? Array.from({ length: n }, (_, i) =>
    +(same.reduce((a, r) => a + r.laps[i] / r.time_seconds, 0) / same.length * 100).toFixed(1)) : []
  return { races, average: avg, shape, lapLength: n ? Math.round(distance / n) : null }
}
