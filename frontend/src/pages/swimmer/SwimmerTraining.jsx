import { me } from '../../swimmerApi'
import SwimmerLoadPage from './SwimmerLoadPage'
import SwimmerSessions from './SwimmerSessions'
import { CoachGoals, GoalsBoard } from './SwimmerGoals'
import { Loading, PageHead, SubTabs, useMine } from './ui'

// Training has three pages: the squad's sessions as cards, the analysis of their
// distance, and their training goals.
const TABS = [
  ['/me/training', 'Sessions', true],
  ['/me/training/analysis', 'Analysis'],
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
          <CoachGoals goals={data.coach_goals.filter(g => g.kind !== 'racing')} />
        </>
      ) : <Loading error={error} />}
    </>
  )
}
