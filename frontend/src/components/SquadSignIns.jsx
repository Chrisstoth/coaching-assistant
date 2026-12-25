import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import LandCoaches from './LandCoaches'
import LinkQr from './LinkQr'

const when = iso => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : null)
const linkFor = code => `${window.location.origin}/me/join#${code}`

const STATUS = {
  none: () => 'No link yet',
  link: r => `Link made ${when(r.created_at)}, not opened`,
  signed_in: r => `Signed in${r.last_seen ? `, last seen ${when(r.last_seen)}` : ''}`,
  locked: () => 'Locked after wrong PINs',
}

export function NewLink({ row, url = linkFor(row.invite) }) {
  const [copied, setCopied] = useState(false)
  const [qr, setQr] = useState(false)
  const copy = () => navigator.clipboard?.writeText(url).then(() => setCopied(true))
  return (
    <li className="space-y-1">
      <p className="text-sm text-pool-100">{row.name}</p>
      <div className="flex gap-2">
        <input readOnly value={url} onFocus={e => e.target.select()}
          className="flex-1 min-w-0 bg-pool-800 border border-pool-600 rounded-md px-2 py-2 text-xs text-pool-200" />
        <button type="button" onClick={copy} className="desk-btn desk-btn--sm px-3">{copied ? 'Copied' : 'Copy'}</button>
        <button type="button" onClick={() => setQr(!qr)} aria-expanded={qr} className="desk-btn desk-btn--sm px-3">{qr ? 'Hide QR' : 'QR'}</button>
      </div>
      {qr && <div className="py-2"><LinkQr url={url} label={`QR code for ${row.name}'s sign-in link`} /></div>}
    </li>
  )
}

/** Sign-ins for the whole over-18s pilot at once: who has one, who hasn't, and links
 * for everyone still without. One-at-a-time changes stay on each swimmer's page. */
export default function SquadSignIns() {
  const [state, setState] = useState(null)
  const [made, setMade] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = () => api.getSquadAccess().then(setState).catch(err => setError(err.message))
  useEffect(() => { load() }, [])

  if (!state) return error ? <p className="text-sm text-red-400">{error}</p> : <p className="text-sm text-pool-400">Loading…</p>

  const make = async (ids, question) => {
    if (!window.confirm(question)) return
    setBusy(true)
    setError('')
    try {
      const res = await api.inviteAllSwimmers(ids)
      setMade(prev => [...res.made, ...prev.filter(p => !res.made.some(m => m.id === p.id))])
      await load()
    } catch (err) { setError(err.message) }
    setBusy(false)
  }

  const rows = state.swimmers
  const without = rows.filter(r => r.eligible && r.status === 'none')
  const count = s => rows.filter(r => r.status === s).length

  return (
    <div className="space-y-4">
      <section className="desk-card p-4 pb-5 space-y-3">
        <div className="flex items-baseline justify-between">
          <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Swimmer sign-ins</p>
          <span className="text-[11px] text-pool-400">Pilot · over-18s · no AI</span>
        </div>
        {!state.pilot_on ? (
          <p className="text-sm text-pool-300">The swimmer side is switched off on the server, so no links can be made. It needs SWIMMER_VIEW_PILOT=on.</p>
        ) : (
          <>
            <p className="text-sm text-pool-200">
              {rows.length} swimmer{rows.length === 1 ? '' : 's'} aged 18 or over: {count('signed_in')} signed in,
              {' '}{count('link')} with a link not opened yet, {without.length} without a link.
            </p>
            {without.length > 0 && (
              <button type="button" disabled={busy} className="desk-btn w-full py-2.5"
                onClick={() => make(null, `Make sign-in links for the ${without.length} swimmer${without.length === 1 ? '' : 's'} without one? Nobody who already has a link is changed.`)}>
                {busy ? 'Making links…' : `Make links for all ${without.length} without one`}
              </button>
            )}
          </>
        )}
        {error && <p className="text-sm text-red-400">{error}</p>}
      </section>

      {made.length > 0 && (
        <section className="desk-card p-4 pb-5 space-y-3">
          <p className="text-sm font-semibold text-pool-100">New links: copy them now</p>
          <p className="text-xs text-pool-300">
            Each link is for that swimmer only. Whoever opens it first chooses the PIN, so give each one to its
            swimmer in person or in a message to them alone, never to a group chat. You won&apos;t see these again
            once you leave this page; a lost one just needs a new link from the swimmer&apos;s page.
          </p>
          <ul className="space-y-3">{made.map(row => <NewLink key={row.id} row={row} />)}</ul>
        </section>
      )}

      <section className="desk-card divide-y divide-pool-700">
        {rows.length === 0 && <p className="p-4 text-sm text-pool-400">No current swimmers are 18 or over by their date of birth.</p>}
        {rows.map(r => (
          <div key={r.id} className="px-4 py-3 flex items-center gap-3">
            <div className="flex-1 min-w-0">
              <Link to={`/swimmers/${r.id}`} className="text-sm text-pool-100 font-medium">{r.name}</Link>
              <span className="text-xs text-pool-400">{r.age != null ? ` · ${r.age}` : ''}</span>
              <p className="text-xs text-pool-300">{STATUS[r.status](r)}{!r.eligible ? ' · not in the pilot now' : ''}</p>
              {r.sharing_waiting.length > 0 && (
                <p className="text-xs text-accent-400">Waiting for you ({r.sharing_waiting.join(', ')}): accept or not on their page</p>
              )}
            </div>
            {state.pilot_on && r.eligible && r.status === 'none' && (
              <button type="button" disabled={busy} className="desk-btn desk-btn--sm px-3 shrink-0"
                onClick={() => make([r.id], `Make a sign-in link for ${r.name}?`)}>Make link</button>
            )}
          </div>
        ))}
      </section>

      {state.pilot_on && <LandCoaches />}

      {state.no_dob.length > 0 && (
        <section className="desk-card p-4 space-y-2">
          <p className="text-sm text-pool-200">
            {state.no_dob.length} current swimmer{state.no_dob.length === 1 ? ' has' : 's have'} no date of birth, so
            {state.no_dob.length === 1 ? ' isn’t' : ' aren’t'} checked for the pilot. Add it on their page if they&apos;re 18 or over.
          </p>
          <p className="text-xs text-pool-400">
            {state.no_dob.map((s, i) => (
              <span key={s.id}>{i ? ', ' : ''}<Link to={`/swimmers/${s.id}`} className="underline">{s.name}</Link></span>
            ))}
          </p>
        </section>
      )}
    </div>
  )
}
