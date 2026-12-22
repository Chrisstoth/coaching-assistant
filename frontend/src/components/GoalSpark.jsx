import { weeklyRatings } from '../swimmerView'

/** A goal's last eight weeks of 1-5 ratings, small. Coach and swimmer goal boards. */
export default function GoalSpark({ updates }) {
  const points = weeklyRatings(updates).slice(-8)
  if (points.length < 2) return null
  const W = 160, H = 28, x = i => 4 + (i * (W - 8)) / (points.length - 1), y = r => H - 4 - (r - 1) * ((H - 8) / 4)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-40 h-7" role="img" aria-label="Weekly ratings">
      <polyline points={points.map((p, i) => `${x(i)},${y(p.rating)}`).join(' ')} fill="none" stroke="rgb(var(--accent-500))" strokeWidth="2" />
    </svg>
  )
}
