import { useEffect, useMemo, useState } from 'react'
import { DISTANCE_BUCKETS } from '../loadZones'
import { ZONE_GROUPS, addZones, bucketsFor, groupColour, metresIn, sessionKey, sessionLabels, weekMetres } from '../loadFilter'

const day = (iso, options) => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', options)
const km = m => (m ? `${(m / 1000).toFixed(1)} km` : '0 km')
const metres = m => `${Math.round(m).toLocaleString('en-GB')} m`
const BUCKET = Object.fromEntries(DISTANCE_BUCKETS.map(([key, label, hex]) => [key, { label, hex }]))

function Toggle({ on, onClick, children, colour, title }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on} title={title}
      className={`desk-btn desk-btn--sm px-2.5 gap-1.5 ${on ? 'desk-btn--primary' : 'opacity-60'}`}>
      {colour && <span className="w-2 h-2 shrink-0" style={{ background: colour }} />}
      {children}
    </button>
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

function ZoneLine({ zones, buckets }) {
  const used = buckets.filter(k => zones?.[k] > 0)
  if (!used.length) return null
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-pool-300">
      {used.map(k => (
        <span key={k} className="inline-flex items-center gap-1.5">
          <span className="w-2 h-2" style={{ background: BUCKET[k]?.hex }} />{BUCKET[k]?.label} {metres(zones[k])}
        </span>
      ))}
    </div>
  )
}

/**
 * Distance week by week, then the picked week in full and each of its sessions.
 * Kinds of work can be switched on and off (all on to start), and so can each
 * session in the week. Shared by the coach's Training tab and the swimmer's Load.
 *
 * weeks: newest first, as /swimmers/:id/load and /me/load give them.
 * sessionHead(s): optional, what to show for a session's title (a link, say).
 * sessionExtra(s), weekExtra(week): optional, shown under a session / the week.
 */
export default function LoadExplorer({ weeks, sessionHead, sessionExtra, weekExtra }) {
  const [open, setOpen] = useState(() => (weeks.find(w => w.sessions) || weeks[0])?.week)
  const [groups, setGroups] = useState([])          // none picked = everything
  const [off, setOff] = useState(() => new Set())   // sessions switched off this week

  useEffect(() => { setOff(new Set()) }, [open])
  useEffect(() => {
    if (!weeks.some(w => w.week === open)) setOpen((weeks.find(w => w.sessions) || weeks[0])?.week)
  }, [weeks]) // eslint-disable-line react-hooks/exhaustive-deps

  const everything = groups.length === 0
  const buckets = useMemo(() => bucketsFor(groups), [groups])
  const week = weeks.find(w => w.week === open) || weeks[0]
  const list = week?.session_list || []
  const labels = useMemo(() => sessionLabels(list), [list])
  const onList = list.filter((s, i) => !off.has(sessionKey(s, i)))
  const allOn = onList.length === list.length
  const zones = useMemo(() => addZones(onList, buckets), [onList, buckets])
  const shownMetres = everything && allOn ? (week?.metres || 0) : (everything ? onList.reduce((n, s) => n + (s.metres || 0), 0) : metresIn(zones, buckets))
  const uw = onList.reduce((n, s) => n + (s.uw_focus || 0), 0)

  const heights = weeks.map(w => weekMetres(w, buckets, everything))
  const most = Math.max(1, ...heights)

  const pickGroup = key => setGroups(g => (g.includes(key) ? g.filter(x => x !== key) : [...g, key]))
  const flip = key => setOff(prev => {
    const next = new Set(prev)
    next.has(key) ? next.delete(key) : next.add(key)
    return next
  })

  if (!week) return <p className="text-sm text-pool-400">No weeks to show.</p>

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">What to add up</p>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Kinds of work">
          <Toggle on={everything} onClick={() => setGroups([])}>Everything</Toggle>
          {ZONE_GROUPS.map(([key, label]) => (
            <Toggle key={key} on={groups.includes(key)} onClick={() => pickGroup(key)} colour={groupColour(key)}>{label}</Toggle>
          ))}
        </div>
      </div>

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
        {list.length > 1 && (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Sessions in the week">
            {list.map((s, i) => (
              <Toggle key={sessionKey(s, i)} on={!off.has(sessionKey(s, i))} onClick={() => flip(sessionKey(s, i))} title={s.title}>
                {labels[i]}
              </Toggle>
            ))}
            {!allOn && <button type="button" onClick={() => setOff(new Set())} className="text-xs underline text-pool-400 px-1">All on</button>}
          </div>
        )}
        <ZoneBars zones={zones} buckets={buckets} uw={everything || groups.includes('underwater') ? uw : 0} />
        {weekExtra?.(week)}
      </div>

      {list.map((s, i) => {
        const key = sessionKey(s, i)
        const on = !off.has(key)
        const m = everything ? (s.metres || 0) : metresIn(s.zones, buckets)
        return (
          <div key={key} className={`border-t border-pool-700 pt-2 space-y-1 ${on ? '' : 'opacity-50'}`}>
            <div className="flex items-start justify-between gap-3 text-sm">
              <button type="button" onClick={() => flip(key)} aria-pressed={on} title={on ? 'Leave out of the week' : 'Add back into the week'}
                className={`mt-0.5 w-4 h-4 shrink-0 border ${on ? 'bg-accent-500 border-accent-500' : 'border-pool-500'}`} />
              <span className="flex-1 min-w-0 text-pool-100 truncate">
                {sessionHead ? sessionHead(s, `${day(s.date, { weekday: 'short' })} ${s.start_time || ''} · ${s.title || 'Session'}`)
                  : `${day(s.date, { weekday: 'short' })} ${s.start_time || ''} · ${s.title || 'Session'}`}
              </span>
              <span className="text-pool-200 whitespace-nowrap">{s.metres ? metres(m) : 'no plan'}</span>
            </div>
            {(s.metres_per_hour || s.estimated) && (
              <p className="text-xs text-pool-500 pl-7">
                {s.metres_per_hour ? `${metres(s.metres_per_hour)} an hour` : ''}
                {s.estimated ? `${s.metres_per_hour ? ' · ' : ''}group not on the register, so estimated` : ''}
              </p>
            )}
            <div className="pl-7 space-y-1">
              <ZoneLine zones={s.zones} buckets={buckets} />
              {s.uw_focus > 0 && (everything || groups.includes('underwater')) && (
                <p className="text-xs text-pool-400">with underwater work {metres(s.uw_focus)}</p>
              )}
              {sessionExtra?.(s)}
            </div>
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
