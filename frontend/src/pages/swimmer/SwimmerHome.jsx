import { Link } from 'react-router-dom'
import { me } from '../../swimmerApi'
import { LOAD_ZONES, dateRange, dayLabel, formatTime, km } from '../../swimmerView'
import { Card, Loading, TalkToYourCoach, useMine } from './ui'
import { NoteButton } from './notes'

export default function SwimmerHome() {
  const { data, error } = useMine(() => me.home())
  if (!data) return <Loading error={error} />
  const { next_session: next, this_week: week, attendance, last_meet: last, meets_ahead: ahead } = data
  const most = Math.max(1, ...LOAD_ZONES.map(([k]) => week.zones?.[k] || 0))

  return (
    <>
      <header className="px-1">
        <h1 className="text-3xl font-extrabold text-pool-100">Hi {data.first_name}</h1>
        {data.squad && <p className="text-sm text-pool-400">{data.squad}</p>}
      </header>

      <TalkToYourCoach />

      <Link to={next ? `/me/sessions?day=${next.date}` : '/me/sessions'} className="block">
        <Card title="Next session" aside={next?.ready ? 'Ready' : null}>
          {next ? (
            <>
              <p className="text-lg font-bold text-pool-100">{dayLabel(next.date)}{next.start_time ? ` · ${next.start_time}` : ''}</p>
              <p className="text-sm text-pool-300">{next.title || 'Session'}{next.my_group ? ` · Group ${next.my_group}` : ''}</p>
              <p className="text-sm font-semibold text-accent-400">See the sheet, and the day&apos;s other groups →</p>
            </>
          ) : <p className="text-sm text-pool-400">Nothing marked ready in the next two weeks yet.</p>}
        </Card>
      </Link>

      <Link to="/me/load" className="block">
        <Card title="This week" aside={`${attendance.this_week.in} of ${attendance.this_week.of} sessions · ${attendance.four_weeks.of ? Math.round(attendance.four_weeks.in / attendance.four_weeks.of * 100) : 0}% over 4 weeks`}>
          <p className="text-2xl font-extrabold text-pool-100">{km(week.metres)}</p>
          <div className="space-y-1.5">
            {LOAD_ZONES.filter(([k]) => week.zones?.[k]).map(([k, label, colour]) => (
              <div key={k} className="flex items-center gap-2 text-xs">
                <span className="w-20 text-pool-300">{label}</span>
                <span className="h-2" style={{ width: `${Math.max(4, (week.zones[k] / most) * 170)}px`, background: colour }} />
                <span className="text-pool-400">{(week.zones[k] / 1000).toFixed(1)}</span>
              </div>
            ))}
          </div>
        </Card>
      </Link>

      <Link to="/me/times" className="block">
        <Card title="Last meet" aside={last ? `${last.name} · ${dateRange(last.date, last.date_to)}` : null}>
          {last ? (
            <div className="space-y-1.5">
              {last.swims.map(s => (
                <div key={s.id} className="grid grid-cols-[minmax(0,1fr)_70px_44px] gap-2 items-center text-sm">
                  <span className="text-pool-200 truncate">{s.event_name || s.event}{s.round ? ` · ${s.round}` : ''}</span>
                  <strong className="text-right tabular-nums text-pool-100">{formatTime(s.time_seconds)}</strong>
                  {s.pb
                    ? <span className="text-[10px] font-extrabold text-center text-white bg-emerald-700 py-0.5">PB</span>
                    : <span className="text-xs text-center text-pool-400">+{s.vs_best?.toFixed(2)}</span>}
                </div>
              ))}
            </div>
          ) : <p className="text-sm text-pool-400">No results yet.</p>}
          {last && <p className="text-xs font-semibold text-accent-400">Notes on each race in Times →</p>}
        </Card>
      </Link>

      <Card title="Notes and trackers">
        <p className="text-sm text-pool-300">Write a note on any set, race, week or day, and track whatever you want to follow.</p>
        <div className="flex gap-2">
          <NoteButton kind="day" refObj={{ date: new Date().toLocaleDateString('en-CA') }} label="Note on today" className="flex-1" />
          <Link to="/me/notes" className="desk-btn desk-btn--sm px-3 flex-1">My notes</Link>
          <Link to="/me/trackers" className="desk-btn desk-btn--sm px-3 flex-1">Trackers</Link>
        </div>
      </Card>

      {ahead.map(m => (
        <Card key={m.id} title="Coming up" aside={dateRange(m.date, m.date_to)}>
          <p className="font-bold text-pool-100">{m.name}{m.location ? <span className="font-normal text-pool-400"> · {m.location}</span> : null}</p>
          <ul className="text-sm space-y-1.5">
            {m.entries.map((e, i) => (
              <li key={i}>
                <span className="text-pool-100">{e.event}</span>
                <span className="block text-xs text-pool-400">
                  {[e.event_number && `Event ${e.event_number}`, e.session, e.warm_up && `warm-up ${e.warm_up}`, e.entry_time && `entry time ${e.entry_time}`].filter(Boolean).join(' · ')}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ))}
    </>
  )
}
