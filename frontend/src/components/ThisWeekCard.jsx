import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'

// This week, worked out by the app (no AI): gala loose ends, sessions to write
// or mark ready, registers not taken - and the job list, where anything said in
// passing that is for later ends up, the coach's own or one of the staff's.
export default function ThisWeekCard() {
  const [data, setData] = useState(null)
  const [adding, setAdding] = useState('')
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')

  const load = () => api.getRoundUp().then(setData).catch(() => setData(null))
  useEffect(() => { load() }, [])

  if (!data) return null

  const galas = (data.galas || []).filter(g => g.loose_ends.length)
  const items = [
    ...galas.map(g => ({ key: `g${g.id}`, to: `/meets/${g.id}`, text: `${g.name} (${g.date}): ${g.loose_ends.join(', ')}` })),
    ...(data.sessions_to_write || []).map(s => ({ key: `w${s.id}`, to: `/builder/${s.id}`, text: `Write ${s.when}${s.squad ? ` · ${s.squad}` : ''}` })),
    ...(data.sessions_to_mark_ready || []).map(s => ({ key: `r${s.id}`, to: `/builder/${s.id}`, text: `Mark ${s.when} ready` })),
    ...(data.registers_not_taken || []).map(s => ({ key: `n${s.id}`, to: `/sessions/${s.id}/register`, text: `Register for ${s.when}` })),
  ]
  const jobs = data.jobs || []

  const finish = async (job, status) => {
    setBusy(job.id)
    setError('')
    try {
      await api.updateJob(job.id, status)
      setData(prev => ({ ...prev, jobs: prev.jobs.filter(j => j.id !== job.id) }))
    } catch (e) {
      setError(`That didn't save: ${e.message}`)
    }
    setBusy(null)
  }

  const add = async event => {
    event.preventDefault()
    const title = adding.trim()
    if (!title) return
    setBusy('add')
    setError('')
    try {
      const job = await api.addJob({ title })
      setData(prev => ({ ...prev, jobs: [...prev.jobs.filter(j => j.id !== job.id), job] }))
      setAdding('')
    } catch (e) {
      setError(`That didn't save: ${e.message}`)
    }
    setBusy(null)
  }

  return (
    <section data-tone="blue" className="desk-card p-4 space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-xs font-semibold text-accent-300 uppercase tracking-wider">This week</p>
        {data.cards_waiting > 0 && (
          <Link to="/ai" className="text-[11px] text-accent-300">{data.cards_waiting} card{data.cards_waiting === 1 ? '' : 's'} to tick ›</Link>
        )}
      </div>

      {items.length > 0 ? (
        <ul className="space-y-1">
          {items.slice(0, 8).map(item => (
            <li key={item.key}>
              <Link to={item.to} className="block text-sm text-pool-200 hover:text-pool-100">{item.text} ›</Link>
            </li>
          ))}
          {items.length > 8 && <li className="text-xs text-pool-400">and {items.length - 8} more</li>}
        </ul>
      ) : (
        <p className="text-sm text-pool-400">Sessions written, registers taken, galas in order.</p>
      )}

      <div className="pt-1 border-t border-pool-700/60 space-y-1.5">
        <p className="text-[11px] font-semibold text-pool-400 uppercase tracking-wide pt-2">The job list</p>
        {jobs.length === 0 && <p className="text-xs text-pool-500">Nothing on it. Say "remind me to…" in the chat, or add one here.</p>}
        {jobs.map(job => (
          <div key={job.id} className="flex items-start gap-2">
            <div className="flex-1 min-w-0">
              <p className="text-sm text-pool-200">{job.title}</p>
              <p className={`text-[11px] ${job.overdue ? 'text-amber-300' : 'text-pool-500'}`}>
                {job.owner_label}{job.due_label ? ` · due ${job.due_label}` : ''}{job.overdue ? ' · late' : ''}
              </p>
            </div>
            <button type="button" disabled={busy === job.id} onClick={() => finish(job, 'done')}
              className="text-xs font-semibold bg-pool-700 rounded-lg px-2.5 py-1 disabled:opacity-40">Done</button>
            <button type="button" disabled={busy === job.id} onClick={() => finish(job, 'dropped')}
              className="text-xs text-pool-400 px-1 py-1 disabled:opacity-40">Drop</button>
          </div>
        ))}
        <form onSubmit={add} className="flex gap-2 pt-1">
          <input value={adding} onChange={e => setAdding(e.target.value)} placeholder="Add a job for yourself"
            className="flex-1 min-w-0 bg-pool-900 border border-pool-600 rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:border-accent-500" />
          <button type="submit" disabled={busy === 'add' || !adding.trim()}
            className="text-xs font-semibold bg-accent-600 text-on-accent rounded-lg px-3 py-1.5 disabled:opacity-40">Add</button>
        </form>
        {error && <p className="text-xs text-red-300">{error}</p>}
      </div>
    </section>
  )
}
