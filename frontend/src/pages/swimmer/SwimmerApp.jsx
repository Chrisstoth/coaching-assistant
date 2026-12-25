// The swimmer side (docs/design/swimmer-view.md): the pilot for over-18s, no AI,
// nothing to pay. Mounted on its own from main.jsx for any /me address, so it never
// touches the coach's sign-in or the coach's data.
import { useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { getInvite, getSwimmerToken, isPreview, me, setInvite, signIn, signOut, startPreview } from '../../swimmerApi'
import { Card, useMine } from './ui'
import { ClubBrandProvider, ClubMark, useClubBrand } from './ClubBrand'
import SwimmerHome from './SwimmerHome'
import SwimmerSessions from './SwimmerSessions'
import SwimmerLoadPage from './SwimmerLoadPage'
import TrainingSessions, { TrainingAnalysis, TrainingGoals, TrainingLand } from './SwimmerTraining'
import SwimmerRacing, { RacingGoals, RacingReviews } from './SwimmerRacing'
import SwimmerTimes from './SwimmerTimes'
import SwimmerPlan from './SwimmerPlan'
import { GoalDetail, GoalsGuide, SwimmerGoals } from './SwimmerGoals'
import { GuideOverlay, SwimmerNotesPage, SwimmerSettings, SwimmerTrackersPage } from './notes'

export default function SwimmerApp() {
  return (
    <ClubBrandProvider>
    <div className="min-h-screen max-w-lg mx-auto flex flex-col">
      <Routes>
        <Route path="/me/join" element={<Join />} />
        <Route path="/me/preview" element={<Preview />} />
        <Route path="/me/sign-in" element={<SignIn />} />
        <Route path="/me/rules" element={<Signed><Rules /></Signed>} />
        <Route path="/me/*" element={<Signed><Shell /></Signed>} />
      </Routes>
    </div>
    </ClubBrandProvider>
  )
}

function Signed({ children }) {
  return getSwimmerToken() ? children : <Navigate to="/me/sign-in" replace />
}

/** The coach's "See what they see" opens /me/preview#<token> in a new tab. */
function Preview() {
  const token = window.location.hash.slice(1)
  if (token) {
    startPreview(token)
    window.history.replaceState(null, '', '/me/preview')
  }
  if (!isPreview()) {
    return (
      <Centre>
        <Card title="Preview ended">
          <p className="text-sm text-pool-200">A preview lasts two hours. Open it again from the swimmer&apos;s page in LaneWatch.</p>
        </Card>
      </Centre>
    )
  }
  return <Navigate to="/me" replace />
}

/** The coach's link ends #<invite>: kept on this phone, then the PIN is set. */
function Join() {
  const invite = window.location.hash.slice(1)
  if (invite) {
    setInvite(invite)
    signOut()
    window.history.replaceState(null, '', '/me/join')
  }
  return <Navigate to="/me/sign-in" replace />
}

function SignIn() {
  const navigate = useNavigate()
  const [pin, setPin] = useState('')
  const [again, setAgain] = useState('')
  const [firstTime, setFirstTime] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const invite = getInvite()

  if (!invite) {
    return (
      <Centre>
        <Card title="Swimmer sign-in">
          <p className="text-sm text-pool-200">Open the link your coach gave you on this phone first. Ask for one at a session.</p>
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
      navigate('/me', { replace: true })
    } catch (err) {
      // A link with no PIN yet asks for the new one twice.
      if (err.status === 409 && err.message === 'new-pin') setFirstTime(true)
      else setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Centre>
      <form onSubmit={submit} className="space-y-3">
        <p className="text-center text-sm text-pool-300">
          {firstTime ? 'Choose a PIN of 4 to 6 numbers. Keep it to yourself.' : 'Enter your PIN. First time here? Choose one now.'}
        </p>
        <input inputMode="numeric" autoComplete={firstTime ? 'new-password' : 'current-password'} type="password"
          maxLength={6} value={pin} onChange={e => setPin(e.target.value.replace(/\D/g, ''))} aria-label="PIN" autoFocus
          className="w-full bg-pool-800 border border-pool-600 rounded-md px-4 py-3 text-center text-xl tracking-[0.5em] text-pool-100 focus:border-accent-500 focus:outline-none" />
        {firstTime && (
          <input inputMode="numeric" type="password" maxLength={6} value={again} aria-label="PIN again"
            onChange={e => setAgain(e.target.value.replace(/\D/g, ''))} placeholder="Same PIN again"
            className="w-full bg-pool-800 border border-pool-600 rounded-md px-4 py-3 text-center text-xl tracking-[0.5em] text-pool-100 placeholder:text-sm placeholder:tracking-normal focus:border-accent-500 focus:outline-none" />
        )}
        {error && <p className="text-sm text-red-400 text-center">{error}</p>}
        <button type="submit" disabled={busy || pin.length < 4} className="desk-btn desk-btn--primary w-full">
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </Centre>
  )
}

function Centre({ children }) {
  const { club_name: club } = useClubBrand()
  return (
    <div className="flex-1 flex flex-col justify-center gap-8 px-6 py-10">
      <div className="flex flex-col items-center gap-2">
        <ClubMark />
        <p className="text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">{club ? `${club} · Swimmer` : 'Swimmer'}</p>
      </div>
      {children}
    </div>
  )
}

export function Rules() {
  const navigate = useNavigate()
  const { data } = useMine(() => me.status())
  const [ticked, setTicked] = useState(false)
  const [error, setError] = useState('')
  const accepted = data?.rules_accepted
  const accept = () => me.acceptRules().then(() => navigate('/me', { replace: true })).catch(err => setError(err.message))

  return (
    <main className="px-4 py-6 space-y-4">
      <header className="px-1">
        <p className="text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">Before you start</p>
        <h1 className="text-2xl font-extrabold text-pool-100">How this works</h1>
      </header>
      <Card title="What it's for">
        <p className="text-sm text-pool-200 leading-relaxed">Your own training: your sessions, your load, your times, your season plan and your goals. Read-only, apart from your own goals, notes and land training, and which sessions you usually come to.</p>
      </Card>
      <Card title="Talk face to face">
        <p className="text-sm text-pool-200 leading-relaxed">There are no messages here, either way. Your coach can&apos;t contact you through the app and you can&apos;t contact them. Anything you want to talk about, bring to a session.</p>
      </Card>
      <Card title="Who sees what">
        <ul className="text-sm text-pool-200 leading-relaxed list-disc pl-5 space-y-1">
          <li>Your coach&apos;s goals for you: you can see them, not change them.</li>
          <li>Your own goals, ratings and updates: your coach can read them but can&apos;t change them or reply.</li>
          <li>Your notes, trackers and land training: only you, unless you turn on sharing in Settings.</li>
          <li>Anything that reads like a message (contact details, links, &quot;message me&quot;) is held back and never reaches your coach.</li>
        </ul>
      </Card>
      <Card title="Please don't">
        <ul className="text-sm text-pool-200 leading-relaxed list-disc pl-5 space-y-1">
          <li>Share your link or your PIN.</li>
          <li>Use the app to try to contact anyone.</li>
          <li>Post screenshots of training data.</li>
        </ul>
      </Card>
      <Card title="Worried about something?">
        <p className="text-sm text-pool-200 leading-relaxed">Talk to the club&apos;s welfare officer (their details are on the club noticeboard and website). If you need someone now, Samaritans are free on 116 123, any time.</p>
      </Card>
      {!accepted && (
        <div className="space-y-3 px-1">
          <label className="flex items-start gap-3 text-sm text-pool-200">
            <input type="checkbox" checked={ticked} onChange={e => setTicked(e.target.checked)} className="mt-1 w-5 h-5" />
            I&apos;ve read this and I&apos;ll stick to it.
          </label>
          {error && <p className="text-sm text-red-400">{error}</p>}
          <button type="button" disabled={!ticked} onClick={accept} className="desk-btn desk-btn--primary w-full">Continue</button>
        </div>
      )}
      {accepted && <button type="button" onClick={() => navigate(-1)} className="desk-btn w-full">Back</button>}
    </main>
  )
}

const TABS = [
  ['/me', 'Home', true],
  ['/me/training', 'Training'],
  ['/me/racing', 'Racing'],
  ['/me/times', 'Times'],
  ['/me/plan', 'Plan'],
]

function Shell() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const { data: status } = useMine(() => me.status())

  useEffect(() => {
    if (status && !status.rules_accepted) navigate('/me/rules', { replace: true })
  }, [status, navigate])

  // The notes and sharing guide, once, the first time they're in
  const [guide, setGuide] = useState(null)
  useEffect(() => {
    if (!status?.rules_accepted || status.preview) return
    me.settings().then(s => {
      if (!s.guide_seen) setGuide({ needsParent: Object.values(s.sharing).some(x => x.needs_parent) })
    }).catch(() => {})
  }, [status])

  useEffect(() => { window.scrollTo(0, 0) }, [pathname])

  const preview = isPreview()
  const leave = () => {
    signOut()
    if (preview) {
      window.close()
      navigate('/me/preview', { replace: true })
    } else {
      navigate('/me/sign-in', { replace: true })
    }
  }

  return (
    <>
      {preview && (
        <div className="sticky top-0 z-30 flex items-center justify-between gap-3 bg-accent-600 px-4 py-1 text-xs font-semibold text-on-accent">
          <span>Coach preview{status?.first_name ? ` of ${status.first_name}` : ''} · read-only</span>
          <button type="button" onClick={leave} className="inline-flex items-center justify-center underline">Close</button>
        </div>
      )}
      {/* The same bar as the coach's: club logo, LaneWatch, a rule in the club's colour */}
      <header className="mb-2 flex h-14 items-center justify-between gap-3 bg-pool-800 px-4 shadow-[inset_0_-3px_0_rgb(var(--accent-500))]">
        <ClubMark />
        <span className="flex shrink-0 items-center gap-3 text-xs whitespace-nowrap">
          <NavLink to="/me/notes" className="inline-flex items-center justify-center text-pool-400 underline">Notes</NavLink>
          <NavLink to="/me/settings" className="inline-flex items-center justify-center text-pool-400 underline">Settings</NavLink>
        </span>
      </header>
      <main className="flex-1 px-4 pt-2 pb-28 space-y-4">
        <Routes>
          <Route index element={<SwimmerHome />} />
          <Route path="training" element={<TrainingSessions />} />
          <Route path="training/analysis" element={<TrainingAnalysis />} />
          <Route path="training/land" element={<TrainingLand />} />
          <Route path="training/land/new" element={<TrainingLand page="form" />} />
          <Route path="training/land/progress" element={<TrainingLand page="progress" />} />
          <Route path="training/land/:id" element={<TrainingLand page="form" />} />
          <Route path="training/goals" element={<TrainingGoals />} />
          <Route path="racing" element={<SwimmerRacing />} />
          <Route path="racing/goals" element={<RacingGoals />} />
          <Route path="racing/reviews" element={<RacingReviews />} />
          <Route path="sessions" element={<SwimmerSessions />} />
          <Route path="load" element={<SwimmerLoadPage />} />
          <Route path="times" element={<SwimmerTimes />} />
          <Route path="plan" element={<SwimmerPlan />} />
          <Route path="goals" element={<SwimmerGoals />} />
          <Route path="goals/guide" element={<GoalsGuide />} />
          <Route path="goals/:id" element={<GoalDetail />} />
          <Route path="notes" element={<SwimmerNotesPage />} />
          <Route path="trackers" element={<SwimmerTrackersPage />} />
          <Route path="settings" element={<SwimmerSettings />} />
          <Route path="*" element={<Navigate to="/me" replace />} />
        </Routes>
      </main>
      {guide && <GuideOverlay needsParent={guide.needsParent} onDone={() => setGuide(null)} />}
      <nav aria-label="Swimmer sections" className="fixed bottom-0 inset-x-0 z-20 bg-pool-900 border-t border-pool-700">
        <div className="max-w-lg mx-auto grid grid-cols-5 pb-[env(safe-area-inset-bottom)]">
          {TABS.map(([to, label, end]) => (
            <NavLink key={to} to={to} end={end}
              className={({ isActive }) => `py-3.5 text-center text-[11px] font-semibold border-t-[3px] ${isActive ? 'text-pool-100 border-accent-500' : 'text-pool-400 border-transparent'}`}>
              {label}
            </NavLink>
          ))}
        </div>
      </nav>
    </>
  )
}
