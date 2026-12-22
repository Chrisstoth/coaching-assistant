import { useState } from 'react'
import AttendanceStats from '../../components/AttendanceStats'
import LoadExplorer from '../../components/LoadExplorer'
import { me } from '../../swimmerApi'
import { km } from '../../swimmerView'
import { Card, Chips, Loading, PageHead, useMine } from './ui'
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
      {embedded ? (
        <p className="px-1 pt-2 text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">
          Load · {km(total)} over {weeks} weeks
        </p>
      ) : (
        <PageHead kicker="Load" title={km(total)}>
          {sessions} session{sessions === 1 ? '' : 's'} over {weeks} weeks
        </PageHead>
      )}
      <Chips label="How far back" value={weeks} onChange={setWeeks}
        options={[['4', '4 weeks'], ['8', '8 weeks'], ['12', '12 weeks'], ['26', '26 weeks']]} />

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

      {!embedded && attendance?.overall_total > 0 && (
        <Card title="Attendance">
          <AttendanceStats stats={attendance} title={null} bare />
        </Card>
      )}
    </>
  )
}
