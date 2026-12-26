import { useEffect, useRef } from 'react'
import { Link, useLocation } from 'react-router-dom'

// How the app works, for a coach opening it for the first time: the staff,
// what each one does, and how their work joins up around the coach.

const STAFF = [
  {
    name: 'Graham', title: 'Periodisation Planner', role: 'planner',
    does: 'Turns what the swimmers need into the season: blocks, weekly structure, lighter weeks, and where the peaks land against the meets.',
    reads: 'Your season plan, what was actually swum (sessions and the register), meet priorities, and what the others have found.',
    flags: 'No recovery week after a competition; a planned load the register shows isn\'t happening.',
  },
  {
    name: 'Jess', title: 'Session Writer', role: 'sessions',
    does: 'Writes and checks sessions in your style. Drafts a session from a short brief, and learns from every session you write.',
    reads: 'Your recent sessions, this week of the plan, who is likely to be there, and what Fiona and Tom say each swimmer needs.',
    flags: 'A session well over the pool time; the same group given hard sessions back to back.',
  },
  {
    name: 'Fiona', title: 'Physiologist', role: 'physiologist',
    does: 'Tracks what each swimmer\'s body is actually getting from training, from the sessions they came to (not the ones planned), and how they\'re coping.',
    reads: 'The register, the group each swimmer swam, metres in each training zone (worked out by the app, not guessed), responses (good / flat / ill / injured).',
    flags: 'A week-on-week load jump over 15%; a swimmer back from injury or illness; hard days stacked up; a growth spurt.',
  },
  {
    name: 'Tom', title: 'Performance Analyst', role: 'analyst',
    does: 'Where races are won and lost: times, splits, pacing and PBs against each swimmer\'s own history. Predicts race times and checks them against results.',
    reads: 'Race results and splits, LaneWatch race analysis, qualifying gaps, and the training before each race.',
    flags: 'Stays quiet when there is no new race evidence.',
  },
  {
    name: 'Erin', title: 'Swimmer Manager', role: 'manager',
    does: 'The swimmer as a person: attendance, availability, school year, injuries and sabbaticals, and whether their group and pathway still fit. Suggests group moves; you decide.',
    reads: 'Attendance, availability, status and each swimmer\'s profile.',
    flags: 'Attendance or wellbeing changing sharply; exam years and life load.',
  },
  {
    name: 'Rhys', title: 'Meet Manager', role: 'meets',
    does: 'The competition calendar: which meets are on, entries, timetables, and getting results recorded.',
    reads: 'The meets, entries and results.',
    flags: 'Two races too close together for a swimmer.',
  },
  {
    name: 'Marcus', title: 'Land Training Adviser', role: 'land',
    does: 'Gym, circuits, core and other land training, from the swimmers who choose to share it: how it sits beside their swimming and the galas, and how their strength work is moving. He advises you and the staff. He never contacts a swimmer or writes a gym programme.',
    reads: 'Only the facts of land training shared with your AI staff (exercises, minutes, ratings, soreness, land goals, and what a land coach set), never a swimmer\'s notes. He says nothing when nobody shares, and keeps no workbook pages about swimmers, so when someone stops sharing their sessions are gone.',
    flags: 'The same place sore again and again; land load well above a swimmer\'s usual week; heavy land work just before a gala or a hard swim.',
  },
  {
    name: 'Maggie', title: 'Records Officer', role: 'records',
    does: 'Reads your old session files (Excel, Word, PDF) into the app, keeps a glossary of your shorthand, and asks when she\'s unsure. Speaks only about data.',
    reads: 'The folders of old sessions you point her at.',
    flags: 'Anything she can\'t read with confidence goes to you to check, never straight in.',
  },
]

const LOOP = [
  { step: 'Plan the season', where: '/season', label: 'Season',
    text: 'In the Season Planner you set the groups, phases, weekly loads and meets. The app\'s training groups follow it, and Graham, Fiona, Jess and Erin read the current week before they say anything.' },
  { step: 'Write the session', where: '/builder/new', label: 'Session Builder',
    text: 'A new session starts with that day\'s groups and swimmers from the plan. Jess can draft it from a brief. As you write, the staff pin short comments on the lines they\'re about.' },
  { step: 'Take the register', where: '/sessions', label: 'Sessions',
    text: 'Who came, which group they swam, how they responded, and whether it was swum as written. This is what the staff learn from, so a quick register matters more than anything else.' },
  { step: 'The staff write it down', where: '/workbooks', label: 'Staff workbooks',
    text: 'After each session Fiona and Jess update their workbooks from what actually happened. Each change is saved as a new version you can read, edit or undo.' },
  { step: 'The weekly review', where: '/workbooks', label: 'Staff workbooks',
    text: 'When you run it, Graham, Fiona, Tom and Jess each look back over the week: gaps (work not done for a while), links between training and performance, and how their predictions turned out. You get one short list.' },
]

