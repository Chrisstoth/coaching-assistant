import test from 'node:test'
import assert from 'node:assert/strict'
import { applyClubOrganiser, autoReadPlan, differenceWords, importWords } from './clubOrganiserImport.js'

const row = (id, name, attended, more = {}) => ({ swimmer_id: id, swimmer_name: name, attended, group_done: null, ...more })
const squad = [row(1, 'Ann', true, { group_done: 2, coach_observation: 'late' }), row(2, 'Bea', true), row(3, 'Cal', false), row(4, 'Fay', true), row(5, 'Gus', false)]

test('ins and outs follow Club Organiser and everything else stays', () => {
  const got = applyClubOrganiser(squad, { present: [1, 3, 99], absent: [2], unknown: ['Zed'] }, 1)
  assert.deepEqual(got.entries.map(e => e.attended), [true, false, true, true, false])
  assert.deepEqual([got.movedIn, got.movedOut, got.check, got.offRegister], [['Cal'], ['Bea'], ['Fay'], 1])
  assert.equal(got.entries[0].coach_observation, 'late')
  assert.equal(got.entries[0].group_done, 2)
  assert.equal(got.entries[2].group_done, 1, 'one group: a swimmer put in is in it')
  assert.equal(importWords(got).length, 6)
})

test('a sheet nobody was ticked on never marks everyone out', () => {
  const got = applyClubOrganiser(squad, { present: [], absent: [1, 2, 3], unknown: [] }, 1)
  assert.equal(got.entries, squad)
  assert.match(importWords(got)[0], /nothing was changed/)
})

test('a register that already matches says so', () => {
  const got = applyClubOrganiser(squad.slice(0, 3), { present: [1, 2], absent: [3], unknown: [] }, 2)
  assert.deepEqual(importWords(got).length, 1)
  assert.match(importWords(got)[0], /matches/)
})

test('on open: fill a register not saved here, compare one that is, leave the rest', () => {
  const s = (date, status = 'planned') => ({ date, status })
  const today = '2026-12-30'
  assert.equal(autoReadPlan({ session: s(today), saved: false, dirty: false, today }), 'fill')
  assert.equal(autoReadPlan({ session: s('2026-12-28'), saved: true, dirty: false, today }), 'compare')
  assert.equal(autoReadPlan({ session: s('2026-12-31'), saved: false, dirty: false, today }), null, 'future: nothing to read')
  assert.equal(autoReadPlan({ session: s(today), saved: false, dirty: true, today }), null, 'a half-taken register is never overwritten')
  assert.equal(autoReadPlan({ session: s(today, 'cancelled'), saved: false, dirty: false, today }), null)
})

test('a saved register is only flagged when Club Organiser differs', () => {
  const same = applyClubOrganiser(squad.slice(0, 3), { present: [1, 2], absent: [3], unknown: [] }, 2)
  assert.equal(differenceWords(same), null)
  const changed = applyClubOrganiser(squad.slice(0, 3), { present: [1, 3], absent: [2], unknown: [] }, 2)
  assert.deepEqual(differenceWords(changed), ['Club Organiser has changed since this register was saved here.', 'In there: Cal.', 'Out there: Bea.'])
  const empty = applyClubOrganiser(squad, { present: [], absent: [1], unknown: [] }, 1)
  assert.equal(differenceWords(empty), null, 'an empty sheet is not a difference')
})
