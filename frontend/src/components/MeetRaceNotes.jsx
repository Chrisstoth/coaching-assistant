import { useMemo, useState } from 'react'
import { api } from '../api'
import { eventKey, formatSeconds } from '../swimmerTimes'

// The coach's notes on a gala and on each race swum at it. Pick a gala, write on
// the gala as a whole, or open one of its races and write on that. Stored as race
// observations (so the staff read them as before), with the gala and the swim
// they're about kept in `structured`.

const day = iso => (iso ? new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '')

export function galasFrom(times) {
  const out = []
  for (const t of times || []) {
    if (!t.date) continue
    const key = t.meet_id ? `id:${t.meet_id}` : `${t.meet || 'Other swims'}|${String(t.date).slice(0, 7)}`
    let g = out.find(x => x.key === key)
    if (!g) out.push(g = { key, meetId: t.meet_id || null, name: t.meet || 'Other swims', first: t.date, last: t.date, swims: [] })
    g.swims.push(t)
    if (t.date < g.first) g.first = t.date
    if (t.date > g.last) g.last = t.date
  }
  for (const g of out) g.swims.sort((a, b) => String(a.date).localeCompare(String(b.date)) || String(a.event).localeCompare(String(b.event)))
  return out.sort((a, b) => b.last.localeCompare(a.last))
}

function Composer({ placeholder, onSave }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    if (!text.trim()) return
    setBusy(true)
    try {
      await onSave(text.trim())
      setText('')
    } catch (e) { alert(`Could not save the note: ${e.message}`) }
    setBusy(false)
  }
  return (
    <div className="space-y-1.5">
      <textarea value={text} onChange={e => setText(e.target.value)} rows={2} placeholder={placeholder}
        className="w-full bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none resize-y" />
      <button type="button" onClick={save} disabled={busy || !text.trim()}
        className="w-full bg-pool-700 border border-pool-600 rounded-lg py-2 text-sm font-semibold disabled:opacity-40">
        {busy ? 'Saving…' : 'Add note'}
      </button>
    </div>
  )
}

function NoteList({ notes, onDelete }) {
  if (!notes.length) return null
  return (
    <div className="space-y-1.5">
      {notes.map(o => (
        <div key={o.id} className="bg-pool-700/50 rounded-lg p-2.5">
          <div className="flex justify-between gap-2">
            <p className="text-sm text-pool-200 leading-relaxed whitespace-pre-wrap">{o.content}</p>
            <button type="button" onClick={() => onDelete(o)} className="text-pool-500 hover:text-red-400 text-sm shrink-0" aria-label="Delete note">✕</button>
          </div>
          <p className="text-[11px] text-pool-500 mt-0.5">{[o.date && day(o.date), o.event].filter(Boolean).join(' · ')}</p>
        </div>
      ))}
    </div>
  )
}

export default function MeetRaceNotes({ swimmerId, times, notes, setNotes }) {
  const galas = useMemo(() => galasFrom(times), [times])
  const [key, setKey] = useState('')
  const [openSwim, setOpenSwim] = useState(null)
  const gala = galas.find(g => g.key === key) || galas[0]

  const about = o => o.structured || {}
  const onGala = gala ? notes.filter(o => (about(o).gala_key === gala.key && !about(o).swim_id)
    || (!about(o).gala_key && !about(o).swim_id && o.date && o.date >= gala.first && o.date <= gala.last)) : []
  const onSwim = id => notes.filter(o => about(o).swim_id === id)
  const loose = notes.filter(o => !about(o).gala_key && !about(o).swim_id && !(o.date && galas.some(g => o.date >= g.first && o.date <= g.last)))

  const add = async (content, swim) => {
    const obs = await api.addObservation(swimmerId, {
      obs_type: 'race',
      date: swim ? swim.date : gala.first,
      event: swim ? eventKey(swim) : null,
      content,
      structured: { gala_key: gala.key, meet_id: gala.meetId, meet: gala.name, swim_id: swim ? swim.id : null },
    })
    setNotes(prev => [obs, ...prev])
  }
  const remove = async o => {
    await api.deleteObservation(swimmerId, o.id)
    setNotes(prev => prev.filter(x => x.id !== o.id))
  }

  return (
    <section className="bg-pool-800 rounded-xl p-4 space-y-3">
      <h3 className="font-semibold text-sm text-pool-100">Gala and race notes</h3>
      {!galas.length ? <p className="text-sm text-pool-400">No races yet.</p> : (
        <>
          <select value={gala?.key || ''} onChange={e => { setKey(e.target.value); setOpenSwim(null) }} aria-label="Gala"
            className="w-full bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none">
            {galas.map(g => <option key={g.key} value={g.key}>{g.name} · {day(g.first)}</option>)}
          </select>

          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">The gala</p>
            <NoteList notes={onGala} onDelete={remove} />
            <Composer placeholder="How the gala went as a whole: the plan, warm-up, how they handled the sessions…" onSave={text => add(text)} />
          </div>

          <div className="space-y-1.5">
            <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Races</p>
            {gala.swims.map(s => {
              const mine = onSwim(s.id)
              const open = openSwim === s.id
              return (
                <div key={s.id} className="bg-pool-700/40 rounded-lg">
                  <button type="button" onClick={() => setOpenSwim(open ? null : s.id)} aria-expanded={open}
                    className="w-full flex items-center justify-between gap-3 px-3 py-2.5 text-left">
                    <span className="min-w-0 text-sm text-pool-100 truncate">{eventKey(s)}{s.round ? <span className="text-pool-400"> · {s.round}</span> : null}</span>
                    <span className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-sm text-pool-200">{formatSeconds(s.time_seconds)}</span>
                      <span className="text-xs text-pool-400">{mine.length ? `${mine.length} note${mine.length === 1 ? '' : 's'}` : '+ note'}</span>
                    </span>
                  </button>
                  {open && (
                    <div className="px-3 pb-3 space-y-2">
                      <NoteList notes={mine} onDelete={remove} />
                      <Composer placeholder="This race: splits, the start, turns, underwaters, the finish…" onSave={text => add(text, s)} />
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </>
      )}
      {loose.length > 0 && (
        <div className="space-y-1.5 border-t border-pool-700 pt-3">
          <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Earlier notes, not tied to a gala</p>
          <NoteList notes={loose} onDelete={remove} />
        </div>
      )}
    </section>
  )
}
