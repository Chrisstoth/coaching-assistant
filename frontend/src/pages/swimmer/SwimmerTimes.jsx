import { Link } from 'react-router-dom'
import SplitBias from '../../components/SplitBias'
import TimesHistory from '../../components/TimesHistory'
import { me } from '../../swimmerApi'
import { Card, Loading, PageHead, useMine } from './ui'

const review = t => `/me/racing/reviews?${new URLSearchParams(t.meet_id ? { meet: t.meet_id, swim: t.id } : { swim: t.id })}`

/** Their own swims, in the same chart and table the coach uses, and how they split.
 * Each swim opens for its splits and a way into its review. */
export default function SwimmerTimes() {
  const { data, error } = useMine(() => me.times())
  if (!data) return <Loading error={error} />
  return (
    <>
      <PageHead kicker="Times" title="My swims">Tap a swim for its splits.</PageHead>
      {data.times.length
        ? <Card><TimesHistory times={data.times} targetEvents={data.target_events}
            rowAction={t => <Link to={review(t)} className="desk-btn desk-btn--sm px-3">Review this race</Link>} /></Card>
        : <Card><p className="text-sm text-pool-400">No results yet.</p></Card>}

      {data.times.length > 0 && <SplitBias times={data.times} />}

      {data.times.length > 0 && (
        <Link to="/me/racing/reviews" className="block">
          <Card title="Gala and race reviews">
            <p className="text-sm text-pool-200">Rate a gala, then the races you pick: plan, feel, energy, attitude and nerves.</p>
            <p className="text-sm font-semibold text-accent-400">Open reviews →</p>
          </Card>
        </Link>
      )}
    </>
  )
}
