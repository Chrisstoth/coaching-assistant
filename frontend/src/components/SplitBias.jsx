import { useEffect, useMemo, useState } from 'react'
import { formatSeconds, splitBias, splitChoices } from '../swimmerTimes'

// How a swimmer splits their races: pick a distance and a stroke, and see whether
// the back half is usually slower or faster than the front, race by race, and
// what share of the time each length takes. Coach's Times tab and the swimmer's.

const signed = s => `${s > 0 ? '+' : ''}${s.toFixed(2)}s`

export default function SplitBias({ times }) {
  const choices = useMemo(() => splitChoices(times), [times])
  const distances = [...new Set(choices.map(c => c.distance))].sort((a, b) => a - b)
  const [distance, setDistance] = useState(null)
  const strokes = choices.filter(c => c.distance === distance).map(c => c.stroke)
  const [stroke, setStroke] = useState(null)
  const [course, setCourse] = useState('')

  useEffect(() => {
    if (!choices.length) return
    if (!distances.includes(distance)) setDistance(choices[0].distance)
  }, [choices]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (strokes.length && !strokes.includes(stroke)) setStroke(strokes[0])
  }, [distance, choices]) // eslint-disable-line react-hooks/exhaustive-deps

  const bias = useMemo(() => (distance && stroke ? splitBias(times, distance, stroke, course || null) : null), [times, distance, stroke, course])

  if (!choices.length) return null
  const most = bias ? Math.max(0.5, ...bias.races.filter(r => r.half).map(r => Math.abs(r.half.diff))) : 1
  const peak = bias?.shape.length ? Math.max(...bias.shape) : 1
  const low = bias?.shape.length ? Math.min(...bias.shape) : 0

  return (
    <section className="bg-pool-800 rounded-xl p-3 space-y-3">
      <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">How they split</p>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Distance">
        {distances.map(d => (
          <button key={d} type="button" onClick={() => setDistance(d)} aria-pressed={distance === d}
            className={`desk-btn desk-btn--sm px-3 ${distance === d ? 'desk-btn--primary' : ''}`}>{d}</button>
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Stroke">
        {strokes.map(s => (
          <button key={s} type="button" onClick={() => setStroke(s)} aria-pressed={stroke === s}
            className={`desk-btn desk-btn--sm px-3 ${stroke === s ? 'desk-btn--primary' : ''}`}>{s}</button>
        ))}
        <select value={course} onChange={e => setCourse(e.target.value)} aria-label="Pool"
          className="bg-pool-700 rounded px-2 text-xs border border-pool-600">
          <option value="">Both pools</option>
          <option value="SCM">SCM</option>
          <option value="LCM">LCM</option>
        </select>
      </div>

      {bias && !bias.races.length && <p className="text-sm text-pool-400">No splits for that race in this pool.</p>}
      {bias && bias.races.length > 0 && (
        <>
          {bias.average != null && (
            <p className="text-sm text-pool-200">
              Back half <b className={bias.average > 0 ? 'text-amber-300' : 'text-emerald-300'}>{signed(bias.average)}</b> on the front half,
              on average over {bias.races.filter(r => r.half).length} race{bias.races.filter(r => r.half).length === 1 ? '' : 's'}
              <span className="text-pool-400"> ({bias.average > 0 ? 'positive split' : bias.average < 0 ? 'negative split' : 'even'})</span>
            </p>
          )}
          {bias.shape.length > 1 && (
            <div>
              <p className="text-[11px] text-pool-400 mb-1">Share of the time each {bias.lapLength} took</p>
              <div className="flex items-end gap-1 h-16">
                {bias.shape.map((pct, i) => (
                  <div key={i} className="flex-1 flex flex-col items-center justify-end gap-0.5 h-full">
                    <span className="text-[10px] text-pool-300 tabular-nums">{pct}%</span>
                    <span className="w-full bg-accent-500" style={{ height: `${20 + ((pct - low) / Math.max(0.1, peak - low)) * 60}%` }} />
                  </div>
                ))}
              </div>
            </div>
          )}
          <div className="space-y-1">
            <p className="text-[11px] text-pool-400">Each race: back half against front (right = slower back half)</p>
            {[...bias.races].reverse().slice(0, 12).filter(r => r.half).map(r => (
              <div key={r.id} className="grid grid-cols-[4.5rem_minmax(0,1fr)_3.5rem] items-center gap-2 text-xs">
                <span className="text-pool-400">{new Date(`${r.date}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: '2-digit' })}</span>
                <span className="relative h-2.5 bg-pool-700/40">
                  <span className="absolute top-0 bottom-0 left-1/2 border-l border-pool-500" />
                  <span className={`absolute top-0 bottom-0 ${r.half.diff > 0 ? 'bg-amber-400' : 'bg-emerald-400'}`}
                    style={r.half.diff > 0
                      ? { left: '50%', width: `${(r.half.diff / most) * 50}%` }
                      : { right: '50%', width: `${(-r.half.diff / most) * 50}%` }} />
                </span>
                <span className="text-right tabular-nums text-pool-300">{signed(r.half.diff)}</span>
              </div>
            ))}
            <p className="text-[11px] text-pool-500">Fastest with splits: {formatSeconds(Math.min(...bias.races.map(r => r.time_seconds)))}</p>
          </div>
        </>
      )}
    </section>
  )
}
