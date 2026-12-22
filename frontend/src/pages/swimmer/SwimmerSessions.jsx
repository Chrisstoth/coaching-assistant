import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { isPreview, me } from '../../swimmerApi'
import { buildSessionPrintHtml, DEFAULT_PRESENTATION, normalisePresentation, openSessionPrint } from '../../sessionPresentation'
import { dayLabel, sheetFor } from '../../swimmerView'
import { Card, Chips, Loading, PageHead, useMine } from './ui'
import { NoteButton, NoteItem, NoteSheet } from './notes'

const norm = text => String(text || '').replace(/\s+/g, ' ').trim().toLowerCase()

/** A sheet row's words, as one line: "3 × 75 as [10-16] @ 1:45". */
const rowText = li => [...li.children].map(c => c.textContent.trim()).filter(Boolean).join(' ') || li.textContent.trim()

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
      {data.sessions.length > 0 && !isPreview() && (
        <p className="px-1 text-xs text-pool-400">Tap any line on the sheet to write a note on it.</p>
      )}
      <p className="px-1 text-xs text-pool-400">You see every group&apos;s session for the day, so everyone knows what&apos;s on. The coach&apos;s own notes and notes about other swimmers are left off.</p>
    </>
  )
}

function SessionSheet({ session, settings, onlyGroup }) {
  const frame = useRef(null)
  const [height, setHeight] = useState(600)
  const [notes, setNotes] = useState([])
  const [line, setLine] = useState(null)
  const shown = useMemo(() => sheetFor(session, onlyGroup), [session, onlyGroup])
  const html = useMemo(
    () => buildSessionPrintHtml({ session: shown, settings, autoPrint: false })
      .replace('</head>', '<style>.screen-actions{display:none}body{width:auto;min-height:0;margin:0;padding:12px}'
        + '.set-row.tap{cursor:pointer}.set-row.tap:active{background:#e8eefc}.set-row.has-note{background:#fff3e0}</style></head>'),
    [shown, settings],
  )
  useEffect(() => { setHeight(600) }, [html])

  const loadNotes = useCallback(() => me.notes({ session: session.id }).then(r => setNotes(r.notes)).catch(() => {}), [session.id])
  useEffect(() => { loadNotes() }, [loadNotes])

  // Lines with notes are tinted; tapping a line opens its notes
  const noted = useMemo(() => new Set(notes.filter(n => n.kind === 'line').map(n => norm(n.label))), [notes])
  const wire = useCallback(() => {
    const doc = frame.current?.contentDocument
    if (!doc) return
    doc.querySelectorAll('li.set-row:not(.is-columns)').forEach(li => {
      const text = rowText(li)
      if (!text || li.classList.contains('empty')) return
      li.classList.add('tap')
      li.classList.toggle('has-note', noted.has(norm(text)))
      li.onclick = () => setLine(text)
    })
  }, [noted])
  useEffect(() => { wire() }, [wire])

  const fit = () => {
    const measure = () => {
      const doc = frame.current?.contentDocument
      if (doc?.body) setHeight(doc.body.scrollHeight + 8)
    }
    measure()
    wire()
    setTimeout(measure, 400)   // again once the sheet's fonts are in
  }
  const sessionNotes = notes.filter(n => n.kind === 'session')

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
      {notes.length > 0 && (
        <Card title="Your notes on this session" aside={`${notes.length}`}>
          {notes.map(n => (
            <div key={n.id}>
              {n.kind === 'line' && <p className="pt-1 text-xs font-semibold text-pool-300">{n.label}</p>}
              <NoteItem note={n} onDeleted={loadNotes} />
            </div>
          ))}
        </Card>
      )}
      <div className="flex gap-2">
        <NoteButton kind="session" refObj={{ session_id: session.id }} count={sessionNotes.length} onChange={loadNotes}
          label="Note on the session" className="flex-1" />
        <button type="button" onClick={() => openSessionPrint({ session: shown, settings, autoPrint: true })} className="desk-btn flex-1">
          Open as PDF
        </button>
      </div>
      {line && (
        <NoteSheet kind="line" refObj={{ session_id: session.id, text: line }} onClose={() => setLine(null)} onChange={loadNotes} />
      )}
    </section>
  )
}
