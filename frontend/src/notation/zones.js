/* Training zones: how much of a session falls in each kind of work.

   The builder's intensity is one number on the common scale (Effort /20,
   6–21). The staff and the load counter think in zones (aerobic, threshold,
   VO2 …), so each set's metres and time are shared out into zones here, in
   code, rather than estimated by the AI.

   The default bands follow Sweetenham's (British Swimming) zones on the
   common scale. They are a starting point: a club can replace them.

   Rules, in this order (a round's note counts as part of each line's words):
   - HVO: an intensity of 21, or "HVO" / "max start", "max turn", "max finish",
     "max STF" with one intensity or none
   - an underwater set ("8 x 25 U/W") counts as underwater; underwater work in a
     swim ("long U/W off every wall") stays where it is and is counted on top
   - drills: proprioception (double arm, fists, breaststroke pull, scull); then
     drill/swim ("Dr/Sw", "50 Dr 50 Sw"), which is proprioception in a warm-up
     block (its name has "warm" in it), aerobic drill/swim at an aerobic
     intensity anywhere else, and a technique drill otherwise; then technique
     drills (drill, 6KR, 6K 3P, catch-up)
   - a set with "kick" in its description counts as kicking, whatever its
     intensity, because the load counter tracks kick separately
   - a set with no intensity counts as "unspecified", never guessed
   - otherwise the intensity decides: one intensity ([16]) puts the whole set
     in that zone; a mix or a build ([14-16], [12->18]) shares the set equally
     between the values given. 10 and under is recovery.
   - aerobic metres are split by kind: build/descend (a build, "desc", "neg
     split", "PB + 18, 15, 12"), fast/easy ("50F 50E"), drill/swim (above), pace hold ("hold",
     "PB + 12"), and steady for the rest
   Mirrored in backend/services/session_notation.py.
*/
import { nodeStats, parseEffort, appliesTo, sessionGroups } from './core.js'

export const DEFAULT_ZONE_BANDS = [
  { zone: 'recovery', below: 10.5 },   // 10 and under: purposeful slow, not aerobic
  { zone: 'aerobic', below: 16.5 },    // A1–A3
  { zone: 'threshold', below: 17.5 },  // AT
  { zone: 'vo2', below: 18.5 },        // MVO2
  { zone: 'lact_tol', below: 19.25 },  // LT
  { zone: 'race_pace', below: 20.5 },  // LP
  { zone: 'hvo', below: Infinity },    // 21: HVO
]

// 'aerobic' on its own is steady aerobic; the other aerobic kinds sit beside it
// and add up with it to all the aerobic work.
export const ZONE_KEYS = [
  'recovery', 'aerobic', 'aerobic_build', 'aerobic_fe', 'aerobic_pace', 'aerobic_drill', 'threshold', 'vo2', 'lact_tol', 'race_pace',
  'hvo', 'underwater', 'drill_prop', 'drill_tech', 'kicking', 'unspecified',
]

export function zoneOfValue(v, bands = DEFAULT_ZONE_BANDS){
  for (const b of bands) if (v < b.below) return b.zone
  return bands[bands.length - 1].zone
}

const KICK = /\bkick/i
const HVO = /\bhvo\b|\bmax\s*(?:start|turn|finish|stf)s?\b|\b(?:start|turn|finish|stf)s?\s*(?:hvo|max)\b/i
const UW = /\bu\s*[/.]\s*w|\buwk?s?\b|\bunder\s*-?\s*waters?\b/i
const NO_UW = /\bno\s+(?:u\s*[/.]\s*w\.?|uwk?s?|under\s*-?\s*waters?)/gi
// underwater work inside a swim (off the walls, on the turns) rather than an underwater set
const UW_FOCUS = /\bevery\b|\beach\b|\bturns?\b|\bwalls?\b|\blong(?:er)?\b|\bmust\b|\besp\b/i
const DRILL_PROP = /\bdouble\s*arms?\b|\bfists?\b|\b(?:brst|brs|br|breast(?:stroke)?)\.?\s*pull\b|\bscull(?:s|ing)?\b/i
// drill and swim in one set ("Dr/Sw", "50 Dr 50 Sw", "25 Drill 25 Swim")
const DRILL_SWIM = /\bdr(?:ill)?s?\b[^.]*?\bsw(?:im)?\b|\bsw(?:im)?\s*\/\s*dr(?:ill)?\b|\bd\s*\/\s*s\b/i
const WARM_UP = /warm/i
const DRILL_TECH = /\bdrills?\b|\bdr\b|\bd\s*\/\s*s\b|\b\d+\s*dr\b|\b\d+\s*k\s*r\b|\b\d+\s*kick\s*[rl]\b|\b\d+\s*k\s*\d+\s*p\b|\bcatch\s*-?\s*up\b/i
const BUILD = /\bbuil?d|\bbuid\b|\bdesc(?:end(?:ing)?)?\b|\bneg(?:ative)?\.?\s*spl|\bprogressive/i
const FAST_EASY = /\bf\s*\/\s*e\b|\b\d+\s*f\s+\d+\s*e\b|\bfast\b[^.]*?\beasy\b|\beasy\b[^.]*?\bfast\b/i
const PACE = /\bhold\b|\bhba\b|\bpace\b|\bpb\s*\+\s*\d/i

