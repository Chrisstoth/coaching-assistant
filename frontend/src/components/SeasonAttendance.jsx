import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'

// A swimmer's whole season on one scrollable line, a column for every day: pool
// sessions (in, missed, excused), land training, and their galas as a dot above
// the days (bright for an A, dull for a C). Zoom from the whole season down to
// day by day. Filter to pool or land, morning or afternoon.
const DAY_MS = 86400000
const dayNum = iso => Math.round(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / DAY_MS)
const dateOf = n => new Date(n * DAY_MS)
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const WEEKDAY_LETTER = ['S', 'M', 'T', 'W', 'T', 'F', 'S']
const longDay = n => dateOf(n).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })

const ZOOMS = [['Season', 5], ['Month', 13], ['Weeks', 30], ['Days', 60]]
const LANES = [
  { key: 'pool-am', kind: 'pool', part: 'am', label: 'Pool AM' },
  { key: 'pool-pm', kind: 'pool', part: 'pm', label: 'Pool PM' },
  { key: 'land-am', kind: 'land', part: 'am', label: 'Land AM' },
  { key: 'land-pm', kind: 'land', part: 'pm', label: 'Land PM' },
  { key: 'land-any', kind: 'land', part: null, label: 'Land, no time' },
]
const LANE_H = 20, LANE_GAP = 4, MEET_H = 26, HEAD_H = 34, LABEL_W = 76

// One colour for galas, told apart by how strong it is.
const DOT = { A: 'bg-amber-400', B: 'bg-amber-400/60', C: 'bg-amber-400/30', none: 'bg-transparent ring-1 ring-amber-400/60' }
const dotClass = p => DOT[p] || DOT.none

const kindWords = k => (k || 'land').replace(/_/g, ' ').replace(/^./, c => c.toUpperCase())

function cellState(marks) {
  if (marks.some(m => m.attended)) return 'in'
  return marks.some(m => !m.excused) ? 'missed' : 'excused'
}
const POOL_COLOUR = { in: 'bg-green-500', missed: 'bg-red-500/80', excused: 'bg-pool-500/70' }
const POOL_WORDS = { in: 'In', missed: 'Missed', excused: 'Excused' }

