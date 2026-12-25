// How the Club Organiser screens sign in: with the login kept on the server when there is
// one, otherwise with the username and password typed on the page (used once, not kept).

// Whether there is a sign-in to use right now.
export function canSignIn(credentials) {
  return Boolean(credentials.connected || (credentials.username.trim() && credentials.password))
}

// The request body for a call that signs in. With a stored login the server uses that one,
// so neither the username nor the password is sent.
export function loginBody(credentials) {
  const body = { club_no: credentials.clubNo.trim(), section_no: credentials.sectionNo.trim() }
  if (!credentials.connected) {
    body.username = credentials.username.trim()
    body.password = credentials.password
  }
  return body
}

// What a send's status means to the coach, in a few words and whether it needs them to act.
export function sendWords(send) {
  if (!send) return { text: '', needsYou: false, done: true }
  switch (send.status) {
    case 'queued': return { text: 'Waiting to send to Club Organiser…', needsYou: false, done: false }
    case 'sending': return { text: 'Sending to Club Organiser…', needsYou: false, done: false }
    case 'sent': return { text: send.message || 'Sent to Club Organiser.', needsYou: (send.unpaired_names || send.detail?.unpaired || []).length > 0, done: true }
    case 'partial': return { text: send.message || 'Some could not be sent.', needsYou: true, done: true }
    case 'failed': return { text: send.message || 'Could not send to Club Organiser.', needsYou: true, done: true }
    case 'needs_login': return { text: send.message || 'Reconnect Club Organiser in Settings.', needsYou: true, done: true }
    case 'skipped': return { text: send.message || 'Not sent to Club Organiser.', needsYou: false, done: true }
    default: return { text: send.message || '', needsYou: false, done: true }
  }
}