function Section({ id, title, children, open = false }) {
  const { hash } = useLocation()
  const wanted = hash === `#${id}`
  const ref = useRef(null)
  useEffect(() => { if (wanted && ref.current) ref.current.scrollIntoView({ block: 'start' }) }, [wanted])
  return (
    <details ref={ref} id={id} open={open || wanted} className="bg-pool-800 border border-pool-700 rounded-xl group scroll-mt-4">
      <summary className="cursor-pointer list-none px-4 py-3 flex items-center justify-between text-sm font-semibold text-pool-100">
        {title}<span className="text-pool-500 group-open:rotate-90 transition-transform">›</span>
      </summary>
      <div className="px-4 pb-4 space-y-3 text-sm text-pool-300 leading-relaxed">{children}</div>
    </details>
  )
}

export default function HelpGuide() {
  return (
    <div className="p-4 space-y-4 pb-10 max-w-2xl">
      <header className="pt-2 space-y-1">
        <Link to="/settings" className="text-xs text-accent-400">‹ Settings</Link>
        <h1 className="text-xl font-bold tracking-tight">How the app works</h1>
        <p className="text-pool-400 text-sm leading-relaxed">
          You coach. The app gives you a staff of eight specialists who read your plan, your sessions and your registers, keep notes,
          and speak up when they have something useful. They suggest; you decide. Nothing they write changes your plan or your sessions.
        </p>
      </header>

      <Section id="idea" title="The idea in one minute" open>
        <p>Each member of staff has one job and a <b>workbook</b>: plain notes they write about the swimmers, the squad and their own area. Because they write things down, they remember from week to week, and you can see exactly what they think and why.</p>
        <p>They all read the same records: the <b>season plan</b>, the <b>sessions</b> you write, the <b>register</b> and <b>race results</b>. Numbers such as metres per training zone are worked out by the app, not guessed by the staff.</p>
        <p>They stay quiet when nothing would change a decision. When they do speak, a <b>safety flag</b> (for example a big jump in load) is kept until you acknowledge it. Anything you accept or dismiss in the Session Builder isn't raised again on that session, not even in other words. Give a reason when you dismiss a <b>preference</b> and they remember it for every session.</p>
      </Section>

      <Section id="staff" title="Meet the staff">
        <div className="space-y-3">
          {STAFF.map(s => (
            <div key={s.name} className="bg-pool-900/40 rounded-lg p-3 space-y-1">
              <p className="text-pool-100 font-semibold">{s.name} <span className="text-pool-400 font-normal">· {s.title}</span></p>
              <p>{s.does}</p>
              <p className="text-xs text-pool-400"><b className="text-pool-300">Reads:</b> {s.reads}</p>
              <p className="text-xs text-pool-400"><b className="text-pool-300">Speaks up about:</b> {s.flags}</p>
              <Link to={`/workbooks/${s.role}`} className="text-xs text-accent-400">Open {s.name}'s workbook ›</Link>
            </div>
          ))}
        </div>
      </Section>

      <Section id="loop" title="How they work together: the weekly loop">
        <ol className="space-y-3">
          {LOOP.map((l, i) => (
            <li key={l.step} className="flex gap-3">
              <span className="shrink-0 w-6 h-6 rounded-full bg-accent-600/30 text-accent-300 text-xs grid place-items-center">{i + 1}</span>
              <div>
                <p className="text-pool-100 font-medium">{l.step} <Link to={l.where} className="text-xs text-accent-400 font-normal">{l.label} ›</Link></p>
                <p>{l.text}</p>
              </div>
            </li>
          ))}
        </ol>
        <p className="text-xs text-pool-400">Then round again: what the staff found feeds the next week of the plan and the next session.</p>
        <div className="bg-pool-900/40 rounded-lg p-3 text-xs text-pool-400 space-y-1">
          <p><b className="text-pool-300">Who passes what to whom</b></p>
          <p>Season plan → Graham, Jess, Fiona and Erin</p>
          <p>Register and responses → Fiona (load and recovery) and Erin (attendance)</p>
          <p>Fiona's view of each swimmer, and Tom's race targets → Jess, when she writes</p>
          <p>Race results → Tom (checks his predictions) and Rhys (records them)</p>
          <p>Your old session files → Maggie → Jess's notes on your style</p>
          <p>Land training a swimmer shares → Marcus, and a line of it to Fiona (load and recovery)</p>
          <p>Everyone's findings → Graham, for the next block</p>
        </div>
      </Section>

      <Section id="land-coaches" title="Land training and land coaches">
        <p><b>On a swimmer&apos;s Training tab</b>, under their pool attendance, you see how much land training they do: sessions and time over the last four weeks, each week&apos;s sessions, and what kind. It counts only what they shared with you, and there&apos;s no percentage because land work isn&apos;t compulsory. If a land coach sets them work, it also shows how much of it they did.</p>
        <p>A land coach is a real person who sets a swimmer&apos;s gym or land training: the club&apos;s own, or one the swimmer brings. Marcus is the AI adviser on your staff; he&apos;s separate and never talks to them.</p>
        <p><b>Add the club&apos;s own</b> under Squad, <b>Sign-ins</b>. Swimmers can then ask for them in their own Settings, or make a link for someone of their own.</p>
        <p><b>You accept each one</b> on the swimmer&apos;s Training tab. Nothing is seen before that. Check you know who they are, and that the club is happy with their qualifications and checks. You or the swimmer can stop it at any time, and it ends straight away.</p>
        <p><b>They see</b> that swimmer&apos;s sessions, attendance, load, season plan, galas, goals and land training, so they can plan around the pool. They never see your notes, the staff&apos;s chat or other swimmers. An injury shows only if you tick it.</p>
        <p><b>You see everything they set</b>, and <b>Pause</b> takes a session off the swimmer&apos;s list. There are no messages between anyone.</p>
        <p><b>Terms of use:</b> swimmers and land coaches agree to them before they start. You agree to yours before you let a land coach in.</p>
      </Section>

      <Section id="builder" title="Writing a session with the staff">
        <p><b>Ask the staff</b> gets a read from Graham, Fiona, Tom and Erin on the session as it stands. With <b>Comment as I write</b> on, they also take a look after you pause for a while. Their comments sit under the line they're about.</p>
        <p><b>Draft with Jess</b>: type or say a short brief ("aerobic Tuesday, 4,000, kick focus") and she writes it in your notation and your current style, using this week of the plan. Undo takes her draft out again.</p>
        <p>At the top of the builder, <b>staff notes from last time</b> shows what they wrote after recent sessions.</p>
        <p><b>Right now</b> lists injuries, illness and other notes that affect how the swimmers in this session train. Say something like "Sam has a shoulder injury, no fly for two weeks" in a debrief, and once you save it, it shows here, poolside and on the session page, and the staff plan around it. It stays until its end date or until you tap it and choose <b>Cleared / back to full</b>. The debrief also asks whether it still holds. Use <b>+ Add</b> to put one on yourself.</p>
        <p><b>Poolside</b>, tick the box beside a set or a block (warm up done) as you go, and tap <b>1</b>, <b>2</b>, <b>3</b> beside a round as each time through finishes. What's done fades so the next set stands out. Tap again to take a tick back. Each group keeps its own ticks and its own place on the page when you switch between them. Ticks stay on your phone. <b>Clear ticks</b> is at the bottom. Tapping the set itself still notes something about it.</p>
        <p><b>Send a set to the LaneWatch stopwatch</b> with the stopwatch button beside a block poolside, or <b>Send to LaneWatch stopwatch</b> in a block's ⋯ menu. You get one watch for each group on its own clock. Where a line has two times (@1:30/1:40), tap the time under a watch to put that watch on the 1st or 2nd time for that line, so a group can be on the faster time for one line and the slower for the next. <b>Download</b> saves a small file; <b>Share</b> sends it to another phone. In LaneWatch, hold the <b>+</b> button and choose <b>Import Set</b>. Each watch arrives with its program ready and a helper under the clock showing the line it's on, the rep, and what's next. Talk lines go on the clock too, with what the talk is about; a talk at the top of the block counts down to the first send-off, so start the watch when you start talking. Rest sets go on an estimated clock (the ~ estimate plus the rest); a swim with no turnaround is left out and named.</p>
        <p><b>Notes on the PDF:</b> type them in the session details under <b>Notes for the bottom of the PDF</b> and they print in a box at the foot of the sheet, above the lines left for writing. <b>PDF look</b> beside it turns on a Christmas sheet: a garland, holly and snowflakes in the margins, with the sheet itself laid out as usual.</p>
        <p><b>Who swims each group</b>: tap the swimmer count on a group (or the button at the top) and tap a group for each swimmer, or fill a group from one of the plan's training groups. If the register is already taken, this is who swam what, and saving moves each swimmer who came into their group on the register too. <b>For…</b> at the very top is who the whole session is for: the squad, one training group, a camp, or swimmers you pick (one or several, e.g. the few who still wanted a session when the pool shut). Picked swimmers make it an <b>extra session</b>: they're marked in on its register straight away, and missing it never counts against anyone's attendance.</p>
      </Section>

      <Section id="import-register" title="Importing a register from Club Organiser">
        <p>If the register was already taken on Club Organiser, open the past session and tap <b>Import register</b> (it&apos;s on the register too). It reads who is ticked there and marks the same swimmers in and out here. Groups, notes and how they went are left alone.</p>
        <p>It lists everyone it changed. Check it, then <b>save</b> as usual, or tap <b>Undo the import</b>. If nobody is ticked there, nothing changes.</p>
        <p>If you&apos;re not signed in to Club Organiser, it asks for your login and then carries on. You only do that once. The session and swimmers need to be paired. Anyone not paired is left as they were and named, so you can check them.</p>
        <Link to="/settings/club-organiser" className="text-xs text-accent-400">Club Organiser settings ›</Link>
      </Section>

      <Section id="moving" title="Moving a plan to another session">
        <p><b>Written sessions</b> (on the Plan page) lists every session you've written. If a plan is on the wrong session, tap <b>Edit</b> and pick the date and session it should be on. Move as many as you like at once.</p>
        <p>Changing the date or time inside a plan doesn't move it to another timetable session. Plans whose date or time doesn't fit the session they're on are pointed out, and the app can pick the right one for you.</p>
        <p><b>Review</b> shows exactly what will happen before anything moves. If the other session already has a plan, the two swap. If a register, notes or a debrief have been done, you choose whether they go with the plan or stay. The staff's comments, target sets and Ready mark always go with it.</p>
        <Link to="/plan/written" className="text-xs text-accent-400">Open written sessions ›</Link>
      </Section>

      <Section id="workbooks" title="Workbooks: what the staff write down">
        <p>Each workbook is a set of pages: one per swimmer, the squad, their own area, a watch list and a journal. Every note says how sure they are: a <b>hypothesis</b>, <b>seen once</b>, or a <b>pattern</b>.</p>
        <p>You can read and edit any page. Your edits win: if a member of staff and you change the same page, yours stands. You can <b>lock</b> a section so they can't change it, compare any two versions, restore an old one, or undo everything one update did.</p>
        <p>Each member of staff writes only in their own workbook. If a swimmer is deleted from the app, they're removed from every workbook as well.</p>
        <Link to="/workbooks" className="text-xs text-accent-400">Open the staff workbooks ›</Link>
      </Section>

      <Section id="swimmers" title="Swimmers and groups">
        <p>Groups, and who is in each, are set on the <b>Squad tab of the Season Planner</b>: add or remove swimmers, change groups, or move someone between groups from a set week. The rest of the app follows it.</p>
        <p>For a few swimmers who need a different few weeks (say a target meet a weekend later), open their group and choose <b>New short-term group</b>. Set the weeks it runs, tick who's in it, and change only the weeks that differ. Outside those weeks its lane is blank; when it finishes, its swimmers go back to the group they were in, and it's put away. Their own plans keep those weeks.</p>
        <p>Swimmers under <b>Not planned</b> (uni or visiting swimmers who come out of term) stay on the register so you can mark them in, but the staff don't plan for them. A swimmer removed from the planner is kept in the app as inactive, with their history.</p>
        <p>The <b>Weeks tab</b> has a strip of every week along the top: tap one to open it. A dot means someone isn't with their group that week, a × that a session was cancelled, and faded weeks are far enough ahead that nothing needs planning yet. Beside the week, <b>What happened</b> shows the whole of last week as it was swum: sessions written, who came, cancelled sessions and extra ones, each with its PDF. It's there to look back at; ‹ › go further back.</p>
        <p><b>The plan</b> lists each group's sessions. Tap one to set its focus and notes, see last time, or write the session. Each group's dropdown says where its sessions come from: <b>Its own sessions</b> or <b>Same as</b> another group. Change one week and <b>Use it for every week of</b> the block makes it the block's usual week.</p>
        <p>Session <b>versions</b> are set once on the Calendar tab's timetable, e.g. Wed AM recovery for those who <i>did</i> Mon PM and Tue PM, the speed set for everyone else. The app works out who's on which from each swimmer's <b>usual sessions</b> (Schedule page or the swimmer's page), and from the register once it's taken; the Session Builder opens that session already split. <b>Split it just this week</b> in a session does it for one week.</p>
        <p><b>Not with their group</b> lists only swimmers whose own week is different: their own load, time away, a camp, a session changed for them, or an injury or illness from a debrief to plan around. A cancelled session takes its share off the week's load; an extra session counts for the swimmers it was for. To plan in micros rather than weeks, set it under <b>How the season is split</b> on the Calendar tab. Staff see the week (or micro) as a guide on Today, which each of them can hide until the next one.</p>
        <Link to="/season" className="text-xs text-accent-400">Open the Season Planner ›</Link>
      </Section>

      <Section id="targets" title="Target times from PBs">
        <p>A <b>target set</b> is your recipe for training target times, worked out from each swimmer's race PBs. For example: their <b>100 PB ÷ 4 for each 25</b>, then <b>+0.5</b> and <b>+1.0</b>, which gives three times per event.</p>
        <p>Pick which PB to start from (or each target event's own PB), the rep distance, the times to show (seconds added to PB pace, e.g. 0, 0.5, 1.0), the strokes (each swimmer's target events from their profile, or the strokes you choose), 25m or 50m pool PBs, and which squad.</p>
        <p>Nothing is copied: the times are worked out from the current PBs each time you open them, so they move on when new times are imported. A swimmer without a PB in that event shows "No time yet" rather than a guess.</p>
        <p>Add a target set to the <b>sessions where you use it</b> (on the session page, or "Used in sessions" on the Targets tab), with a note such as "Main set 16 x 25". The times then show poolside, and the staff read them when they analyse the session. For a past session they use the PBs swimmers had on that day, so a later PB doesn't change the story.</p>
        <Link to="/swimmers?view=targets" className="text-xs text-accent-400">Open target sets ›</Link>
      </Section>

      <Section id="scales" title="Your intensity system">
        <p>Every intensity is stored on one common line (Effort /20). Your scale (colours, Sweetenham bands, RPE and so on) only changes how it's shown and typed, so you can switch scale or change one without changing any session.</p>
        <p>It's yours as the coach, not the club's. Pick the scale you use, make your own, or copy a standard one and change your copy. To plan one session in a different scale, change it in that session's details in the Session Builder.</p>
        <p>Your <b>zone names</b> are what reports, printouts, the register and the staff call each kind of work. Take them from one of your scales (Maglischo's EN1, EN2… for example) or write your own.</p>
        <Link to="/settings/intensity-scales" className="text-xs text-accent-400">Your intensity system ›</Link>
      </Section>

      <Section id="maggie" title="Your old sessions (Maggie)">
        <p>Point Maggie at the folders your old sessions are in. She reads them in batches, checks totals where the file has them, and puts anything she's unsure of on your list rather than guessing.</p>
        <p>When she meets shorthand she doesn't know, she asks you once and adds it to her glossary. Jess then compares the years so you can tell her what you've <b>moved on from</b> and what's still your <b>current style</b>.</p>
        <Link to="/history-import" className="text-xs text-accent-400">Open Maggie's desk ›</Link>
      </Section>

      <Section id="control" title="What stays in your hands">
        <p>The staff never change your plan, your sessions or your groups. They comment, suggest and keep notes. Group moves, plan changes and anything about a swimmer's status are yours.</p>
        <p>Each club has its own staff and workbooks. What one club's staff learn stays with that club.</p>
        <p>AI costs are tracked in <Link to="/settings" className="text-accent-400">Settings</Link>.</p>
      </Section>
    </div>
  )
}
