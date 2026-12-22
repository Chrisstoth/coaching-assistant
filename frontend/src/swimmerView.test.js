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

import { addZones, bucketsFor, metresIn, sessionLabels, weekMetres } from './loadFilter.js'

test('picking kinds of work: aerobic keeps its kinds apart, none picked is everything', () => {
  assert.deepEqual(bucketsFor(['recovery', 'anaerobic']), ['recovery', 'anaerobic'])
  assert.deepEqual(bucketsFor(['aerobic']), ['aerobic', 'aerobic_build', 'aerobic_fe', 'aerobic_pace', 'aerobic_drill'])
  assert.ok(bucketsFor([]).includes('kick'))
  const sessions = [
    { zones: { recovery: 800, aerobic: 1900, aerobic_build: 100, kick: 600 } },
    { zones: { recovery: 950, anaerobic: 500, hvo: 150 } },
  ]
  const zones = addZones(sessions, bucketsFor(['recovery', 'anaerobic']))
  assert.deepEqual(zones, { recovery: 1750, anaerobic: 500 })
  assert.equal(metresIn(sessions[0].zones, bucketsFor(['aerobic'])), 2000)
  assert.equal(weekMetres({ metres: 5850, zones: { recovery: 1750 } }, ['recovery'], false), 1750)
  assert.equal(weekMetres({ metres: 5850, zones: { recovery: 1750 } }, bucketsFor([]), true), 5850)
})

test('sessions in a week get short names', () => {
  assert.deepEqual(sessionLabels([
    { date: '2026-12-21', start_time: '05:30' }, { date: '2026-12-21', start_time: '20:30' },
    { date: '2026-12-23', start_time: '06:00' }, { date: '2026-12-23', start_time: '07:30' },
  ]), ['Mon AM', 'Mon PM', 'Wed AM 1', 'Wed AM 2'])
})

import { halves, lapSplits, splitBias, splitChoices } from './swimmerTimes.js'

test('splits: laps or running totals, halves and the bias', () => {
  assert.deepEqual(lapSplits({ splits: [41.2, 45.2, null], time_seconds: 86.35 }), [41.2, 45.2])
  assert.deepEqual(lapSplits({ splits: [27.1, 57.5], time_seconds: 57.5 }), [27.1, 30.4])
  assert.equal(lapSplits({ splits: [183.1, null], time_seconds: 183.1 }), null)
  assert.deepEqual(halves([42.4, 48.3, 50.6, 51.9]), { front: 90.7, back: 102.5, diff: 11.8 })
  const times = [
    { race: '100 Freestyle', race_course: 'SCM', date: '2026-01-01', time_seconds: 52, splits: [25, 27] },
    { race: '100 Freestyle', race_course: 'SCM', date: '2026-02-01', time_seconds: 51, splits: [24.8, 26.2] },
    { race: '200 Freestyle', race_course: 'SCM', date: '2026-02-01', time_seconds: 113, splits: [27, 28, 29, 29] },
  ]
  assert.deepEqual(splitChoices(times).map(c => [c.distance, c.n]), [[100, 2], [200, 1]])
  const bias = splitBias(times, 100, 'Freestyle')
  assert.equal(bias.average, 1.7)
  assert.equal(bias.lapLength, 50)
})
