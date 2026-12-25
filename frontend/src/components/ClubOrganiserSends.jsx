import { useEffect, useState } from 'react'
import { api } from '../api'
import { sendWords } from '../clubOrganiserLogin'

const dot = { sent: 'bg-green-500', partial: 'bg-amber-400', failed: 'bg-red-400', needs_login: 'bg-red-400',
  skipped: 'bg-pool-500', queued: 'bg-teal-400', sending: 'bg-teal-400' }

// What happened to each register sent to Club Organiser, with a button to send one again.
export default function ClubOrganiserSends({ connected }) {
  const [sends, setSends] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(null)

  const load = async () => {
    try {
      setSends(await api.getClubOrganiserSends())
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => { load() }, [connected])

  const again = async (sessionId) => {
    setBusy(sessionId)
    setError('')
    try {
      await api.retryClubOrganiserSend(sessionId)
      await load()
    } catch (e) {
      setError(e.message)
    }
    setBusy(null)
  }

  if (!sends || sends.length === 0) {
    return sends ? (
      <section className="space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500 pl-1">Registers sent</h2>
        <p className="text-xs text-pool-500 pl-1">Nothing has been sent yet. Save a register and it appears here.</p>
      </section>
    ) : null
  }

  return (
    <section className="space-y-2">
      <div className="flex items-center">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500 pl-1 flex-1">Registers sent</h2>
        <button type="button" onClick={load} className="text-xs text-pool-400">Refresh</button>
      </div>
      <ol className="bg-pool-800 border border-pool-700 rounded-xl divide-y divide-pool-700">
        {sends.map(send => {
          const words = sendWords(send)
          return (
            <li key={send.session_id} className="p-3 space-y-1">
              <div className="flex items-start gap-3">
                <span className={`mt-1.5 w-2.5 h-2.5 shrink-0 ${dot[send.status] || 'bg-pool-500'}`} aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-pool-100">{send.session_title || 'Session'} <span className="text-pool-500">· {send.session_date}</span></p>
                  <p className="text-xs text-pool-400 leading-relaxed">{words.text}</p>
                </div>
                {connected && send.status !== 'queued' && send.status !== 'sending' && (
                  <button type="button" onClick={() => again(send.session_id)} disabled={busy === send.session_id}
                    className="text-xs text-accent-400 disabled:opacity-50 shrink-0">
                    {busy === send.session_id ? 'Queuing…' : 'Send again'}
                  </button>
                )}
              </div>
              {send.failed?.length > 0 && (
                <p className="text-xs text-amber-300 pl-5">
                  Not sent: {send.failed.map(f => `${f.swimmer_name} (${f.reason})`).join(', ')}
                </p>
              )}
              {send.unpaired_names?.length > 0 && (
                <p className="text-xs text-pool-400 pl-5">Not paired with Club Organiser: {send.unpaired_names.join(', ')}</p>
              )}
            </li>
          )
        })}
      </ol>
      {error && <p className="text-xs text-red-300">{error}</p>}
    </section>
  )
}
