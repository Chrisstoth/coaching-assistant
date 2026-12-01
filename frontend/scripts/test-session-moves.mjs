import assert from 'node:assert/strict'
import { filterRows, isMoved, isUnfinished, movesFor, needsChecking, periodRange, slotNote, sortRows, squadsOf, withSuggestions } from '../src/sessionMoves.js'

const rows = [
  { id: 1, date: '2026-12-07', pool_slot_id: 10, slot_time: '05:30', start_time: '18:00', title: 'Aerobic', squad: 'Silver 1', metres: 3400, groups: ['Girls'],
    suggestion: { date: '2026-12-07', pool_slot_id: 11, place: 'Mon 7 Dec, Mon PM 18:00' } },
  { id: 2, date: '2026-12-07', pool_slot_id: 11, slot_time: '18:00', start_time: '18:00', title: 'Speed', squad: 'Silver 1', metres: 2000, groups: [] },
  { id: 3, date: '2026-12-01', pool_slot_id: null, start_time: '07:00', title: null, squad: 'Gold', metres: null, groups: [] },
]

// Dates
const now = new Date(2026, 10, 30, 23, 30)
assert.deepEqual(periodRange('near', now), { date_from: '2026-11-02' })
assert.deepEqual(periodRange('ahead', now), { date_from: '2026-11-30' })
assert.deepEqual(periodRange('all', now), {})

// Finding and sorting
assert.deepEqual(sortRows(rows).map(r => r.id), [3, 1, 2])
assert.deepEqual(sortRows(rows, { key: 'metres', dir: -1 }).map(r => r.id), [1, 2, 3])
assert.deepEqual(filterRows(rows, { find: 'girls aero' }).map(r => r.id), [1])
assert.deepEqual(filterRows(rows, { squad: 'Gold' }).map(r => r.id), [3])
assert.deepEqual(filterRows(rows, { check: true }).map(r => r.id), [1])
assert.deepEqual(squadsOf(rows), ['Gold', 'Silver 1'])
assert.equal(needsChecking(rows[0]), true)
assert.equal(needsChecking(rows[2]), false, 'outside the timetable on purpose')

// Picks: only those that really move are sent, with where the plan was when it was picked
assert.equal(isMoved(rows[0], undefined), false)
assert.equal(isMoved(rows[0], { date: '2026-12-07', pool_slot_id: 10 }), false, 'picked back where it was')
assert.equal(isMoved(rows[0], { date: '2026-12-08', pool_slot_id: null }), false)
assert.equal(isUnfinished({ date: '2026-12-08', pool_slot_id: null }), true)
assert.deepEqual(movesFor(rows, { 1: { date: '2026-12-07', pool_slot_id: 11 }, 2: { date: '2026-12-07', pool_slot_id: 11 }, 3: { date: '2026-12-08', pool_slot_id: 12, with_register: false } }), [
  { session_id: 1, from_date: '2026-12-07', from_slot_id: 10, date: '2026-12-07', pool_slot_id: 11 },
  { session_id: 3, from_date: '2026-12-01', from_slot_id: null, date: '2026-12-08', pool_slot_id: 12, with_register: false },
])

// The app's suggestions never replace what the coach picked
assert.deepEqual(withSuggestions(rows, {}), { 1: { date: '2026-12-07', pool_slot_id: 11 } })
assert.deepEqual(withSuggestions(rows, { 1: { date: '2026-12-09', pool_slot_id: 13 } }), { 1: { date: '2026-12-09', pool_slot_id: 13 } })

// What each session says about itself follows the other picks
const pm = { pool_slot_id: 11, session_id: 2, plan: 'Speed', cancelled: false }
assert.equal(slotNote(pm, rows[0], rows, {}, '2026-12-07'), 'swaps with “Speed”')
assert.equal(slotNote(pm, rows[0], rows, { 2: { date: '2026-12-08', pool_slot_id: 12 } }, '2026-12-07'), '“Speed” is moving off')
assert.equal(slotNote(pm, rows[1], rows, {}, '2026-12-07'), 'where it is now')
assert.equal(slotNote(pm, rows[2], rows, { 1: { date: '2026-12-07', pool_slot_id: 11 } }, '2026-12-07'), '“Aerobic” is going here')
assert.equal(slotNote({ ...pm, plan: null, session_id: null }, rows[0], rows, {}, '2026-12-07'), 'nothing written')
assert.equal(slotNote({ ...pm, cancelled: true }, rows[0], rows, {}, '2026-12-07'), 'cancelled')

console.log('Session moves check passed')
