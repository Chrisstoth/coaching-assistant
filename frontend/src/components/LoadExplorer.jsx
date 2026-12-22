import { useEffect, useMemo, useRef, useState } from 'react'
import { DISTANCE_BUCKETS } from '../loadZones'
import Tick from './Tick'
import { ZONE_GROUPS, addZones, bucketsFor, groupColour, metresIn, sessionKey, weekMetres } from '../loadFilter'

const day = (iso, options) => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', options)
const km = m => (m ? `${(m / 1000).toFixed(1)} km` : '0 km')
const metres = m => `${Math.round(m).toLocaleString('en-GB')} m`
const BUCKET = Object.fromEntries(DISTANCE_BUCKETS.map(([key, label, hex]) => [key, { label, hex }]))

/** Which kinds of work to add up, as a dropdown of tick boxes. None ticked = everything. */
function ZonePicker({ groups, onChange }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const close = e => { if (!box.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])
  const summary = groups.length ? ZONE_GROUPS.filter(([k]) => groups.includes(k)).map(([, label]) => label).join(', ') : 'Everything'
  const flip = key => onChange(groups.includes(key) ? groups.filter(x => x !== key) : [...groups, key])
  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="listbox"
        className="w-full flex items-center gap-2 bg-pool-800 border border-pool-600 rounded-md px-3 py-2 text-sm text-left">
        <span className="text-xs text-pool-400 shrink-0">Adding up</span>
        <span className="flex-1 min-w-0 truncate text-pool-100">{summary}</span>
        <span className="text-pool-400 text-xs" aria-hidden="true">{open ? '▲' : '▼'}</span>
      </button>
      {open && (
        <div className="absolute z-20 inset-x-0 mt-1 bg-pool-900 border border-pool-600 shadow-xl py-1 max-h-80 overflow-y-auto" role="listbox" aria-multiselectable="true">
          <div className="flex items-center gap-3 px-3 py-2">
            <Tick on={!groups.length} onClick={() => onChange([])} label="Everything" />
            <span className="text-sm text-pool-100">Everything</span>
          </div>
          {ZONE_GROUPS.map(([key, label]) => (
            <div key={key} className="flex items-center gap-3 px-3 py-2 border-t border-pool-800">
              <Tick on={groups.includes(key)} onClick={() => flip(key)} label={label} />
              <span className="w-2.5 h-2.5 shrink-0" style={{ background: groupColour(key) }} />
              <span className="text-sm text-pool-100">{label}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/** Each kind of work in the picked buckets as a bar, the aerobic kinds kept apart. */
function ZoneBars({ zones, buckets, uw }) {
  const used = buckets.filter(k => zones[k] > 0)
  const most = Math.max(1, ...used.map(k => zones[k]))
  if (!used.length) return <p className="text-xs text-pool-500">None of the picked kinds of work.</p>
  return (
    <div className="space-y-1.5">
      {used.map(k => (
        <div key={k} className="grid grid-cols-[7.5rem_minmax(0,1fr)_4.5rem] items-center gap-2 text-xs">
          <span className="text-pool-300 leading-tight">{BUCKET[k]?.label || k}</span>
          <span className="h-2.5 bg-pool-700/40">
            <span className="block h-full" style={{ width: `${Math.max(2, (zones[k] / most) * 100)}%`, background: BUCKET[k]?.hex }} />
          </span>
          <span className="text-right tabular-nums text-pool-300">{metres(zones[k])}</span>
        </div>
      ))}
      {uw > 0 && <p className="text-xs text-pool-400">Swims with underwater work off the walls: {metres(uw)} (already counted above)</p>}
    </div>
  )
}

/**
 * Distance week by week, then the picked week in full and each of its sessions.
 * Kinds of work are picked from a dropdown (everything to start), and each session
 * in the week can be ticked out of the total; tap a session for its breakdown.
 * Shared by the coach's Training tab and the swimmer's Analysis.
 *
 * weeks: newest first, as /swimmers/:id/load and /me/load give them.
 * sessionHead(s, text): optional, a link to the session, shown when it's opened.
 * sessionExtra(s), weekExtra(week): optional, shown under a session / the week.
 */
export default function LoadExplorer({ weeks, sessionHead, sessionExtra, weekExtra }) {
  const [open, setOpen] = useState(() => (weeks.find(w => w.sessions) || weeks[0])?.week)
  const [groups, setGroups] = useState([])          // none picked = everything
  const [off, setOff] = useState(() => new Set())   // sessions switched off this week
  const [expanded, setExpanded] = useState(() => new Set())   // sessions opened up

  useEffect(() => { setOff(new Set()); setExpanded(new Set()) }, [open])
  useEffect(() => {
    if (!weeks.some(w => w.week === open)) setOpen((weeks.find(w => w.sessions) || weeks[0])?.week)
  }, [weeks]) // eslint-disable-line react-hooks/exhaustive-deps

  const everything = groups.length === 0
  const buckets = useMemo(() => bucketsFor(groups), [groups])
  const week = weeks.find(w => w.week === open) || weeks[0]
  const list = week?.session_list || []
  const onList = list.filter((s, i) => !off.has(sessionKey(s, i)))
  const allOn = onList.length === list.length
  const zones = useMemo(() => addZones(onList, buckets), [onList, buckets])
  const shownMetres = everything && allOn ? (week?.metres || 0) : (everything ? onList.reduce((n, s) => n + (s.metres || 0), 0) : metresIn(zones, buckets))
  const uw = onList.reduce((n, s) => n + (s.uw_focus || 0), 0)

  const heights = weeks.map(w => weekMetres(w, buckets, everything))
  const most = Math.max(1, ...heights)

  const expand = key => setExpanded(prev => {
    const next = new Set(prev)
    next.has(key) ? next.delete(key) : next.add(key)
    return next
  })
  const flip = key => setOff(prev => {
    const next = new Set(prev)
    next.has(key) ? next.delete(key) : next.add(key)
    return next
  })

  if (!week) return <p className="text-sm text-pool-400">No weeks to show.</p>

  return (
    <div className="space-y-4">
      <ZonePicker groups={groups} onChange={setGroups} />

      <div>
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400 mb-1">
          Distance by week{everything ? '' : ', picked work only'}
        </p>
        <div className="flex items-end gap-1 h-32">
          {[...weeks].reverse().map(w => {
            const total = weekMetres(w, buckets, everything)
            const stack = buckets.filter(k => w.zones?.[k] > 0)
            const zoneSum = metresIn(w.zones, stack) || 1
            const selected = w.week === week.week
            return (
              <button key={w.week} type="button" onClick={() => setOpen(w.week)}
                aria-label={`Week of ${day(w.week, { day: 'numeric', month: 'short' })}: ${km(total)}`} aria-pressed={selected}
                className={`flex-1 min-w-0 h-full flex flex-col justify-end items-center gap-1 ${selected ? 'bg-pool-700/50' : ''}`}>
                <span className={`text-[10px] ${selected ? 'text-pool-100 font-bold' : 'text-pool-400'}`}>{total ? (total / 1000).toFixed(1) : ''}</span>
                <span className="w-full flex flex-col-reverse" style={{ height: `${Math.max(2, (total / most) * 72)}%` }}>
                  {stack.map(k => (
                    <span key={k} className="block w-full" style={{ height: `${(w.zones[k] / zoneSum) * 100}%`, background: BUCKET[k]?.hex }} />
                  ))}
                  {!stack.length && <span className="block w-full h-full bg-pool-600" />}
                </span>
                <span className={`text-[10px] ${selected ? 'text-pool-100' : 'text-pool-500'}`}>{day(w.week, { day: 'numeric', month: 'numeric' })}</span>
              </button>
            )
          })}
        </div>
        <p className="text-[11px] text-pool-500 mt-1">Tap a week to open it.</p>
      </div>

      <div className="space-y-3 border-t border-pool-700 pt-3">
        <div>
          <p className="text-sm font-semibold text-pool-100">Week of {day(week.week, { day: 'numeric', month: 'long' })}</p>
          <p className="text-xs text-pool-400">
            {km(shownMetres)} · {allOn ? `${list.length} session${list.length === 1 ? '' : 's'}` : `${onList.length} of ${list.length} sessions`}
            {allOn && everything && week.metres_per_hour ? ` · ${metres(week.metres_per_hour)} an hour` : ''}
          </p>
        </div>
        {!allOn && (
          <button type="button" onClick={() => setOff(new Set())} className="text-xs underline text-pool-400">Put every session back in</button>
        )}
        <ZoneBars zones={zones} buckets={buckets} uw={everything || groups.includes('underwater') ? uw : 0} />
        {weekExtra?.(week)}
      </div>

      {list.map((s, i) => {
        const key = sessionKey(s, i)
        const on = !off.has(key)
        const opened = expanded.has(key)
        const m = everything ? (s.metres || 0) : metresIn(s.zones, buckets)
        const when = `${day(s.date, { weekday: 'short', day: 'numeric', month: 'short' })}${s.start_time ? ` · ${s.start_time}` : ''}`
        return (
          <div key={key} className="border-t border-pool-700 pt-2">
            <div className="flex items-center gap-3">
              <Tick on={on} onClick={() => flip(key)} label={on ? 'In the week: tap to leave it out' : 'Left out: tap to add it back'} />
              <button type="button" onClick={() => expand(key)} aria-expanded={opened}
                className={`flex-1 min-w-0 flex items-center gap-3 text-left ${on ? '' : 'opacity-50'}`}>
                <span className="flex-1 min-w-0 leading-tight">
                  <span className="block text-[11px] font-semibold uppercase tracking-wider text-pool-400">{when}</span>
                  <span className="block text-sm text-pool-100 truncate">{s.title || 'Session'}</span>
                </span>
                <span className="text-sm text-pool-200 tabular-nums whitespace-nowrap">{s.metres ? metres(m) : 'no plan'}</span>
                <span className="text-pool-400 w-3 text-center" aria-hidden="true">{opened ? '−' : '+'}</span>
              </button>
            </div>
            {opened && (
              <div className="pl-8 pt-3 pb-1 space-y-3">
                <ZoneBars zones={s.zones || {}} buckets={buckets} uw={everything || groups.includes('underwater') ? (s.uw_focus || 0) : 0} />
                <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs">
                  <dt className="text-pool-400">Distance</dt>
                  <dd className="text-pool-200 tabular-nums">{s.metres ? metres(s.metres) : 'no written plan'}</dd>
                  {s.metres_per_hour ? (<><dt className="text-pool-400">Pace of work</dt><dd className="text-pool-200 tabular-nums">{metres(s.metres_per_hour)} an hour</dd></>) : null}
                  {s.estimated ? (<><dt className="text-pool-400">Group</dt><dd className="text-pool-200">not on the register, so estimated</dd></>) : null}
                </dl>
                {(sessionHead || sessionExtra) && (
                  <div className="flex flex-wrap items-center gap-2">
                    {sessionHead?.(s, 'Open the session →')}
                    {sessionExtra?.(s)}
                  </div>
                )}
              </div>
            )}
          </div>
        )
      })}
      {week.without_distance > 0 && (
        <p className="text-xs text-pool-500">
          {week.without_distance} session{week.without_distance === 1 ? ' has' : 's have'} no written plan, so the metres are short by that much.
        </p>
      )}
    </div>
  )
}
