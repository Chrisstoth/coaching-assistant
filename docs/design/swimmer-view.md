# Swimmer view

Status: design agreed 2026-12-21, not built yet.

A swimmer (and, for younger swimmers, a parent) logs in and sees their own
training: sessions coming up, attendance, load, results, meets, the season plan,
and goals. They also keep their own goals and private debriefs. The coach side
and the swimmer side are kept apart. The swimmer side has its own staff, so
nothing private can leak into the coach's chat by accident.

## Decisions

- **Logins.** The coach taps *Invite* on a swimmer's page and gets a personal
  link to send. The swimmer opens it once and sets a PIN. The coach can turn
  access off at any time. No emails or passwords to manage.
- **Parents.** An under-18 can't finish setting up until a parent ticks consent
  (name and date are stored). Under-13s also get a parent login that sees the
  same view.
- **Two separate sides.** A swimmer token is a different kind of token from the
  coach's. Every existing coach page refuses it. The swimmer side has its own
  `/me` pages, and these only return that one swimmer's data.
- **Separate staff.** The swimmer side has its own worker(s). The coach's
  workers (staff room, front desk, Jess, Maggie and the rest) never see the
  swimmer side's private tables, and the swimmer worker never sees the coach's
  notes. A test checks this, so a future change can't quietly connect them.
- **Private debriefs.** Seen only by the swimmer and their parent. They are not
  shared with the coach, and no share button exists. (See the safeguarding
  question below.)
- **Two goal lists.**
  - Coach goals: the existing `swimmer_targets` list. The swimmer sees it but
    can't change it.
  - Swimmer goals: a new, separate list. The swimmer sets the goals and rates
    themselves against them. The coach can see them and the ratings but can't
    change them. They never go into the Season Planner's copy or the athlete
    plan.
  - Goal updates (agreed 2026-12-21): on each of their own goals the swimmer
    can add short dated updates (up to 280 characters, with a 1–5 rating)
    and see their progress as a weekly chart. The coach can read the updates
    but can't reply to them or change them. Updates are free text, so they
    are screened like any other text crossing to the coach side.
  - Goals guide: a SMART page (Specific, Measurable, Achievable, Relevant,
    Time-bound) with a swimming example, vague against SMART, and the three
    kinds of goal: process, performance and outcome. It opens next to "Add
    a goal". It's static text, so it costs nothing.
- **Home and plan screens.** Home shows the results of the latest meet they
  swam (time, place, PB mark for each swim) instead of a single PB, plus the
  next meet. The season plan lists every meet with its dates and week;
  tapping a meet jumps to that week.
- **What the swimmer sees.** Facts and plans: their sessions (marked Ready),
  attendance, load, times and PBs, meet entries and schedules, their group's
  season plan, and coach goals (read-only). They do **not** see coach
  observations, register response taps, the AI profile, AI reads of sessions,
  staff notes or right now notes.
- **Profile interview.** The swimmer can answer the same foundation-profile
  interview. Their answers go to the coach as an offer. The coach chooses what,
  if anything, to fold into the coach's own profile. Nothing changes until the
  coach does that.

## Reuse what the app already has (agreed 2026-12-21)

The swimmer side uses the coach side's own pieces, in read-only form, behind
the `/me` routes. No second set of code to keep up to date.

- **Session sheet.** Same `buildSessionPrintHtml` sheet and PDF as the coach's
  (frontend/src/sessionPresentation.js), with "My group" or "All of today's
  groups". The server builds the swimmer's copy without `coach_intent` and
  without `individual_mods`: the sheet prints every swimmer's notes by name, so
  those must never be sent to a swimmer. Remove them on the server, not just
  hide them on the page. Shown once the session is marked Ready.
- **Load.** Same numbers as `SwimmerLoad` (`swimmer_session_loads`), plus a
  day chart with AM and PM side by side (AM = a session starting before 12:00)
  and ranges of week, 4 weeks and season. Needs a `by=day` option on the load
  endpoint.
- **Times.** `TimesHistory` as it is: their own swims only, with event picker,
  ranges, drag and zoom, the swim table, the PB and the goal line. Add
  short course / long course and "PBs only" filters.
- **Season plan.** The planner (`mountPlanner`) in its locked mode, opened on
  their own line. The server sends a cut-down plan and roster: their group's
  branch, their own weeks and their own goals, and nobody else's. The planner
  normally loads the whole squad, so this cut-down must happen on the server.
  With one line instead of the whole squad there's room for planned against
  done per week, blocks, meets, and a week card.

### Changed 2026-12-22

- **Sessions are cards, not days.** Coming up first, then the ones already
  swum, with older ones on request (`GET /me/session-list`). Opening a card
  shows its sheet (`GET /me/sessions/{id}`), lines tappable for notes.
