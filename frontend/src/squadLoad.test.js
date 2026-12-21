import test from 'node:test'
import assert from 'node:assert/strict'
import { addUp } from './squadLoad.js'

test('weeks add up, with the rate taken from the timed metres', () => {
  const total = addUp([
    { metres: 3000, target: 6000, sessions: 1, timed_metres: 3000, timed_minutes: 60, zones: { aerobic: 3000 } },
    { metres: 5000, target: 10000, sessions: 2, timed_metres: 3000, timed_minutes: 90, zones: { aerobic: 4000, kick: 1000 } },
  ])
  assert.equal(total.metres, 8000)
  assert.equal(total.percent, 50)
  assert.equal(total.sessions, 3)
  assert.equal(total.metres_per_hour, 2400)
  assert.deepEqual(total.zones, { aerobic: 7000, kick: 1000 })
})
