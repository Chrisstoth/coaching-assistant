import { useState } from 'react'
import { api, whenAwake } from '../api'
import { visitorMatches } from '../clubHubLinks'

// Add a visitor to the register: a swimmer from another squad, picked from the
// club hub's list. They are kept here as a visitor, on this register only.
export default function VisitorPicker({ onAdd, presentIds }) {
  const [open, setOpen] = useState(false)
  const [choices, setChoices] = useState(null)
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const start = async () => {
    setOpen(true)
    setError('')
    if (choices) return
    try {
      setChoices((await whenAwake(() => api.getClubHubVisitors())).visitors)
    } catch (e) {
      setError(e.message)
    }
  }

  const pick = async (choice) => {
    if (busy) return
    setBusy(choice.hub_id)
    setError('')
    try {
      const swimmer = await api.addClubHubVisitor(choice.hub_id)
      onAdd(swimmer)
      setQuery('')
      setOpen(false)
    } catch (e) {
      setError(e.message)
    }
    setBusy('')
  }

  if (!open) {
    return (
      <button type="button" onClick={start} className="w-full px-3 py-3 text-left text-sm text-accent-400">
        + Add a visitor (from another squad)
      </button>
    )
  }
  const shown = visitorMatches(choices, query, presentIds)
  return (
    <div className="px-3 py-3 space-y-2 bg-pool-800/60">
      <div className="flex items-center gap-2">
        <input autoFocus value={query} onChange={e => setQuery(e.target.value)} placeholder="Search the club list"
          aria-label="Search the club list for a visitor"
          className="flex-1 bg-pool-700 border border-pool-600 rounded-lg px-3 py-2 text-sm text-pool-100" />
        <button type="button" onClick={() => setOpen(false)} className="text-xs text-pool-400 px-2">Cancel</button>
      </div>
      {error && <p className="text-xs text-red-300">{error}</p>}
      {!choices && !error && <p className="text-xs text-pool-500">Reading the club list…</p>}
      {choices && (
        <div className="max-h-64 overflow-y-auto divide-y divide-pool-700">
          {shown.length === 0 && <p className="text-xs text-pool-500 py-2">No one in the club list matches.</p>}
          {shown.map(c => (
            <button key={c.hub_id} type="button" onClick={() => pick(c)} disabled={Boolean(busy)}
              className="w-full flex items-center justify-between gap-2 py-2 text-left disabled:opacity-50">
              <span className="text-sm text-pool-100 truncate">{c.name}</span>
              <span className="text-[11px] text-pool-500 shrink-0">{busy === c.hub_id ? 'Adding…' : c.squad}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
