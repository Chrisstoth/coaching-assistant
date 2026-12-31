import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { clubHubCheck, noticeWords } from '../clubHubLinks'

// From the club hub, on the home page: a new swimmer to put in a group (only when their squad's
// season plan has groups), who has left the club or moved squad, and what leadership decided.
export default function ClubHubNotices() {
  const [notices, setNotices] = useState([])
  const load = () => api.getClubHubNotices().then(r => setNotices(r.notices || [])).catch(() => setNotices([]))
  useEffect(() => {
    load()
    clubHubCheck(api.checkClubHub, 15000).then(changed => { if (changed) load() })
  }, [])
  if (!notices.length) return null

  const dismiss = async (n) => {
    setNotices(prev => prev.filter(x => !(x.kind === n.kind && x.id === n.id)))
    try { await api.dismissClubHubNotice(n.kind, n.id) } catch { load() }
  }

  return (
    <section className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-2" aria-label="From the club hub">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500">From the club hub</h2>
      {notices.map(n => {
        const words = noticeWords(n)
        return (
          <div key={`${n.kind}-${n.id}`} className="flex items-start gap-2">
            <p className="flex-1 min-w-0 text-sm text-pool-200 leading-snug">
              <Link to={`/swimmers/${n.swimmer_id}`} className="font-semibold text-pool-100">{n.swimmer_name}</Link> {words.text}
              {words.detail && <span className="block text-xs text-pool-400">{words.detail}</span>}
            </p>
            {n.type === 'new_swimmer'
              ? <Link to={`/swimmers/${n.swimmer_id}`} className="text-xs text-accent-400 shrink-0 pt-0.5">Put in a group ›</Link>
              : <button type="button" onClick={() => dismiss(n)} className="text-xs text-pool-400 shrink-0 pt-0.5">Dismiss</button>}
          </div>
        )
      })}
    </section>
  )
}
