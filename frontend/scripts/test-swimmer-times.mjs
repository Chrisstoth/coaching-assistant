import assert from 'node:assert/strict'
import {
  eventOptions, swimsFor, sortSwims, formatSeconds, openingWindow, clampWindow, timeRange, eventBase,
} from '../src/swimmerTimes.js'

const t = (id, event, date, s, course) => ({ id, event, date, time_seconds: s, course })
const times = [
  t(1, '100 Freestyle SCM', '2025-01-10', 62.1), t(2, '100 Freestyle SCM', '2025-06-10', 60.5),
  t(3, '100 Freestyle SCM', '2025-09-10', 61.0), t(4, '200 Backstroke LCM', '2025-03-01', 150),
  t(5, '50 Butterfly', '2025-04-01', 31.2, 'SCM'), t(6, '50 Butterfly', '2025-05-01', 30.9, 'SCM'),
]
const targets = [{ event: '200 Backstroke', course: 'LCM' }, { event: '100 Freestyle', course: 'SCM' }]

const opts = eventOptions(times, targets)
assert.deepEqual(opts.map(o => o.key), ['200 Backstroke LCM', '100 Freestyle SCM', '50 Butterfly SCM'])
assert.deepEqual(opts.map(o => o.target), [true, true, false])
// A target on the other course does not make this one a target.
assert.equal(eventOptions(times, [{ event: '100 Freestyle', course: 'LCM' }])[0].target, false)
assert.equal(eventOptions(times, [{ event: '100 Freestyle', course: 'Both' }])[0].target, true)
assert.equal(eventBase('100 Freestyle SCM'), '100 Freestyle')

const swims = swimsFor(times, '100 Freestyle SCM')
assert.deepEqual(swims.map(s => s.pb), [true, true, false])
assert.equal(sortSwims(swims, 'time', 'asc')[0].id, 2)
assert.equal(sortSwims(swims, 'date', 'desc')[0].id, 3)
// Messy imports: the server's race and course win over the stored event text.
const messy = [{ id: 9, event: '50 100 Breaststroke L', race: '100 Breaststroke', race_course: 'LCM', date: '2024-01-01', time_seconds: 80 }]
assert.equal(eventOptions(messy, [{ event: '100 Breaststroke', course: 'LCM' }])[0].key, '100 Breaststroke LCM')
assert.equal(eventOptions(messy, [{ event: '100 Breaststroke', course: 'LCM' }])[0].target, true)
assert.equal(formatSeconds(62.1), '1:02.10')
assert.equal(formatSeconds(31.2), '31.20')

const win = openingWindow(swims, Date.parse('2026-01-01'))
assert.ok(Math.abs((win.to - win.from) - 730 * 86400000) < 1000)
const clamped = clampWindow({ from: win.from - 1e12, to: win.to - 1e12 + 1 }, swims)
assert.ok(clamped.to > clamped.from)
const range = timeRange(swims, { from: 0, to: Infinity })
assert.ok(range.lo < 60.5 && range.hi > 62.1)
const points = timeRange([{ at: 1, wa_points: 400 }, { at: 2, wa_points: 500 }], { from: 0, to: 3 }, r => r.wa_points)
assert.ok(points.lo < 400 && points.hi > 500)
console.log('Swimmer times checks passed')
