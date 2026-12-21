// Small workings for the swimmer side's screens (docs/design/swimmer-view.md).

export const LOAD_ZONES = [
  ['aerobic', 'Aerobic', '#3b82f6'],
  ['threshold', 'Threshold', '#eab308'],
  ['vo2', 'VO2', '#f97316'],
  ['anaerobic', 'Anaerobic', '#ef4444'],
  ['kick', 'Kick', '#14b8a6'],
  ['unmarked', 'No intensity set', '#8a8f98'],
]

const iso = d => d.toISOString().slice(0, 10)
const noon = s => new Date(`${String(s).slice(0, 10)}T12:00:00Z`)

/** AM is a session starting before midday; one with no time counts as PM. */
export function partOfDay(startTime) {
  const hour = parseInt(String(startTime || '').split(':')[0], 10)
  return Number.isFinite(hour) && hour < 12 ? 'am' : 'pm'
}

/** Each day of the weeks (oldest first), its metres split into AM and PM, by zone. */
export function dayBars(weeks) {
  const sessions = (weeks || []).flatMap(w => w.session_list || [])
  const mondays = (weeks || []).map(w => w.week).sort()
  if (!mondays.length) return []
  const out = []
  const first = noon(mondays[0])
  const last = noon(mondays[mondays.length - 1])
  last.setUTCDate(last.getUTCDate() + 6)
  for (const d = new Date(first); d <= last; d.setUTCDate(d.getUTCDate() + 1)) {
    const date = iso(d)
    const day = { date, am: emptyPart(), pm: emptyPart() }
    for (const s of sessions.filter(s => s.date === date)) {
      const part = day[partOfDay(s.start_time)]
      part.sessions += 1
      part.metres += s.metres || 0
      for (const [key] of LOAD_ZONES) part.zones[key] += s.zones?.[key] || 0
      part.titles.push(s.title)
    }
    day.metres = day.am.metres + day.pm.metres
    out.push(day)
  }
  return out
}

function emptyPart() {
  return { sessions: 0, metres: 0, titles: [], zones: Object.fromEntries(LOAD_ZONES.map(([k]) => [k, 0])) }
}

/** The Monday of a date's week. */
export function mondayOf(date) {
  const d = noon(date)
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7))
  return iso(d)
}

/** One point a week for a goal: the last rating given that week (oldest week first). */
export function weeklyRatings(updates) {
  const byWeek = new Map()
  for (const u of [...(updates || [])].sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)))) {
    const week = mondayOf(u.created_at)
    const prev = byWeek.get(week)
    byWeek.set(week, { week, rating: u.rating, wrote: Boolean(u.text) || Boolean(prev?.wrote) })
  }
  return [...byWeek.values()].sort((a, b) => a.week.localeCompare(b.week))
}

/** Runs of weeks on the same block, for the strip over the season plan. */
export function blockSpans(weeks) {
  const spans = []
  for (const w of weeks || []) {
    const last = spans[spans.length - 1]
    if (last && last.block === w.block) last.weeks += 1
    else spans.push({ block: w.block, weeks: 1, first: w.i })
  }
  return spans
}

/** The session as the sheet should draw it: one group, or all of them. */
export function sheetFor(session, onlyGroup) {
  if (!session) return null
  if (!onlyGroup) return session
  const groups = (session.groups || []).filter(g => g.group_number === onlyGroup).map(g => ({ ...g, keep_number: true }))
  return groups.length ? { ...session, groups } : session
}

export function km(metres) {
  return metres ? `${(metres / 1000).toFixed(1)} km` : '—'
}

export function dayLabel(date, options = { weekday: 'short', day: 'numeric', month: 'short' }) {
  return noon(date).toLocaleDateString('en-GB', { ...options, timeZone: 'UTC' })
}

export function dateRange(from, to) {
  if (!to || to === from) return dayLabel(from, { day: 'numeric', month: 'short' })
  const a = noon(from), b = noon(to)
  if (a.getUTCMonth() === b.getUTCMonth()) return `${a.getUTCDate()}–${dayLabel(to, { day: 'numeric', month: 'short' })}`
  return `${dayLabel(from, { day: 'numeric', month: 'short' })} – ${dayLabel(to, { day: 'numeric', month: 'short' })}`
}

export function formatTime(seconds) {
  if (seconds == null) return '—'
  const m = Math.floor(seconds / 60)
  const s = (seconds - m * 60).toFixed(2).padStart(5, '0')
  return m ? `${m}:${s}` : (seconds).toFixed(2)
}
