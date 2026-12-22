import { useState } from 'react'

// The sessions a swimmer normally comes to: the Schedule page's list of who comes
// to each slot. Folded away to start; a tap on a slot saves it. The coach's page
// and the swimmer's own Home use the same list.
export default function UsualSessions({ slots, attending, onToggle, saving, squad, startOpen = false, readOnly = false }) {
  const [open, setOpen] = useState(startOpen)
  const shown = (slots || []).filter(s => !s.squad || !squad || s.squad === squad || attending.has(s.id))
  const picked = shown.filter(s => attending.has(s.id))
  const days = []
  for (const s of shown) {
    const d = days.find(x => x.day === s.day_name)
    if (d) d.slots.push(s)
    else days.push({ day: s.day_name, slots: [s] })
  }

  return (
    <section className="bg-pool-800 rounded-xl">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="w-full flex items-center justify-between gap-3 p-4 text-left">
        <span className="min-w-0">
          <span className="block text-sm font-semibold text-pool-100">Usual sessions</span>
          <span className="block text-xs text-pool-400 truncate">
            {picked.length ? picked.map(s => `${s.day_name?.slice(0, 3)} ${s.time}`).join(' · ') : 'None picked yet'}
          </span>
        </span>
        <span className="text-pool-400 text-lg leading-none" aria-hidden="true">{saving ? '…' : open ? '−' : '+'}</span>
      </button>
      {open && (
        <div className="px-4 pb-4 space-y-3">
          {!shown.length && <p className="text-sm text-pool-400">No sessions on the timetable yet.</p>}
          {days.map(d => (
            <div key={d.day} className="space-y-1.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-pool-500">{d.day}</p>
              <div className="grid grid-cols-2 gap-1.5">
                {d.slots.map(s => {
                  const on = attending.has(s.id)
                  return (
                    <button key={s.id} type="button" disabled={readOnly} onClick={() => onToggle(s.id)} aria-pressed={on}
                      className={`rounded-lg px-3 py-2.5 text-left text-sm ${on ? 'bg-accent-600 text-on-accent' : 'bg-pool-700 text-pool-300'}`}>
                      <span className="block font-semibold">{s.time}</span>
                      <span className="block text-xs opacity-80 truncate">{s.label}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
