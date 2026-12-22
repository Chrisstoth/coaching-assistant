import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { isPreview, me } from '../../swimmerApi'
import PdfPages from '../../components/PdfPages'
import { buildSessionPrintHtml, DEFAULT_PRESENTATION, normalisePresentation } from '../../sessionPresentation'
import { dayLabel, sheetFor } from '../../swimmerView'
import { Card, Chips, Loading, PageHead, useMine } from './ui'
import { NoteButton, NoteItem, NoteSheet } from './notes'

const norm = text => String(text || '').replace(/\s+/g, ' ').trim().toLowerCase()

/** A sheet row's words, as one line: "3 × 75 as [10-16] @ 1:45". */
const rowText = li => [...li.children].map(c => c.textContent.trim()).filter(Boolean).join(' ') || li.textContent.trim()

const todayIso = () => new Date().toLocaleDateString('en-CA')

/** The squad's sessions as cards, coming up first, then the ones already swum.
 * Opening a card shows the coach's own PDF of it: the same file the coach exports
 * and prints, their group's sheet first. */
export default function SwimmerSessions({ embedded = false }) {
  const [params] = useSearchParams()
  const wantDay = /^\d{4}-\d{2}-\d{2}$/.test(params.get('day') || '') ? params.get('day') : null
  const { data, error, setData } = useMine(() => me.sessionList())
  const { data: style } = useMine(() => me.sheetStyle().catch(() => null))
  const settings = useMemo(() => (style ? normalisePresentation(style) : DEFAULT_PRESENTATION), [style])
  const [open, setOpen] = useState(() => new Set())
  const [loadingMore, setLoadingMore] = useState(false)

  // From Home's "Next session": that day's sessions open to start with
  useEffect(() => {
    if (!data || !wantDay) return
    setOpen(prev => new Set([...prev, ...data.sessions.filter(s => s.date === wantDay).map(s => s.id)]))
  }, [data, wantDay])

  if (!data) return <Loading error={error} />
  const today = data.today || todayIso()
  const ahead = data.sessions.filter(s => s.date >= today).sort((a, b) => (a.date + (a.start_time || '')).localeCompare(b.date + (b.start_time || '')))
  const done = data.sessions.filter(s => s.date < today)
  const flip = id => setOpen(prev => {
    const next = new Set(prev)
    next.has(id) ? next.delete(id) : next.add(id)
    return next
  })
  const older = async () => {
    setLoadingMore(true)
    try {
      const more = await me.sessionList(data.more_before)
      setData({ ...data, sessions: [...data.sessions, ...more.sessions.filter(s => !data.sessions.some(x => x.id === s.id))], more_before: more.more_before })
    } catch { /* the button stays for another try */ }
    setLoadingMore(false)
  }

  return (
    <>
      {embedded
        ? <p className="px-1 text-xs text-pool-400">Tap a session for its plan, as your coach prints it.</p>
        : (
          <PageHead kicker="Sessions" title="Your squad's sessions">
            Tap a session to see the sheet. Sessions appear once your coach marks them ready.
          </PageHead>
        )}
      {ahead.length > 0 && <p className="px-1 pt-1 text-xs font-semibold text-pool-400">Coming up</p>}
      {ahead.map(s => (
        <SessionCard key={s.id} card={s} open={open.has(s.id)} onFlip={() => flip(s.id)} settings={settings} />
      ))}
      {done.length > 0 && <p className="px-1 pt-2 text-xs font-semibold text-pool-400">Already swum</p>}
      {done.map(s => (
        <SessionCard key={s.id} card={s} open={open.has(s.id)} onFlip={() => flip(s.id)} settings={settings} />
      ))}
      {!data.sessions.length && (
        <Card><p className="text-sm text-pool-400">No sessions to show yet. Sessions appear once your coach marks them ready.</p></Card>
      )}
      {data.more_before && (
        <button type="button" onClick={older} disabled={loadingMore} className="desk-btn w-full">
          {loadingMore ? 'Loading…' : 'Older sessions'}
        </button>
      )}
      <p className="px-1 text-xs text-pool-400">You see every group&apos;s session, so everyone knows what&apos;s on: the same plans your coach prints for poolside.</p>
    </>
  )
}

function SessionCard({ card, open, onFlip, settings }) {
  const when = [dayLabel(card.date, { weekday: 'short', day: 'numeric', month: 'short' }),
    card.start_time ? `${card.start_time}${card.end_time ? `–${card.end_time}` : ''}` : null].filter(Boolean).join(' · ')
  return (
    <section className="desk-card p-0 overflow-hidden">
      <button type="button" onClick={onFlip} aria-expanded={open} className="w-full text-left p-4 flex items-start justify-between gap-3">
        <span className="min-w-0">
          <span className="block text-[11px] font-bold uppercase tracking-wider text-pool-400">{when}</span>
          <span className="block text-base font-bold text-pool-100 truncate">
            {card.title || 'Session'}{card.status === 'cancelled' && <span className="text-red-400"> · cancelled</span>}
          </span>
          <span className="block text-xs text-pool-400">
            {[card.my_group && `Your group ${card.my_group}`, card.metres && `${card.metres.toLocaleString('en-GB')} m`,
              card.attended === true && 'you were in', card.attended === false && 'you were out'].filter(Boolean).join(' · ')}
          </span>
        </span>
        <span className="text-pool-400 text-lg leading-none pt-1" aria-hidden="true">{open ? '−' : '+'}</span>
      </button>
      {open && <SessionBody card={card} settings={settings} />}
    </section>
  )
}

