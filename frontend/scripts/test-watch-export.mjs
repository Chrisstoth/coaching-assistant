// A set sent to the LaneWatch stopwatch: one watch per route through the set.
import assert from 'node:assert/strict'
import { parseText, newBlock } from '../src/notation/core.js'
import { blockHasSecond, buildProgram, defaultWatches, programSeconds, routeOf, setRows, stepText, watchFile, fileName, FILE_TYPE } from '../src/notation/watchExport.js'

const block = (text, name = 'Main set', groups = []) => newBlock(name, groups, parseText(text))
const brief = p => p.steps.map(s => `${s.reps}x${s.seconds}${s.label ? ' ' + s.label : ''}${s.approx ? ' ~' : ''}`)

// one send-off per line: a step per line, labelled with what is swum
{
  const b = block('4x100 Free @1:30\n4x50 Kick @1:00')
  const p = buildProgram(b)
  assert.deepEqual(brief(p), ['4x90 100 Free', '4x60 50 Kick'])
  assert.equal(p.rounds, 1)
  assert.equal(programSeconds(p), 600)
  assert.equal(blockHasSecond(b), false)
}

// 1st and 2nd times: each watch picks per line
{
  const b = block('4x100 Free @1:30/1:40\n4x50 Kick @55/1:00\n8x25 Fast @30')
  assert.equal(blockHasSecond(b), true)
  const [l1, l2, l3] = b.items
  assert.deepEqual(brief(buildProgram(b, () => 1)), ['4x90 100 Free', '4x55 50 Kick', '8x30 25 Fast'])
  assert.deepEqual(brief(buildProgram(b, () => 2)), ['4x100 100 Free', '4x60 50 Kick', '8x30 25 Fast'])
  // fast on line 1, slow on line 2
  const mixed = { name: 'A', all: 1, lane: { [l2.id]: 2 } }
  assert.deepEqual(brief(buildProgram(b, routeOf(mixed))), ['4x90 100 Free', '4x60 50 Kick', '8x30 25 Fast'])
  const rows = setRows(b)
  assert.deepEqual(rows.map(r => [r.t1, r.t2, r.choice]), [['1:30', '1:40', true], ['0:55', '1:00', true], ['0:30', '0:30', false]])
  assert.equal(rows[2].id, l3.id)
}

// a block that is one round runs as rounds of its inside
{
  const b = block('3x\n  4x50 Swim @50\n  1x100 Easy @2:00')
  const p = buildProgram(b)
  assert.equal(p.rounds, 3)
  assert.deepEqual(brief(p), ['4x50 50 Swim', '1x120 100 Easy'])
}

// rounds inside a longer block are written out
{
  const b = block('200 Easy @3:30\n2x\n  2x50 Fast @1:00')
  const p = buildProgram(b)
  assert.equal(p.rounds, 1)
  assert.deepEqual(brief(p), ['1x210 200 Easy', '4x60 50 Fast'])
}

// numbered lines: in order, or alternating with "alt"
{
  const p = buildProgram(block('4x100 @1:30 1) Kick 2) Drill 3) Swim @1:40 4) Build'))
  assert.deepEqual(brief(p), ['1x90 100 Kick', '1x90 100 Drill', '1x100 100 Swim', '1x90 100 Build'])
}
{
  // 8 reps over 2 lines: four of each, in order
  const p = buildProgram(block('8x50 @1:00 1) Easy 2) Fast'))
  assert.deepEqual(brief(p), ['4x60 50 Easy', '4x60 50 Fast'])
}
{
  const p = buildProgram(block('4x50 alt max dive start (1:10) and max finish (1:50)'))
  assert.deepEqual(p.steps.map(s => s.seconds), [70, 110, 70, 110])
  assert.ok(p.steps.every(s => s.label.startsWith('50 max')))
}

// rest sets go on an estimated clock and say so; a rest-only line is a timed gap
{
  const p = buildProgram(block('4x100 Pull r20 ~1:20\nRest 1 min\n4x50 @1:00'))
  assert.deepEqual(brief(p), ['4x100 100 Pull ~', '1x60 Rest', '4x60 50'])
}

// a swim with no turnaround can't be timed: it is left out and named
{
  const p = buildProgram(block('4x100 Choice\n4x50 @1:00'))
  assert.deepEqual(brief(p), ['4x60 50'])
  assert.deepEqual(p.skipped, ['Choice'])
}

// talk is on the clock wherever it falls, with what it's about; two talks never merge
{
  const p = buildProgram(block('Talk 2:00 explain\n4x50 @1:00\nTalk 1:00 turns\n4x50 @1:00\nTalk 1:00\nTalk 1:00'))
  assert.deepEqual(brief(p), ['1x120 Talk', '4x60 50', '1x60 Talk', '4x60 50', '1x60 Talk', '1x60 Talk'])
  assert.equal(p.steps[0].note, 'explain')
  assert.equal(p.steps[4].note, undefined)
  assert.equal(stepText(p.steps[0]), 'Talk 2:00 · explain')
  assert.equal(stepText(p.steps[4]), 'Talk 1:00')
  assert.equal(programSeconds(p), 120 + 240 + 60 + 240 + 120)
}

// default watches and the file
{
  const session = { title: 'Tuesday threshold', date: '2026-12-23', groups: [{ id: 'g1', name: 'Silver' }, { id: 'g2', name: 'Bronze' }] }
  const two = block('4x100 @1:30/1:40', 'Main set', ['g1', 'g2'])
  const ws = defaultWatches(session, two, null)
  assert.deepEqual(ws.map(w => [w.name, w.all]), [['Silver', 1], ['Bronze', 2]])
  const f = watchFile(session, two, ws)
  assert.equal(f.type, FILE_TYPE)
  assert.equal(f.name, 'Main set')
  assert.equal(f.from, 'Tuesday threshold · 2026-12-23')
  assert.deepEqual(f.watches.map(w => [w.name, w.rounds, w.steps[0].seconds, w.steps[0].dir]), [['Silver', 1, 90, 'down'], ['Bronze', 1, 100, 'down']])
  assert.equal(fileName(two), 'main-set.lanewatch.json')

  const one = block('4x100 @1:30', 'Kick set', ['g2'])
  assert.deepEqual(defaultWatches(session, one, null).map(w => w.name), ['Bronze'])
  assert.deepEqual(defaultWatches(session, block('4x100 @1:30/1:40'), null).map(w => w.name), ['Silver', 'Bronze'])
  const three = { ...session, groups: [...session.groups, { id: 'g3', name: 'Gold' }] }
  assert.deepEqual(defaultWatches(three, block('4x100 @1:30/1:40'), null).map(w => w.name), ['1st times', '2nd times'])
}

console.log('watch export: sets become stopwatch programs')

assert.equal(stepText({ reps: 4, seconds: 90, label: '100 Free' }), '4×100 Free @1:30')
assert.equal(stepText({ reps: 1, seconds: 60, label: 'Rest' }), 'Rest 1:00')
assert.equal(stepText({ reps: 4, seconds: 100, label: '100 Pull', approx: true }), '4×100 Pull @~1:40')
console.log('watch export: helper lines read like the plan')
