import { me } from '../../swimmerApi'
import SwimmerLoadPage from './SwimmerLoadPage'
import SwimmerSessions from './SwimmerSessions'
import { LandForm } from './LandForm'
import { LandLog, LandProgress } from './SwimmerLand'
import { CoachGoals, GoalsBoard } from './SwimmerGoals'
import { Loading, PageHead, SubTabs, useMine } from './ui'

// Training has four pages: the squad's sessions as cards, the analysis of their
// distance, their own land training, and their training goals.
const TABS = [
  ['/me/training', 'Sessions', true],
  ['/me/training/analysis', 'Analysis'],
  ['/me/training/land', 'Land'],
  ['/me/training/goals', 'Goals'],
]

function Head({ title }) {
  return (
    <>
      <PageHead kicker="Training" title={title} />
      <SubTabs tabs={TABS} />
    </>
  )
}

export default function TrainingSessions() {
  return (
    <>
      <Head title="Sessions" />
      <SwimmerSessions embedded />
    </>
  )
}

export function TrainingAnalysis() {
  return (
    <>
      <Head title="Analysis" />
      <SwimmerLoadPage embedded />
    </>
  )
}

/** Their own log of what they do out of the pool. */
export function TrainingLand({ page = 'log' }) {
  const [title, Page] = { log: ['Land training', LandLog], form: ['Land session', LandForm], progress: ['Land progress', LandProgress] }[page]
  return (
    <>
      {/* The form has no big heading or page tabs: it's kept to one phone screen */}
      {page === 'form' ? <h1 className="sr-only">{title}</h1> : <Head title={title} />}
      <Page />
    </>
  )
}

/** Their training goals: add one, rate how close they are, write how it's going. */
export function TrainingGoals() {
  const { data, error, reload } = useMine(() => me.goals())
  return (
    <>
      <Head title="Training goals" />
      {data ? (
        <>
          <GoalsBoard goals={data.own_goals.filter(g => (g.kind || 'training') === 'training')} kind="training"
            title="My training goals" onChanged={reload} placeholder="e.g. 5 kicks off every wall in main sets" />
          <GoalsBoard goals={data.own_goals.filter(g => g.kind === 'land')} kind="land"
            title="My land goals" onChanged={reload} placeholder="e.g. 10 pull-ups in a row" />
          <CoachGoals goals={data.coach_goals.filter(g => g.kind !== 'racing')} />
        </>
      ) : <Loading error={error} />}
    </>
  )
}
