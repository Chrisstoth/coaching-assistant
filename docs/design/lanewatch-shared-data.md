# LaneWatch shared data and terms

Draft, 2026-12-30. Not agreed yet: the decisions still open are marked **Decide**.

The club hub (`<code>.lanewatch.app`, repo `BPSC Local`) and the coaching assistant (`coach.lanewatch.app`) are to share one club's data. This page sets out what is shared, which app owns each piece, and the one word both apps use for each thing.

## Rules

1. **Each piece of data has one owner.** The other app reads it from the owner and sends any change to the owner. Neither app keeps its own copy and tries to sync it.
2. **One word for one thing, in both apps:** on screen, in the data passed between the apps, and in the AI staff's vocabulary. Where an app stores something differently, it translates where data enters and leaves it. Users never see two words.
3. **Club Organiser is always the attendance master.** Both apps read it when a register opens, and send it only what differs when a register is saved.
4. **The coaching assistant's own data stays its own:** session content, debriefs, profiles, goals, plans, and the swimmer side. The club hub never receives it.

## Who owns what

| Data | Owner | The other app |
|---|---|---|
| Swimmer identity: ID, name, date of birth, F/M | Club hub | Coach reads it; "Add swimmer" and edits are sent to the hub |
| Squad and squad history | Club hub (squad moves) | Coach reads it; links to the hub to move a swimmer |
| Status: Left, Paused | Club hub | Coach reads it |
| Injured, para class | Coach | Not sent |
| Club Organiser pairing (member number, section) | Club hub | Coach reads it, so swimmers are paired once |
| Timetable: weekly slots, venues, lanes, coach, squads | Club hub (Timetable builder) | Coach reads it for Weeks and the planner |
| Changes to a date: cancelled, cover, extra session | Club hub | Coach reads them |
| Session content, groups, sub groups, debriefs | Coach | Hub may show a "session planned" mark later |
| Register: Here / Away / Extra | Club Organiser (master), taken in either app | Each app reads Club Organiser on open |
| Who did which group on the day | Coach | Not sent |
| Meet calendar: name, venue, dates, days | Club hub | Coach reads it |
| Meet entries, target meets, entry rule | Coach | Not sent |
| Qualifying times (Counties, Regionals, …) | **Decide**: both apps hold a set today | |
| Results and times | Club hub (it imports results) | Coach reads them; LaneWatch race analysis stays a live read |

## Three databases, linked rather than merged

| Database | Holds | Owned by |
|---|---|---|
| LaneWatch: Neon Postgres (London), API on Cloud Run | Accounts, clubs and memberships, race analysis (splits, stroke rates, video) | The swimmer: their sharing settings decide who sees what, enforced in the database itself (RLS) |
| Club hub: SQLite on a Render disk | Roster, squads, timetable, registers, meets, results | The club |
| Coaching assistant: Render | Sessions, plans, debriefs, profiles, goals, swimmer side | The coach |

They stay separate. Merging them would put club data and coaching notes beside data each swimmer controls, and weaken the protection LaneWatch has now. They link by three shared keys instead:
- **Person:** the LaneWatch account ID (once Sign in with LaneWatch is built).
- **Club:** the club code, e.g. `BAST`.
- **Swimmer:** the Tiref (or temporary ID) in the club hub and the coaching assistant. A link table pairs each Tiref with the swimmer's LaneWatch ID. The coaching assistant has this table today (`lanewatch_swimmer_links`). Later it moves to the club hub, so a swimmer is paired once per club.

Race data is still read live from LaneWatch and never copied. When a swimmer stops sharing, it disappears from the other apps straight away.

## Swimmer ID

