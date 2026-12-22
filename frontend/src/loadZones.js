// Every kind of work a session's metres are counted in, with its name, short name
// and colour, for every screen that shows a breakdown. The zones come from the
// Session Builder's rules (notation/zones.js); sprint and short race pace are
// older keys that AI-written sessions still use. "aerobic" alone is steady aerobic.
export const LOAD_KEYS = [
  ['recovery', 'Recovery', 'Rec', '#6ee7b7', 'bg-emerald-300'],
  ['aerobic', 'Aerobic steady', 'Aer', '#3b82f6', 'bg-blue-500'],
  ['aerobic_build', 'Aerobic build/descend', 'Bld', '#1d4ed8', 'bg-blue-700'],
  ['aerobic_fe', 'Aerobic fast/easy', 'F/E', '#38bdf8', 'bg-sky-400'],
  ['aerobic_pace', 'Aerobic pace hold', 'Pace', '#818cf8', 'bg-indigo-400'],
  ['aerobic_drill', 'Aerobic drill/swim', 'D/S', '#93c5fd', 'bg-blue-300'],
  ['threshold', 'Threshold', 'Thr', '#eab308', 'bg-yellow-500'],
  ['vo2', 'VO2', 'VO2', '#f97316', 'bg-orange-500'],
  ['race_pace', 'Race pace', 'RP', '#a855f7', 'bg-purple-500'],
  ['lact_tol', 'Lactate', 'LT', '#ef4444', 'bg-red-500'],
  ['short_race_pace', 'Short race pace', 'SRP', '#ec4899', 'bg-pink-500'],
  ['hvo', 'HVO', 'HVO', '#be123c', 'bg-rose-700'],
  ['sprint', 'Sprint', 'Spr', '#22c55e', 'bg-green-500'],
  ['underwater', 'Underwater', 'UW', '#0891b2', 'bg-cyan-600'],
  ['drill_prop', 'Drill: proprioception', 'Prop', '#84cc16', 'bg-lime-500'],
  ['drill_tech', 'Drill: technique', 'Tech', '#4d7c0f', 'bg-lime-700'],
  ['kicking', 'Kick', 'Kck', '#14b8a6', 'bg-teal-500'],
]

const BY_KEY = Object.fromEntries(LOAD_KEYS.map(([key, label, short, hex, bg]) => [key, { key, label, short, hex, bg }]))

export const loadZone = key => BY_KEY[key] || { key, label: key, short: key, hex: '#8a8f98', bg: 'bg-pool-500' }

// The Distance tabs add some zones together (lactate, race pace and sprint as
// anaerobic); same order as backend/services/swimmer_load.py BUCKETS.
export const DISTANCE_BUCKETS = [
  ['recovery', 'Recovery', '#6ee7b7', 'bg-emerald-300'],
  ['aerobic', 'Aerobic steady', '#3b82f6', 'bg-blue-500'],
  ['aerobic_build', 'Aerobic build/descend', '#1d4ed8', 'bg-blue-700'],
  ['aerobic_fe', 'Aerobic fast/easy', '#38bdf8', 'bg-sky-400'],
  ['aerobic_pace', 'Aerobic pace hold', '#818cf8', 'bg-indigo-400'],
  ['aerobic_drill', 'Aerobic drill/swim', '#93c5fd', 'bg-blue-300'],
  ['threshold', 'Threshold', '#eab308', 'bg-yellow-500'],
  ['vo2', 'VO2', '#f97316', 'bg-orange-500'],
  ['anaerobic', 'Anaerobic', '#ef4444', 'bg-red-500'],
  ['hvo', 'HVO', '#be123c', 'bg-rose-700'],
  ['underwater', 'Underwater', '#0891b2', 'bg-cyan-600'],
  ['drill_prop', 'Drill: proprioception', '#84cc16', 'bg-lime-500'],
  ['drill_tech', 'Drill: technique', '#4d7c0f', 'bg-lime-700'],
  ['kick', 'Kick', '#14b8a6', 'bg-teal-500'],
  ['unmarked', 'No intensity set', '#8a8f98', 'bg-pool-500'],
]
