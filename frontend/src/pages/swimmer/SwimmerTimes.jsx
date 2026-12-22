import { useMemo, useState } from 'react'
import SplitBias from '../../components/SplitBias'
import TimesHistory from '../../components/TimesHistory'
import { me } from '../../swimmerApi'
import { dayLabel, formatTime } from '../../swimmerView'
import { NoteButton, useNoteCounts } from './notes'
import { Card, Loading, PageHead, useMine } from './ui'

/** Their own swims only, in the same chart and table the coach uses, then each race
 * with room for their own notes. */
export default function SwimmerTimes() {
  const { data, error } = useMine(() => me.times())
  const [swimNotes, reloadSwims] = useNoteCounts('swim')
  const [meetNotes, reloadMeets] = useNoteCounts('meet')
  const [shown, setShown] = useState(6)
  const meets = useMemo(() => {
    const out = []
    for (const t of data?.times || []) {
      const key = t.meet_id ? `id:${t.meet_id}` : `${t.meet || 'Other swims'}|${(t.date || '').slice(0, 7)}`
      let m = out.find(x => x.key === key)
      if (!m) out.push(m = { key, name: t.meet || 'Other swims', meetId: t.meet_id, date: t.date, swims: [] })
      m.swims.push(t)
      if (t.date && (!m.date || t.date < m.date)) m.date = t.date
    }
    return out
  }, [data])

  if (!data) return <Loading error={error} />
  return (
    <>
      <PageHead kicker="Times" title="My swims">Tap a swim for its splits, and to write how it went.</PageHead>
      {data.times.length
        ? <Card><TimesHistory times={data.times} targetEvents={data.target_events}
            rowAction={t => <NoteButton kind="swim" refObj={{ swim_id: t.id }} count={swimNotes[`swim:${t.id}`]} onChange={reloadSwims} label="Note on this race" />} /></Card>
        : <Card><p className="text-sm text-pool-400">No results yet.</p></Card>}

      {data.times.length > 0 && <SplitBias times={data.times} />}

      {meets.length > 0 && (
        <>
          <p className="px-1 pt-2 text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">Races · your notes</p>
          {meets.slice(0, shown).map(m => (
            <Card key={m.key} title={m.name} aside={m.date ? dayLabel(m.date, { day: 'numeric', month: 'short', year: 'numeric' }) : null}>
              {m.swims.map(t => (
                <div key={t.id} className="flex items-center justify-between gap-3 py-1">
                  <span className="min-w-0 text-sm text-pool-200">
                    <b className="text-pool-100">{t.event_name || t.event}</b>{t.round ? <span className="text-pool-400"> · {t.round}</span> : null}
                    <span className="block tabular-nums text-pool-300">{formatTime(t.time_seconds)}</span>
                  </span>
                  <NoteButton kind="swim" refObj={{ swim_id: t.id }} count={swimNotes[`swim:${t.id}`]} onChange={reloadSwims} />
                </div>
              ))}
              {m.meetId && (
                <div className="pt-1">
                  <NoteButton kind="meet" refObj={{ meet_id: m.meetId }} count={meetNotes[`meet:${m.meetId}`]} onChange={reloadMeets}
                    label="Note on the whole meet" className="w-full" />
                </div>
              )}
            </Card>
          ))}
          {meets.length > shown && (
            <button type="button" onClick={() => setShown(shown + 10)} className="desk-btn w-full">Older races</button>
          )}
        </>
      )}
    </>
  )
}
