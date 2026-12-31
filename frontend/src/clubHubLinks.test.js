import { test } from 'node:test'
import assert from 'node:assert/strict'
import { askWords, changeWords, clubHubCheck, noticeWords, visitorEntry, visitorMatches, confidenceWords, defaultSelection, hubChoices, pairsToSave } from './clubHubLinks.js'

const suggestions = [
  { swimmer_id: 1, hub_id: '1234567', hub_name: 'Anna Brooks', confidence: 'same Tiref' },
  { swimmer_id: 2, hub_id: 'T0001', hub_name: 'Zed Quill', confidence: 'same name and date of birth' },
  { swimmer_id: 3, hub_id: '222', hub_name: 'Remy Dove', confidence: 'same name, different date of birth' },
  { swimmer_id: 4, hub_id: '301', hub_name: 'Ottilie Jane Vance', confidence: 'close name' },
]

test('only the certain suggestions start ticked', () => {
  assert.deepEqual(defaultSelection(suggestions), {
    '1:1234567': true, '2:T0001': true, '3:222': false, '4:301': false,
  })
})

test('one pair per swimmer and per hub ID', () => {
  const selected = defaultSelection(suggestions)
  const freeHub = [{ id: '900', name: 'Pia Marlowe' }]
  const pairs = pairsToSave(suggestions, selected, { 5: '900', 6: '1234567', 7: '' }, freeHub)
  assert.deepEqual(pairs, [
    { swimmer_id: 1, hub_id: '1234567', hub_name: 'Anna Brooks' },
    { swimmer_id: 2, hub_id: 'T0001', hub_name: 'Zed Quill' },
    { swimmer_id: 5, hub_id: '900', hub_name: 'Pia Marlowe' },
  ])
})

test('choices are grouped by squad, paused and left last, without ones picked elsewhere', () => {
  const freeHub = [
    { id: '1', name: 'A', squad: 'Silver 1', status: 'active' },
    { id: '2', name: 'B', squad: 'Bronze', status: 'active' },
    { id: '3', name: 'C', squad: 'Silver 1', status: 'left' },
    { id: '4', name: 'D', squad: 'Bronze', status: 'paused' },
    { id: '5', name: 'E', squad: 'Bronze', status: 'active' },
  ]
  const groups = hubChoices(freeHub, { 10: '5', 11: '' }, 11)
  assert.deepEqual(groups.map(g => [g.squad, g.swimmers.map(s => s.id)]), [
    ['Bronze', ['2']], ['Silver 1', ['1']], ['Paused', ['4']], ['Left', ['3']],
  ])
})

test('the less certain ones say to check them', () => {
  assert.equal(confidenceWords('same Tiref'), 'same Tiref')
  assert.match(confidenceWords('close name, same date of birth'), /check this one/)
  assert.match(confidenceWords('same name, different date of birth'), /different date of birth/)
})

test('changes from the hub read plainly', () => {
  assert.equal(changeWords({ field: 'squad', old: 'Silver 1', new: 'Gold' }), 'squad Silver 1 → Gold')
  assert.equal(changeWords({ field: 'dob', old: null, new: '2012-03-04' }), 'date of birth 2012-03-04')
  assert.equal(changeWords({ field: 'active', old: 'True', new: 'False' }), 'left the club (off the squad here)')
  assert.equal(changeWords({ field: 'status', old: 'active', new: 'sabbatical' }), 'on sabbatical (paused in the hub)')
  assert.equal(changeWords({ field: 'added', old: null, new: 'Silver 1' }), 'new in the hub: added here (Silver 1)')
  assert.equal(changeWords({ field: 'club_organiser', old: '900', new: '901' }), 'Club Organiser number 901 (was 900)')
})

test('the check as a page opens never holds it up', async () => {
  assert.equal(await clubHubCheck(async () => ({ checked: true, changed: 3 })), 3)
  assert.equal(await clubHubCheck(async () => { throw new Error('offline') }), 0)
  assert.equal(await clubHubCheck(() => new Promise(() => {}), 20), 0)
})

test('the visitor search finds by name and leaves out who is already on the register', () => {
  const choices = [
    { hub_id: '1', name: 'Gold Visitor', squad: 'Gold', swimmer_id: null },
    { hub_id: '2', name: 'Golda Mayfield', squad: 'Bronze', swimmer_id: 7 },
    { hub_id: '3', name: 'Remy Dove', squad: 'Gold', swimmer_id: null },
  ]
  assert.deepEqual(visitorMatches(choices, 'gold', new Set([7])).map(c => c.hub_id), ['1'])
  assert.deepEqual(visitorMatches(choices, 'dove remy', new Set()).map(c => c.hub_id), ['3'])
  const row = visitorEntry({ swimmer_id: 9, swimmer_name: 'Gold Visitor', squad: 'Gold' })
  assert.equal(row.attended, true)
  assert.equal(row.expected, false)
  assert.equal(row.visitor, true)
})

test('asks and notices read plainly', () => {
  assert.equal(askWords({ kind: 'move', target: 'Gold', effective: '2027-01-05' }), 'move to Gold from 5 Jan')
  assert.equal(askWords({ kind: 'leave', target: 'Left', effective: '2027-01-01' }), 'left the club on 1 Jan')
  assert.equal(noticeWords({ type: 'new_swimmer', squad: 'Silver 1' }).text, 'is new in Silver 1: put them in a group.')
  assert.equal(noticeWords({ type: 'left' }).text, 'has left the club.')
  const declined = noticeWords({ type: 'declined', ask: 'move', target: 'Gold', effective: '2027-01-05', decided_by: 'Head Coach', answer: 'After the gala' })
  assert.equal(declined.text, 'moving to Gold from 5 Jan: declined in the club hub.')
  assert.equal(declined.detail, 'Head Coach: After the gala')
})
