// What the coach (or, when linked, the club hub) calls squads, groups and sub groups.
// Most clubs say squad / group / sub group; some call their squads "groups", and then
// a group's splits are "sub groups". Pages use these words in place of the bare ones:
//   const w = useLevelWords();  w.Squad, w.squads, w.Groups, w.sub_group ...

export const DEFAULT_LEVEL_NAMES = { squad: 'Squad', group: 'Group', sub_group: 'Sub group' }
export const LEVELS = ['squad', 'group', 'sub_group']

export function pluralWord(word) {
  return word + (/(s|x|z|ch|sh)$/i.test(word) ? 'es' : 's')
}

const capital = level => level.charAt(0).toUpperCase() + level.slice(1)

/** Every form a page needs: squad, squads, Squad, Squads; group, groups, Group, Groups; sub_group, sub_groups, Sub_group, Sub_groups. */
export function levelWords(names) {
  const out = {}
  for (const level of LEVELS) {
    const raw = String(names?.[level] || '').trim()
    const word = raw || DEFAULT_LEVEL_NAMES[level]
    out[level] = word.toLowerCase()
    out[level + 's'] = pluralWord(word).toLowerCase()
    out[capital(level)] = word
    out[capital(level) + 's'] = pluralWord(word)
  }
  return out
}

/** Problems with a set of names the coach typed, or '' when they're fine (the server checks the same). */
export function levelNamesProblem(names) {
  const seen = new Set()
  for (const level of LEVELS) {
    const word = String(names?.[level] || '').replace(/\s+/g, ' ').trim()
    if (!word) return 'Give each level a name.'
    if (word.length > 24 || !/^[A-Za-z][A-Za-z '-]*$/.test(word)) return `"${word}" won't work as a name. Use letters, spaces or hyphens.`
    if (seen.has(word.toLowerCase())) return 'Each level needs a different name.'
    seen.add(word.toLowerCase())
  }
  return ''
}
