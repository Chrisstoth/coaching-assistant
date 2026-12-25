import { useState } from 'react'
import { isPreview, me } from '../../swimmerApi'
import LinkQr from '../../components/LinkQr'
import { Card, useMine } from './ui'

function words(l) {
  if (l.active) return l.signed_in ? 'On. They can see your training.' : "On, but they haven't opened their link yet."
  if (l.needs_parent && !l.parent_at) return 'Waiting for a parent to agree.'
  return 'Waiting for your coach to accept. They can\'t see anything yet.'
}

/** Who sets their land training: the club's land coach, one of their own, or nobody. Theirs to start and stop. */
export default function LandCoachCard() {
  const { data, setData } = useMine(() => me.landCoaches())
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const [link, setLink] = useState(null)
  const [copied, setCopied] = useState(false)
  const [problem, setProblem] = useState('')
  if (!data) return null
  const preview = isPreview()

  const run = async (call, forName) => {
    setProblem('')
    try {
      const r = await call()
      setData(r)
      setCopied(false)
      setLink(r.invite ? { name: forName, url: `${window.location.origin}/land-coach/join#${r.invite}` } : null)
      setAdding(false)
      setName('')
    } catch (err) { setProblem(err.message) }
  }
  const ask = (who, forName) => {
    if (window.confirm(`Let ${forName} see your training? It starts once your coach accepts. You can stop it any time.`)) run(() => me.askLandCoach(who), forName)
  }
  const stop = l => {
    if (window.confirm(`Stop ${l.name}? They can't see anything of yours from now, and sessions they set that you haven't done go.`)) run(() => me.stopLandCoach(l.id))
  }

  return (
    <Card title="Land coach">
      <p className="text-sm text-pool-300">Someone who sets your gym or land training. They can see what helps them plan it, and only for you.</p>
      {data.links.map(l => (
        <div key={l.id} className="space-y-1 border-t border-pool-700 pt-3">
          <div className="flex items-center justify-between gap-3">
            <p className="font-bold text-pool-100">{l.name}{l.kind === 'club' && <span className="font-normal text-pool-400"> · club</span>}</p>
            {!preview && <button type="button" onClick={() => stop(l)} className="desk-btn desk-btn--sm px-3">Stop</button>}
          </div>
          <p className="text-sm text-pool-200">{words(l)}</p>
          {!preview && l.kind === 'personal' && !l.signed_in && link?.name !== l.name && (
            <button type="button" onClick={() => run(() => me.newLandCoachLink(l.id), l.name)} className="text-xs text-pool-400 underline">Lost the link? Make a new one</button>
          )}
        </div>
      ))}
      {link && (
        <div className="space-y-2 border-t border-pool-700 pt-3">
          <p className="text-sm text-pool-200">Give this to {link.name} and nobody else: whoever opens it first chooses the PIN. You won&apos;t see it again.</p>
          <div className="flex gap-2">
            <input readOnly value={link.url} aria-label="Their link" onFocus={e => e.target.select()}
              className="flex-1 min-w-0 bg-pool-800 border border-pool-600 rounded-md px-2 py-2 text-xs text-pool-200" />
            <button type="button" className="desk-btn desk-btn--sm px-3"
              onClick={() => navigator.clipboard?.writeText(link.url).then(() => setCopied(true))}>{copied ? 'Copied' : 'Copy'}</button>
          </div>
          <LinkQr url={link.url} label={`QR code for ${link.name}'s link`} />
        </div>
      )}
      {!preview && data.club.map(c => (
        <button key={c.id} type="button" onClick={() => ask({ land_coach_id: c.id }, c.name)} className="desk-btn w-full">Ask for {c.name} (club)</button>
      ))}
      {!preview && (adding ? (
        <div className="space-y-2">
          <input value={name} onChange={e => setName(e.target.value)} maxLength={60} placeholder="Their name" aria-label="Land coach's name"
            className="w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100" />
          <div className="flex gap-2">
            <button type="button" onClick={() => setAdding(false)} className="desk-btn flex-1">Cancel</button>
            <button type="button" disabled={!name.trim()} onClick={() => ask({ name }, name.trim())} className="desk-btn desk-btn--primary flex-1">Make their link</button>
          </div>
        </div>
      ) : <button type="button" onClick={() => setAdding(true)} className="desk-btn w-full border-dashed">+ Add my own land coach</button>)}
      {problem && <p className="text-sm text-red-400" role="alert">{problem}</p>}
      <details>
        <summary className="cursor-pointer text-xs text-pool-400">What they can and can&apos;t see</summary>
        <ul className="list-disc space-y-1 pl-5 pt-2 text-xs text-pool-300">
          <li>They see: your name and squad, your sessions and attendance, your swim load, your season plan and galas, your goals, and from now on your land training and your energy before and after a swim.</li>
          <li>They don&apos;t see: your notes, trackers, race reviews or goal updates, anything marked &quot;just for me&quot;, or any other swimmer.</li>
          <li>An injury shows only if your coach picks it for them.</li>
          <li>Your coach sees everything they set, and can pause it. There are no messages either way.</li>
        </ul>
      </details>
    </Card>
  )
}
