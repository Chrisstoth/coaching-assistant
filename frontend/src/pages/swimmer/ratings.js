// What a swimmer rates, out of 5 to one decimal (the server's swimmer_notes.RATINGS).
export const SESSION_RATINGS = [
  ['attitude', 'Attitude'],
  ['execution', 'Execution', 'Did you swim the sets as they were written?'],
  ['energy_before', 'Energy before'],
  ['energy_after', 'Energy after'],
  ['discipline', 'Discipline', 'Walls, streamlines, turns, on the clock'],
]
export const LAND_RATINGS = [
  ['effort', 'Effort', '1 easy · 5 all I had'],
  ['energy_before', 'Energy before'],
  ['energy_after', 'Energy after'],
  ['technique', 'Technique'],
  ['power', 'Power'],
]
export const MEET_RATINGS = [['overall', 'The gala overall']]
export const SWIM_RATINGS = [
  ['plan', 'Plan execution', 'Did you race it the way you planned?'],
  ['feel', 'Feel'],
  ['energy_before', 'Energy before'],
  ['energy_after', 'Energy after'],
  ['attitude', 'Attitude'],
  ['nerves', 'Pre-race nerves', '1 calm · 5 very nervous'],
]

/** Only the ratings they actually set. */
export const setRatings = values => Object.fromEntries(Object.entries(values || {}).filter(([, v]) => v != null))

/** "Attitude 4.0 · Feel 3.5", in the order of the list. */
export function ratingsText(ratings, list) {
  return list.filter(([k]) => ratings?.[k] != null).map(([k, label]) => `${label} ${Number(ratings[k]).toFixed(1)}`).join(' · ')
}
