import TimesHistory from '../../components/TimesHistory'
import { me } from '../../swimmerApi'
import { Card, Loading, PageHead, useMine } from './ui'

/** Their own swims only, in the same chart and table the coach uses. */
export default function SwimmerTimes() {
  const { data, error } = useMine(() => me.times())
  if (!data) return <Loading error={error} />
  return (
    <>
      <PageHead kicker="Times" title="My swims" />
      {data.times.length
        ? <Card><TimesHistory times={data.times} targetEvents={data.target_events} /></Card>
        : <Card><p className="text-sm text-pool-400">No results yet.</p></Card>}
    </>
  )
}
