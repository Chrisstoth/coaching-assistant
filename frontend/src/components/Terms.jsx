import { useState } from 'react'

/** The terms of use, as the server words them (backend/services/terms.py), so what's on the
 * page is always the version being agreed to. The same for swimmers, land coaches and the coach. */
export default function Terms({ sections }) {
  return sections.map(s => (
    <section key={s.title} className="desk-card p-4 pb-5 space-y-2">
      <h2 className="text-[11px] font-bold uppercase tracking-wider text-pool-400">{s.title}</h2>
      <ul className="text-sm text-pool-200 leading-relaxed list-disc pl-5 space-y-1">
        {s.points.map(p => <li key={p}>{p}</li>)}
      </ul>
    </section>
  ))
}

export function AgreeToTerms({ onAgree }) {
  const [ticked, setTicked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const agree = async () => {
    setBusy(true)
    setError('')
    try { await onAgree() } catch (err) { setError(err.message); setBusy(false) }
  }
  return (
    <div className="space-y-3 px-1">
      <label className="flex items-start gap-3 text-sm text-pool-200">
        <input type="checkbox" checked={ticked} onChange={e => setTicked(e.target.checked)} className="mt-0.5 w-5 h-5 shrink-0" />
        I&apos;ve read these terms and I agree to them.
      </label>
      {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
      <button type="button" disabled={!ticked || busy} onClick={agree} className="desk-btn desk-btn--primary w-full">I agree</button>
    </div>
  )
}
