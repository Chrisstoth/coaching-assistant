import { useMemo, useState } from 'react'

// The galas coming up for one swimmer over the next six months: a strip showing
// when they fall and how bunched up they are, coloured by how much each matters
// (A / B / C), then the list. Solid = entered or picked; outline = on the calendar
// but not theirs. Shared by the coach's Racing tab and the swimmer's Racing.

export const PRIORITY = {
  A: { label: 'A', hex: '#ef4444', words: 'A · the one that counts' },
  B: { label: 'B', hex: '#f59e0b', words: 'B · important' },
  C: { label: 'C', hex: '#38bdf8', words: 'C · racing practice' },
  '': { label: '–', hex: '#8a8f98', words: 'No priority set' },
}
const DAY = 86400000
const noon = iso => new Date(`${iso}T12:00:00`).getTime()
const short = iso => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

export function meetDates(m) {
  return m.date_to && m.date_to !== m.date ? `${short(m.date)} – ${short(m.date_to)}` : short(m.date)
}

export function isTheirs(m) {
  return m.entered || m.targeted || m.my_target
}

/** The coach's priority for the gala, else the swimmer's own. */
export const priorityOf = m => m.priority || m.my_plan?.priority || ''

function Badge({ priority, small, title }) {
  const p = PRIORITY[priority || '']
  return (
    <span className={`inline-flex items-center justify-center font-extrabold text-white shrink-0 ${small ? 'w-4 h-4 text-[9px]' : 'w-6 h-6 text-[11px]'}`}
      style={{ background: p.hex }} title={title || p.words}>{p.label}</span>
  )
}

