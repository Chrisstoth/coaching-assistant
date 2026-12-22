// Attendance from the register: overall, the last four weeks, week by week and by
// session slot. The coach's Training tab and the swimmer's Load page show the same.
const tone = pct => (pct >= 80 ? 'text-green-400' : pct >= 60 ? 'text-yellow-400' : 'text-red-400')
const bar = pct => (pct >= 80 ? 'bg-green-500' : pct >= 60 ? 'bg-yellow-500' : 'bg-red-500')

// parts: which pieces to show (summary, weekly, slots); all of them unless said.
export default function AttendanceStats({ stats, title = 'Attendance', bare = false, parts = ['summary', 'weekly', 'slots'] }) {
  if (!stats || !(stats.overall_total > 0)) return null
  const body = (
    <>
      {title && <h3 className="font-semibold text-sm text-pool-300">{title}</h3>}
      {parts.includes('summary') && <div className="flex gap-4">
        <div className="flex-1 bg-pool-700/50 rounded-lg p-3 text-center">
          <p className="text-2xl font-bold text-pool-100">{stats.overall_pct}%</p>
          <p className="text-xs text-pool-400 mt-0.5">overall</p>
          <p className="text-xs text-pool-500">{stats.overall_attended}/{stats.overall_total} sessions</p>
        </div>
        {stats.four_week_total > 0 && (
          <div className="flex-1 bg-pool-700/50 rounded-lg p-3 text-center">
            <p className={`text-2xl font-bold ${tone(stats.four_week_pct)}`}>{stats.four_week_pct}%</p>
            <p className="text-xs text-pool-400 mt-0.5">last 4 weeks</p>
            <p className="text-xs text-pool-500">{stats.four_week_attended}/{stats.four_week_total} sessions</p>
          </div>
        )}
      </div>}

      {parts.includes('weekly') && stats.weekly?.length > 0 && (
        <div>
          <p className="text-xs text-pool-500 mb-1.5">Weekly attendance, last 8 weeks</p>
          <div className="flex gap-1">
            {stats.weekly.map(w => {
              const pct = w.total > 0 ? w.attended / w.total : 0
              const starts = new Date(`${w.starts}T12:00:00`)
              return (
                <div key={w.week} className="flex-1 min-w-0 text-center">
                  <p className="text-[10px] text-pool-400">{w.total > 0 ? `${w.attended}/${w.total}` : '–'}</p>
                  <div className="h-12 flex items-end bg-pool-700/40">
                    <div className={`w-full ${bar(pct * 100)}`} style={{ height: w.total > 0 ? `${Math.max(pct * 100, 6)}%` : 0 }} />
                  </div>
                  <p className="text-[9px] text-pool-500">{starts.getDate()}/{starts.getMonth() + 1}</p>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {parts.includes('slots') && stats.per_slot && Object.keys(stats.per_slot).length > 0 && (
        <div className="space-y-1.5">
          <p className="text-xs text-pool-500">By session slot</p>
          {Object.entries(stats.per_slot).map(([slot, v]) => (
            <div key={slot} className="flex items-center gap-2">
              <p className="text-xs text-pool-300 w-28 shrink-0">{slot}</p>
              <div className="flex-1 bg-pool-700 rounded-full h-1.5">
                <div className={`h-1.5 rounded-full ${bar(v.pct)}`} style={{ width: `${v.pct}%` }} />
              </div>
              <p className="text-xs text-pool-400 w-16 text-right">{v.pct}% ({v.attended}/{v.total})</p>
            </div>
          ))}
        </div>
      )}
    </>
  )
  return bare ? <div className="space-y-3">{body}</div> : <section className="bg-pool-800 rounded-xl p-4 space-y-3">{body}</section>
}
