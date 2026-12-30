// Filling in a register from the one already taken on Club Organiser. Only who was in and
// out changes: groups, notes and how they went stay. Nothing is saved until the coach saves.

/** The register with Club Organiser's ins and outs, and what the coach needs to know. */
export function applyClubOrganiser(entries, read, groupCount) {
  const present = new Set(read.present), absent = new Set(read.absent)
  const nobody = present.size + read.unknown.length === 0
  const known = id => present.has(id) || absent.has(id)
  const movedIn = [], movedOut = []
  const next = nobody ? entries : entries.map(e => {
    if (!known(e.swimmer_id)) return e
    const attended = present.has(e.swimmer_id)
    if (Boolean(e.attended) === attended) return { ...e, attended }
    ;(attended ? movedIn : movedOut).push(e.swimmer_name)
    return { ...e, attended, group_done: attended && groupCount === 1 ? 1 : e.group_done }
  })
  const here = new Set(entries.map(e => e.swimmer_id))
  return {
    entries: next,
    nobody,
    movedIn,
    movedOut,
    // Club Organiser can't say: left as they were. Those already out don't need a look.
    check: nobody ? [] : entries.filter(e => !known(e.swimmer_id) && e.attended).map(e => e.swimmer_name),
    unknown: read.unknown,
    offRegister: read.present.filter(id => !here.has(id)).length,
  }
}

/** What to tell the coach, one line each. */
export function importWords(result) {
  if (result.nobody) return ['Nobody is ticked on Club Organiser for this session, so nothing was changed.']
  const inCount = result.entries.filter(e => e.attended).length
  const list = names => names.join(', ')
  return [
    result.movedIn.length || result.movedOut.length
      ? `Filled in from Club Organiser: ${inCount} in. Check it, then save.`
      : `This matches Club Organiser: ${inCount} in. Save it if you haven't yet.`,
    result.movedIn.length && `Now in: ${list(result.movedIn)}.`,
    result.movedOut.length && `Now out: ${list(result.movedOut)}.`,
    result.check.length && `Not paired, or not on that sheet, so left in for you to check: ${list(result.check)}.`,
    result.unknown.length && `Ticked there but not paired with anyone here: ${list(result.unknown)}.`,
    result.offRegister && `${result.offRegister} ticked there ${result.offRegister === 1 ? "isn't" : "aren't"} on this register (not an active swimmer here).`,
  ].filter(Boolean)
}

/**
 * What to do with Club Organiser when the register opens, without being asked.
 * 'fill': this app hasn't saved one, so start from what is already ticked there (the club
 * hub may have taken it). 'compare': one is saved here, so only say if Club Organiser now
 * differs. null: nothing to read (a future session, a cancelled one, or a half-finished
 * register on this phone, which is never overwritten).
 */
export function autoReadPlan({ session, saved, dirty, today }) {
  if (!session || dirty) return null
  if (['cancelled', 'dismissed'].includes(session.status)) return null
  if (!session.date || session.date > today) return null
  return saved ? 'compare' : 'fill'
}

/** Club Organiser differs from the register saved here: what to tell the coach, or null if it matches. */
export function differenceWords(result) {
  if (result.nobody || (!result.movedIn.length && !result.movedOut.length)) return null
  const list = names => names.join(', ')
  return [
    'Club Organiser has changed since this register was saved here.',
    result.movedIn.length && `In there: ${list(result.movedIn)}.`,
    result.movedOut.length && `Out there: ${list(result.movedOut)}.`,
  ].filter(Boolean)
}