- The ID is the swimmer's **Tiref** (Swim England number), as the hub already uses.
- A swimmer with no Tiref yet gets a **temporary ID** from the hub, shown as "Temporary" wherever the ID appears. Proposed form: `T` plus a number, e.g. `T0001`, so it can never clash with a Tiref.
- When the real Tiref is known, the hub swaps it in one go everywhere: results, squad history, registers, Club Organiser pairing. It also records the old→new change, so the coaching assistant can follow it. A swimmer never becomes two people.
- The coaching assistant stores the hub ID on its swimmer record. The first link is made once: by Tiref where the coaching assistant has one, otherwise by name and date of birth, which the coach confirms.

## Terms: where the apps differ today

| Thing | Club hub says | Coaching assistant says | Shared word |
|---|---|---|---|
| Pool length | `SC` / `LC` | `SCM` / `LCM` | **SC / LC** (proposed; what coaches and results say) |
| Race | `100 Freestyle` + course separately | `100 Freestyle SCM` (course inside the name) | **`100 Freestyle`**, with the course always alongside it (see below) |
| Not swimming for a while | squad `Pause` | status `sabbatical` | **Paused** |
| Gone | squad `Left` | `active = false` | **Left** |
| Injured | not held | status `injury` | **Injured** (coach only) |
| Sex for competition | "competition category" F / M | gender F / M | **F / M**, labelled the same in both |
| The weekly timetable entry | `session` (day, venue, time, lanes, squads, coach) | `PoolSlot` | **Timetable slot** |
| One slot on one date | `occurrence` | `Session` | **Session** |
| Where | `place` + `mode` ("BSV LC", "50m mode") | `PoolSlot` course + pool config | **Venue** (from the hub's pool directory) |
| Register mark: came | "Here" ("Everyone here") | "In" | **In** (agreed; hub renamed 2026-12-31, button "Everyone in") |
| Register mark: didn't come | "Away" | "Out" | **Out** (agreed) |
| Turned up from another squad | "Someone else turned up" (saved, never counts against their own squad) | no separate mark | **Visitor** (agreed; hub renamed 2026-12-31; the coaching assistant gets Visitors once it reads the hub's full roster, since today it lists only its own squad) |
| Sets of squads (e.g. academy) | squad "groups" (Settings → Squads) | not held | **Decide**, see below |
| Split of a squad in a session | not held | group 1/2/3, sub group A/B | **Group, sub group** |
| Meet location | `venue` | `location` | **Venue** |
| Meet kind | `type` | `level`, plus licence level | **Decide**: they hold different things |

### Race and course

A race is always the event **and** the course together: `100 Freestyle` + `SC` is a different race from `100 Freestyle` + `LC`. They never share a PB, ranking or target unless something asks for a conversion on purpose (as Counties and Regionals do). Splitting the two only changes how a race is stored. Anything can still be filtered, grouped or shown by course, and wherever course matters on screen the race reads "100 Freestyle SC". What's gone is the coaching assistant's habit of hiding the course inside the name, where nothing could filter on it reliably.

### Timetable slot names

A timetable slot has one name everywhere, e.g. "Silver 1 Mon PM", set in the hub's Timetable builder. The coaching assistant reads the slots from the hub, so its Weeks tab, planner, register and PDFs show the same name. A slot is never renamed separately in the coaching assistant. Club Organiser has its own word for a weekly slot ("session", numbered 5801–5809) that we can't change; each slot is paired to it once, behind the scenes.

### The word "group"

The hub uses "groups" for sets of squads (e.g. which squads make the academy). The coaching assistant uses "group" for a split of swimmers within a session. Both meanings can't keep the bare word. Proposal: the coaching assistant keeps **group / sub group**, which is the training meaning coaches use every day. The hub's become **squad sets**. **Decide.**

### "Bronze" covers Bronze 1 and Bronze 2

In the hub, a timetable slot for "Bronze" covers Bronze 1 and Bronze 2 (`in_squads` in attendance.py). The coaching assistant must use the same rule when it reads the timetable. Otherwise a Bronze 1 swimmer would look as if they had no sessions.

## Where people go

| Address | What it is | Who |
|---|---|---|
| `hub.lanewatch.app` | Sign in, then a start page showing a tile for each place you can go | Everyone |
| `swimmer.lanewatch.app` | Swimmers' own area: their race analysis (in "hub" today) plus the swimmer view piloted in the coaching assistant at `/me` | Swimmers (parents later) |
| `coach.lanewatch.app` | The coaching assistant, AI driven | Coaches |
| `<code>.lanewatch.app` | The club hub: squads, timetable, meets, registers, club health | Committee and coaches |

- **After sign-in (agreed 2026-12-30):** a swimmer goes **straight to the swimmer area**. A coach gets a choice: **their club's hub** (each club they coach at, by club code) or **the coaching assistant**.
- **One person can hold several roles:** a coach who's also a parent, a committee member who coaches, a masters swimmer who coaches juniors. They see a tile for every place they're entitled to.
- **Sign in once.** Each place sends you to `hub.lanewatch.app` to sign in. If you're already signed in there, you come straight back without typing anything.
- **The consent page stays on hub** (`hub.lanewatch.app/connect`), because that's where sign-in lives. Old race analysis links on `hub.lanewatch.app` are redirected to `swimmer.lanewatch.app`.
- **The swimmer area keeps the wall.** Swimmer-side data and workers stay apart from the coach side, as agreed for the swimmer view.

## Linking coaches, clubs and apps

LaneWatch (`hub.lanewatch.app`, the swimlytics API) already has most of what's needed:
- **One account per person:** Firebase sign-in, on a lanewatch.app address.
- **Clubs**, with coaches and swimmers as members and a club admin (`clubs`, `club_coaches`, `club_swimmers`).
- **Connect with LaneWatch:** the OAuth flow (authorisation code + PKCE) that the coaching assistant already uses. A tool gets a key that acts as the coach.

So LaneWatch becomes the one place that answers "who is this?" and "which club do they coach at?" for every tool. What's missing:
1. **A club code** (e.g. `BAST`) on the LaneWatch club, so the club hub, the coaching assistant and LaneWatch all name the same club.
2. **Sign in with LaneWatch** in the club hub, in place of its own email and password, and in the coaching assistant, in place of `APP_PASSWORD`. Being a coach at a club then comes from LaneWatch membership. Roles inside a tool (e.g. leadership in the club hub) stay in that tool.
3. **A sign-in scope for connected-app keys.** Today a key may call only two read routes (roster, swim logs). Sign-in needs "who am I and which clubs".
4. **`coach.lanewatch.app/lanewatch/callback`** added to the coaching assistant's registered return addresses when it moves (today it's the Netlify address).

LaneWatch provides **identity and membership only**. The club hub's data (roster, timetable, registers) never passes through LaneWatch. Swimmers' race data keeps its own rules: the swimmer decides what the club and each coach can see.

**For now (BAST only):** the coaching assistant calls the club hub with an **app key** (a secret on both Render servers), and each call names the coach who made the change. That lets the data work start straight away. Sign in with LaneWatch replaces it when a second club joins.

The hub is on Render's always-on plan, so the coaching assistant can rely on it being awake. It still shows a clear message if the hub can't be reached.

## Build order

1. **Register:** read Club Organiser automatically when a register opens that this app hasn't saved, in both apps (removes "last save wins").
2. **Hub:** app key, then list / add / edit swimmers, plus temporary IDs and the Tiref swap.
3. **Coach:** store the hub ID and link existing swimmers once; read identity, squad, status and Club Organiser pairing from the hub; "Add swimmer" goes to the hub.
4. **Terms:** rename to the shared words on screen in both apps (SC/LC, Paused, Left, the register marks, Venue, squad sets).
5. **Coach:** read the timetable (slots, date changes, venues) from the hub, replacing PoolSlot setup.
6. **Coach:** read the meet calendar and results from the hub.
