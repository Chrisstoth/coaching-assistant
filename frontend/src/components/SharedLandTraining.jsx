import { useEffect, useState } from 'react'
import { api } from '../api'
import { setsWords, soreWords } from '../landTraining'
import { LAND_RATINGS, ratingsText } from '../pages/swimmer/ratings'
import { dayLabel } from '../swimmerView'
import LandStats from './LandStats'

const DAY = 24 * 60 * 60 * 1000
const within = (date, days) => Date.now() - new Date(`${date}T00:00:00`).getTime() < days * DAY

/** The land training a swimmer chose to share, read-only, as it was when they shared it
 * (docs/design/swimmer-view.md, Land training). Not there at all until something is. */
export default function SharedLandTraining({ swimmerId, firstName }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [all, setAll] = useState(false)
  const [open, setOpen] = useState(null)
  useEffect(() => {
    let live = true
    setData(null)
    setError('')
    setAll(false)
    setOpen(null)
    api.getSwimmerLand(swimmerId).then(r => live && setData(r)).catch(err => live && setError(err.message))
    return () => { live = false }
  }, [swimmerId])

  if (error) return <p className="mb-4 text-sm text-red-400">Land training: {error}</p>
  if (!data || (!data.active && !data.sessions.length)) return null
  const kinds = Object.fromEntries(data.options.kinds), areas = Object.fromEntries(data.options.areas)
  const parts = Object.fromEntries(data.options.parts), setBy = Object.fromEntries(data.options.set_by)
  const week = data.sessions.filter(s => within(s.date, 7))
  const sore = data.sessions.filter(s => within(s.date, 14))
    .flatMap(s => s.soreness.filter(x => x.level >= 3).map(x => ({ ...x, date: s.date })))
  const shown = all ? data.sessions : data.sessions.slice(0, 5)
  const total = key => week.reduce((n, s) => n + (s[key] || 0), 0)

  return (
    <section className="desk-card mb-4 p-4 pb-5 space-y-2">
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Land training</p>
        <span className="text-[11px] text-pool-400">{data.active ? `Shared by ${firstName} · read only` : 'Sharing is off · what you already had'}</span>
      </div>
      {!data.sessions.length && <p className="text-sm text-pool-400">Nothing shared yet. Sessions {firstName} logs from now on show here.</p>}
      <LandStats stats={data.overview} />
      {week.length > 0 && (
        <p className="text-sm text-pool-200">
          Last 7 days: {week.length} session{week.length === 1 ? '' : 's'} · {total('minutes')} min · land load {total('load')}
        </p>
      )}
      {sore.length > 0 && (
        <p className="text-sm text-amber-400">
          Sore lately: {sore.map(x => `${soreWords(x, areas)} (${dayLabel(x.date, { day: 'numeric', month: 'short' })})`).join(' · ')}
        </p>
      )}
      <div className="divide-y divide-pool-700">
        {shown.map(s => (
          <div key={s.id} className="py-2">
            <button type="button" onClick={() => setOpen(open === s.id ? null : s.id)} aria-expanded={open === s.id}
              className="flex w-full items-start justify-between gap-3 text-left">
              <span className="min-w-0">
                <span className="block text-sm font-semibold text-pool-100">{s.title || kinds[s.kind]}</span>
                <span className="block text-xs text-pool-400">
                  {[dayLabel(s.date), parts[s.part], s.title && kinds[s.kind], s.minutes && `${s.minutes} min`].filter(Boolean).join(' · ')}
                </span>
              </span>
              <span className="shrink-0 text-xs text-pool-300">{s.load != null ? `Load ${s.load}` : ''}</span>
            </button>
            {open === s.id && (
              <div className="space-y-1.5 pt-2">
                {s.exercises.map((e, i) => <p key={i} className="text-sm text-pool-300"><b className="text-pool-100">{e.name}</b> {setsWords(e)}</p>)}
                {Object.keys(s.ratings).length > 0 && <p className="text-xs text-pool-200">{ratingsText(s.ratings, LAND_RATINGS)}</p>}
                {s.soreness.length > 0 && <p className="text-xs text-pool-200">Sore: {s.soreness.map(x => soreWords(x, areas)).join(' · ')}</p>}
                {s.set_by && <p className="text-xs text-pool-400">Set by: {s.set_by === 'me' ? firstName : setBy[s.set_by]}</p>}
                {s.notes && <p className="text-sm text-pool-100 whitespace-pre-line">{s.notes}</p>}
              </div>
            )}
          </div>
        ))}
      </div>
      {!all && data.sessions.length > 5 && (
        <button type="button" onClick={() => setAll(true)} className="desk-btn desk-btn--sm w-full">Show earlier ones</button>
      )}
      <p className="text-[11px] text-pool-400">Land load is effort × minutes, not part of swim load. You can&apos;t reply here: talk about it at a session.</p>
    </section>
  )
}
