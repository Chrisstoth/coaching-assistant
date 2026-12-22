import { useCallback, useEffect, useState } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'

export function Card({ title, aside, tone, children, className = '' }) {
  return (
    <section className={`desk-card p-4 pb-5 space-y-2 ${className}`} data-tone={tone}>
      {(title || aside) && (
        <div className="flex items-baseline justify-between gap-3">
          {title && <p className="text-[11px] font-bold uppercase tracking-wider text-pool-400">{title}</p>}
          {aside && <span className="text-xs text-pool-400">{aside}</span>}
        </div>
      )}
      {children}
    </section>
  )
}

export function PageHead({ kicker, title, children }) {
  return (
    <header className="px-1 space-y-0.5">
      {kicker && <p className="text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">{kicker}</p>}
      <h1 className="text-2xl font-extrabold text-pool-100">{title}</h1>
      {children && <p className="text-sm text-pool-400">{children}</p>}
    </header>
  )
}

/** Raise it at a session: this app carries no messages either way. */
export function TalkToYourCoach({ children }) {
  return (
    <Card title="Talk to your coach" tone="now">
      <p className="font-bold text-pool-100">{children || 'Something on your mind? Raise it at your next session.'}</p>
      <p className="text-sm text-pool-300 leading-relaxed">
        This app doesn&apos;t carry messages. Your coach can&apos;t message you here and you can&apos;t message them.
        Talk face to face, poolside.
      </p>
    </Card>
  )
}

/** Loads a screen's data; sends the swimmer to sign in or to the rules when the server says so. */
export function useMine(load, deps = []) {
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const run = useCallback(() => {
    setError('')
    return load().then(setData).catch(err => {
      if (err.status === 401) navigate('/me/sign-in', { replace: true })
      else if (err.status === 403 && err.message === 'rules') navigate('/me/rules', { replace: true })
      else setError(err.message)
    })
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { run() }, [run])
  return { data, error, reload: run, setData }
}

export function Loading({ error, children = 'Loading…' }) {
  return <p className={`px-1 text-sm ${error ? 'text-red-400' : 'text-pool-400'}`}>{error || children}</p>
}

export function Chips({ options, value, onChange, label }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map(([key, text]) => (
        <button key={key} type="button" onClick={() => onChange(key)} aria-pressed={value === key}
          className={`desk-btn desk-btn--sm px-3 ${value === key ? 'desk-btn--primary' : ''}`}>
          {text}
        </button>
      ))}
    </div>
  )
}

/** A row of sub-pages under one bottom tab: Sessions · Analysis · Goals. */
export function SubTabs({ tabs }) {
  return (
    <nav className="flex gap-1 border-b border-pool-700" aria-label="Pages">
      {tabs.map(([to, label, end]) => (
        <NavLink key={to} to={to} end={end}
          className={({ isActive }) => `flex-1 py-2.5 text-center text-sm font-semibold border-b-[3px] -mb-px ${isActive ? 'text-pool-100 border-accent-500' : 'text-pool-400 border-transparent'}`}>
          {label}
        </NavLink>
      ))}
    </nav>
  )
}

/** A rating out of 5 to one decimal: drag the arrow. Nothing is set until they touch it
 * (value null), so a rating left alone isn't saved as a 3. */
export function RatingSlider({ label, hint, value, onChange, disabled = false }) {
  const set = value != null
  return (
    <div className={disabled ? 'opacity-60' : ''}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-sm font-semibold text-pool-100">{label}</span>
        <span className="flex items-baseline gap-2">
          <span className={`text-base font-extrabold tabular-nums ${set ? 'text-accent-400' : 'text-pool-500'}`}>{set ? value.toFixed(1) : '–'}</span>
          {set && !disabled && (
            <button type="button" onClick={() => onChange(null)} className="text-xs text-pool-400 underline" aria-label={`Clear ${label}`}>clear</button>
          )}
        </span>
      </div>
      <input type="range" min="1" max="5" step="0.1" value={set ? value : 3} disabled={disabled} aria-label={label}
        className={`rate-range ${set ? '' : 'is-unset'}`}
        onPointerDown={() => { if (!set) onChange(3) }}
        onChange={e => onChange(Math.round(Number(e.target.value) * 10) / 10)} />
      <div className="flex justify-between text-[10px] text-pool-500 -mt-1">
        {[1, 2, 3, 4, 5].map(n => <span key={n} className="w-3 text-center">{n}</span>)}
      </div>
      {hint && <p className="text-[11px] text-pool-500">{hint}</p>}
    </div>
  )
}
