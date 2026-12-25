// The land coach's side (docs/design/swimmer-view.md, Land coaches). Mounted on its own
// from main.jsx for any /land-coach address. They see the swimmers who asked for them,
// and set land training. There is nowhere to send a message.
import { useEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { getInvite, getNewInvite, getToken, land, setNewInvite, signIn, signOut, takeInvite } from '../../landCoachApi'
import { dayLabel } from '../../swimmerView'
import Terms, { AgreeToTerms } from '../../components/Terms'
import { ClubBrandProvider, ClubMark, useClubBrand } from '../swimmer/ClubBrand'
import { Card, Loading, PageHead } from '../swimmer/ui'
import { SwimmerGoalsPage, SwimmerLandPage, SwimmerSeasonPage, SwimmerWeekPage } from './LandCoachSwimmer'
import SetSessionPage from './SetSessionPage'
import SwimSheetPage from './SwimSheetPage'
import useLand from './useLand'

const FROM = { brand: land.brand, brandFor: land.brandFor, token: getToken, invite: getInvite }

export default function LandCoachApp() {
  return (
    <ClubBrandProvider from={FROM}>
      <div className="min-h-screen max-w-lg mx-auto flex flex-col">
        <Routes>
          <Route path="/land-coach/join" element={<Join />} />
          <Route path="/land-coach/sign-in" element={<SignIn />} />
          <Route path="/land-coach/*" element={<Signed><Shell /></Signed>} />
        </Routes>
      </div>
    </ClubBrandProvider>
  )
}

function Signed({ children }) {
  return getToken() ? children : <Navigate to="/land-coach/sign-in" replace />
}

function Centre({ children }) {
  const { club_name: club } = useClubBrand()
  return (
    <div className="flex-1 flex flex-col justify-center gap-8 px-6 py-10">
      <div className="flex flex-col items-center gap-2">
        <ClubMark />
        <p className="text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">{club ? `${club} · Land coach` : 'Land coach'}</p>
      </div>
      {children}
    </div>
  )
}

/** A link ends #<invite>. Someone already signed in can add the swimmer to the sign-in they have. */
function Join() {
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const hash = window.location.hash.slice(1)
  if (hash) {
    if (getToken() && hash !== getInvite()) setNewInvite(hash)
    else if (!getToken()) takeInvite(hash)
    window.history.replaceState(null, '', '/land-coach/join')
  }
  const invite = getNewInvite()
  if (!getToken()) return <Navigate to="/land-coach/sign-in" replace />
  if (!invite) return <Navigate to="/land-coach" replace />

  const instead = () => { takeInvite(invite); navigate('/land-coach/sign-in', { replace: true }) }
  const add = async () => {
    try {
      await land.join(invite)
      setNewInvite(null)
      navigate('/land-coach', { replace: true })
    } catch (err) {
      if (err.status === 403) navigate('/land-coach/terms')
      else if (err.status === 401) instead()
      else setError(err.message)
    }
  }
  return (
    <Centre>
      <Card title="Another link">
        <p className="text-sm text-pool-200">You&apos;re already signed in on this phone. Add this swimmer to the sign-in you have?</p>
        {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
        <button type="button" onClick={add} className="desk-btn desk-btn--primary w-full">Add to my sign-in</button>
        <button type="button" onClick={instead} className="desk-btn w-full">Sign in with the new link instead</button>
        <button type="button" onClick={() => { setNewInvite(null); navigate('/land-coach', { replace: true }) }} className="desk-btn w-full">Not now</button>
      </Card>
    </Centre>
  )
}

function SignIn() {
  const navigate = useNavigate()
  const [pin, setPin] = useState('')
  const [again, setAgain] = useState('')
  const [firstTime, setFirstTime] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (!getInvite()) {
    return (
      <Centre>
        <Card title="Land coach sign-in">
          <p className="text-sm text-pool-200">Open the link you were given on this phone first. It comes from the swimmer, or from the club&apos;s coach.</p>
        </Card>
      </Centre>
    )
  }
  const submit = async e => {
    e.preventDefault()
    if (firstTime && pin !== again) { setError("Those two PINs don't match."); return }
    setBusy(true)
    setError('')
    try {
      await signIn(pin, firstTime ? again : null)
      navigate('/land-coach', { replace: true })
      return
    } catch (err) {
      if (err.status === 409 && err.message === 'new-pin') setFirstTime(true)
      else setError(err.message)
    }
    setBusy(false)
  }
  const box = 'w-full bg-pool-800 border border-pool-600 rounded-md px-4 py-3 text-center text-xl tracking-[0.5em] text-pool-100 placeholder:text-sm placeholder:tracking-normal focus:border-accent-500 focus:outline-none'
  return (
    <Centre>
      <form onSubmit={submit} className="space-y-3">
        <p className="text-center text-sm text-pool-300">
          {firstTime ? 'Choose a PIN of 4 to 6 numbers. Keep it to yourself.' : 'Enter your PIN. First time here? Choose one now.'}
        </p>
        <input inputMode="numeric" autoComplete={firstTime ? 'new-password' : 'current-password'} type="password" maxLength={6} value={pin}
          onChange={e => setPin(e.target.value.replace(/\D/g, ''))} aria-label="PIN" autoFocus className={box} />
        {firstTime && (
          <input inputMode="numeric" type="password" maxLength={6} value={again} aria-label="PIN again" placeholder="Same PIN again"
            onChange={e => setAgain(e.target.value.replace(/\D/g, ''))} className={box} />
        )}
        {error && <p className="text-center text-sm text-red-400" role="alert">{error}</p>}
        <button type="submit" disabled={busy || pin.length < 4} className="desk-btn desk-btn--primary w-full">{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </Centre>
  )
}

function Shell() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return (
    <>
      <header className="mb-2 flex h-14 items-center justify-between gap-3 bg-pool-800 px-4 shadow-[inset_0_-3px_0_rgb(var(--accent-500))]">
        <Link to="/land-coach" aria-label="My swimmers" className="flex h-full min-w-0 items-center"><ClubMark /></Link>
        <span className="flex shrink-0 items-center gap-3 text-xs whitespace-nowrap">
          <Link to="/land-coach/terms" className="inline-flex items-center text-pool-400 underline">Terms</Link>
          <button type="button" onClick={() => { signOut(); navigate('/land-coach/sign-in', { replace: true }) }} className="inline-flex items-center text-pool-400 underline">Sign out</button>
        </span>
      </header>
      <main className="flex-1 space-y-4 px-4 pb-10 pt-2">
        <Routes>
          <Route index element={<Swimmers />} />
          <Route path="terms" element={<TermsPage />} />
          <Route path="s/:id" element={<SwimmerWeekPage />} />
          <Route path="s/:id/land" element={<SwimmerLandPage />} />
          <Route path="s/:id/season" element={<SwimmerSeasonPage />} />
          <Route path="s/:id/goals" element={<SwimmerGoalsPage />} />
          <Route path="s/:id/swim/:swimId" element={<SwimSheetPage />} />
          <Route path="s/:id/set" element={<SetSessionPage />} />
          <Route path="s/:id/set/:setId" element={<SetSessionPage />} />
          <Route path="*" element={<Navigate to="/land-coach" replace />} />
        </Routes>
      </main>
    </>
  )
}

function TermsPage() {
  const navigate = useNavigate()
  const { data, error } = useLand(() => Promise.all([land.terms(), land.status()]))
  if (!data) return <Loading error={error} />
  const [terms, status] = data
  const agreed = () => navigate(getNewInvite() ? '/land-coach/join' : '/land-coach', { replace: true })
  return (
    <>
      <PageHead kicker={status.terms_accepted ? 'Land coach' : 'Before you start'} title="Terms of use" />
      <Terms sections={terms.sections} />
      {status.terms_accepted
        ? <button type="button" onClick={() => navigate(-1)} className="desk-btn w-full">Back</button>
        : <AgreeToTerms onAgree={() => land.acceptTerms(terms.version).then(agreed)} />}
    </>
  )
}

function Swimmers() {
  const { data, error } = useLand(() => land.swimmers())
  if (!data) return <Loading error={error} />
  return (
    <>
      <PageHead kicker="Land coach" title="My swimmers" />
      {data.swimmers.length > 0 && (
        <Card>
          {data.swimmers.map(s => (
            <Link key={s.id} to={`/land-coach/s/${s.id}`} className="flex items-center justify-between gap-3 border-t border-pool-700 py-2.5 first:border-t-0">
              <span className="min-w-0">
                <span className="block font-bold text-pool-100">{s.name}</span>
                <span className="block text-xs text-pool-400">{[s.squad, s.last_logged ? `last logged ${dayLabel(s.last_logged)}` : 'nothing logged yet'].filter(Boolean).join(' · ')}</span>
              </span>
              <span className="shrink-0 text-xs text-pool-300">{s.to_do ? `${s.to_do} to do` : 'nothing set'}</span>
            </Link>
          ))}
        </Card>
      )}
      {!data.swimmers.length && !data.waiting && (
        <Card><p className="text-sm text-pool-300">Nobody yet. A swimmer asks for you from their own app, then their coach accepts.</p></Card>
      )}
      {data.waiting > 0 && (
        <p className="px-1 text-sm text-pool-300">
          {data.waiting === 1 ? '1 swimmer is' : `${data.waiting} swimmers are`} waiting for their coach to accept. You&apos;ll see them here once that&apos;s done.
        </p>
      )}
    </>
  )
}
