import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { DISTANCE_BUCKETS } from '../loadZones'
import LoadExplorer from './LoadExplorer'

export const ZONES = DISTANCE_BUCKETS.map(([key, label, , bg]) => [key, label, bg])

/** The coach's view of one swimmer's distance: the same chart the swimmer has on Load. */
export default function SwimmerLoad({ swimmerId }) {
  const [weeks, setWeeks] = useState(null)
  const [failed, setFailed] = useState(false)
  const [howMany, setHowMany] = useState(8)

  useEffect(() => {
    setFailed(false)
    api.getSwimmerLoad(swimmerId, howMany)
      .then(data => setWeeks(data.weeks))
      .catch(() => setFailed(true))
  }, [swimmerId, howMany])

  if (failed) return <p className="text-sm text-pool-400">Couldn&apos;t load the distance figures.</p>
  if (!weeks) return <p className="text-sm text-pool-500">Adding up the metres…</p>
  const total = weeks.reduce((sum, w) => sum + (w.metres || 0), 0)
  const sessions = weeks.reduce((n, w) => n + (w.sessions || 0), 0)

  return (
    <section className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-pool-300">
          <span className="text-xs font-semibold uppercase tracking-wider text-pool-400">Distance</span>
          {' · '}<b className="text-pool-100">{(total / 1000).toFixed(1)} km</b> · {sessions} session{sessions === 1 ? '' : 's'}
        </p>
        <select value={howMany} onChange={e => setHowMany(Number(e.target.value))} aria-label="How far back"
          className="bg-pool-800 border border-pool-600 rounded-md px-3 py-2 text-sm text-pool-100">
          {[4, 8, 12, 26].map(n => <option key={n} value={n}>Last {n} weeks</option>)}
        </select>
      </div>
      <LoadExplorer weeks={weeks}
        sessionHead={(s, text) => s.session_id && <Link to={`/sessions/${s.session_id}`} className="text-xs font-semibold text-accent-400 hover:underline">{text}</Link>} />
    </section>
  )
}
