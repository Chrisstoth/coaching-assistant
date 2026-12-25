import { lengthWords } from '../landTraining'

// Land training beside the pool's attendance: how often, how long, what kind, and how
// much of a land coach's set work got done. No percentage and no red or green, because
// nobody has to do land work. The coach's page and the swimmer's own show the same.
export default function LandStats({ stats, parts = ['summary', 'weekly', 'kinds'] }) {
  if (!stats) return null
  const { four_weeks: month, weekly, kinds, sets } = stats
  const most = Math.max(3, ...weekly.map(w => w.sessions || 0))
  const all = kinds.reduce((n, k) => n + k.sessions, 0)
  const tiles = [
    [month.sessions, `session${month.sessions === 1 ? '' : 's'}`, month.sessions > 0 && `${month.a_week} a week`],
    month.minutes > 0 && [lengthWords(month.minutes), 'on land'],
    sets && [`${sets.done}/${sets.asked}`, 'set sessions', 'done'],
  ].filter(Boolean)
  return (
    <div className="space-y-3">
      {parts.includes('summary') && (
        <div>
          <p className="mb-1.5 text-xs text-pool-400">Last 4 weeks</p>
          <div className="flex gap-2">
            {tiles.map(([big, label, small]) => (
              <div key={label} className="min-w-0 flex-1 rounded-lg bg-pool-700/50 px-2 py-3 text-center">
                <p className="whitespace-nowrap text-xl font-bold text-pool-100">{big}</p>
                <p className="mt-0.5 text-xs text-pool-400">{label}</p>
                {small && <p className="text-xs text-pool-400">{small}</p>}
              </div>
            ))}
          </div>
        </div>
      )}
      {parts.includes('weekly') && (
        <div>
          <p className="mb-1.5 text-xs text-pool-400">Land sessions a week, last 8 weeks</p>
          <div className="flex gap-1">
            {weekly.map(w => {
              const starts = new Date(`${w.week}T12:00:00`)
              return (
                <div key={w.week} className="min-w-0 flex-1 text-center">
                  <p className="text-[10px] text-pool-400">{w.sessions ?? '–'}</p>
                  <div className="flex h-12 items-end bg-pool-700/40">
                    <div className="w-full bg-accent-500" style={{ height: `${((w.sessions || 0) / most) * 100}%` }} />
                  </div>
                  <p className="text-[9px] text-pool-400">{starts.getDate()}/{starts.getMonth() + 1}</p>
                </div>
              )
            })}
          </div>
        </div>
      )}
      {parts.includes('kinds') && kinds.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-xs text-pool-400">What kind, last 8 weeks</p>
          {kinds.map(k => (
            <div key={k.kind} className="flex items-center gap-2">
              <p className="w-36 shrink-0 text-xs text-pool-300">{k.label}</p>
              <div className="h-1.5 flex-1 rounded-full bg-pool-700">
                <div className="h-1.5 rounded-full bg-accent-500" style={{ width: `${(k.sessions / all) * 100}%` }} />
              </div>
              <p className="w-6 text-right text-xs text-pool-400">{k.sessions}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