// "PB + 18, 15, 12" or "+20/15": targets that come down rep by rep
function descendingList(text){
  for (const m of text.matchAll(/\+\s*(\d+(?:\s*[,/]\s*\d+)+)/g)) {
    const nums = m[1].split(/[,/]/).map(Number)
    if (nums.every((v, i) => i === 0 || v < nums[i - 1])) return true
  }
  return false
}

function uwKind(text){
  const t = text.replace(NO_UW, ' ')
  if (!UW.test(t)) return null
  return UW_FOCUS.test(t) ? 'focus' : 'set'
}

// Which kind of aerobic work a set is: build/descend, fast/easy, a pace held, or steady.
export function aerobicKind(text, eff){
  if (/->|→|>/.test(String(eff || '')) || BUILD.test(text) || descendingList(text)) return 'aerobic_build'
  if (FAST_EASY.test(text)) return 'aerobic_fe'
  if (PACE.test(text)) return 'aerobic_pace'
  return 'aerobic'
}

function emptyZones(){
  const o = {}
  ZONE_KEYS.forEach(k => { o[k] = { dist: 0, time: 0 } })
  return o
}

function put(acc, z, dist, time){ acc[z].dist += dist; acc[z].time += time }

// The order matters: HVO, then an underwater set, then drills, then kick, then the
// intensity. A round's note counts as part of each of its lines' words.
function addLine(acc, n, k, bands, context, focus, warm){
  // the coach talking isn't training: it has no zone
  if (n.talk != null) return
  const st = nodeStats(n)
  const dist = st.dist * k, time = st.time * k
  if (!dist && !time) return
  const text = [context, String(n.desc || '')].filter(Boolean).join(' ')
  const nums = parseEffort(n.eff) ? (String(n.eff).match(/\d+(?:\.\d+)?/g) || []).map(Number) : []
  const hvoBand = bands[bands.length - 1]
  const allHvo = nums.length > 0 && nums.every(v => zoneOfValue(v, bands) === hvoBand.zone)
  if (allHvo || (HVO.test(text) && nums.length <= 1)) return put(acc, 'hvo', dist, time)
  const uw = uwKind(text)
  if (uw === 'set') return put(acc, 'underwater', dist, time)
  if (uw === 'focus' && focus) focus.dist += dist
  if (DRILL_PROP.test(text)) return put(acc, 'drill_prop', dist, time)
  if (DRILL_SWIM.test(text)) {
    // drill/swim in the warm-up is for feel; in a main set at an aerobic level it is aerobic work
    if (warm) return put(acc, 'drill_prop', dist, time)
    if (nums.some(v => zoneOfValue(v, bands) === 'aerobic')) {
      const share = 1 / nums.length
      nums.forEach(v => {
        const z = zoneOfValue(v, bands)
        put(acc, z === 'aerobic' ? 'aerobic_drill' : z, dist * share, time * share)
      })
      return
    }
    return put(acc, 'drill_tech', dist, time)
  }
  if (DRILL_TECH.test(text)) return put(acc, 'drill_tech', dist, time)
  if (KICK.test(text)) return put(acc, 'kicking', dist, time)
  if (!nums.length) return put(acc, 'unspecified', dist, time)
  const share = 1 / nums.length
  nums.forEach(v => {
    let z = zoneOfValue(v, bands)
    if (z === 'aerobic') z = aerobicKind(text, n.eff)
    put(acc, z, dist * share, time * share)
  })
}

function walkItems(acc, items, k, bands, context = '', focus = null, warm = false){
  for (const n of items || []) {
    if (n.t === 'round') walkItems(acc, n.items, k * (n.times || 0), bands, [context, n.note].filter(Boolean).join(' '), focus, warm)
    else addLine(acc, n, k, bands, context, focus, warm)
  }
}

// Zones for a list of items (a block, or a round's contents).
export function itemZones(items, bands = DEFAULT_ZONE_BANDS){
  const acc = emptyZones()
  walkItems(acc, items, 1, bands)
  return acc
}

// Zones for each group in a session: the shared blocks plus the group's own.
// uw_focus is the metres of swims with underwater work in them (off the walls),
// counted on top: those metres stay in their own zone.
export function sessionZones(s, bands = DEFAULT_ZONE_BANDS){
  return sessionGroups(s).map(({ id: gid, name: g }) => {
    const acc = emptyZones()
    const focus = { dist: 0 }
    for (const b of s.blocks || []) if (b.kind !== 'notes' && appliesTo(b, gid)) walkItems(acc, b.items, 1, bands, '', focus, WARM_UP.test(String(b.name || '')))
    return { g, gid, zones: acc, uw_focus: focus.dist }
  })
}
