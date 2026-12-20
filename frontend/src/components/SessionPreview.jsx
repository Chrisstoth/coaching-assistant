import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'

// A session on a staff card, read through over the chat: the sets as they read
// poolside, the PDF, and the tick. Nothing is saved until "Write it in".
export default function SessionPreview({ noteId, status, busy, onApprove, onClose }) {
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [making, setMaking] = useState(false)

  // Fetched again once it is written in, so the DRAFT mark goes.
  useEffect(() => {
    let live = true
    api.getSessionCardPreview(noteId)
      .then(found => { if (live) setData(found) })
      .catch(e => { if (live) setError(e.message) })
    return () => { live = false }
  }, [noteId, status])

  const download = async () => {
    setMaking(true)
    try {
      const { openSessionPdf } = await import('../notation/sessionPdf.js')
      await openSessionPdf(data)
    } catch (e) {
      alert(`Could not make the PDF: ${e.message}`)
    }
    setMaking(false)
  }

  const sheet = data?.sheet
  return createPortal(
    <div className="fixed inset-0 z-[70] flex items-end justify-center" role="dialog" aria-modal="true" aria-label="Session preview">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-black/70 cursor-default" onClick={onClose} />
      <div className="relative w-full max-w-lg h-[92dvh] bg-pool-800 border-t border-pool-600 rounded-t-2xl flex flex-col safe-bottom">
        <div className="flex items-start gap-3 px-4 pt-4 pb-3 border-b border-pool-700">
          <div className="flex-1 min-w-0">
            <h2 className="text-base font-semibold text-pool-100">{sheet?.title || 'Session'}</h2>
            {data && <p className="text-xs text-pool-400">{[data.squad, data.session?.slot].filter(Boolean).join(' · ')}</p>}
            {data?.draft && <p className="text-xs font-semibold text-amber-400 mt-0.5">Draft · not saved yet</p>}
          </div>
          <button type="button" onClick={onClose} className="text-sm text-accent-300 px-2 py-1">Close</button>
        </div>

        <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-3 space-y-4">
          {!data && !error && <p className="text-sm text-pool-500">Opening the session…</p>}
          {error && <p className="text-sm text-red-300">Could not open it: {error}</p>}
          {sheet?.aims.map(aim => <p key={aim} className="text-sm text-pool-300">Aim: {aim}</p>)}
          {sheet?.blocks.map((block, i) => (
            <section key={i}>
              <div className="flex items-baseline gap-2 border-b border-pool-700 pb-1 mb-1.5">
                <h3 className="text-sm font-bold uppercase text-pool-100">{block.name}</h3>
                {block.groups && <span className="text-xs text-accent-300">{block.groups}</span>}
                <span className="ml-auto text-xs text-pool-400 whitespace-nowrap">
                  {block.metres && `${block.metres} m`}{block.time && ` · ${block.time}`}
                </span>
              </div>
              {block.lines.map((line, j) => (
                <p key={j} className="text-base leading-7 text-pool-200 whitespace-pre-wrap">{line}</p>
              ))}
            </section>
          ))}
          {sheet && (
            <div className="border-t border-pool-700 pt-2">
              {sheet.totals.map(t => (
                <p key={t.group} className="text-sm font-semibold text-pool-100">{t.group}: {t.metres} m · {t.time}</p>
              ))}
            </div>
          )}
        </div>

        <div className="flex gap-2 px-4 py-3 border-t border-pool-700">
          <button type="button" onClick={download} disabled={!data || making}
            className="flex-1 py-2.5 text-sm font-semibold rounded-xl bg-pool-700 border border-pool-600 disabled:opacity-40">
            {making ? 'Making…' : data?.draft ? 'Draft PDF' : 'Download PDF'}
          </button>
          {status === 'proposed' ? (
            <button type="button" onClick={onApprove} disabled={!data || busy}
              className="flex-1 py-2.5 text-sm font-semibold rounded-xl bg-accent-600 text-on-accent disabled:opacity-40">
              {busy ? 'Writing…' : 'Write it in'}
            </button>
          ) : (
            <button type="button" onClick={() => navigate(`/builder/${data.id}`)} disabled={!data}
              className="flex-1 py-2.5 text-sm font-semibold rounded-xl bg-accent-600 text-on-accent disabled:opacity-40">
              Edit in Builder
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  )
}
