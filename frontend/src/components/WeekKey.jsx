// Where the week sits in the season plan: macro, meso and micro (the plan's
// "2.3.1"), the block, its focus and how hard the week should feel. Shown at the
// top of the coach's Overview and the swimmer's Home.
export default function WeekKey({ week, className = '' }) {
  if (!week) {
    return (
      <section className={`bg-pool-800 rounded-xl p-4 ${className}`}>
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">This week</p>
        <p className="text-sm text-pool-400 mt-1">Not on a season plan this week.</p>
      </section>
    )
  }
  const off = week.code === 'Off'
  const cells = [['Macro', week.macro], ['Meso', week.meso], ['Micro', week.micro]]
  const load = Number.isFinite(week.load) ? Math.round(week.load * 100) : null
  return (
    <section className={`bg-pool-800 rounded-xl p-4 space-y-3 ${className}`}>
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">This week</p>
        <p className="text-xs text-pool-400">
          {new Date(`${week.week_start}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}
          {' – '}
          {new Date(`${week.week_end}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}
        </p>
      </div>
      {off ? <p className="text-lg font-bold text-pool-100">Off week</p> : (
        <div className="grid grid-cols-3 gap-2">
          {cells.map(([label, value]) => (
            <div key={label} className="bg-pool-700/50 rounded-lg py-2 text-center">
              <p className="text-2xl font-extrabold tabular-nums text-pool-100">{value ?? '–'}</p>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-pool-400">{label}</p>
            </div>
          ))}
        </div>
      )}
      <div className="text-sm text-pool-200 space-y-0.5">
        {week.block && <p><span className="font-semibold">{week.block}</span>{load != null ? <span className="text-pool-400"> · {load}% load</span> : null}</p>}
        {week.focus && <p className="text-pool-300">{week.focus}</p>}
        {(week.away || week.camp) && <p className="text-xs text-pool-400">{week.camp ? 'Camp week' : 'Away this week'}</p>}
      </div>
    </section>
  )
}
