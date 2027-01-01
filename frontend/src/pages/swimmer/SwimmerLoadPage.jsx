import { useState } from 'react'
import AttendanceStats from '../../components/AttendanceStats'
import SeasonAttendance from '../../components/SeasonAttendance'
import LoadExplorer from '../../components/LoadExplorer'
import { me } from '../../swimmerApi'
import { km } from '../../swimmerView'
import { Card, Loading, PageHead, useMine } from './ui'
import { NoteButton, useNoteCounts } from './notes'

/** Their own distance, the same chart the coach has on their page: the week in full,
 * then each session, with kinds of work and sessions to switch on and off. */
export default function SwimmerLoadPage({ embedded = false }) {
  const [weeks, setWeeks] = useState('8')
  const { data, error } = useMine(() => me.load(Number(weeks)), [weeks])
  const { data: attendance } = useMine(() => me.attendance().catch(() => null))
  const [weekNotes, reloadWeeks] = useNoteCounts('week')
  const [sessionNotes, reloadSessions] = useNoteCounts('session')

  if (!data) return <Loading error={error} />
  const total = data.weeks.reduce((sum, w) => sum + (w.metres || 0), 0)
  const sessions = data.weeks.reduce((n, w) => n + w.sessions, 0)

  return (
    <>
      {!embedded && (
        <PageHead kicker="Load" title={km(total)}>
          {sessions} session{sessions === 1 ? '' : 's'} over {weeks} weeks
        </PageHead>
      )}
      <div className="flex items-center justify-between gap-3 px-1">
        <p className="text-sm text-pool-300">
          <b className="text-pool-100">{km(total)}</b> · {sessions} session{sessions === 1 ? '' : 's'}
        </p>
        <select value={weeks} onChange={e => setWeeks(e.target.value)} aria-label="How far back"
          className="bg-pool-800 border border-pool-600 rounded-md px-3 py-2 text-sm text-pool-100">
          {[['4', 'Last 4 weeks'], ['8', 'Last 8 weeks'], ['12', 'Last 12 weeks'], ['26', 'Last 26 weeks']].map(([k, label]) => (
            <option key={k} value={k}>{label}</option>
          ))}
        </select>
      </div>

      <Card>
        <LoadExplorer weeks={data.weeks}
          weekExtra={week => (
            <NoteButton kind="week" refObj={{ date: week.week }} count={weekNotes[`week:${week.week}`]} onChange={reloadWeeks}
              label="Note on this week" className="w-full" />
          )}
          sessionExtra={s => s.session_id && (
            <NoteButton kind="session" refObj={{ session_id: s.session_id }} count={sessionNotes[`session:${s.session_id}`]}
              onChange={reloadSessions} label="Note on this session" />
          )} />
      </Card>

      <SeasonAttendance swimmerId="me" fetcher={me.attendanceTimeline} own />
      {!embedded && attendance?.overall_total > 0 && (
        <Card title="Attendance">
          <AttendanceStats stats={attendance} title={null} bare />
        </Card>
      )}
    </>
  )
}
