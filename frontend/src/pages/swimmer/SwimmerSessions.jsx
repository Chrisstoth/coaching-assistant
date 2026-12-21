import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { me } from '../../swimmerApi'
import { buildSessionPrintHtml, DEFAULT_PRESENTATION, normalisePresentation, openSessionPrint } from '../../sessionPresentation'
import { dayLabel, sheetFor } from '../../swimmerView'
import { Card, Chips, Loading, PageHead, useMine } from './ui'

const todayIso = () => new Date().toLocaleDateString('en-CA')

/** The coach's own session sheet, read-only. The server has already taken out the
 * coach's intent, notes and anything said about named swimmers. */
export default function SwimmerSessions() {
  const [params] = useSearchParams()
  const [day, setDay] = useState(() => (/^\d{4}-\d{2}-\d{2}$/.test(params.get('day') || '') ? params.get('day') : todayIso()))
  const { data, error } = useMine(() => me.sessions(day), [day])
  const { data: style } = useMine(() => me.sheetStyle().catch(() => null))
  const settings = useMemo(() => (style ? normalisePresentation(style) : DEFAULT_PRESENTATION), [style])
  const [which, setWhich] = useState('mine')

  if (!data) return <Loading error={error} />
  const days = data.days
  const before = [...days].reverse().find(d => d < day)
  const after = days.find(d => d > day)

  return (
    <>
      <PageHead kicker="Sessions" title={dayLabel(day, { weekday: 'long', day: 'numeric', month: 'long' })} />
      <div className="flex gap-2">
        <button type="button" disabled={!before} onClick={() => setDay(before)} className="desk-btn w-14" aria-label="Earlier session">‹</button>
        <button type="button" onClick={() => setDay(todayIso())} className="desk-btn flex-1">Today</button>
        <button type="button" disabled={!after} onClick={() => setDay(after)} className="desk-btn w-14" aria-label="Later session">›</button>
      </div>
      {data.sessions.length > 0 && (
        <Chips label="Groups" value={which} onChange={setWhich} options={[['mine', 'My group'], ['all', "All of today's groups"]]} />
      )}
      {data.sessions.length === 0 && (
        <Card><p className="text-sm text-pool-400">No sessions to show this day. Sessions appear once your coach marks them ready.</p></Card>
      )}
      {data.sessions.map(s => (
        <SessionSheet key={s.id} session={s} settings={settings} onlyGroup={which === 'mine' ? s.my_group : null} />
      ))}
      <p className="px-1 text-xs text-pool-400">You see every group&apos;s session for the day, so everyone knows what&apos;s on. The coach&apos;s own notes and notes about other swimmers are left off.</p>
    </>
  )
}

function SessionSheet({ session, settings, onlyGroup }) {
  const frame = useRef(null)
  const [height, setHeight] = useState(600)
  const shown = useMemo(() => sheetFor(session, onlyGroup), [session, onlyGroup])
  const html = useMemo(
    () => buildSessionPrintHtml({ session: shown, settings, autoPrint: false })
      .replace('</head>', '<style>.screen-actions{display:none}body{width:auto;min-height:0;margin:0;padding:12px}</style></head>'),
    [shown, settings],
  )
  useEffect(() => { setHeight(600) }, [html])

  const fit = () => {
    const measure = () => {
      const doc = frame.current?.contentDocument
      if (doc?.body) setHeight(doc.body.scrollHeight + 8)
    }
    measure()
    setTimeout(measure, 400)   // again once the sheet's fonts are in
  }

  return (
    <section className="space-y-2">
      <div className="flex items-baseline justify-between px-1">
        <p className="text-sm font-bold text-pool-100">
          {session.start_time || ''}{session.end_time ? `–${session.end_time}` : ''} {session.title || 'Session'}
          {session.status === 'cancelled' && <span className="text-red-400"> · cancelled</span>}
        </p>
        <span className="text-xs text-pool-400">
          {session.my_group ? `You: group ${session.my_group}` : ''}{session.attended ? ' · you were in' : ''}
        </span>
      </div>
      <iframe ref={frame} title={`Session sheet ${session.title || ''}`} srcDoc={html} onLoad={fit}
        className="w-full bg-white border border-pool-700" style={{ height }} />
      <button type="button" onClick={() => openSessionPrint({ session: shown, settings, autoPrint: true })} className="desk-btn w-full">
        Open as PDF
      </button>
    </section>
  )
}
