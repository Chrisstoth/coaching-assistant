import { me } from '../../swimmerApi'
import SwimmerLoadPage from './SwimmerLoadPage'
import SwimmerSessions from './SwimmerSessions'
import { GoalsBoard } from './SwimmerGoals'
import { Loading, PageHead, useMine } from './ui'

/** Training: their training goals as a progress board (rate each week, a few words),
 * then the squad's sessions as cards, then their load. */
export default function SwimmerTraining() {
  const { data, error, reload } = useMine(() => me.goals())
  return (
    <>
      <PageHead kicker="Training" title="Training" />
      {data
        ? <GoalsBoard goals={data.own_goals.filter(g => (g.kind || 'training') === 'training')} kind="training"
            title="Training goals" onChanged={reload} placeholder="e.g. 5 kicks off every wall in main sets" />
        : <Loading error={error} />}
      <SwimmerSessions embedded />
      <SwimmerLoadPage embedded />
    </>
  )
}
