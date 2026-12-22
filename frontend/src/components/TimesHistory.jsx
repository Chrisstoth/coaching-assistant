import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { LaneWatchMark } from './LaneWatchBrand'
import {
  clampWindow, eventOptions, formatSeconds, halves, lapSplits, openingWindow, raceParts, sortSwims, swimsFor, timeRange,
} from '../swimmerTimes'

// A swimmer's times, one event at a time: the trend chart (two years to start
// with, then drag to move and pinch, scroll or +/- to zoom) and every swim in a
// table that sorts by date or by time. The target events come first.

const W = 340
const H = 210
const PAD = { l: 44, r: 12, t: 12, b: 26 }
const DAY = 86400000

const RANGES = [['6 months', 182], ['1 year', 365], ['2 years', 730], ['All', null]]

function dateLabel(ms, span) {
  const d = new Date(ms)
  return span > 400 * DAY
    ? d.toLocaleDateString('en-GB', { month: 'short', year: '2-digit' })
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}

function niceTicks(lo, hi, count = 4) {
  const step = (hi - lo) / count
  return Array.from({ length: count + 1 }, (_, i) => lo + step * i)
}

function Chart({ rows }) {
  const [win, setWin] = useState(() => openingWindow(rows))
  const [pick, setPick] = useState(null)
  const [metric, setMetric] = useState('time')
  const svg = useRef(null)
  const pointers = useRef(new Map())
  const drag = useRef(null)

  useEffect(() => { setWin(openingWindow(rows)); setPick(null) }, [rows])

  const span = win.to - win.from
  // Some swims carry no points, so the points view plots only those that do.
  const points = metric === 'points'
  const plotted = points ? rows.filter(r => r.wa_points > 0) : rows
  const value = r => (points ? r.wa_points : r.time_seconds)
  const label = v => (points ? String(Math.round(v)) : formatSeconds(v))
  const { lo, hi } = timeRange(plotted, win, value)
  const x = at => PAD.l + ((at - win.from) / span) * (W - PAD.l - PAD.r)
  // A plain axis, zero downwards: PBs take a time line down and a points line up.
  const y = v => PAD.t + ((hi - v) / (hi - lo)) * (H - PAD.t - PAD.b)

  const apply = next => setWin(clampWindow(next, rows))
  const zoom = (factor, centre = (win.from + win.to) / 2) => {
    const k = (centre - win.from) / span
    const nextSpan = span * factor
    apply({ from: centre - nextSpan * k, to: centre + nextSpan * (1 - k) })
  }
  const atX = clientX => {
    const box = svg.current.getBoundingClientRect()
    const px = ((clientX - box.left) / box.width) * W
    return win.from + ((px - PAD.l) / (W - PAD.l - PAD.r)) * span
  }
  const dxToMs = dx => {
    const box = svg.current.getBoundingClientRect()
    return (dx / box.width) * W / (W - PAD.l - PAD.r) * span
  }

  const down = e => {
    svg.current.setPointerCapture?.(e.pointerId)
    pointers.current.set(e.pointerId, { x: e.clientX })
    drag.current = { x: e.clientX, from: win.from, to: win.to, moved: false, pinch: null }
  }
  const move = e => {
    const mine = pointers.current.get(e.pointerId)
    if (!mine) return
    mine.x = e.clientX
    const pts = [...pointers.current.values()]
    if (pts.length === 2) {
      const gap = Math.abs(pts[0].x - pts[1].x) || 1
      const d = drag.current
      if (!d.pinch) d.pinch = { gap, from: win.from, to: win.to, centre: atX((pts[0].x + pts[1].x) / 2) }
      const factor = d.pinch.gap / gap
      const s = (d.pinch.to - d.pinch.from) * factor
      const k = (d.pinch.centre - d.pinch.from) / (d.pinch.to - d.pinch.from)
      d.moved = true
      apply({ from: d.pinch.centre - s * k, to: d.pinch.centre + s * (1 - k) })
      return
    }
    const d = drag.current
    if (!d || d.pinch) return
    const dx = e.clientX - d.x
    if (Math.abs(dx) > 3) d.moved = true
    if (d.moved) {
      const shift = dxToMs(dx)
      apply({ from: d.from - shift, to: d.to - shift })
    }
  }
  const up = e => {
    pointers.current.delete(e.pointerId)
    if (pointers.current.size === 0) drag.current = null
  }
  // A listener, not React's onWheel, so the page does not scroll while zooming.
  useEffect(() => {
    const el = svg.current
    const onWheel = e => {
      e.preventDefault()
      zoom(e.deltaY > 0 ? 1.15 : 1 / 1.15, atX(e.clientX))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  })

  const first = rows[0]?.at
  const setRange = days => {
    const to = Math.max(Date.now(), rows[rows.length - 1]?.at || 0)
    apply(days ? { from: to - days * DAY, to } : { from: first - 14 * DAY, to: to + 14 * DAY })
  }

  const visible = plotted.filter(r => r.at >= win.from - span * 0.02 && r.at <= win.to + span * 0.02)
  const path = plotted.map((r, i) => `${i ? 'L' : 'M'}${x(r.at).toFixed(1)} ${y(value(r)).toFixed(1)}`).join(' ')
  const best = plotted.reduce((b, r) => (!b || (points ? value(r) > value(b) : value(r) < value(b)) ? r : b), null)
  const months = []
  const cursor = new Date(win.from)
  cursor.setDate(1)
  // About six labels at most, however far back the chart goes.
  const step = span > 3000 * DAY ? 24 : span > 1100 * DAY ? 12 : span > 500 * DAY ? 6 : span > 200 * DAY ? 3 : 1
  cursor.setMonth(Math.ceil(cursor.getMonth() / step) * step)
  for (let i = 0; i < 40 && cursor.getTime() < win.to; i++) {
    if (cursor.getTime() >= win.from) months.push(cursor.getTime())
    cursor.setMonth(cursor.getMonth() + step)
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-1.5" role="group" aria-label="Chart shows">
        {[['time', 'Time'], ['points', 'WA points']].map(([name, text]) => (
          <button key={name} type="button" aria-pressed={metric === name} onClick={() => setMetric(name)}
            className={`text-[11px] px-2.5 py-1 rounded-md border ${metric === name ? 'border-accent-500 text-pool-100' : 'border-pool-700 text-pool-400'}`}>
            {text}
          </button>
        ))}
      </div>
      <div className="flex items-center gap-1.5 flex-wrap">
        {RANGES.map(([label, days]) => (
          <button key={label} type="button" onClick={() => setRange(days)}
            className="text-[11px] px-2.5 py-1 rounded-md border border-pool-700 text-pool-300 hover:border-accent-500">
            {label}
          </button>
        ))}
        <span className="ml-auto flex gap-1">
          <button type="button" onClick={() => zoom(1.4)} aria-label="Zoom out"
            className="w-7 h-7 rounded-md border border-pool-700 text-pool-300">−</button>
          <button type="button" onClick={() => zoom(1 / 1.4)} aria-label="Zoom in"
            className="w-7 h-7 rounded-md border border-pool-700 text-pool-300">+</button>
        </span>
      </div>

      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="w-full select-none bg-pool-900 rounded-lg"
        style={{ touchAction: 'pan-y', cursor: 'grab' }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} role="img"
        aria-label="Times over time. Drag to move, pinch or scroll to zoom.">
        <defs><clipPath id="times-plot"><rect x={PAD.l} y={PAD.t - 4} width={W - PAD.l - PAD.r} height={H - PAD.t - PAD.b + 8} /></clipPath></defs>
        {niceTicks(lo, hi).map(v => (
          <g key={v}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} stroke="rgb(var(--pool-700))" strokeWidth="0.6" />
            <text x={PAD.l - 5} y={y(v) + 3} textAnchor="end" fontSize="8.5" fill="rgb(var(--pool-400))">{label(v)}</text>
          </g>
        ))}
        {months.map(ms => (
          <g key={ms}>
            <line x1={x(ms)} x2={x(ms)} y1={PAD.t} y2={H - PAD.b} stroke="rgb(var(--pool-800))" strokeWidth="0.6" />
            <text x={x(ms)} y={H - 9} textAnchor="middle" fontSize="8.5" fill="rgb(var(--pool-400))">{dateLabel(ms, span)}</text>
          </g>
        ))}
        <g clipPath="url(#times-plot)">
          {best && <line x1={PAD.l} x2={W - PAD.r} y1={y(value(best))} y2={y(value(best))}
            stroke="rgb(var(--accent-500))" strokeWidth="0.8" strokeDasharray="3 3" opacity="0.7" />}
          <path d={path} fill="none" stroke="rgb(var(--pool-400))" strokeWidth="1.2" strokeLinejoin="round" />
          {visible.map(r => (
            <circle key={r.id} cx={x(r.at)} cy={y(value(r))} r={r.pb ? 4 : 2.8}
              fill={r.pb ? 'rgb(var(--accent-500))' : 'rgb(var(--pool-300))'}
              stroke={pick === r.id ? 'rgb(var(--pool-100))' : 'rgb(var(--pool-900))'} strokeWidth="1.2"
              onClick={() => !drag.current?.moved && setPick(pick === r.id ? null : r.id)} style={{ cursor: 'pointer' }} />
          ))}
        </g>
        <text x={PAD.l} y={8} fontSize="7.5" fill="rgb(var(--pool-500))">{points ? 'more points ↑' : 'faster ↓'}</text>
      </svg>

      <div className="min-h-[2.25rem] text-xs text-pool-300">
        {pick ? (() => {
          const r = rows.find(row => row.id === pick)
          return r ? (
            <p><b className="font-mono text-pool-100">{r.time_display || formatSeconds(r.time_seconds)}</b>
              {' · '}{new Date(r.at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}
              {r.wa_points > 0 ? ` · ${Math.round(r.wa_points)} WA points` : ''}
              {r.meet ? ` · ${r.meet}` : ''}{r.pb ? ' · a PB at the time' : ''}</p>
          ) : null
        })() : (
          <p className="text-pool-500">
            Drag to move along, pinch or scroll to zoom, tap a dot for the swim. The larger coloured dots were a PB when swum.
          </p>
        )}
      </div>
    </div>
  )
}

function SortHead({ label, column, sort, onSort, align = 'left' }) {
  const on = sort.column === column
  return (
    <th className={`py-1.5 font-medium text-${align}`}>
      <button type="button" onClick={() => onSort(column)} aria-sort={on ? (sort.direction === 'asc' ? 'ascending' : 'descending') : 'none'}
        className={`inline-flex items-center gap-1 ${on ? 'text-accent-400' : 'text-pool-400'}`}>
        {label}<span aria-hidden="true" className="text-[9px]">{on ? (sort.direction === 'asc' ? '▲' : '▼') : '↕'}</span>
      </button>
    </th>
  )
}

// rowAction(swim): optional, something to put at the end of each swim's row (the
// swimmer's side puts a note button there).
/** One swim opened up: its lengths, front and back half, points and LaneWatch. */
function SwimDetail({ swim, action }) {
  const laps = lapSplits(swim)
  const half = halves(laps)
  const { distance } = raceParts(swim)
  const lap = laps && distance ? Math.round(distance / laps.length) : null
  let running = 0
  return (
    <div className="space-y-2 py-2">
      {laps ? (
        <table className="w-full text-xs tabular-nums">
          <thead><tr className="text-pool-500"><th className="text-left font-medium">Length</th><th className="text-right font-medium">Split</th><th className="text-right font-medium">Running</th></tr></thead>
          <tbody>
            {laps.map((l, i) => {
              running += l
              return (
                <tr key={i} className="text-pool-200">
                  <td>{lap ? `${lap * i}–${lap * (i + 1)} m` : `Length ${i + 1}`}</td>
                  <td className="text-right font-mono">{l.toFixed(2)}</td>
                  <td className="text-right font-mono text-pool-400">{formatSeconds(running)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      ) : <p className="text-xs text-pool-500">No splits for this swim.</p>}
      {half && (
        <p className="text-xs text-pool-300">
          Front half {formatSeconds(half.front)} · back half {formatSeconds(half.back)}
          <span className={half.diff > 0 ? 'text-amber-300' : 'text-emerald-300'}> ({half.diff > 0 ? '+' : ''}{half.diff.toFixed(2)}s)</span>
        </p>
      )}
      {swim.wa_points ? <p className="text-xs text-pool-400">{Math.round(swim.wa_points)} WA points</p> : null}
      <div className="flex flex-wrap gap-2">
        {swim.lanewatch_url && (
          <a href={swim.lanewatch_url} target="_blank" rel="noopener noreferrer" className="desk-btn desk-btn--sm px-3">
            <LaneWatchMark className="h-3.5" label="LaneWatch" /> Race in LaneWatch
          </a>
        )}
        {action}
      </div>
    </div>
  )
}

export default function TimesHistory({ times, targetEvents, rowAction }) {
  const options = useMemo(() => eventOptions(times, targetEvents), [times, targetEvents])
  const [key, setKey] = useState('')
  const [sort, setSort] = useState({ column: 'date', direction: 'desc' })
  useEffect(() => {
    if (!options.some(o => o.key === key)) setKey(options[0]?.key || '')
  }, [options, key])

  const rows = useMemo(() => swimsFor(times, key), [times, key])
  const [openSwim, setOpenSwim] = useState(null)
  const sorted = useMemo(() => sortSwims(rows, sort.column, sort.direction), [rows, sort])
  const onSort = column => setSort(s => s.column === column
    ? { column, direction: s.direction === 'asc' ? 'desc' : 'asc' }
    : { column, direction: column === 'time' ? 'asc' : 'desc' })

  if (!options.length) return <p className="text-pool-400 text-sm">No times imported yet.</p>
  const targets = options.filter(o => o.target)
  const others = options.filter(o => !o.target)
  const best = rows.reduce((b, r) => (!b || r.time_seconds < b.time_seconds ? r : b), null)
  const label = o => `${o.key} (${o.count})`

  return (
    <div className="space-y-3">
      <label className="block space-y-1">
        <span className="text-xs text-pool-400">Event</span>
        <select value={key} onChange={e => setKey(e.target.value)}
          className="w-full bg-pool-800 rounded-lg px-3 py-2 text-sm border border-pool-700 focus:border-accent-500 focus:outline-none">
          {targets.length > 0 && <optgroup label="Target events">{targets.map(o => <option key={o.key} value={o.key}>★ {label(o)}</option>)}</optgroup>}
          {others.length > 0 && <optgroup label={targets.length ? 'Other events' : 'Events'}>{others.map(o => <option key={o.key} value={o.key}>{label(o)}</option>)}</optgroup>}
        </select>
      </label>

      {!options.find(o => o.key === key)?.course && (
        <p className="text-xs text-amber-300">
          These swims have no pool length, so they aren&apos;t in either pool&apos;s history and none counts as a PB.
          Setting the gala&apos;s course (short or long) moves them into the right event.
        </p>
      )}

      {options.find(o => o.key === key)?.target && (
        <span className="inline-block text-[10px] font-semibold uppercase tracking-wide text-on-accent bg-accent-600 px-2 py-0.5 -skew-x-12">
          <span className="inline-block skew-x-12">Target event</span>
        </span>
      )}

      {rows.length > 0 && (
        <>
          <div className="bg-pool-800 rounded-xl p-3 space-y-2">
            {best && (
              <p className="text-xs text-pool-400">
                Best <b className="font-mono text-accent-400">{best.time_display || formatSeconds(best.time_seconds)}</b>
                {' · '}{rows.length} swim{rows.length === 1 ? '' : 's'}
              </p>
            )}
            <Chart rows={rows} />
          </div>

          <div className="bg-pool-800 rounded-xl px-3 py-1">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-xs border-b border-pool-700">
                  <SortHead label="Date" column="date" sort={sort} onSort={onSort} />
                  <SortHead label="Time" column="time" sort={sort} onSort={onSort} />
                  <th className="py-1.5 font-medium text-left text-pool-400 pl-3">Meet</th>
                  <th className="w-4" />
                </tr>
              </thead>
              <tbody>
                {sorted.map(r => (
                  <Fragment key={r.id}>
                    <tr onClick={() => setOpenSwim(openSwim === r.id ? null : r.id)} aria-expanded={openSwim === r.id}
                      className={`cursor-pointer ${openSwim === r.id ? '' : 'border-b border-pool-700/50 last:border-0'}`}>
                      <td className="py-2 text-xs text-pool-300 whitespace-nowrap">
                        {new Date(r.at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: '2-digit' })}
                      </td>
                      <td className="py-2 font-mono font-semibold text-pool-100 whitespace-nowrap">
                        {r.time_display || formatSeconds(r.time_seconds)}
                        {r.pb && <span className="ml-1.5 text-[9px] font-sans font-semibold text-accent-400">PB</span>}
                        {r.lanewatch_log_id && (
                          <span title="Race analysis in LaneWatch" className="ml-1.5 inline-block align-middle">
                            <LaneWatchMark className="h-3" label="Analysed in LaneWatch" />
                          </span>
                        )}
                      </td>
                      <td className="py-2 pl-3 text-xs text-pool-400 truncate max-w-[9rem]">
                        {r.meet || 'Training'}{r.round ? ` · ${r.round}` : ''}
                      </td>
                      <td className="py-2 pl-1 text-right text-pool-500 text-xs w-4">{openSwim === r.id ? '−' : '+'}</td>
                    </tr>
                    {openSwim === r.id && (
                      <tr className="border-b border-pool-700/50">
                        <td colSpan={4}><SwimDetail swim={r} action={rowAction?.(r)} /></td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
