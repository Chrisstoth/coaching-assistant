import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'

export const ZONES = [
  ['aerobic', 'Aerobic', 'bg-blue-500'],
  ['threshold', 'Threshold', 'bg-yellow-500'],
  ['vo2', 'VO2', 'bg-orange-500'],
  ['anaerobic', 'Anaerobic', 'bg-red-500'],
  ['kick', 'Kick', 'bg-teal-500'],
  ['unmarked', 'No intensity set', 'bg-pool-500'],
]

const day = (iso, options) => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', options)
const km = m => (m ? `${(m / 1000).toFixed(1)} km` : '—')
const metres = m => `${m.toLocaleString('en-GB')} m`

function Zones({ zones }) {
  const used = ZONES.filter(([key]) => zones[key] > 0)
  if (!used.length) return null
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-pool-300">
      {used.map(([key, label, colour]) => (
        <span key={key} className="inline-flex items-center gap-1.5">
          <span className={`w-2 h-2 ${colour}`} />{label} {metres(zones[key])}
        </span>
      ))}
    </div>
  )
}

export default function SwimmerLoad({ swimmerId }) {
  const [weeks, setWeeks] = useState(null)
  const [open, setOpen] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    setWeeks(null)
    setFailed(false)
    api.getSwimmerLoad(swimmerId, 8)
      .then(data => { setWeeks(data.weeks); setOpen((data.weeks.find(w => w.sessions) || data.weeks[0])?.week) })
      .catch(() => setFailed(true))
  }, [swimmerId])

  if (failed) return <p className="text-sm text-pool-400">Couldn&apos;t load the distance figures.</p>
  if (!weeks) return <p className="text-sm text-pool-500">Adding up the metres…</p>

  const most = Math.max(1, ...weeks.map(w => w.metres))
  const week = weeks.find(w => w.week === open) || weeks[0]

  return (
    <section className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
      <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Distance by week</p>
      <div className="flex items-end gap-1 h-28">
        {[...weeks].reverse().map(w => (
          <button key={w.week} type="button" onClick={() => setOpen(w.week)}
            aria-label={`Week of ${day(w.week, { day: 'numeric', month: 'short' })}: ${km(w.metres)}`}
            className="flex-1 min-w-0 h-full flex flex-col justify-end items-center gap-1">
            <span className="text-[10px] text-pool-400">{w.metres ? (w.metres / 1000).toFixed(1) : ''}</span>
            <span className={`w-full ${w.week === week.week ? 'bg-accent-500' : 'bg-pool-600'}`}
              style={{ height: `${Math.max(2, (w.metres / most) * 70)}%` }} />
            <span className="text-[10px] text-pool-500">{day(w.week, { day: 'numeric', month: 'numeric' })}</span>
          </button>
        ))}
      </div>

      <div className="space-y-2 border-t border-pool-700 pt-3">
        <p className="text-sm font-semibold text-pool-100">Week of {day(week.week, { day: 'numeric', month: 'long' })}</p>
        <p className="text-xs text-pool-400">
          {km(week.metres)} · {week.sessions} session{week.sessions === 1 ? '' : 's'}
          {week.metres_per_hour ? ` · ${metres(week.metres_per_hour)} an hour` : ''}
        </p>
        <Zones zones={week.zones} />
      </div>

      {week.session_list.map(s => (
        <Link key={s.session_id} to={`/sessions/${s.session_id}`} className="block border-t border-pool-700 pt-2 space-y-1">
          <div className="flex justify-between gap-3 text-sm">
            <span className="text-pool-100 truncate">{day(s.date, { weekday: 'short' })} {s.start_time} · {s.title}</span>
            <span className="text-pool-200 whitespace-nowrap">{s.metres ? metres(s.metres) : 'no plan'}</span>
          </div>
          {(s.metres_per_hour || s.estimated) && (
            <p className="text-xs text-pool-500">
              {s.metres_per_hour ? `${metres(s.metres_per_hour)} an hour` : ''}
              {s.estimated ? ' · group not on the register, so estimated' : ''}
            </p>
          )}
          <Zones zones={s.zones} />
        </Link>
      ))}
      {week.without_distance > 0 && (
        <p className="text-xs text-pool-500">
          {week.without_distance} session{week.without_distance === 1 ? ' has' : 's have'} no written plan, so the metres are short by that much.
        </p>
      )}
    </section>
  )
}
