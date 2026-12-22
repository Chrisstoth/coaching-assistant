import { useMemo, useState } from 'react'
import { me } from '../../swimmerApi'
import { LOAD_ZONES, dayBars, dayLabel, km } from '../../swimmerView'
import { Card, Chips, Loading, PageHead, useMine } from './ui'
import { NoteButton, useNoteCounts } from './notes'

const HEIGHT = 170

function Stack({ part, scale, label }) {
  return (
    <span className="flex-1 min-w-0 flex flex-col justify-end" aria-label={label} title={label}>
      {LOAD_ZONES.map(([k, , colour]) => part.zones[k] > 0 && (
        <span key={k} className="block w-full" style={{ height: `${(part.zones[k] / scale) * HEIGHT}px`, background: colour }} />
      ))}
    </span>
  )
}

export default function SwimmerLoadPage() {
  const [weeks, setWeeks] = useState('2')
  const [split, setSplit] = useState(true)
  const { data, error } = useMine(() => me.load(Number(weeks)), [weeks])
  const days = useMemo(() => dayBars(data?.weeks), [data])
  const [picked, setPicked] = useState(null)
  const [dayNotes, reloadDays] = useNoteCounts('day')

  if (!data) return <Loading error={error} />
  const total = data.weeks.reduce((sum, w) => sum + (w.metres || 0), 0)
  const scale = Math.max(1000, ...days.map(d => (split ? Math.max(d.am.metres, d.pm.metres) : d.metres)))
  const day = days.find(d => d.date === picked) || [...days].reverse().find(d => d.metres) || days[days.length - 1]
  const narrow = days.length > 14

  return (
    <>
      <PageHead kicker="Load" title={km(total)}>
        {(n => `${n} session${n === 1 ? '' : 's'}`)(data.weeks.reduce((n, w) => n + w.sessions, 0))} {weeks === '1' ? 'this week' : `over ${weeks} weeks`}
      </PageHead>
      <Chips label="How far back" value={weeks} onChange={v => { setWeeks(v); setPicked(null) }}
        options={[['1', 'This week'], ['2', '2 weeks'], ['4', '4 weeks'], ['8', '8 weeks']]} />

      <Card title="Per day" aside={
        <button type="button" onClick={() => setSplit(!split)} className="underline">{split ? 'Show whole days' : 'Split AM / PM'}</button>
      }>
        <div className="flex items-end gap-[3px]" style={{ height: HEIGHT }}>
          {days.map(d => (
            <button key={d.date} type="button" onClick={() => setPicked(d.date)} aria-label={`${dayLabel(d.date)}: ${km(d.metres)}`}
              className={`flex-1 min-w-0 h-full flex items-end gap-px ${d.date === day?.date ? 'bg-pool-700/60' : ''}`}>
              {split ? (
                <>
                  <Stack part={d.am} scale={scale} label="AM" />
                  <Stack part={d.pm} scale={scale} label="PM" />
                </>
              ) : (
                <Stack part={{ zones: Object.fromEntries(LOAD_ZONES.map(([k]) => [k, d.am.zones[k] + d.pm.zones[k]])) }} scale={scale} label="Day" />
              )}
            </button>
          ))}
        </div>
        {!narrow && (
          <div className="flex gap-[3px] text-[10px] text-pool-400 text-center">
            {days.map(d => <span key={d.date} className="flex-1">{dayLabel(d.date, { weekday: 'narrow' })}</span>)}
          </div>
        )}
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-pool-300 pt-1">
          {LOAD_ZONES.slice(0, 5).map(([k, label, colour]) => (
            <span key={k} className="inline-flex items-center gap-1.5"><span className="lw-mark" style={{ '--mark': colour }} />{label}</span>
          ))}
          {split && <span className="text-pool-400">· left bar AM, right bar PM</span>}
        </div>
      </Card>

      {day && (
        <Card title={dayLabel(day.date, { weekday: 'long', day: 'numeric', month: 'short' })} aside={km(day.metres)}>
          {['am', 'pm'].map(part => day[part].sessions > 0 && (
            <div key={part} className="text-sm text-pool-200">
              <p className="font-bold">{part.toUpperCase()} · {km(day[part].metres)} <span className="font-normal text-pool-400">{day[part].titles.join(', ')}</span></p>
              <p className="text-xs text-pool-400">
                {LOAD_ZONES.filter(([k]) => day[part].zones[k]).map(([k, label]) => `${label} ${day[part].zones[k].toLocaleString('en-GB')} m`).join(' · ')}
              </p>
            </div>
          ))}
          {!day.metres && <p className="text-sm text-pool-400">Nothing swum this day.</p>}
          <div className="pt-1">
            <NoteButton kind="day" refObj={{ date: day.date }} count={dayNotes[`day:${day.date}`]} onChange={reloadDays}
              label="Note on this day" className="w-full" />
          </div>
        </Card>
      )}
    </>
  )
}
