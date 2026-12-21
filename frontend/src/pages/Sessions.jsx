import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import useLongPress from '../hooks/useLongPress'

/* Every session in one place: written or not, any regular day and time, one group or swimmer, any tag.
   The same filters are open to the staff (find_sessions), so they mean the same thing to both. */

const PERIODS = [
  { key: 'near', label: 'Last 4 weeks and ahead', range: () => ({ from: -28 }) },
  { key: '12w', label: 'Last 12 weeks and ahead', range: () => ({ from: -84 }) },
  { key: 'year', label: 'This year', range: () => ({ from: `${new Date().getFullYear()}-01-01` }) },
  { key: 'all', label: 'Everything', range: () => ({}) },
]
const dayKey = offset => {
  const d = new Date()
  d.setDate(d.getDate() + offset)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const field = 'bg-pool-800 border border-pool-700 rounded-lg px-2.5 py-2 text-xs text-pool-100 min-w-0'
const dateLabel = iso => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })

function Chip({ children, tone = 'pool' }) {
  const tones = {
    pool: 'text-pool-300 border-pool-600',
    ready: 'text-teal-200 border-teal-600/50',
    part: 'text-amber-200 border-amber-700/50',
    done: 'text-emerald-300 border-emerald-700/50',
  }
  return <span className={`inline-block text-[10px] font-semibold rounded border px-1.5 py-0.5 ${tones[tone]}`}>{children}</span>
}

function TagRow({ s, onSaved }) {
  const [adding, setAdding] = useState(false)
  const [text, setText] = useState('')
  const input = useRef(null)
  useEffect(() => { if (adding) input.current?.focus() }, [adding])
  const save = async tags => {
    try { onSaved(s.id, await api.setSessionTags(s.id, tags)) } catch { /* the chips stay as they were */ }
  }
  const add = async () => {
    const value = text.trim()
    setText(''); setAdding(false)
    if (value) await save([...(s.own_tags || []), value])
  }
  return (
    <div className="flex flex-wrap items-center gap-1 mt-2" onClick={e => e.stopPropagation()}>
      {s.tags.map(t => {
        const mine = (s.own_tags || []).some(o => o.toLowerCase() === t.toLowerCase())
        return (
          <span key={t} className={`inline-flex items-center gap-1 text-[10px] rounded px-1.5 py-0.5 ${mine ? 'bg-accent-600/25 text-accent-200' : 'bg-pool-700 text-pool-300'}`}>
            {t}
            {mine && <button type="button" aria-label={`Remove the ${t} tag`} onClick={() => save(s.own_tags.filter(o => o.toLowerCase() !== t.toLowerCase()))}
              className="text-pool-400 leading-none" style={{ minHeight: 0 }}>×</button>}
          </span>
        )
      })}
      {adding ? (
        <input ref={input} value={text} onChange={e => setText(e.target.value)} maxLength={30} placeholder="Tag"
          onKeyDown={e => { if (e.key === 'Enter') add(); if (e.key === 'Escape') { setText(''); setAdding(false) } }}
          onBlur={add} className="bg-pool-900 border border-pool-600 rounded px-1.5 py-0.5 text-[11px] w-24 text-pool-100" />
      ) : (
        <button type="button" onClick={() => setAdding(true)} className="text-[10px] text-pool-500 border border-dashed border-pool-600 rounded px-1.5 py-0.5" style={{ minHeight: 0 }}>+ tag</button>
      )}
    </div>
  )
}

function SessionCard({ s, onLongPress, onTags }) {
  const navigate = useNavigate()
  const longPress = useLongPress(() => onLongPress(s), () => navigate(`/sessions/${s.id}`))
  const clock = s.start_time ? `${s.start_time}${s.end_time ? `–${s.end_time}` : ''}` : ''
  return (
    <div className="bg-pool-800 rounded-xl p-4 hover:bg-pool-700 transition-colors select-none cursor-pointer">
      <div {...longPress}>
        <div className="flex justify-between items-start gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 min-w-0">
              <p className="font-medium text-sm truncate">{s.title || 'Session'}</p>
              {s.cycle_code && <span className="text-[10px] font-semibold text-teal-300 bg-teal-900/35 rounded px-1.5 py-0.5 shrink-0">{s.cycle_code}</span>}
            </div>
            <p className="text-pool-400 text-xs mt-0.5">
              {dateLabel(s.date)}{clock && ` · ${clock}`}{s.audience ? ` · ${s.audience}` : s.squad ? ` · ${s.squad}` : ''}
            </p>
            {s.why && <p className="text-[11px] text-accent-300 mt-0.5">{s.why}</p>}
            {s.intent && <p className="text-pool-400 text-xs mt-1 line-clamp-1">Intent: {s.intent}</p>}
          </div>
          <div className="flex flex-col items-end gap-1.5 shrink-0">
            <span className="flex gap-1 flex-wrap justify-end">
              {s.written ? <Chip tone={s.ready ? 'ready' : 'part'}>{s.ready ? 'Ready' : 'Written'}</Chip> : <Chip>Not written</Chip>}
              {s.registered && <Chip tone="done">Register</Chip>}
            </span>
            <Link to={`/sessions/${s.id}/register`} onClick={e => e.stopPropagation()} className="text-xs text-accent-400">Register →</Link>
          </div>
        </div>
      </div>
      <TagRow s={s} onSaved={onTags} />
    </div>
  )
}

