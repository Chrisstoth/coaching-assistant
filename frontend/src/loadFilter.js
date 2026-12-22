// Picking what a distance chart adds up: which kinds of work, and which of a
// week's sessions. Used by the coach's Training tab and the swimmer's Load page.
import { DISTANCE_BUCKETS } from './loadZones.js'

// The chips: each turns on one or more of the Distance buckets. The aerobic
// chip keeps its kinds apart in the bars (steady, build, fast/easy, pace, drill/swim).
export const ZONE_GROUPS = [
  ['recovery', 'Recovery', ['recovery']],
  ['aerobic', 'Aerobic', ['aerobic', 'aerobic_build', 'aerobic_fe', 'aerobic_pace', 'aerobic_drill']],
  ['threshold', 'Threshold', ['threshold']],
  ['vo2', 'VO2', ['vo2']],
  ['anaerobic', 'Anaerobic', ['anaerobic']],
  ['hvo', 'HVO', ['hvo']],
  ['underwater', 'Underwater', ['underwater']],
  ['drills', 'Drills', ['drill_prop', 'drill_tech']],
  ['kick', 'Kick', ['kick']],
  ['unmarked', 'No intensity set', ['unmarked']],
]

const GROUP_COLOUR = Object.fromEntries(ZONE_GROUPS.map(([key, , buckets]) => [
  key, (DISTANCE_BUCKETS.find(([k]) => k === buckets[0]) || [])[2] || '#8a8f98',
]))
export const groupColour = key => GROUP_COLOUR[key]

/** The buckets switched on by a set of chip keys; none picked means everything. */
export function bucketsFor(groupKeys) {
  const on = new Set(groupKeys || [])
  if (!on.size) return DISTANCE_BUCKETS.map(([k]) => k)
  return ZONE_GROUPS.filter(([k]) => on.has(k)).flatMap(([, , buckets]) => buckets)
}

/** Metres in the picked buckets, from one zones object. */
export function metresIn(zones, buckets) {
  return (buckets || []).reduce((sum, k) => sum + (zones?.[k] || 0), 0)
}

/** Zones added up across sessions, only the picked buckets kept. */
export function addZones(sessions, buckets) {
  const out = Object.fromEntries((buckets || []).map(k => [k, 0]))
  for (const s of sessions || []) for (const k of buckets || []) out[k] += s.zones?.[k] || 0
  return out
}

/** A week's total for the picked kinds of work. With everything picked it is the
 * week's own total, so metres a session has without zones still count. */
export function weekMetres(week, buckets, everything) {
  if (everything) return week?.metres || 0
  return metresIn(week?.zones, buckets)
}

/** A short name for a session in its week: "Mon AM", or "Mon 2" when two share a half-day. */
export function sessionLabels(sessions) {
  const base = (sessions || []).map(s => {
    const day = new Date(`${s.date}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short' })
    const hour = parseInt(String(s.start_time || '').split(':')[0], 10)
    return `${day} ${Number.isFinite(hour) && hour < 12 ? 'AM' : 'PM'}`
  })
  const seen = {}
  return base.map(label => {
    const n = base.filter(x => x === label).length
    if (n < 2) return label
    seen[label] = (seen[label] || 0) + 1
    return `${label} ${seen[label]}`
  })
}

/** A key for a session in a week (the coach's rows have ids; fall back to the slot). */
export const sessionKey = (s, i) => String(s.session_id ?? `${s.date}|${s.start_time}|${i}`)
