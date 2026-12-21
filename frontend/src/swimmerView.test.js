import test from 'node:test'
import assert from 'node:assert/strict'
import { blockSpans, dateRange, dayBars, formatTime, partOfDay, sheetFor, weeklyRatings } from './swimmerView.js'

test('a session before midday is AM, the rest (and untimed ones) PM', () => {
  assert.equal(partOfDay('06:00'), 'am')
  assert.equal(partOfDay('11:59'), 'am')
  assert.equal(partOfDay('17:30'), 'pm')
  assert.equal(partOfDay(null), 'pm')
})

test('days split into AM and PM, every day of the weeks shown', () => {
  const days = dayBars([{
    week: '2026-12-14',
    session_list: [
      { date: '2026-12-15', start_time: '06:00', metres: 3000, zones: { aerobic: 2500, kick: 500 }, title: 'AM' },
      { date: '2026-12-15', start_time: '17:30', metres: 4000, zones: { threshold: 1000, aerobic: 3000 }, title: 'PM' },
    ],
  }])
  assert.equal(days.length, 7)
  const tue = days.find(d => d.date === '2026-12-15')
  assert.equal(tue.am.metres, 3000)
  assert.equal(tue.pm.zones.threshold, 1000)
  assert.equal(tue.metres, 7000)
})

test('a goal shows the last rating of each week, and whether words were written', () => {
  const weeks = weeklyRatings([
    { rating: 2, text: 'hard', created_at: '2026-12-01T10:00:00Z' },
    { rating: 3, text: null, created_at: '2026-12-03T10:00:00Z' },
    { rating: 4, text: null, created_at: '2026-12-09T10:00:00Z' },
  ])
  assert.deepEqual(weeks, [
    { week: '2026-11-30', rating: 3, wrote: true },
    { week: '2026-12-07', rating: 4, wrote: false },
  ])
})

test('blocks run across weeks', () => {
  assert.deepEqual(blockSpans([{ i: 0, block: 'Base' }, { i: 1, block: 'Base' }, { i: 2, block: 'Build' }]),
    [{ block: 'Base', weeks: 2, first: 0 }, { block: 'Build', weeks: 1, first: 2 }])
})

test('the sheet can show one group, or all of them', () => {
  const s = { groups: [{ group_number: 1 }, { group_number: 2 }] }
  assert.equal(sheetFor(s, 2).groups.length, 1)
  assert.equal(sheetFor(s, 2).groups[0].keep_number, true)
  assert.equal(sheetFor(s, null).groups.length, 2)
  assert.equal(sheetFor(s, 5).groups.length, 2)
})

test('dates and times read naturally', () => {
  assert.equal(dateRange('2027-01-16', '2027-01-17'), '16–17 Jan')
  assert.equal(formatTime(58.94), '58.94')
  assert.equal(formatTime(129.8), '2:09.80')
})
