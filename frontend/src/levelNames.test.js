import { test } from 'node:test'
import assert from 'node:assert/strict'
import { levelWords, levelNamesProblem, pluralWord } from './levelNames.js'

test('the usual words', () => {
  const w = levelWords(null)
  assert.equal(w.Squad, 'Squad')
  assert.equal(w.squads, 'squads')
  assert.equal(w.Sub_groups, 'Sub groups')
  assert.equal(w.sub_group, 'sub group')
})

test('a club that calls its squads groups', () => {
  const w = levelWords({ squad: 'Group', group: 'Sub group', sub_group: 'Lane group' })
  assert.equal(w.Squads, 'Groups')
  assert.equal(w.group, 'sub group')
  assert.equal(w.Sub_group, 'Lane group')
})

test('plurals', () => {
  assert.equal(pluralWord('Class'), 'Classes')
  assert.equal(pluralWord('Pod'), 'Pods')
})

test('problems', () => {
  assert.equal(levelNamesProblem({ squad: 'Squad', group: 'Group', sub_group: 'Sub group' }), '')
  assert.match(levelNamesProblem({ squad: 'Squad', group: 'squad', sub_group: 'Sub group' }), /different/)
  assert.match(levelNamesProblem({ squad: 'Squad', group: '', sub_group: 'Sub group' }), /Give each/)
  assert.match(levelNamesProblem({ squad: 'Squad 1', group: 'Group', sub_group: 'Sub group' }), /won't work/)
})
