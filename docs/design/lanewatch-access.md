# LaneWatch access: one sign-in, one set of roles, one set of rules

Draft, 2026-12-31. Not agreed yet. Open decisions are marked **Decide**. Goes with [lanewatch-shared-data.md](lanewatch-shared-data.md).

## Today: three different ways in

| | LaneWatch (`swim_data_tracker` + `swimlytics-api`) | Club hub (`BPSC Local`) | Coaching assistant |
|---|---|---|---|
| Sign-in | Firebase account (email/Google) at hub.lanewatch.app | Email + password, first set with a setup code from leadership | One shared app password; swimmers use an invite link + PIN |
| Roles | swimmer, coach, club_admin (one per account) | coach, plus a leadership flag | the coach; swimmer (pilot); land coach |
| Who sees a swimmer's data | The swimmer: storage, reach (just me / coach / club / public), anonymity, context per swim; enforced in the database (RLS) | Every signed-in coach sees everyone | Sharing agreements per kind (notes, trackers, goal updates), with age rules |
| Parents | none | none | designed (consent for under-18s, own login under 13), not built |
| Tools acting for someone | Connect with LaneWatch: a key that acts as the coach, read-only, two routes | none | uses a LaneWatch key; stores its own Club Organiser login |

## The aligned model

### 1. One account per person: LaneWatch

- Everyone signs in at `hub.lanewatch.app`, with the existing Firebase sign-in. The club hub and the coaching assistant drop their own passwords and use **Sign in with LaneWatch**.
- After sign-in: a swimmer goes straight to `swimmer.lanewatch.app`. A coach chooses their club's hub (`<code>.lanewatch.app`) or `coach.lanewatch.app`. Committee go to their club's hub.
- One person can hold **several roles**, and roles belong to a club. Example: a coach at BAST who is also a parent of a BAST swimmer. LaneWatch's "one role per account" (`users.role`) has to become a list of roles per club.

### 2. One list of roles, the same in every app

| Role | Means | Mostly uses |
|---|---|---|
| Swimmer | Swims for the club | swimmer.lanewatch.app |
| Parent | Linked to their child, one link per child | swimmer.lanewatch.app (their child's view) |
| Coach | Coaches one or more squads at the club | coach.lanewatch.app, club hub |
| Head coach / leadership | Coach who runs the timetable, squad moves, people & sign-in | club hub |
| Committee | Runs the club, not coaching | club hub |
| Welfare officer | Safeguarding; their own login | Only flagged passages, and the swimmer side's on/off switch |
| Land coach | Coaches land training | What swimmers share with them about land |
| Club admin | Sets the club up in LaneWatch, invites people, gives roles | hub.lanewatch.app |

### 3. Who decides, by who owns the data

The rule from the shared data doc carries on: **whoever owns the data decides who sees it.**

- **The swimmer's own data** (race analysis, notes, trackers, own goals, goal updates, land log, later debriefs): **the swimmer decides**. Parents also decide for under-18s, as agreed for the swimmer view:
  - 18+: the swimmer opts in and the coach accepts.
  - 13–17: the swimmer, a parent and the coach.
  - Under 13: a parent and the coach.
- **The club's data** (roster, squads, timetable, registers, meets, results): **the club decides, by role**. Leadership gives the roles.
- **The coach's working data** (session content and intent, profiles, observations, AI staff, plans): **the coach**. Only training content crosses to swimmers, as agreed (sessions when Ready; parents only after the session's end).

### 4. One consent system, kept in LaneWatch

LaneWatch's reach ladder and the swimmer view's sharing agreements answer the same question: who may see my data? With the swimmer side moving into `swim_data_tracker`, they become one system there:
- **Race swims** keep reach, anonymity and context exactly as now.
- **Everything else the swimmer keeps** (notes, trackers, goal updates, land log) uses the sharing agreements: one on/off per kind, who agreed and when, age rules, and the coach accepting deliberately. These are stored in LaneWatch beside reach.
- **Who it's shared with is a choice, not one switch (agreed 2026-12-31).** When a swimmer or parent shares something, they choose **my coach** and, separately, **the head coach too**. The head coach choice is off unless they tick it. The same age rules apply: under-18s need a parent to agree, under-13s are shared by the parent.
- The coaching assistant reads only what is shared, through its LaneWatch key, and live, like race data today.
- Every swimmer-side table moves out of the coaching assistant's database into LaneWatch's. The coach-side AI then **cannot** reach swimmer data except as shared.

### 5. Who sees what

✅ yes · 👁 read only · — no · 🔒 only if the swimmer (and parent) shared it

| Data | Swimmer | Parent | Coach | Leadership | Committee | Welfare |
|---|---|---|---|---|---|---|
| Own race analysis | ✅ | 👁 | 🔒 | 🔒 | — | — |
| Own notes, trackers, goal updates, land log | ✅ | 👁 | 🔒 | 🔒 only if the head coach was ticked | — | flagged passage only |
| Coach goals for the swimmer | 👁 | 👁 | ✅ | 👁 | — | — |
| Sessions (sheet, load) | 👁 when Ready | 👁 after it ends | ✅ | 👁 | — | — |
| Coach observations, profile, staff notes | — | — | ✅ | 👁 (agreed) | — | — |
| Roster, squads | own squad | child's squad | ✅ | ✅ | **Decide** | — |
| Registers / attendance | own | child's | ✅ | ✅ | **Decide** | — |
| Timetable, meets | 👁 | 👁 | 👁 | ✅ | 👁 | — |
| Results and times | own | child's | ✅ | ✅ | **Decide** | — |
| Club health, squad numbers | — | — | 👁 | ✅ | ✅ | — |

### 6. Tools and apps acting for someone

- **Connect with LaneWatch** keeps working as now: a key acts as one person and can do only what that person may do. It gains **scopes**:
  - `sign-in` (who am I, which clubs and roles)
  - `roster`
  - `shared swims`
  - `shared notes`
- **Coaching assistant ↔ club hub:** an app key while it's only BAST (see the shared data doc). Later, calls carry the signed-in coach's LaneWatch identity, and the hub checks that person's role.
- **Club Organiser** stays one login per app for now. Later the club hub could hold the club's one Club Organiser connection, with the coaching assistant going through it.

## Gaps to close

1. LaneWatch: roles as a list per club, not one per account. Add parent links, a committee role, a welfare officer role and a land coach role. Store the sharing agreements beside reach. Add date-of-birth-based consent rules.
2. LaneWatch: a club code on each club, e.g. `BAST`.
3. LaneWatch: the scopes above, and the coaching assistant's new return address.
4. Club hub: Sign in with LaneWatch in place of its passwords. Coaches and leadership come from LaneWatch roles, matched once by email.
5. Coaching assistant: Sign in with LaneWatch in place of `APP_PASSWORD`. The swimmer side moves out to `swim_data_tracker`, and its tables move to LaneWatch.

## Decided

- **Head coach (2026-12-31):** can read their coaches' observations and swimmer profiles (read only). A swimmer's own notes reach the head coach only if the swimmer (or parent) ticked "the head coach too" when sharing.

## Decisions open

- **Committee:** how much do they see in the club hub? Club-level only (club health, timetable, meets, squad numbers), or individual registers and times too?
- **Coaches' race tools** (roster, stopwatch) in `swim_data_tracker`: stay there behind a coach tile, or move into `coach.lanewatch.app`?
