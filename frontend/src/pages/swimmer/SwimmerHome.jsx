import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import AttendanceStats from '../../components/AttendanceStats'
import UsualSessions from '../../components/UsualSessions'
import WeekKey from '../../components/WeekKey'
import { isPreview, me } from '../../swimmerApi'
import { dayLabel, km } from '../../swimmerView'
import { Card, Loading, TalkToYourCoach, useMine } from './ui'
import { NoteButton } from './notes'

export default function SwimmerHome() {
  const { data, error } = useMine(() => me.home())
  const { data: attendance } = useMine(() => me.attendance().catch(() => null))
  if (!data) return <Loading error={error} />
  const { next_session: next, this_week: week, week_sessions: sessions = [] } = data

  return (
    <>
      <header className="px-1">
        <h1 className="text-3xl font-extrabold text-pool-100">Hi {data.first_name}</h1>
        {data.squad && <p className="text-sm text-pool-400">{data.squad}</p>}
      </header>

      <WeekKey week={data.week_key} className="desk-card" />

      <Link to={next ? `/me/training?day=${next.date}` : '/me/training'} className="block">
        <Card title="Next session" aside={next ? (next.ready ? 'Plan ready' : 'Plan not up yet') : null}>
          {next ? (
            <>
              <p className="text-lg font-bold text-pool-100">{dayLabel(next.date)}{next.start_time ? ` · ${next.start_time}` : ''}</p>
              <p className="text-sm text-pool-300">{next.title || 'Session'}{next.my_group ? ` · Group ${next.my_group}` : ''}</p>
              <p className="text-sm font-semibold text-accent-400">{next.ready ? 'See the plan →' : 'Your coach hasn’t put the plan up yet'}</p>
            </>
          ) : <p className="text-sm text-pool-400">Nothing on the timetable in the next two weeks yet.</p>}
        </Card>
      </Link>

      <Card title="This week" aside={week.metres ? `${km(week.metres)} so far` : null}>
        {sessions.length ? (
          <div className="space-y-1">
            {sessions.map(s => (
              <Link key={s.id} to={`/me/training?day=${s.date}`} className="grid grid-cols-[4.5rem_minmax(0,1fr)_auto] gap-2 items-baseline text-sm py-0.5">
                <span className="text-pool-400">{dayLabel(s.date, { weekday: 'short' })} {s.start_time || ''}</span>
                <span className="text-pool-100 truncate">{s.title || 'Session'}{s.my_group ? <span className="text-pool-400"> · G{s.my_group}</span> : null}</span>
                <span className="text-xs text-pool-400 text-right">
                  {s.attended === true ? 'in' : s.attended === false ? 'out' : s.ready ? (s.metres ? `${s.metres.toLocaleString('en-GB')} m` : 'ready') : 'not up yet'}
                </span>
              </Link>
            ))}
          </div>
        ) : <p className="text-sm text-pool-400">No sessions this week.</p>}
      </Card>

      <Card title="Attendance">
        {attendance?.overall_total > 0
          ? <AttendanceStats stats={attendance} title={null} bare parts={['summary', 'weekly', 'slots']} />
          : <p className="text-sm text-pool-400">Shows once the register has you on it.</p>}
      </Card>

      <MyUsualSessions />

      <Card title="Notes and trackers">
        <div className="flex gap-2">
          <NoteButton kind="day" refObj={{ date: new Date().toLocaleDateString('en-CA') }} label="Note on today" className="flex-1" />
          <Link to="/me/notes" className="desk-btn desk-btn--sm px-3 flex-1">My notes</Link>
          <Link to="/me/trackers" className="desk-btn desk-btn--sm px-3 flex-1">Trackers</Link>
        </div>
      </Card>

      <TalkToYourCoach />
    </>
  )
}

/** The sessions they usually come to: theirs to set, and the coach's register expects them there. */
function MyUsualSessions() {
  const [slots, setSlots] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { me.slots().then(r => setSlots(r.slots)).catch(() => setSlots([])) }, [])
  if (!slots?.length) return null
  const attending = new Set(slots.filter(s => s.attending).map(s => s.id))
  const toggle = async id => {
    const next = new Set(attending)
    next.has(id) ? next.delete(id) : next.add(id)
    setSaving(true)
    setError('')
    try { setSlots((await me.setSlots([...next])).slots) } catch (e) { setError(e.message) }
    setSaving(false)
  }
  return (
    <>
      <UsualSessions slots={slots} attending={attending} onToggle={toggle} saving={saving} readOnly={isPreview()} />
      {error && <p className="px-1 text-sm text-red-400">{error}</p>}
    </>
  )
}
