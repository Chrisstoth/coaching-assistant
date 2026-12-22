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

  return (
    <section className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Distance</p>
        <div className="flex gap-1" role="group" aria-label="How many weeks">
          {[4, 8, 12, 26].map(n => (
            <button key={n} type="button" onClick={() => setHowMany(n)} aria-pressed={howMany === n}
              className={`text-xs px-2 py-1 border ${howMany === n ? 'border-accent-500 text-pool-100' : 'border-pool-700 text-pool-400'}`}>
              {n} wk
            </button>
          ))}
        </div>
      </div>
      <LoadExplorer weeks={weeks}
        sessionHead={(s, text) => <Link to={`/sessions/${s.session_id}`} className="hover:underline">{text}</Link>} />
    </section>
  )
}