function CancelledSessionCard({ session }) {
  return (
    <div className="bg-pool-900/50 border border-pool-700 rounded-xl px-4 py-3 opacity-80">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-pool-300">{session.title || 'Cancelled session'}</p>
          <p className="text-xs text-pool-500 mt-0.5">
            {dateLabel(session.date)}
            {session.start_time && <span> · {session.start_time}{session.end_time ? `–${session.end_time}` : ''}</span>}
          </p>
        </div>
        <span className="text-[10px] bg-red-900/30 border border-red-800/40 text-red-300 rounded px-2 py-1">Cancelled</span>
      </div>
    </div>
  )
}

export default function Sessions() {
  const [options, setOptions] = useState({ slots: [], groups: [], tags: [] })
  const [swimmers, setSwimmers] = useState([])
  const [filters, setFilters] = useState({ text: '', written: '', slot: '', group: '', swimmer: '', tag: '', period: 'near' })
  const [rows, setRows] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(null)
  const [limit, setLimit] = useState(60)
  const set = (key, value) => { setLimit(60); setFilters(f => ({ ...f, [key]: value })) }

  useEffect(() => {
    api.getSessionFilterOptions().then(setOptions).catch(() => {})
    api.getSwimmers().then(list => setSwimmers((list || []).filter(s => s.active !== false))).catch(() => {})
  }, [])

  const query = useMemo(() => {
    const [weekday, time] = filters.slot ? filters.slot.split('@') : ['', '']
    const range = PERIODS.find(p => p.key === filters.period).range()
    const from = typeof range.from === 'number' ? dayKey(range.from) : range.from
    return {
      text: filters.text.trim(), written: filters.written, weekday, time, group_id: filters.group,
      swimmer_id: filters.swimmer, tag: filters.tag, date_from: from || '', limit,
    }
  }, [filters, limit])

  useEffect(() => {
    let live = true
    const wait = setTimeout(() => {
      setLoading(true)
      api.findSessions(query)
        .then(res => { if (live) { setRows(res.sessions); setTotal(res.total); setFailed(false) } })
        .catch(() => { if (live) setFailed(true) })
        .finally(() => { if (live) setLoading(false) })
    }, filters.text ? 250 : 0)
    return () => { live = false; clearTimeout(wait) }
  }, [query]) // eslint-disable-line react-hooks/exhaustive-deps

  const handleDelete = async () => {
    if (!confirmDelete) return
    await api.deleteSession(confirmDelete.id)
    setRows(prev => prev.filter(s => s.id !== confirmDelete.id))
    setConfirmDelete(null)
  }
  const onTags = (id, res) => setRows(prev => prev.map(s => (s.id === id ? { ...s, tags: res.tags, own_tags: res.own_tags } : s)))

  const sessionLog = rows.filter(s => !['cancelled', 'dismissed'].includes(s.status))
  const cancelledSessions = rows.filter(s => s.status === 'cancelled')
  const active = ['text', 'written', 'slot', 'group', 'swimmer', 'tag'].filter(k => filters[k]).length
  const clear = () => { setLimit(60); setFilters(f => ({ ...f, text: '', written: '', slot: '', group: '', swimmer: '', tag: '' })) }

  return (
    <div className="p-4 space-y-4">
      <div className="flex justify-between items-center pt-2 gap-2">
        <h1 className="text-xl font-bold flex-1">Sessions</h1>
        <Link to="/plan/written" className="text-xs font-semibold text-pool-200 border border-pool-600 rounded px-3 py-2">Move plans</Link>
        <Link to="/sessions/new" className="bg-accent-600 text-on-accent rounded px-4 py-1.5 text-sm font-semibold">+ New</Link>
      </div>

      <div className="space-y-2">
        <input value={filters.text} onChange={e => set('text', e.target.value)} placeholder="Find a session…" aria-label="Find a session"
          className={`${field} w-full py-2.5 text-sm`} />
        <div className="flex gap-1.5" role="group" aria-label="Written or not">
          {[['', 'All'], ['true', 'Written'], ['false', 'Not written']].map(([value, label]) => (
            <button key={label} type="button" aria-pressed={filters.written === value} onClick={() => set('written', value)}
              className={`flex-1 text-xs font-semibold rounded-lg border py-2 ${filters.written === value ? 'border-accent-500 bg-pool-800 text-pool-100' : 'border-pool-700 text-pool-400'}`}>
              {label}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <select value={filters.slot} onChange={e => set('slot', e.target.value)} aria-label="Day and time" className={field}>
            <option value="">Any day and time</option>
            {options.slots.map(sl => <option key={`${sl.weekday}@${sl.time}`} value={`${sl.weekday}@${sl.time}`}>{sl.label}</option>)}
          </select>
          <select value={filters.group} onChange={e => set('group', e.target.value)} aria-label="Group" className={field}>
            <option value="">Any group</option>
            {options.groups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
          </select>
          <select value={filters.swimmer} onChange={e => set('swimmer', e.target.value)} aria-label="Swimmer" className={field}>
            <option value="">Any swimmer</option>
            {swimmers.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <select value={filters.tag} onChange={e => set('tag', e.target.value)} aria-label="Tag" className={field}>
            <option value="">Any tag</option>
            {options.tags.map(t => <option key={t.tag} value={t.tag}>{t.tag} ({t.count})</option>)}
          </select>
        </div>
        <div className="flex items-center gap-2">
          <select value={filters.period} onChange={e => set('period', e.target.value)} aria-label="Dates" className={`${field} flex-1`}>
            {PERIODS.map(p => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
          {active > 0 && <button type="button" onClick={clear} className="text-xs font-semibold text-accent-400 px-2">Clear {active} filter{active === 1 ? '' : 's'}</button>}
        </div>
      </div>

      {failed ? (
        <p className="text-sm text-pool-300">Couldn&apos;t load the sessions. Try again in a moment.</p>
      ) : loading && rows.length === 0 ? (
        <p className="text-pool-400 text-sm">Loading...</p>
      ) : sessionLog.length === 0 ? (
        <div className="text-center py-10 space-y-3">
          <p className="text-pool-400">{active ? 'No sessions match those filters.' : 'No saved or completed sessions yet.'}</p>
          {active > 0
            ? <button type="button" onClick={clear} className="text-accent-400 text-sm">Clear the filters</button>
            : <Link to="/import" className="text-accent-400 text-sm">Import session files →</Link>}
        </div>
      ) : (
        <div className="space-y-2">
          <p className="text-xs text-pool-500 text-center">
            {total} session{total === 1 ? '' : 's'} · hold one to delete it
          </p>
          {sessionLog.map(s => <SessionCard key={s.id} s={s} onLongPress={setConfirmDelete} onTags={onTags} />)}
          {total > rows.length && (
            <button type="button" onClick={() => setLimit(n => n + 60)} className="w-full text-xs text-pool-400 py-2">Show more</button>
          )}
        </div>
      )}

      {!loading && cancelledSessions.length > 0 && (
        <details className="border border-pool-700 rounded-xl bg-pool-800/40">
          <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-pool-400">
            Cancelled sessions ({cancelledSessions.length})
          </summary>
          <div className="px-3 pb-3 space-y-2">
            <p className="text-[10px] text-pool-600 px-1">Kept as cancellation history; these were not completed sessions.</p>
            {cancelledSessions.map(session => <CancelledSessionCard key={session.id} session={session} />)}
          </div>
        </details>
      )}

      {confirmDelete && (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 px-4 pb-8">
          <div className="bg-pool-800 border border-pool-600 rounded-2xl p-5 w-full max-w-sm space-y-4">
            <p className="font-semibold text-sm">Delete session?</p>
            <p className="text-pool-400 text-xs">{confirmDelete.title || 'Session'} · {confirmDelete.date}</p>
            <div className="flex gap-3">
              <button onClick={() => setConfirmDelete(null)} className="flex-1 py-2.5 rounded-xl bg-pool-700 text-sm font-medium">Cancel</button>
              <button onClick={handleDelete} className="flex-1 py-2.5 rounded-xl bg-red-600 text-sm font-medium text-white">Delete</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