/** One gala's entries, day by day. */
export function EntriesByDay({ entries }) {
  const days = []
  for (const e of entries || []) {
    const d = days.find(x => x.day === e.day)
    if (d) d.rows.push(e)
    else days.push({ day: e.day, rows: [e] })
  }
  if (!days.length) return <p className="text-xs text-pool-400">No events entered yet.</p>
  return (
    <div className="space-y-2">
      {days.map(d => (
        <div key={d.day || 'none'}>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-pool-400">
            {d.day ? new Date(`${d.day}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'short' }) : 'Day not set'}
          </p>
          {d.rows.map((e, i) => (
            <p key={i} className="text-sm text-pool-200">
              {e.event}
              <span className="text-xs text-pool-400">
                {[e.event_number && ` · event ${e.event_number}`, e.session && ` · ${e.session}`, e.warm_up && ` · warm-up ${e.warm_up}`,
                  e.entry_time && ` · entry ${e.entry_time}`].filter(Boolean).join('')}
              </span>
            </p>
          ))}
        </div>
      ))}
    </div>
  )
}

export default function MeetCalendar({ meets, months = 6, onPick, picked, actions, listless = false }) {
  const [all, setAll] = useState(false)
  const [open, setOpen] = useState(null)
  const today = useMemo(() => noon(new Date().toLocaleDateString('en-CA')), [])
  const end = today + months * 30.5 * DAY
  const list = (meets || []).filter(m => all || isTheirs(m))
  const monthStarts = useMemo(() => {
    const out = []
    const d = new Date(today)
    d.setDate(1)
    for (let i = 0; i <= months; i++) {
      const at = new Date(d.getFullYear(), d.getMonth() + i, 1, 12).getTime()
      if (at <= end) out.push(at)
    }
    return out
  }, [today, end, months])
  const x = t => `${Math.max(0, Math.min(100, ((t - today) / (end - today)) * 100))}%`
  const perMonth = monthStarts.map((start, i) => {
    const stop = monthStarts[i + 1] ?? end
    return (meets || []).filter(m => isTheirs(m) && noon(m.date) >= start && noon(m.date) < stop).length
  })
  const busiest = Math.max(1, ...perMonth)

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Galas · next {months} months</p>
        <button type="button" onClick={() => setAll(!all)} className="text-xs underline text-pool-400">
          {all ? 'Only theirs' : 'Every gala'}
        </button>
      </div>

      {/* When they fall, and how bunched up */}
      <div className="bg-pool-800 rounded-xl p-3 space-y-1">
        <div className="relative h-14 border-b border-pool-600">
          {monthStarts.map(t => <span key={t} className="absolute top-0 bottom-0 border-l border-pool-700" style={{ left: x(t) }} />)}
          {(meets || []).filter(m => all || isTheirs(m)).map(m => {
            const p = PRIORITY[priorityOf(m)]
            const from = noon(m.date)
            const to = noon(m.date_to || m.date)
            const solid = isTheirs(m)
            return (
              <button key={m.id} type="button" onClick={() => setOpen(open === m.id ? null : m.id)} title={`${m.name} · ${meetDates(m)}`}
                className="absolute bottom-1 h-9 min-w-[8px]"
                style={{
                  left: x(from), width: `max(8px, calc(${x(to + DAY)} - ${x(from)}))`,
                  background: solid ? p.hex : 'transparent', border: `2px solid ${p.hex}`, opacity: solid ? 1 : 0.6,
                }} />
            )
          })}
        </div>
        <div className="relative h-4">
          {monthStarts.map(t => (
            <span key={t} className="absolute text-[10px] text-pool-400" style={{ left: x(t) }}>
              {new Date(t).toLocaleDateString('en-GB', { month: 'short' })}
            </span>
          ))}
        </div>
        <div className="flex gap-1 pt-1" aria-label="Galas a month">
          {perMonth.map((n, i) => (
            <span key={i} className="flex-1 h-1.5" title={`${n} gala${n === 1 ? '' : 's'}`}
              style={{ background: n ? `rgb(var(--accent-500) / ${0.25 + 0.75 * (n / busiest)})` : 'rgb(var(--pool-700))' }} />
          ))}
        </div>
        <div className="flex flex-wrap gap-x-3 gap-y-1 pt-1 text-[11px] text-pool-400">
          {['A', 'B', 'C', ''].map(k => (
            <span key={k || 'none'} className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5" style={{ background: PRIORITY[k].hex }} />{PRIORITY[k].words}
            </span>
          ))}
        </div>
      </div>

      {!listless && !list.length && <p className="text-sm text-pool-400">{all ? 'No galas on the calendar.' : 'Not entered in or aiming at any gala yet.'}</p>}
      {!listless && <div className="space-y-2">
        {list.map(m => {
          const isOpen = open === m.id
          return (
            <div key={m.id} className={`bg-pool-800 rounded-xl ${isTheirs(m) ? '' : 'opacity-70'}`}>
              <button type="button" onClick={() => setOpen(isOpen ? null : m.id)} aria-expanded={isOpen}
                className="w-full flex items-start gap-3 p-3 text-left">
                <span className="flex flex-col items-center gap-1 shrink-0">
                  <Badge priority={priorityOf(m)} title={m.priority ? `Coach: ${PRIORITY[m.priority].words}` : undefined} />
                  {m.priority && m.my_plan?.priority && (
                    <Badge small priority={m.my_plan.priority} title={`The swimmer's own: ${PRIORITY[m.my_plan.priority].words}`} />
                  )}
                </span>
                <span className="flex-1 min-w-0">
                  <span className="block text-sm font-semibold text-pool-100 truncate">{m.name}</span>
                  <span className="block text-xs text-pool-400">
                    {meetDates(m)}{m.course ? ` · ${m.course}` : ''}{m.location ? ` · ${m.location}` : ''}
                  </span>
                  <span className="block text-xs text-pool-300">
                    {[m.days_away > 0 ? `in ${m.days_away} day${m.days_away === 1 ? '' : 's'}` : 'on now',
                      m.entered && `${m.entries.length} event${m.entries.length === 1 ? '' : 's'}`,
                      m.targeted && 'coach target', m.my_plan?.going ? 'they say they\'re going' : m.my_target && 'their target',
                      m.my_plan?.priority && `their priority ${m.my_plan.priority}`].filter(Boolean).join(' · ')}
                  </span>
                </span>
                <span className="text-pool-400 text-lg leading-none" aria-hidden="true">{isOpen ? '−' : '+'}</span>
              </button>
              {isOpen && (
                <div className="px-3 pb-3 space-y-2">
                  {m.target_events?.length > 0 && <p className="text-xs text-pool-300">Target events: {m.target_events.join(', ')}</p>}
                  {m.my_plan && (
                    <div className="bg-pool-700/40 rounded-lg px-3 py-2 text-xs text-pool-300 space-y-0.5">
                      <p className="font-semibold text-pool-200">What the swimmer said</p>
                      <p>{[m.my_plan.going ? 'Going' : 'Not said they\'re going',
                        m.my_plan.priority ? PRIORITY[m.my_plan.priority].words : 'no priority picked'].join(' · ')}</p>
                      {m.my_plan.events?.length > 0 && <p>Events they mean to swim: {m.my_plan.events.join(', ')}</p>}
                      <p className="text-pool-500">From their side of the app. Only they can change it.</p>
                    </div>
                  )}
                  <EntriesByDay entries={m.entries} />
                  {actions?.(m)}
                  {onPick && (
                    <button type="button" onClick={() => onPick(m)} className="desk-btn desk-btn--sm px-3 w-full">
                      {picked?.has(m.id) ? 'Aiming at this one' : 'Aim at this gala'}
                    </button>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>}
    </section>
  )
}
