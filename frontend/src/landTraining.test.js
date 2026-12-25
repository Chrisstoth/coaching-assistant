import test from 'node:test'
import assert from 'node:assert/strict'
import {
  blankForm, clock, lengthWords, countSets, dropDraft, editForm, exerciseForm, formWords, fromSet, galaWords, keepDraft, parseClock,
  progressWords, readDraft, setAll, setsWords, soreWords, startFrom, targetWords, toBody, weekWords,
} from './landTraining.js'

test('times read and write', () => {
  assert.equal(clock(1500), '25:00')
  assert.equal(clock(3723), '1:02:03')
  assert.equal(parseClock('25:00'), 1500)
  assert.equal(parseClock('1:02:03'), 3723)
  assert.equal(parseClock('25'), 1500)
  assert.equal(parseClock('fast'), null)
})

test('sets in words, runs of the same one together', () => {
  assert.equal(setsWords({ measure: 'weight', sets: [{ kg: 60, reps: 5 }, { kg: 60, reps: 5 }, { kg: 65, reps: 3 }] }), '2 sets of 60 kg × 5 · 65 kg × 3')
  assert.equal(setsWords({ measure: 'distance', sets: [{ metres: 5000, seconds: 1500 }] }), '5,000 m in 25:00')
})

test('one row covers every set until they differ', () => {
  let e = { ...exerciseForm(), name: 'Squat' }
  assert.deepEqual([e.sets.length, e.each, formWords(e)], [3, false, 'no numbers yet'])
  e = { ...e, sets: countSets(setAll(setAll(e.sets, 'kg', '60'), 'reps', '5'), 1) }
  assert.equal(formWords(e), '4 sets of 60 kg × 5')
  assert.equal(countSets([{ kg: '60' }], -1).length, 1)
  assert.equal(exerciseForm({ name: 'Squat', measure: 'weight', sets: [{ kg: 60, reps: 5 }, { kg: 65, reps: 3 }] }).each, true)
  assert.equal(exerciseForm({ name: 'Run', measure: 'distance' }).sets.length, 1)
})

test('sore places in words, and an unshared session stays unshared when changed', () => {
  assert.equal(soreWords({ area: 'knee', side: 'left', level: 2 }, { knee: 'Knee' }), 'left knee 2/5')
  assert.equal(soreWords({ area: 'knee', side: 'both', level: 2 }, { knee: 'Knee' }), 'knee (both) 2/5')
  const s = { date: '2026-12-20', kind: 'gym', exercises: [], ratings: {}, soreness: [] }
  assert.deepEqual([null, 'now'].map(shared => toBody(editForm({ ...s, shared })).private), [true, false])
})

test('a routine starts with last time\'s numbers, and nothing about how it felt', () => {
  const routine = { name: 'Leg day', kind: 'gym', minutes: 40, exercises: [
    { name: 'Squat', measure: 'weight', sets: [{ kg: 50, reps: 5 }] }, { name: 'Plank', measure: 'hold', sets: [{ seconds: 45 }] }] }
  const last = [{ name: 'squat', measure: 'weight', sets: [{ kg: 65, reps: 5 }] }]
  const form = startFrom(routine, last, '2026-12-25')
  assert.deepEqual(form.exercises.map(e => e.sets), [[{ kg: '65', reps: '5' }], [{ seconds: '45' }]])
  assert.deepEqual([form.date, form.ratings, form.soreness, form.notes], ['2026-12-25', {}, [], ''])
})

test('the form goes to the server without its blanks', () => {
  const form = { ...blankForm('2026-12-25'), minutes: ' 45 ', ratings: { effort: 3.5, power: null },
    exercises: [exerciseForm(), { ...exerciseForm(), name: 'Run', measure: 'distance', sets: [{ metres: '5000', seconds: '25:00' }, {}] }] }
  const body = toBody(form)
  assert.deepEqual(body.exercises, [{ name: 'Run', measure: 'distance', sets: [{ metres: '5000', seconds: 1500 }] }])
  assert.deepEqual([body.minutes, body.ratings], ['45', { effort: 3.5 }])
  form.exercises[1].sets[0].seconds = 'quick'
  assert.throws(() => toBody(form), /25:00/)
})

