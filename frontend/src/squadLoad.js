// Adding a swimmer's weeks together, for comparing people over more than one week.
export function addUp(weeks) {
  const sum = key => weeks.reduce((total, w) => total + (w[key] || 0), 0)
  const zones = {}
  for (const w of weeks) {
    for (const [name, value] of Object.entries(w.zones || {})) zones[name] = (zones[name] || 0) + value
  }
  const minutes = sum('timed_minutes')
  const target = sum('target')
  return {
    target,
    percent: target ? Math.round(sum('metres') / target * 100) : null,
    metres: sum('metres'),
    sessions: sum('sessions'),
    without_distance: sum('without_distance'),
    uw_focus: sum('uw_focus'),
    metres_per_hour: minutes ? Math.round(sum('timed_metres') / minutes * 60) : null,
    zones,
  }
}
