import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import ClubPrintHeader, { usePrintColours } from '../components/ClubPrintHeader'

// A gala day by day: each session, and our swimmers' races in the order they
// are swum - for the phone on poolside or the clipboard. Races whose event is
// not on the timetable yet are listed apart, never guessed onto a day.
export default function MeetDaySheet() {
  const { id } = useParams()
  const [sheet, setSheet] = useState(null)
  const [error, setError] = useState('')
  const [day, setDay] = useState('all')
  const colours = usePrintColours()

  useEffect(() => {
    api.getMeetDaySheet(id).then(setSheet).catch(e => setError(e.message))
  }, [id])

  useEffect(() => {
    if (sheet) document.title = `${sheet.meet.name} — day sheet`
  }, [sheet])

  if (error) return <div className="lw-paper fixed inset-0 bg-white text-red-700 p-8">Could not load the day sheet: {error}</div>
  if (!sheet) return <div className="lw-paper fixed inset-0 bg-white text-gray-500 p-8">Preparing the day sheet…</div>

  const clashKey = (swimmerId, dayLabel, session, event) => `${swimmerId}|${dayLabel}|${session}|${event}`
  const tight = new Set()
  for (const c of sheet.clashes || []) {
    tight.add(clashKey(c.swimmer_id, c.day, c.session, c.first))
    tight.add(clashKey(c.swimmer_id, c.day, c.session, c.second))
  }
  const days = day === 'all' ? sheet.days : sheet.days.filter(d => d.date === day)
  const range = sheet.meet.first_day === sheet.meet.last_day
    ? sheet.meet.first_day
    : `${sheet.meet.first_day} – ${sheet.meet.last_day}`

  return (
    <div className="lw-paper min-h-screen bg-white text-gray-900 p-4 print:p-0">
      <div className="no-print flex flex-wrap items-center gap-2 mb-4">
        <Link to={`/meets/${sheet.meet.id}`} className="text-sm" style={colours.link}>‹ Back to the gala</Link>
        <div className="ml-auto flex flex-wrap gap-1">
          {sheet.days.length > 1 && (
            <>
              <DayButton active={day === 'all'} onClick={() => setDay('all')}>All days</DayButton>
              {sheet.days.map(d => (
                <DayButton key={d.date || d.day} active={day === d.date} onClick={() => setDay(d.date)}>
                  {(d.day || '').split(' ')[0]}
                </DayButton>
              ))}
            </>
          )}
          <button onClick={() => window.print()}
            className="rounded-lg px-4 py-1.5 text-sm font-semibold" style={colours.button}>Print</button>
        </div>
      </div>

      <ClubPrintHeader />
      <header className="mb-3">
        <h1 className="text-lg font-bold">{sheet.meet.name}</h1>
        <p className="text-xs text-gray-600">
          {[range, sheet.meet.location, sheet.meet.course].filter(Boolean).join(' · ')}
          {' · '}{sheet.swimmer_count} swimmers, {sheet.race_count} races
        </p>
      </header>

      {!sheet.has_timetable && (
        <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded p-2 mb-3">
          No timetable has been added to this gala yet, so races can't be put on days.
        </p>
      )}

      {days.map(d => (
        <section key={d.date || d.day} className="mb-5 break-inside-avoid-page">
          <h2 className="text-base font-bold border-b-2 border-gray-800 mb-2">{d.day}</h2>
          {d.sessions.map(s => (
            <div key={s.id} className="mb-3 break-inside-avoid">
              <h3 className="text-sm font-semibold">
                {s.name}
                <span className="font-normal text-gray-600">
                  {s.warm_up ? ` · warm-up ${s.warm_up}` : ''}{s.start ? ` · start ${s.start}` : ''}
                </span>
              </h3>
              {s.races.length === 0 ? (
                <p className="text-xs text-gray-500 pl-1">Nobody swimming.</p>
              ) : (
                <table className="w-full text-sm border-collapse">
                  <thead>
                    <tr className="text-left text-xs text-gray-500 border-b">
                      <th className="py-1 pr-2 w-10">Ev</th>
                      <th className="py-1 pr-2">Event</th>
                      <th className="py-1 pr-2">Swimmer</th>
                      <th className="py-1 pr-2">Entry</th>
                      <th className="py-1">Target</th>
                    </tr>
                  </thead>
                  <tbody>
                    {s.races.map((r, i) => {
                      const flagged = tight.has(clashKey(r.swimmer_id, d.day, s.name, r.event))
                      return (
                        <tr key={i} className={`border-b border-gray-100 ${flagged ? 'bg-amber-50' : ''}`}>
                          <td className="py-1 pr-2 tabular-nums">{r.event_number || ''}</td>
                          <td className="py-1 pr-2">{r.event}{r.round ? ` (${r.round})` : ''}{r.time ? <span className="text-gray-500"> · {r.time}</span> : null}</td>
                          <td className="py-1 pr-2 font-medium">{r.swimmer}{flagged ? <span className="text-amber-700 text-xs"> · quick turnaround</span> : null}</td>
                          <td className="py-1 pr-2 tabular-nums">{r.entry_time || ''}</td>
                          <td className="py-1 tabular-nums">{r.target || ''}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              )}
            </div>
          ))}
        </section>
      ))}

      {sheet.not_on_timetable.length > 0 && (
        <section className="mb-5">
          <h2 className="text-base font-bold border-b-2 border-gray-800 mb-2">Not on the timetable yet</h2>
          <p className="text-xs text-gray-600 mb-1">These entries don't match an event on the gala's timetable, so they have no day.</p>
          <ul className="text-sm">
            {sheet.not_on_timetable.map((r, i) => (
              <li key={i}>{r.swimmer} — {r.event}{r.entry_time ? ` (${r.entry_time})` : ''}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function DayButton({ active, onClick, children }) {
  return (
    <button onClick={onClick}
      className={`rounded-lg px-3 py-1.5 text-sm border ${active ? 'bg-gray-900 text-white border-gray-900' : 'bg-white text-gray-800 border-gray-300'}`}>
      {children}
    </button>
  )
}