test('changing how an exercise is measured leaves the old numbers behind', () => {
  const form = { ...blankForm('2026-12-25'), exercises: [{ key: 'a', name: 'Pull-ups', measure: 'reps', sets: [{ kg: '60', reps: '8' }] }] }
  assert.deepEqual(toBody(form).exercises[0].sets, [{ reps: '8' }])
})

test('a saved session goes through the form unchanged', () => {
  const saved = { date: '2026-12-20', part: 'pm', kind: 'run', title: null, minutes: 25, set_by: 'me', ratings: { effort: 3 },
    soreness: [{ area: 'knee', side: null, level: 2 }], notes: null,
    exercises: [{ name: 'Run', measure: 'distance', sets: [{ metres: 5000, seconds: 1500 }] }] }
  const body = toBody(editForm(saved))
  assert.deepEqual(body.exercises, [{ name: 'Run', measure: 'distance', sets: [{ metres: '5000', seconds: 1500 }] }])
  assert.deepEqual(body.soreness, saved.soreness)
})

test('this week against the usual, once there is a usual', () => {
  const week = load => ({ load })
  assert.equal(weekWords([week(0), week(0), week(0), week(100), week(50)]), null)
  assert.equal(weekWords([week(100), week(100), week(100), week(100), week(0)]), null)
  assert.equal(weekWords([week(100), week(100), week(100), week(100), week(60)]).percent, 60)
  assert.equal(galaWords({ name: 'Spring Open', priority: 'A', days: 12 }), 'Spring Open (A) is in 12 days.')
  assert.equal(galaWords({ name: 'Spring Open', priority: null, days: 1 }), 'Spring Open is tomorrow.')
})

test('a draft only opens for the sign-in that wrote it', () => {
  const kept = {}
  const storage = { getItem: k => kept[k] ?? null, setItem: (k, v) => { kept[k] = v }, removeItem: k => { delete kept[k] } }
  keepDraft('one', blankForm('2026-12-25'), storage)
  assert.equal(readDraft('one', storage).date, '2026-12-25')
  assert.equal(readDraft('two', storage), null)
  assert.equal(readDraft(null, storage), null)
  dropDraft(storage)
  assert.equal(readDraft('one', storage), null)
})

test('a set session goes into the form, with the weight left to them', () => {
  const set = { id: 7, kind: 'gym', title: 'Leg day', minutes: 40, exercises: [{ name: 'Squat', measure: 'weight', sets: [{ reps: 8 }, { reps: 8 }] }] }
  const form = fromSet(set, '2026-12-25')
  assert.equal(formWords(form.exercises[0]), '2 sets of 8 reps')
  const body = toBody(form)
  assert.deepEqual([body.set_id, body.set_by, body.exercises[0].sets], [7, 'land_coach', [{ reps: '8' }, { reps: '8' }]])
  assert.equal('set_id' in toBody(blankForm('2026-12-25')), false)
})

test('a session a land coach can see stays that way when changed', () => {
  const s = { date: '2026-12-20', kind: 'gym', exercises: [], ratings: {}, soreness: [], shared: null, private: false }
  assert.deepEqual([[], ['Alex']].map(seen_by => editForm({ ...s, seen_by }).private), [true, false])
  assert.equal(editForm({ ...s, private: true, shared: 'earlier' }).private, true)
})

test('a goal and how close it is, in words', () => {
  const target = { name: 'Squat', measure: 'weight', value: 80, reps: 5 }
  assert.equal(targetWords(target), 'Squat: 80 kg × 5')
  assert.equal(progressWords({ target, progress: { best: 60, percent: 75, reached: false } }), 'Best so far 60 kg, 75% of the target.')
  assert.equal(progressWords({ target, progress: { best: null } }), 'Nothing logged towards it yet.')
  assert.equal(progressWords({ target: null, progress: null }), '')
})

test('minutes read as people say them', () => {
  assert.deepEqual([45, 60, 125, 200].map(lengthWords), ['45 min', '1 h', '2 h 05', '3 h 20'])
})
