import { mondayFor } from './calendarDates.js'

export function localDateKey(value = new Date()) {
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function minutesFromTime(value) {
  const match = String(value || '').match(/^(\d{1,2}):(\d{2})/)
  if (!match) return null
  return Number(match[1]) * 60 + Number(match[2])
}

export function sessionDaypart(session) {
  const start = minutesFromTime(session.time || session.start_time)
  if (start !== null) return start < 12 * 60 ? 'AM' : 'PM'

  const label = `${session.label || ''} ${session.title || ''}`.toLowerCase()
  if (/\b(am|morning)\b/.test(label)) return 'AM'
  if (/\b(pm|afternoon|evening)\b/.test(label)) return 'PM'
  return null
}

// The session's end time has passed (an earlier day, or later today).
export function sessionEnded(session, now = new Date()) {
  if (!session || ['cancelled', 'dismissed'].includes(session.status)) return false
  const today = localDateKey(now)
  if (session.date < today) return true
  if (session.date > today) return false
  const start = minutesFromTime(session.time || session.start_time)
  let end = minutesFromTime(session.end_time)
  if (end === null) end = start === null ? null : start + 90
  return end !== null && now.getHours() * 60 + now.getMinutes() >= end
}

export function isSessionNear(session, now = new Date()) {
  if (!session || ['cancelled', 'completed', 'dismissed'].includes(session.status)) return false
  if (session.date !== localDateKey(now)) return false

  const currentMinutes = now.getHours() * 60 + now.getMinutes()
  const currentDaypart = currentMinutes < 12 * 60 ? 'AM' : 'PM'
  if (sessionDaypart(session) === currentDaypart) return true

  // Keep a session visible across the noon boundary when it is genuinely close.
  const start = minutesFromTime(session.time || session.start_time)
  if (start === null) return true
  let end = minutesFromTime(session.end_time)
  if (end === null || end < start) end = start + 120
  return currentMinutes >= start - 180 && currentMinutes <= end + 120
}

export function calendarSessions(calendar) {
  return (calendar || []).flatMap(day =>
    (day.items || []).map(item => ({ ...item, date: day.date, day_name: day.day_name }))
  )
}

export function weekStartKey(now = new Date()) {
  return localDateKey(mondayFor(now))
}

// How far ahead the desk always looks, so the next couple of days are there
// to plan even when they fall in next week (Sunday night planning Monday AM).
export const DESK_LOOKAHEAD_DAYS = 2

// The desk runs from this week's Monday to this Sunday, or to the end of the
// look-ahead if that reaches into next week.
export function deskWindow(now = new Date()) {
  const from = weekStartKey(now)
  const sunday = new Date(`${from}T12:00:00`)
  sunday.setDate(sunday.getDate() + 6)
  const ahead = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12)
  ahead.setDate(ahead.getDate() + DESK_LOOKAHEAD_DAYS)
  const to = localDateKey(ahead > sunday ? ahead : sunday)
  return { from, to }
}

// The calendar weeks the desk needs, by Monday: this week, plus next week
// once the look-ahead reaches into it.
export function deskWeekStarts(now = new Date()) {
  const { from, to } = deskWindow(now)
  const weeks = [from]
  const last = weekStartKey(new Date(`${to}T12:00:00`))
  if (last !== from) weeks.push(last)
  return weeks
}

export function weeklySessionQueue(calendar, now = new Date()) {
  const { from, to } = deskWindow(now)
  return calendarSessions(calendar)
    .filter(item => item.date >= from && item.date <= to)
    .filter(item => !['cancelled', 'completed', 'dismissed'].includes(item.status))
    // Someone else took it: once it's over there's nothing left for the coach to do.
    .filter(item => !(item.taken_by_other && sessionEnded(item, now)))
    .sort((a, b) => {
      if (a.status === 'active' && b.status !== 'active') return -1
      if (b.status === 'active' && a.status !== 'active') return 1
      return `${a.date}T${a.time || a.start_time || '23:59'}`.localeCompare(
        `${b.date}T${b.time || b.start_time || '23:59'}`
      )
    })
}

// Sessions that have already been and gone: this week's finished ones, and
// each week further back once the coach steps back. Cancelled and dismissed
// ones stay out. `reach` 1 is this week only; every step adds a week.
export function earlierSessions(calendar, reach, now = new Date(), queue = []) {
  if (!reach) return []
  const start = new Date(`${weekStartKey(now)}T12:00:00`)
  start.setDate(start.getDate() - 7 * (reach - 1))
  const from = localDateKey(start)
  const inQueue = new Set(queue.map(item => `${item.date}-${item.session_id || `slot-${item.slot_id}`}`))
  return calendarSessions(calendar)
    .filter(item => item.date >= from && !['cancelled', 'dismissed'].includes(item.status))
    .filter(item => sessionEnded(item, now))
    .filter(item => !inQueue.has(`${item.date}-${item.session_id || `slot-${item.slot_id}`}`))
    .sort((a, b) => `${a.date}T${a.time || a.start_time || '00:00'}`.localeCompare(`${b.date}T${b.time || b.start_time || '00:00'}`))
}

export function proximateSessions(calendar, now = new Date()) {
  return calendarSessions(calendar)
    .filter(item => isSessionNear(item, now))
    .sort((a, b) => {
      if (a.status === 'active' && b.status !== 'active') return -1
      if (b.status === 'active' && a.status !== 'active') return 1
      const nowMinutes = now.getHours() * 60 + now.getMinutes()
      const aDistance = Math.abs((minutesFromTime(a.time || a.start_time) ?? nowMinutes) - nowMinutes)
      const bDistance = Math.abs((minutesFromTime(b.time || b.start_time) ?? nowMinutes) - nowMinutes)
      return aDistance - bDistance
    })
}

export function matchingWeeklySessions(microcycles, session, dateKey) {
  const dayName = new Date(`${dateKey}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'long' }).toLowerCase()
  const candidates = (microcycles || []).flatMap(micro =>
    (micro.sessions || []).map(planned => ({ ...planned, _microcycle: micro }))
  )

  const sameDay = candidates.filter(planned => {
    if (planned.date) return planned.date === dateKey
    const day = String(planned.day || '').toLowerCase()
    return day === dayName || day.startsWith(dayName.slice(0, 3))
  })
  if (sameDay.length <= 1) return sameDay

  const wantedPart = sessionDaypart(session)
  const matchingPart = sameDay.filter(planned => sessionDaypart({
    time: planned.time || planned.start_time,
    label: `${planned.slot_label || ''} ${planned.day || ''}`,
  }) === wantedPart)
  return matchingPart.length > 0 ? matchingPart : sameDay
}
