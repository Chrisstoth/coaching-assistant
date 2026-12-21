import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'

const STATES = {
  saved: ['Saved', 'View'],
  ready: ['To check', 'Review'],
  processing: ['Writing up', 'View'],
  in_progress: ['Started', 'Continue'],
  skipped: ['Skipped', 'Debrief'],
  not_done: ['Not done', 'Debrief'],
}

const day = iso => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })

/** Past debriefs, done or skipped, so any of them can be gone back to. */
export default function DebriefHistory({ refreshKey }) {
  const [days, setDays] = useState(7)
  const [items, setItems] = useState(null)

  useEffect(() => {
    api.getDebriefHistory(days).then(data => setItems(data.items || [])).catch(() => setItems([]))
  }, [days, refreshKey])

  if (!items) return null

  return (
    <section className="desk-card">
      <p className="px-4 pt-4 pb-3 text-xs font-semibold uppercase tracking-wider text-accent-300">
        Last {days} days
      </p>
      {!items.length && <p className="px-4 pb-3 text-sm text-pool-400">No past debriefs in this time.</p>}
      <div className="desk-divide desk-rule">
        {items.map(item => {
          const [label, action] = STATES[item.state] || STATES.saved
          return (
            <div key={item.debrief_id ? `d${item.debrief_id}` : `s${item.session_id}`} className="px-4 py-3 flex items-center gap-3">
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-pool-100 truncate">{item.title}</p>
                <p className="text-xs text-pool-400 mt-0.5">
                  {[day(item.date), item.start_time, label].filter(Boolean).join(' · ')}
                </p>
              </div>
              <Link to={item.debrief_id ? `/debrief/${item.debrief_id}` : `/debrief?session=${item.session_id}`}
                className="desk-btn desk-btn--sm">
                {action}
              </Link>
            </div>
          )
        })}
      </div>
      {days < 56 && (
        <button type="button" onClick={() => setDays(d => d + 14)} className="desk-quiet w-full py-2">Show older</button>
      )}
    </section>
  )
}