- **The PDF is the coach's PDF.** "Open the PDF" draws the Session Builder's
  own PDF (`notation/sessionPdf.js`) from `GET /me/sessions/{id}/pdf`: the
  builder session less its aims, its notes blocks and who is in each group
  (`swimmer_side.pdf_builder`). A session with no written plan falls back to
  the HTML sheet.
- **Load is the coach's chart.** `LoadExplorer` is shared by the coach's
  Training tab and the swimmer's Load page: weeks stacked by zone, the picked
  week in full, then each session. Kinds of work (aerobic kept split into its
  kinds) and each session in the week switch on and off; everything starts on.
  The per-day AM/PM chart is gone.
- **Attendance as the coach sees it** (`GET /me/attendance`, the same
  `build_attendance_stats`), on the Load page, through the shared
  `AttendanceStats` card.
- **Race notes from where the race is.** A Note button by each swim in the
  Times table and on each race of Home's last meet.
- **No pool length, no PB.** A swim with no course is shown apart ("pool
  length not set") and never marked a PB. Typed gala results now need the
  gala's course; setting a gala's course moves its swims into that pool.

### Both profiles laid out again (2026-12-22)

Coach's swimmer page: header is name, age and school year, with "Ask the staff"
(a sheet over the page) and Edit under it. Tabs:

- **Overview**: the week key (macro / meso / micro from the season plan,
  `swimmer_overview.week_key`), cards pointing to Training, Racing and Profile,
  attendance week on week, the next gala with events by day, the athlete plan.
- **Training**: attendance (summary, weekly, by slot) with the usual sessions
  folded underneath, load events and availability (each added with a +), then
  distance, block, readiness and the rest.
- **Racing**: target events (folded), the galas calendar (next six months,
  coloured A / B / C, solid when entered or targeted, a strip for how bunched
  they are), gala and race notes (pick a gala, note on it or on each race),
  goals, the racing story and the analyses.
- **Times**: how they split (front half against back half, by distance and
  stroke), the times chart; a swim opens to its splits and a LaneWatch link
  (`LANEWATCH_RACE_URL`, `{id}` for the race).
- **Profile**: as before, plus the swimmer-view access card.
- **Notes**: observations, and what the staff raised about this swimmer (notes
  naming more than three swimmers are squad-wide and left out).

Swimmer side, five tabs: **Home** (week key, next session and whether its plan
is up, this week's sessions, attendance as the coach sees it, their usual
sessions, which they set themselves), **Training** (training goals as a board
with a weekly rating and a few words, then the session cards, then load),
**Racing** (galas they're aiming at, racing goals and the coach's goals, the
same galas calendar, the last meet), **Times** (as the coach's, with the split
bias), **Plan**. A swimmer's own goals have a kind: training, racing, or a gala
(`meet_id`). AI notes from conversation wait for the swimmer AI (not in the pilot).

## Adults-only pilot, no cost (agreed 2026-12-21)

Before anything else, a pilot with the over-18s only:
- **Invites only for swimmers who are 18 or over,** checked against date of
  birth on the server. No parent consent or parent login is needed.
- **No AI at all,** so it costs nothing: no swimmer worker, no voice, no
  Stripe, no credit.
- **In:** logins (invite link and PIN), the rules page, home, session sheet and
  PDF, load, times, season plan, coach goals (read-only), and their own goals
  and ratings.
- **Out until later:** private debriefs (they need the safety check), AI,
  payments, parents, and the welfare officer login.
- **Still applies:** no-messaging rules, the allow-list of fields, and the
  rules page with the welfare officer's details and Samaritans (116 123).
- The welfare officer should still be told about the pilot. Lighter than the
  full sign-off, because everyone in it is an adult.

## No messaging, either way (agreed 2026-12-21)

The app is **not** a channel between coaches and swimmers. It has no messaging,
and nothing else can be used as messaging. This follows Swim England Wavepower:
no private one-to-one digital contact between an adult and a young person.
Conversations happen face to face, at sessions.

Rules the code must keep to:
- **Coach to swimmer: training content only.** Swimmers see set text, times,
  dates, goal labels and target times, and meet entries. Swimmers never see
  coach-written free text that isn't training content: coach notes, intent,
  observations, register taps, individual mods for other swimmers, goal
  descriptions, staff notes, right now notes, debrief text.
- **Swimmer to coach: structured or one-off only.** That covers swimmer goals
  (label, event, time), ratings (numbers) and profile-interview answers. Nothing
  can be replied to: no threads, no comments on comments, no notifications that
  carry text.
- **Screened at the border.** Any free text crossing either way gets a cheap
  check first: a session line for one swimmer, a goal label, a profile answer.
  Text that reads like a message (contact details, "call me", meeting
  arrangements, personal remarks) is held back with a plain explanation, and
  the held item is logged.
- **Nothing hidden.** For under-18s, the parent sees everything the swimmer sees
  and everything they send. The one exception is sessions (see below). The welfare officer can open a log of what crossed.
  Edits keep their history.
- **Workers don't carry messages.** If a swimmer asks the swimmer worker to
  "tell my coach…", the worker says to talk to the coach at the next session
  and offers to help them work out what to say (that stays private). Coach-side
  workers refuse "tell [swimmer]…" in the same way.
- **The app pushes face to face.** The swimmer home has a standing "Talk to your
  coach at a session" card. The debrief and goals screens nudge the same way
  (for example, "Worth raising with your coach at Thursday's session?") with the
  next session's date.

## Who sees sessions, and when (agreed 2026-12-21)

- A session is between the coach and the swimmers.
- **Swimmers** see a session ahead of time, once it's marked Ready.
- **Parents** see a session only after it has finished, meaning after its end
  time (or the end of the day if it has no end time).
- **Openness inside the squad:** a swimmer sees every group's session on that
  day, not just their own. Nothing is written for one swimmer in secret.
- A one-swimmer session (away / special) shows in the day's list like the
  others. Its text must never give a health reason; the border check holds it
  back if it does.

## Safeguarding in private debriefs (proposed 2026-12-21)

This follows what AI platforms do now, plus the UK youth-service rule of
"confidential unless we're worried about your safety" (Childline and Kooth
work this way):

1. **Said up front,** on the rules page and on the debrief screen: "Your
   debriefs are private, unless something you write makes us worried about your
   safety."
2. **Checked on every save.** A small safety check runs on each private debrief,
   even with AI turned off. The club pays for it, not the swimmer, and it costs
   pennies a month.
3. **Help shown straight away** when the check flags something: Childline 0800
   1111, Samaritans 116 123, text SHOUT to 85258, and 999 if they're in danger
   now.
4. **A person decides, not the app.** The **welfare officer** (with a deputy as
   backup) gets an alert with the swimmer's name, the date, the kind of concern
   and *only the flagged passage*. They never see the rest of the debrief or
   any earlier ones. They then follow the club's Wavepower procedure.
5. **Parents aren't told automatically.** OpenAI alerts parents, but here the
   concern may be about home, so the welfare officer decides who is told.
6. **The coach is never alerted by the app,** and coach-side workers never see
   these alerts. The concern may be about the coach. Anything the coach needs to
   know comes from the welfare officer, in person.
7. **The swimmer is told** that the passage went to the welfare officer. No
   hidden reporting.

**Club sign-off gate.** The swimmer side is off for the whole club until the
welfare officer approves it in their own login. Only they can switch it on, and
switching it off logs every swimmer and parent out straight away. Coaches can't
switch it on. Before approving, the club should also complete a short data
protection impact assessment, because the app holds children's data, some of
it about health, and the ICO's Children's Code applies.

This needs a third login: **welfare officer.** It sees only the safety alerts
and the border log. It sees no training data and no coach pages.

## Rules page (first use, always one tap away)

Shown at first use to the swimmer and, for under-18s, the parent. Both accept
it, and a new version needs accepting again. Since 2026-12-25 this page is the
terms of use: see "Terms of use" below for what was built.

- **What the app is for:** your own training, your goals, getting ready for
  meets.
- **What we encourage:** talking to your coach face to face at sessions, honest
  self-ratings, asking for help early.
- **What to avoid:** sharing your link or PIN, using the app to try to contact
  anyone, posting screenshots of training data, treating the AI as a doctor or
  physio.
- **Who sees what:** your debriefs (only you and your parent), your goals and
  ratings (your coach can see them but can't change them), your coach's goals
  for you (you can see them but can't change them).
- **The AI:** it's a computer, not a person. What it costs, and that you can
  turn it off.
- **Worried about something:** the welfare officer's name and contact (set in
  Settings), Childline 0800 1111.

The coach side has a matching short card: no contact through the app, and
what swimmers can and can't see.

## AI is optional and paid for by the swimmer (agreed 2026-12-21)

- **AI off by default.** Everything that isn't AI works free: data views, goals,
  typed self-ratings, typed debriefs. For under-18s, a parent turns AI on.
- **Credit.** AI use (the swimmer worker, voice through Whisper, debrief help)
  runs against a credit balance in pounds. When the balance reaches zero, AI
  stops; nothing goes into debt. The swimmer and parent see the balance, what
  each use cost and a daily cap.
- **Metering.** `ai_usage_logs` already logs every call's cost. Add
  `swimmer_access_id` to it, deduct each call from `swimmer_credit`, and check
  the balance and cap *before* each call.
- **Paying is in the app.** Stripe Checkout, from the parent login only (or an
  adult swimmer's own). It buys prepaid credit, with a minimum top-up so card
  fees don't eat it. There's no auto-renew. Price = API cost plus a margin that
  covers Stripe's fee. Unused credit is refunded when a swimmer leaves.
- **The coach's own API use is kept apart.** The swimmer side gets its own
  Anthropic workspace key and its own OpenAI project key, each with a hard
  monthly spend limit set at the provider. A bug can't touch the coach's
  allowance, and the app also enforces a club-wide monthly ceiling.
- **Models.** Cheap by default: Haiku 5.5 for the worker, Whisper only when the
  mic is used.

## How it's built

**Tokens.** Coach tokens get a `role: coach` claim. A token with no role is
treated as a coach token, so the coach's current 60-day logins keep working.
`verify_token` refuses any other role. Swimmer and parent tokens carry `role`,
`swimmer_id` and `access_id`, and every request checks `access_id` against the
database so that revoking access works straight away.

**New tables**
- `swimmer_access`: swimmer_id, kind (swimmer / parent), invite token hash, PIN
  hash, parent consent name and time, status, revoked_at, last_seen.
- `swimmer_own_goals` and `swimmer_goal_ratings`: the swimmer's goals and dated
  self-ratings.
- `swimmer_goal_updates`: goal id, date, rating, text (≤280), screening result.
- `swimmer_debriefs`: private. Read only by `/me` routes and the swimmer
  worker.
- `swimmer_profile_answers`: interview answers, with a status for the coach
  (new / used / set aside).
- `swimmer_credit_ledger`: top-ups by the coach, AI spend, and the running
  balance; plus `ai_enabled` and a daily cap on `swimmer_access`.
- `rules_acceptances`: who accepted which version of the rules page, and when.
- `border_log`: every piece of free text that crossed between the sides,
  whether it was held back, and why. The welfare officer can read it.

**Routes**
- `/me/*`: the swimmer side, scoped to the token's swimmer.
- `/swimmer-access/*`: coach side. Invite, revoke, list, plus read-only views of
  swimmer goals and profile answers.

**Sessions for one swimmer.** A session already records who it was for (squad,
group, camp, one swimmer). A one-swimmer session, such as one for when they're
away, shows in that swimmer's view once it's marked Ready.

## Pilot as built (2026-12-21)

- **Switch:** the swimmer side is off unless the server has `SWIMMER_VIEW_PILOT=on`.
  With it off, no invites, no sign-ins, and every `/me` route answers 503.
- **Sign-in:** the coach makes a link on the swimmer's page (Swimmer access card,
  18+ by date of birth only). The link is `/me/join#<invite>`; only its hash is
  stored. Whoever opens it first chooses a PIN (typed twice). Five wrong PINs
  lock it; a new link replaces the old one; "Stop access" signs them out on
  their next request. Swimmer tokens carry `role: swimmer` and are refused on
  every coach route; coach tokens are refused on `/me`.
- **Rules page:** must be accepted (version `pilot-1`) before any data is served.
- **Screens:** Home (next session, this week, last meet, meets coming up with
  their entries and warm-up), Sessions (the coach's sheet and PDF, my group or
  all groups; Ready or past only), Load (per day, AM/PM), Times (TimesHistory,
  own swims), Plan (own line, blocks, planned vs swum, meets), Goals (coach's
  read-only, own goals, goal updates with a weekly chart, SMART guide).
- **Season plan load (coach's correction, 2026-12-21):** load is a perceived value,
  how hard the week should feel, not a distance. The swimmer sees the planner's
  own figure ("40% load", 100% = a full, normal week) and its aerobic, anaerobic
  endurance and speed parts. What they swam is a separate line in the week card,
  never drawn against the load.
- **Meets on the plan:** every meet in the season, not just theirs, in three
  groups: Coming up (next three months), Future (three months away or more) and
  Been and gone. A past meet they didn't swim is faded; entered ones are marked.
- **Built differently from the table list above:** ratings live on
  `swimmer_goal_updates` (a rating with no words is an update), so there is no
  separate `swimmer_goal_ratings`. Held text goes in `border_log`.
- **Message check (no AI):** phone numbers, emails, links, social handles,
  messaging apps and phrases like "message me" or "between us". Held text is
  kept for the swimmer, marked, and never shown to the coach.
- **Session Builder sessions:** the sheet is built from the builder's set blocks
  for each group. The aims (the coach's intent) and notes blocks are left off.
  Block names come through as headings, so a name like "Pull 400" is never read
  as a set.
- **Sign-ins for the whole pilot:** a Sign-ins tab on the Squad page lists
  every current swimmer aged 18 or over and where they are up to. One button
  makes a link for everyone who has none yet. Each link still belongs to its
  own swimmer, and nobody who already has a link is changed. Current swimmers
  with no date of birth are listed so it can be added. New links are shown
  once, with the reminder never to post them to a group.
- **Coach preview:** "See what {name} sees" on the coach's card opens that
  swimmer's side in a new tab, read-only, for two hours. It works for any
  swimmer, before the pilot switch is on, and with no rules step. It can't add
  or change goals, and held text stays hidden. The token is kept for that tab
  only, so it never replaces a swimmer's sign-in on a shared phone.
- **Notes, trackers and sharing (built 2026-12-22):**
  - **Where notes go:** on a sheet line (tap it on the sheet), a session, a
    race and a meet (Times), a plan week and its meets, a load day, or today
    (Home). Goal updates stay as they were.
  - **When a note is shared:** a note is marked as shared at the moment it's
    written. It's shared only if the agreement is on, it isn't "just for me",
    and it passed the message check. Private notes aren't checked or logged.
  - **Deleting:** removes the note for the swimmer. One that was already
    shared stays on the coach's card.
  - **Coach preview:** shows only what was shared, never private notes.
  - **Tables:** `swimmer_notes`, `swimmer_trackers`, `swimmer_tracker_values`,
    `swimmer_sharing` (plus `swimmer_sharing_events` for the welfare officer)
    and `swimmer_guides_seen`.
  - **Code:** backend/routers/me_notes.py, backend/services/swimmer_notes.py
    and frontend/src/pages/swimmer/notes.jsx.
- **Code:** backend/routers/me.py, backend/routers/swimmer_access.py,
  backend/services/swimmer_side.py; frontend/src/pages/swimmer/, swimmerApi.js,
  swimmerView.js, components/SwimmerAccessCard.jsx. A test fails if anything
  else in the backend reads the swimmer-side tables.

## Notes and trackers, across the whole swimmer view (agreed 2026-12-22)

- **A note can go on anything the swimmer sees.** Examples:
  - a line or block of a session sheet
  - a whole session
  - a race (one swim: "went out too fast, died on the last 15", splits, how
    the start and turns felt)
  - a meet
  - a week of the season plan
  - a day of their load
  - one of their goals

  Each note records what it's attached to, so it shows in that place and also
  in one list of all their notes. Goal updates are this same kind of note,
  attached to a goal.
- **One sharing rule for every note** (see Sharing agreements below). With no
  agreement, notes are the swimmer's alone. Shared notes show read-only on the
  coach's swimmer page, next to the thing they're about (the race, the session,
  the week), after the message check. The coach can't reply.
- **Trackers are the swimmer's own.** Each swimmer tracks whatever they want.
  They make a tracker with a name and a kind: a time, a number, a 1–10 scale,
  yes/no, or words. Times held, effort (1–10) and strokes per length come ready
  to use. Any note, wherever it is, can log a value for any tracker, and each
  tracker has its own chart. Race trackers work the same way: underwater kicks
  off the start, breaths on the last 25, or how a race felt (1–10) for a
  particular event. Notes on the same set in other weeks (matched by reps,
  distance, send-off and zone) show side by side, and so do notes on the same
  event at different meets.
- **AI comes later, and it's the swimmer's own.** The pilot has no AI, so it
  tracks the numbers the swimmer logs. From step 6, the swimmer's own worker
  (opt-in, paid from their credit) reads their notes, suggests trackers ("you've
  mentioned your shoulder four times") and fills values in from their words.
  The coach's agents never read swimmer notes, shared or not.
  (Facts such as land training numbers can reach them as a separate copy, with
  its own permission: see Land training.)

## Sharing agreements (agreed 2026-12-22)

One general rule for anything a swimmer might share with their coach: notes,
trackers, goal updates and, later, debriefs. Each has its own on/off, and every
agreement records who agreed and when, so the welfare officer can see exactly
what was agreed for any swimmer.

- **18 and over:** the swimmer turns sharing on in their settings, and the
  coach accepts it.
- **13–17:** the swimmer opts in, a parent consents and the coach accepts. All
  three are needed: a parent can't send a teenager's private notes to the coach.
- **Under 13:** parent login only, so the parent opts in and the coach accepts.
- **The coach accepting is deliberate.** It means the coach takes on reading
  what's shared (a sore shoulder, a worry), so it's never switched on for them.
- **Parents see what's shared.** For under-18s, the parent can read everything
  shared with the coach. There is no private channel between a coach and a
  child.
- **Anyone can stop it, straight away:** the swimmer, the parent or the coach.
  Anything already shared stays with the coach, since they may have acted on
  it. Nothing new is shared.
- **Off by default.** Nothing is shared until the swimmer turns it on (and, for
  under-18s, the parent consents) and the coach accepts.
- **A guide on first opening.** The first time a swimmer opens the app after
  signing in, a short guide explains notes, trackers and sharing: what the
  coach would see, that it's off unless they turn it on, and that they can stop
  it at any time. Dismissing it is saved on the server against their sign-in,
  so it doesn't come back on another phone or after clearing the browser. A
  coach preview never marks it as seen. Parents get the same guide in their
  own login.
- **Settings.** The swimmer side gets a Settings page: the sharing switches and
  who has agreed, the guide (always there to read again), the rules, and sign
  out.
- **A single note can stay private.** With sharing on, notes go to the coach by
  default. The swimmer can mark any one "just for me".
- **Pilot:** 18+ only, so the swimmer and the coach agree. The parent part comes
  with parent logins.

## Build order

**Pilot (over-18s, no AI): steps 1–3 below, adults only, with the parent and
welfare parts left out. Everything from step 4 on comes after the pilot.**

1. **Logins and rules.** Split coach and swimmer tokens, add invite link and
   PIN, parent consent, revoke, and a parent login for under-13s. Add the rules
   page and its acceptance, and welfare officer details in Settings. Add a
   Swimmer access card on the swimmer page.
2. **Read-only swimmer home** (phone first): next sessions, attendance, load by
   week, times and PBs, meets (entries and schedule), coach goals, season plan
   outline. Add the "Talk to your coach at a session" card. Each `/me`
   response is built from an allow-list of fields, so a new coach field stays
   hidden from swimmers unless it's added to the list on purpose.
3. **Swimmer goals, self-ratings, goal updates and the goals guide**, shown
   read-only on the coach's swimmer page. The pilot has no AI, so free text
   (goal labels and updates) goes through a plain rule check instead: phone
   numbers, emails, links, social handles and phrases like "message me" are
   held back and logged. The AI check takes over in step 7.
4. **One-swimmer sessions** (away / special) in their view.
5. **Profile interview from the swimmer side**, sent to the coach as an offer.
6. **AI switch, Stripe top-ups, credit ledger, metering, and separate provider
   keys** (no AI features before this).
7. **Welfare officer login, the safety check, border screening, then private
   debriefs with the swimmer worker.** Only once the welfare officer has agreed
   the safeguarding route.

## Swimmer side, second pass (2026-12-22)

- **Home.** "This week" shows each session's day, time, group, metres and where it
  stands (swum, missed, plan up, plan not up yet). New **Assess a session** card:
  pick one of the last ten days' sessions, drag a rating (1 to 5, one decimal) for
  attitude, execution, energy before, energy after and discipline, add a few
  words, and optionally update one training goal. Saving again replaces the
  earlier assessment.
- **Training** has three pages: Sessions, Analysis, Goals. A session card shows the
  Session Builder PDF exactly as the coach exports and prints it (aims and notes
  included, one sheet per group, theirs first), drawn in the page with pdf.js.
  Group membership is still never sent.
- **Analysis** (the shared distance chart, the coach's too): the kinds of work are
  a dropdown of tick boxes, the session buttons above the bars are gone, each
  session has an orange tick box, and tapping a session opens its breakdown.
- **Racing** has Galas, Goals and Reviews. On Galas the swimmer ticks the galas
  they'll be at, sets their own priority (A/B/C) and picks events from the
  timetable, or the standard list if no timetable is in. This is their own
  list (`swimmer_meet_plans`). The coach's entries are separate. The coach sees
  it read-only on the swimmer page's gala calendar, through
  `GET /swimmer-access/{id}/meet-plans`. That view is not gated by sharing,
  because it is about the gala, not their writing, and the swimmer is told the
  coach can see it. The staff and the coach's overview never read it. On the
  chart the coach's priority wins, and the swimmer's own shows beside it when
  both are set. **Reviews**: pick a gala and rate it, then tick
  the races to rate (plan execution, feel, energy before and after, attitude,
  pre-race nerves), with words. Ratings start blank and only the ones set are
  saved. Stored as notes with `ratings`, so the sharing agreement covers them.
- **Coach's swimmer page, goals.** The coach's goals (`swimmer_targets`, still the one
  list the Season Planner and athlete plan use) are split into a Training goals board
  on the Training tab and a Racing goals board on the Racing tab. They're laid out like
  the swimmer's board: the coach's latest 1-5 read, the weeks as a line, and an update
  right there (`swimmer_target_progress`, coach-side). `kind` is training or racing;
  when unset, an event or meet makes it racing. Under each board are the swimmer's own
  goals of that kind, read-only. The swimmer's goal pages show the coach's goals split
  the same way.
- **Times** (shared with the coach): Time / WA points and the time frame are
  dropdowns. The help text is gone from the chart, and the swim table is ten
  rows high and scrolls. Split bias has distance, stroke and pool dropdowns on
  one line.

## Club colours (asked for 2026-12-25)

The whole swimmer side takes the club's colour, logo and name from the coach's
settings, sign-in page included. Swimmers can't change it. Light or dark follows
their phone. `GET /me/brand` serves it once signed in; `POST /me/brand` takes an
invite link that still works, for the sign-in page. Only those three things are sent.

## Land training (agreed 2026-12-25)

The swimmer's own log of what they do out of the pool: gym, circuits, core,
mobility, running and so on. It's led by the swimmer and optional. The coach
doesn't set it, and nothing in the app writes a gym programme for a swimmer.

**What a session holds**
- The day, part of the day, kind, minutes, and who set it (themselves, school,
  a gym coach, a physio, someone else).
- Exercises with sets. Each exercise is measured one way: weight and reps, reps,
  a hold in seconds, a distance (with a time if they like), or a height or
  jump in cm.
- Ratings on the same 1–5 slider as a swim session: energy before, energy
  after, effort, technique, power. Blank until set.
- Soreness: where, which side, and 1–5. At 4 or 5 the app says to speak to
  their coach or a physio before training on it. It doesn't alert anyone.
- Notes in their own words.

**What they get back**
- *Land load* for each session: effort × minutes. It is never added to swim load,
  which is the planner's own perceived figure.
- A weekly chart, and how this week compares with their usual week, next to the
  next gala they've said they're going to.
- The next swim after each land session and the energy they rated before it.
- Progress for each exercise: their best set each time.
- Routines, and last time's numbers filled in, so logging is quick.

**Left out on purpose:** leaderboards, body weight, calories, and one-rep-max
tests or estimates.

### Two permissions (step 2)

| | Coach sees it | Coach's agents see it |
|---|---|---|
| Private (the default) | No | No |
| Shared with the coach | Yes | No |
| Shared with the coach and their agents | Yes | The facts only |

- "Share with my coach" and "Let my coach's AI staff use it" are separate
  agreements, because the second sends the data to an AI provider. The second
  needs the first. Both follow the Sharing agreements section: the swimmer, a
  parent for under-18s, and the coach.
- **A copy, not access.** When something is shared, the facts are copied into a
  separate shared table. The coach's agents read only that table and never the
  swimmer side's own tables, so the test that guards those tables stays as it
  is.
- **Facts only:** exercises, sets, minutes, ratings, soreness and, later, tracker
  numbers. Written notes never go in the copy. The coach reads those on the
  swimmer's page, if they're shared.
- **Names are free text too.** Session, exercise and routine names go through the
  message check before anything is copied.
- **One way.** The swimmer's agent and the coach's agents never talk to each
  other, and nothing the swimmer tells their own agent crosses. Nor do private
  debriefs.
- **Turning it off:** the agents' copy is deleted straight away. What the coach
  could already read stays with the coach, as for notes. A summary an agent has
  already written isn't recalled, and the switch must say so.
- This narrows the earlier rule that the coach's agents never read swimmer
  notes. That still holds for notes: only the copied facts are new.

### Build order

1. **Logging, routines and progress** (built 2026-12-25). No AI. The coach's
   preview shows no land training.
2. **Sharing** (built 2026-12-25), both permissions, with a land training section
   on the coach's swimmer page (Training tab).
3. **A land training agent** (built 2026-12-25) on the coach's staff, reading only
   the copied facts. It advises the coach and the staff. It never contacts a swimmer.

### As built

- **Logging stays short (the coach asked, 2026-12-25).** The form fits about one
  phone screen: day, when, kind, minutes and effort, then one line each for
  exercises, how it felt, soreness, notes and name. One opens at a time, and Save
  stays on screen. An exercise is one row (sets, reps, kg) unless its sets differed.
- **Tables:** `swimmer_land_sessions` and `swimmer_land_routines` are the
  swimmer's. `land_training_shared` is the staff's copy of the facts.
- **What the coach reads** is `shared_copy`, the session as it was when it was
  shared, never the live row. Changing it privately, or after sharing stops,
  leaves the coach with the earlier version. Deleting a shared session empties
  the swimmer's row and leaves the coach's copy. One that was never shared is
  removed.
- **Only from then on.** Sessions logged before sharing started aren't sent, even
  if they're changed later, unless the swimmer unticks "just for me".
- **The staff's copy** goes when either agreement stops, the session is deleted,
  or it's changed to "just for me". It has no session name and no notes.
- **Message check:** the name, exercise names and notes are checked together. If
  any reads like a message, the whole session stays with the swimmer.
- **Soreness never alerts anyone.** The coach's section lists anything rated 3 or
  more in the last two weeks, and the form tells the swimmer that sharing isn't
  telling.
- **Code:** backend/routers/me_land.py, backend/services/swimmer_land.py,
  frontend/src/pages/swimmer/SwimmerLand.jsx and LandForm.jsx,
  frontend/src/landTraining.js, frontend/src/components/SharedLandTraining.jsx.
- **The agent is Marcus, the Land Training Adviser** (role key `land`). He answers in
  the chat like the rest of the staff, and the others can ask him. He has no actions
  to propose, and he can't write a gym programme, diagnose, or go against a physio's
  or gym coach's plan.
  - backend/services/land_training.py does the sums (last seven days against their
    usual week, repeated soreness, best sets, the swims the same and next day) and is
    the only staff code that reads `land_training_shared`. `get_land_training` is the
    tool for it. Fiona gets one line per swimmer, so land work counts when she looks
    at load and in the Session Builder.
  - Nobody who isn't sharing is ever named, and the staff are told not to ask. When
    nobody in question shares, he isn't brought in unless the coach asks for him.
  - He keeps no workbook pages, so turning sharing off leaves nothing of theirs there.
    Advice already given in the chat stays, as the switch says.
- A half-written session is kept on the phone until it's saved, so a lost signal
  in the gym doesn't lose it. Signing out clears it.

### Beside the pool attendance (built 2026-12-25)

The coach asked for something like attendance, for land training. `swimmer_land.overview` gives
sessions, time, average a week and set sessions done over the last four weeks, then sessions week by
week and by kind over eight. There is no percentage and no red or green: land work isn't compulsory.
The one "x of y" is a land coach's set sessions (done against done, skipped and missed; paused, undated and
today's open ones don't count). Weeks before the first session show a dash, not a nought.

- Swimmer: from their own rows, on Home under Attendance and on Training > Land.
- Coach: from the shared copies only, on the Training tab under pool attendance, and only while
  sharing is on, so a swimmer who stops sharing doesn't look like one who stopped training.

## Land coaches and land goals (agreed and built 2026-12-25)

Swimmers may have the club's land coach, their own, both or nobody. Access belongs
to the swimmer, and works the same way for all of them.

- **Getting in.** The swimmer picks the club's land coach from a list, or makes a
  link for their own (Settings, Land coach). Then a parent agrees for under-18s,
  and the coach accepts on the swimmer's page. Until all of them have, the land
  coach sees a count of who's waiting and no names. Over-18s only for now, like the
  rest of the pilot, so there's no parent screen yet.
- **Stopping.** The swimmer or the coach can stop it. It's checked on every request
  and nothing is cached on the land coach's phone, so it ends there and then.
  Undone sessions and unanswered suggestions go; what was done stays as a record. A
  personal land coach with no swimmers left has no sign-in left. If the swimmer's
  own sign-in is stopped, the land coach's view of them stops too.
- **What they see:** name and squad, sessions that are ready or swum, attendance,
  swim load, the season plan, the swimmer's galas, both sets of goals, and, from
  when the swimmer asked, land sessions and the energy ratings before and after a
  swim.
- **What they never see:** notes, trackers, race reviews, goal updates, "just for me",
  anything logged earlier, the coach's notes, the staff's chat or another swimmer. A
  right-now note (an injury) shows only if the coach ticks it, and then only its
  title and what it means for training.
- **What they can do:** set a session (for one or several of their swimmers), change
  or take off one not done yet, and suggest a goal. Both are checked for anything
  that reads like a message; it's refused and logged (`border_log`). No replies.
- **The swimmer** sees "Set for you" on Land: log it (filled in, to change to what
  they did) or skip it. A suggested goal isn't a goal until they take it on.
- **The coach** sees everything set, and can pause a session. Two land coaches of the
  same swimmer see what each other set and can't change it.
- **Links.** A swimmer can remake a personal link only until it's opened. After that
  it may show other swimmers too, so only the coach can. A second swimmer's link can
  be added to a sign-in the land coach already has; the coach accepts that one too.
- **Land goals** are the swimmer's own goals with kind `land`. One can name an
  exercise and a number, and it fills in from the log. A weight counts only when it
  was lifted for the reps asked. Each reader's progress uses only the land training
  that reader may see.
- **Marcus** gets land goals and the exercises set, facts only (`land_plan_shared`),
  while the AI permission is on. Never the session's name, its note, or who set it.
- **Code:** backend/routers/land_coach.py (their side), land_coaches.py (the coach's),
  backend/services/land_coaches.py (every rule about who sees what),
  frontend/src/pages/landcoach/, SwimmerLandCoach.jsx, SwimmerLandCoaches.jsx,
  LandCoaches.jsx.

## Terms of use (asked for 2026-12-25)

Behaviour, who sees what, information and AI, training safely, sign-ins, and who to
go to with a worry. Three versions of the same thing: swimmers, land coaches and the
coach. The words are in backend/services/terms.py with their version number, and the
page shows whatever is there. Change the words and the version together and everyone
is asked again.

- Swimmers and land coaches agree before they can use anything. The coach agrees
  before adding or accepting a land coach.
- What was agreed, and when, is kept (`swimmer_rules_acceptances`,
  `terms_acceptances`).
- **It's a plain-words draft, not legal advice.** The club and its welfare officer
  need to read it, and check it against the club's own policies, before it goes to
  more swimmers or to anyone under 18.

## Open questions

- **Safeguarding route.** The proposal above needs the club welfare officer (and
  a deputy) to agree to it.
- **Stripe account holder.** Who is the merchant: the club or the coach? Terms,
  refunds and VAT follow from that.
- **AI with children.** Before step 6 is switched on, check Anthropic's rules
  for products that minors use. Keep the swimmer worker narrow: no medical,
  diet or weight advice; for injuries, point to their parent, coach or physio.
- **Season plan detail.** Should swimmers see the full planner weeks for their
  group or just an outline (blocks, meets, focus)? The outline is assumed for
  now.
- **Worker name** for the swimmer side.