export default function SeasonAttendance({ swimmerId, fetcher, own = false }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [show, setShow] = useState({ pool: true, land: true, am: true, pm: true })
  const [zoom, setZoom] = useState(1)
  const [picked, setPicked] = useState('')
  const scroller = useRef(null)
  const anchor = useRef(null)             // the day to keep in the middle across a zoom

  useEffect(() => {
    let live = true
    setData(null)
    setError('')
    setPicked('')
    anchor.current = null
    (fetcher || api.getAttendanceTimeline)(swimmerId).then(r => live && setData(r)).catch(err => live && setError(err.message))
    return () => { live = false }
  }, [swimmerId]) // eslint-disable-line react-hooks/exhaustive-deps

  const px = ZOOMS[zoom][1]
  const view = useMemo(() => {
    if (!data) return null
    const first = dayNum(data.from), total = dayNum(data.to) - first + 1
    const today = dayNum(data.today) - first
    const byLane = Object.fromEntries(LANES.map(l => [l.key, new Map()]))
    for (const m of data.pool) {
      const day = dayNum(m.date) - first
      const lane = byLane[`pool-${m.part}`]
      lane.set(day, [...(lane.get(day) || []), m])
    }
    for (const m of data.land || []) {
      const day = dayNum(m.date) - first
      const lane = byLane[m.part ? `land-${m.part}` : 'land-any']
      lane.set(day, [...(lane.get(day) || []), m])
    }
    const meets = data.meets.map(m => ({ ...m, day: dayNum(m.date) - first, end: dayNum(m.date_to) - first }))
    return { first, total, today, byLane, meets }
  }, [data])

  // Land is on its own when nobody shared it; a land log with no time of day shows only while both AM and PM are on.
  const lanes = view ? LANES.filter(l => {
    if (!show[l.kind]) return false
    if (l.part === null) return show.am && show.pm && view.byLane[l.key].size > 0
    return show[l.part]
  }) : []

  useLayoutEffect(() => {
    const el = scroller.current
    if (!el || !view) return
    const centre = anchor.current ?? Math.min(Math.max(view.today, 0), view.total - 1) - el.clientWidth * 0.2 / px
    el.scrollLeft = Math.max(0, centre * px - el.clientWidth / 2)
    anchor.current = null
  }, [view, zoom]) // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <p className="text-sm text-red-400">Season chart: {error}</p>
  if (!view) return null
  if (!data.pool.length && !data.land?.length && !view.meets.length) return null

  const landShared = data.land !== null
  const toggle = key => setShow(s => ({ ...s, [key]: !s[key] }))
  const setZoomKeepingCentre = n => {
    const el = scroller.current
    if (el) anchor.current = (el.scrollLeft + el.clientWidth / 2) / px
    setZoom(n)
  }

  // What the chart is showing, in words.
  const upTo = view.today
  const poolMarks = show.pool ? data.pool.filter(m => show[m.part] && dayNum(m.date) - view.first <= upTo) : []
  const counted = poolMarks.filter(m => !m.excused)
  const poolIn = counted.filter(m => m.attended).length
  const excused = poolMarks.length - counted.length
  const landCount = show.land && landShared ? (data.land || []).filter(m => (m.part ? show[m.part] : show.am && show.pm)).length : 0

  const days = Array.from({ length: view.total }, (_, i) => view.first + i)
  const width = view.total * px
  const lanesHeight = lanes.length * (LANE_H + LANE_GAP)
  const cellW = Math.max(2, px - (px >= 13 ? 2 : 1))

  const pick = text => setPicked(p => (p === text ? '' : text))

  return (
    <section className="desk-card p-4 space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="font-semibold text-sm text-pool-100">Season{data.season ? ` · ${data.season}` : ''}</h3>
        <p className="text-xs text-pool-400">
          {show.pool && counted.length > 0 && <>Pool {poolIn}/{counted.length} ({Math.round(poolIn / counted.length * 100)}%){excused > 0 && ` · ${excused} excused`}</>}
          {show.pool && counted.length > 0 && landCount > 0 && ' · '}
          {landCount > 0 && <>Land {landCount} session{landCount === 1 ? '' : 's'}</>}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Chip on={show.pool} onClick={() => toggle('pool')}>Pool</Chip>
        <Chip on={show.land && landShared} disabled={!landShared} onClick={() => toggle('land')}>Land</Chip>
        <span className="w-px h-5 bg-pool-600" aria-hidden="true" />
        <Chip on={show.am} onClick={() => toggle('am')}>AM</Chip>
        <Chip on={show.pm} onClick={() => toggle('pm')}>PM</Chip>
        <span className="flex-1" />
        <div className="flex items-center gap-1" role="group" aria-label="Zoom">
          {ZOOMS.map(([label], i) => <Chip key={label} on={zoom === i} onClick={() => setZoomKeepingCentre(i)}>{label}</Chip>)}
        </div>
      </div>
      {!landShared && <p className="text-xs text-pool-400">{own ? 'Land training isn’t shown here.' : 'Land training isn’t shared with the coach, so it isn’t on this chart.'}</p>}

      {lanes.length === 0 ? (
        <p className="text-sm text-pool-400">Nothing switched on. Choose Pool or Land, and AM or PM.</p>
      ) : (
        <div className="flex">
          <div className="shrink-0" style={{ width: LABEL_W }}>
            <div style={{ height: HEAD_H + MEET_H }} />
            {lanes.map(l => (
              <p key={l.key} className="text-[11px] leading-none text-pool-300 flex items-center" style={{ height: LANE_H, marginBottom: LANE_GAP }}>{l.label}</p>
            ))}
          </div>
          <div ref={scroller} className="min-w-0 flex-1 overflow-x-auto pb-2">
            <div className="relative" style={{ width, height: HEAD_H + MEET_H + lanesHeight }}>
              {/* weekends, so a week reads at a glance once the days are wide enough */}
              {px >= 13 && days.map((n, i) => [0, 6].includes(dateOf(n).getUTCDay()) && (
                <div key={`w${n}`} className="absolute bg-pool-700/30" style={{ left: i * px, width: px, top: HEAD_H, bottom: 0 }} aria-hidden="true" />
              ))}

              {/* months, then weeks or days */}
              {days.map((n, i) => {
                const d = dateOf(n)
                const monthStart = i === 0 || d.getUTCDate() === 1
                const showDay = px >= 30 || (px >= 13 && d.getUTCDay() === 1)
                return (
                  <div key={`h${n}`}>
                    {monthStart && (
                      <p className="absolute text-[11px] font-semibold text-pool-200 whitespace-nowrap" style={{ left: i * px + 2, top: 0 }}>
                        {MONTHS[d.getUTCMonth()]}{(i === 0 || d.getUTCMonth() === 0) ? ` ${d.getUTCFullYear()}` : ''}
                      </p>
                    )}
                    {showDay && (
                      <p className="absolute text-[10px] leading-none text-pool-400 text-center" style={{ left: i * px, width: px, top: 17 }}>
                        {px >= 30 && <span className="block text-[9px]">{WEEKDAY_LETTER[d.getUTCDay()]}</span>}
                        {d.getUTCDate()}
                      </p>
                    )}
                    {monthStart && <div className="absolute w-px bg-pool-600/60" style={{ left: i * px, top: 0, bottom: 0 }} aria-hidden="true" />}
                  </div>
                )
              })}

              {/* today */}
              {view.today >= 0 && view.today < view.total && (
                <div className="absolute w-0.5 bg-accent-400/80" style={{ left: view.today * px + px / 2 - 1, top: 0, bottom: 0 }} title="Today" aria-hidden="true" />
              )}

              {/* galas: a dot over the first day, a thin line over the rest of a weekend or week */}
              <div className="absolute inset-x-0" style={{ top: HEAD_H, height: MEET_H }}>
                {view.meets.map(m => {
                  const text = `${m.name}, ${longDay(view.first + m.day)}${m.end > m.day ? ` to ${longDay(view.first + m.end)}` : ''}${m.priority ? ` · ${m.priority} meet` : ''}`
                  return (
                    <div key={m.id}>
                      {m.end > m.day && (
                        <div className={`absolute h-0.5 rounded ${m.priority ? DOT[m.priority] : 'bg-amber-400/40'}`}
                          style={{ left: m.day * px + px / 2, width: (m.end - m.day) * px, top: 11 }} aria-hidden="true" />
                      )}
                      <button type="button" title={text} aria-label={text} onClick={() => pick(text)}
                        className={`absolute h-3 w-3 rounded-full ${dotClass(m.priority)}`}
                        style={{ left: m.day * px + px / 2 - 6, top: 6 }} />
                      {px >= 30 && (
                        <span className="pointer-events-none absolute whitespace-nowrap text-[10px] text-pool-300" style={{ left: m.day * px + px / 2 + 9, top: 5 }}>
                          {m.priority ? `${m.priority} · ` : ''}{m.name}
                        </span>
                      )}
                    </div>
                  )
                })}
              </div>

              {/* the lanes */}
              <div className="absolute inset-x-0" style={{ top: HEAD_H + MEET_H }}>
                {lanes.map(l => (
                  <div key={l.key} className="relative rounded-sm bg-pool-700/40" style={{ height: LANE_H, marginBottom: LANE_GAP }}>
                    {[...view.byLane[l.key]].map(([day, marks]) => {
                      const when = longDay(view.first + day)
                      if (l.kind === 'pool') {
                        const state = cellState(marks)
                        const text = `${when} · ${l.label}${marks.length > 1 ? ` · ${marks.length} sessions` : ''} · ${marks.map(m => `${m.start || ''} ${m.attended ? 'In' : m.excused ? 'Excused' : 'Missed'}`.trim()).join(', ')}`
                        return (
                          <button key={day} type="button" title={text} aria-label={text} onClick={() => pick(text)}
                            className={`absolute rounded-sm ${POOL_COLOUR[state]}`} style={{ left: day * px + (px - cellW) / 2, width: cellW, top: 2, bottom: 2 }} />
                        )
                      }
                      const minutes = marks.reduce((n, m) => n + (m.minutes || 0), 0)
                      const text = `${when} · ${l.label} · ${marks.map(m => kindWords(m.kind)).join(', ')}${minutes ? ` · ${minutes} min` : ''}`
                      return (
                        <button key={day} type="button" title={text} aria-label={text} onClick={() => pick(text)}
                          className={`absolute rounded-sm bg-accent-500 text-[9px] leading-none text-white flex items-center justify-center ${l.part ? '' : 'opacity-60'}`}
                          style={{ left: day * px + (px - cellW) / 2, width: cellW, top: 2, bottom: 2 }}>
                          {px >= 30 && marks.length > 1 ? marks.length : ''}
                        </button>
                      )
                    })}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      <p className="min-h-[1.25rem] text-sm text-pool-100">{picked || <span className="text-pool-400">Tap a mark to see what it is.</span>}</p>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-pool-400">
        <Key swatch="bg-green-500">In</Key>
        <Key swatch="bg-red-500/80">Missed</Key>
        <Key swatch="bg-pool-500/70">Excused</Key>
        {landShared && <Key swatch="bg-accent-500">Land</Key>}
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-400" /><span className="h-2.5 w-2.5 rounded-full bg-amber-400/60" /><span className="h-2.5 w-2.5 rounded-full bg-amber-400/30" />
          Gala: A, B, C
        </span>
      </div>
    </section>
  )
}

function Chip({ on, onClick, disabled, children }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-pressed={!!on}
      className={`rounded-full border px-3 py-1 text-xs ${on ? 'border-pool-300 bg-pool-600 text-pool-50' : 'border-pool-600 text-pool-400'} ${disabled ? 'opacity-40' : ''}`}>
      {children}
    </button>
  )
}

function Key({ swatch, children }) {
  return <span className="flex items-center gap-1.5"><span className={`h-2.5 w-2.5 rounded-sm ${swatch}`} />{children}</span>
}