/** An open card: the coach's own PDF for the session (their group's, as the coach
 * exports it for each group, or the whole session), drawn in the card. A session
 * with no written plan falls back to the app's sheet. */
function SessionBody({ card, settings }) {
  const [payload, setPayload] = useState(null)
  const [noPdf, setNoPdf] = useState(false)
  const [group, setGroup] = useState(null)
  const [file, setFile] = useState(null)
  const [sheet, setSheet] = useState(null)
  const [failed, setFailed] = useState('')
  const [notes, setNotes] = useState([])
  const [opening, setOpening] = useState(false)

  useEffect(() => {
    me.sessionPdf(card.id).then(p => { setPayload(p); setGroup(p.my_group_id || '') }).catch(() => setNoPdf(true))
  }, [card.id])
  useEffect(() => {
    if (!noPdf || sheet) return
    me.session(card.id).then(setSheet).catch(e => setFailed(e.message))
  }, [noPdf, sheet, card.id])
  useEffect(() => {
    if (!payload || group == null) return undefined
    let gone = false
    setFile(null)
    import('../../notation/sessionPdf.js')
      .then(m => m.sessionPdf(payload, group || null))
      .then(f => { if (!gone) setFile(f) })
      .catch(() => { if (!gone) setNoPdf(true) })
    return () => { gone = true }
  }, [payload, group])

  const loadNotes = useCallback(() => me.notes({ session: card.id }).then(r => setNotes(r.notes)).catch(() => {}), [card.id])
  useEffect(() => { loadNotes() }, [loadNotes])
  const sessionNotes = notes.filter(n => n.kind === 'session')

  const groups = payload?.session?.groups || []
  const openPdf = async () => {
    setOpening(true)
    try {
      const { openSessionPdf } = await import('../../notation/sessionPdf.js')
      await openSessionPdf(payload, group || null)
    } catch { /* the PDF is on the card anyway */ }
    setOpening(false)
  }

  return (
    <div className="px-3 pb-4 space-y-2">
      {!noPdf && !file && <Loading>Opening the session plan…</Loading>}
      {!noPdf && groups.length > 1 && (
        <Chips label="Which sheet" value={group ?? ''} onChange={setGroup}
          options={[...groups.map(g => [g.id, g.id === payload.my_group_id ? `${g.name || 'Group'} · mine` : g.name || 'Group']), ['', 'All groups']]} />
      )}
      {!noPdf && file && <PdfPages blob={file.blob} label={`Session plan ${card.title || ''}`} onFailed={() => setNoPdf(true)} />}
      {noPdf && !sheet && <Loading error={failed}>Opening the sheet…</Loading>}
      {noPdf && sheet && <SessionSheet session={sheet} settings={settings} onlyGroup={sheet.my_group} notes={notes} onNotes={loadNotes} />}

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
        <NoteButton kind="session" refObj={{ session_id: card.id }} count={sessionNotes.length} onChange={loadNotes}
          label="Note on the session" className="flex-1" />
        {payload && !noPdf && (
          <button type="button" onClick={openPdf} disabled={opening} className="desk-btn flex-1">
            {opening ? 'Opening…' : 'Open the PDF'}
          </button>
        )}
      </div>
    </div>
  )
}

/** The app's own sheet, for a session with no written plan to make the PDF from.
 * Tapping a line opens its notes. */
function SessionSheet({ session, settings, onlyGroup, notes, onNotes }) {
  const frame = useRef(null)
  const [height, setHeight] = useState(600)
  const [line, setLine] = useState(null)
  const shown = useMemo(() => sheetFor(session, onlyGroup), [session, onlyGroup])
  const html = useMemo(
    () => buildSessionPrintHtml({ session: shown, settings, autoPrint: false })
      .replace('</head>', '<style>.screen-actions{display:none}body{width:auto;min-height:0;margin:0;padding:12px}'
        + '.set-row.tap{cursor:pointer}.set-row.tap:active{background:#e8eefc}.set-row.has-note{background:#fff3e0}</style></head>'),
    [shown, settings],
  )
  useEffect(() => { setHeight(600) }, [html])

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

  return (
    <section className="space-y-2">
      <iframe ref={frame} title={`Session sheet ${session.title || ''}`} srcDoc={html} onLoad={fit}
        className="w-full bg-white border border-pool-700" style={{ height }} />
      {!isPreview() && <p className="px-1 text-xs text-pool-400">Tap any line on the sheet to write a note on it.</p>}
      {line && (
        <NoteSheet kind="line" refObj={{ session_id: session.id, text: line }} onClose={() => setLine(null)} onChange={onNotes} />
      )}
    </section>
  )
}
