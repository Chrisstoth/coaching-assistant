import assert from 'node:assert/strict'
import {
  buildSessionPrintHtml,
  energyPresentation,
  formatSetHtml,
} from '../src/sessionPresentation.js'

const custom = {
  club_name: 'Test Club',
  logo_data_url: 'data:image/png;base64,abc',
  terminology_name: 'Colour system',
  terminology_levels: [
    { id: 'red', label: 'Red', description: 'Hard aerobic power', colour: '#dc2626', canonical_zone: 'vo2' },
  ],
}

assert.equal(energyPresentation('vo2', custom).label, 'Red')
assert.match(formatSetHtml('8 x 100 free @ 1:30 Red (hold form)', custom), /set-dose/)
assert.match(formatSetHtml('8 x 100 free @ 1:30 Red (hold form)', custom), /set-sendoff/)
assert.match(formatSetHtml('8 x 100 free @ 1:30 Red (hold form)', custom), /set-energy/)
assert.match(formatSetHtml('8 x 100 free @ 1:30 Red (hold form)', custom), /<em>/)

const oneGroup = buildSessionPrintHtml({
  session: {
    title: '<script>alert(1)</script>',
    date: '2026-08-27',
    energy_system_focus: 'vo2',
    groups: [{ group_number: 1, description: 'Everyone', sets: { raw: '8 x 100 @ 1:30 Red' } }],
  },
  settings: custom,
  autoPrint: false,
})
assert.match(oneGroup, /groups-grid count-1/)
assert.match(oneGroup, /Whole squad/)
assert.match(oneGroup, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/)
assert.doesNotMatch(oneGroup, /<script>alert\(1\)<\/script>/)

const oneUsedOfThree = buildSessionPrintHtml({
  session: { groups: { 1: { sets: ['400 easy'] }, 2: { sets: '' }, 3: { sets: '' } } },
  settings: custom,
  autoPrint: false,
})
assert.match(oneUsedOfThree, /groups-grid count-1/)
assert.match(oneUsedOfThree, /Whole squad/)
assert.doesNotMatch(oneUsedOfThree, /Group 2/)

const threeGroups = buildSessionPrintHtml({
  session: { groups: { 1: { sets: ['A'] }, 2: { sets: ['B'] }, 3: { sets: ['C'] } } },
  settings: custom,
  autoPrint: false,
})
assert.match(threeGroups, /groups-grid count-3/)
assert.match(threeGroups, /Group 1/)


// Each set prints as aligned columns: dose left, wording middle, effort then
// clock on the right — and a prescribed rest never reads as a send-off.
const columns = buildSessionPrintHtml({
  session: {
    groups: [{
      group_number: 1,
      sets: { raw: [
        'Warm up:',
        '400 choice',
        '8 x 50 kick with 20s rest',
        '3x:',
        '  4 x 100 free @ 1:30 Red',
      ].join('\n') },
    }],
  },
  settings: custom,
  autoPrint: false,
})
assert.match(columns, /class="set-row is-columns"/)
assert.match(columns, /<b class="col-dose">8 × 50<\/b>/)
assert.match(columns, /<span class="col-what">kick<\/span>/)
assert.match(columns, /class="col-clock is-rest"><i>rest<\/i> 20s/)
assert.match(columns, /class="col-clock is-sendoff">@ 1:30/)
assert.match(columns, /class="col-effort" style="--energy:#dc2626">Red/)
assert.match(columns, /class="set-row is-heading">Warm up/)
assert.match(columns, /class="set-row is-repeat"/)
assert.match(columns, /class="set-row is-nested"/)
// The rows carry the metres when the group never recorded a total.
assert.match(columns, /class="group-total">2,000m/)

const noSets = buildSessionPrintHtml({ session: { groups: [{ group_number: 1, description: 'Whole squad' }] }, settings: custom, autoPrint: false })
assert.match(noSets, /No sets recorded/)

console.log('session presentation checks passed')

// Zone names come from the coach's intensity scale.
{
  const { levelsFromScale, zoneNameChoices, LANEWATCH_ZONE_NAMES } = await import('../src/sessionPresentation.js')
  const maglischo = { key: 'maglischo', name: 'Maglischo energy systems', zones: [
    { label: 'REC', lo: 0, c: 8, note: 'recovery' }, { label: 'EN1', lo: 9.5, c: 12.5, note: 'basic endurance' },
    { label: 'EN2', lo: 15.5, c: 16.5, note: 'threshold endurance' }, { label: 'EN3', lo: 17.5, c: 18 },
    { label: 'SP1', lo: 18.5, c: 19 }, { label: 'SP2', lo: 19.25, c: 20 }, { label: 'SP3', lo: 20.5, c: 21 }] }
  const levels = levelsFromScale(maglischo)
  assert.deepEqual(levels.map(l => l.label), ['REC', 'EN1', 'EN2', 'EN3', 'SP1', 'SP2', 'SP3'])
  assert.deepEqual(levels.map(l => l.canonical_zone), ['recovery', 'aerobic', 'threshold', 'vo2', 'lact_tol', 'race_pace', 'sprint'])
  assert.equal(levels[1].description, 'basic endurance')
  assert.equal(levels[3].description, 'VO2', 'a zone with no note is described by its tracking zone')
  assert.ok(levels.every(l => /^#[0-9a-f]{6}$/.test(l.colour)))
  const white = levelsFromScale({ zones: [{ label: 'White', c: 10, color: '#F1F2F4' }, { label: 'Red', c: 17, color: '#D62839' }] })
  assert.equal(white[0].colour, '#9ca3af', 'a near-white zone is greyed so it shows on paper')
  assert.equal(white[1].colour, '#d62839')
  assert.equal(levelsFromScale({ zones: [] })[0].label, 'Recovery', 'no named zones: LaneWatch names')

  const choices = zoneNameChoices({
    standard: [{ key: 'effort20', name: 'Effort /20', numeric: true }, { ...maglischo, hidden: false },
               { key: 'rpe', name: 'RPE', hidden: true, zones: [{ label: '1', c: 7 }] }],
    custom: [{ key: 'c-1', name: 'BPSC HR colours', zones: [{ label: 'Red', c: 17 }] }],
  })
  assert.deepEqual(choices.map(c => c.name), [LANEWATCH_ZONE_NAMES, 'Maglischo energy systems', 'BPSC HR colours'],
    'numbers-only and hidden scales bring no names')
}
console.log('zone names from scales: ok')
