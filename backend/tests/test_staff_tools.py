"""The chat reads what the app shows: galas, right-now notes, goals, sessions, registers, staff notes."""
import json
import os
import unittest
from datetime import date, timedelta

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services.claude_service import execute_tool, match_meets, match_swimmers  # noqa: E402
from backend.services.event_normalizer import (  # noqa: E402
    canonicalize_event, gender_of, recanonicalise_events, relink_all_meet_entries,
    sync_meet_session_events, upsert_meet_entry,
)
from backend.tests import reset_database  # noqa: E402


class EventSpellingTests(unittest.TestCase):
    def test_dotted_and_slashed_im_are_im(self):
        for name in ("Open/Male 100 I.M", "Female 100m I.M.", "100 I/M", "100 Individual Medley", "100 IM"):
            self.assertEqual(canonicalize_event(name), "100 individual medley", name)
        self.assertEqual(canonicalize_event("Open/Male 50m Butterfly"), "50 butterfly")
        self.assertEqual(canonicalize_event("Mixed 4x50 Medley Relay"), "4x50 medley relay")

    def test_gender_is_read_from_the_field_or_the_event_name(self):
        for value, expected in (
            ("F", "F"), ("M", "M"), ("Female", "F"), ("Girls", "F"), ("Open/Male", "M"),
            ("Female 50m Freestyle", "F"), ("Open/Male 100 I.M", "M"), ("Boys 200 Fly", "M"),
            ("Open 400 Free", "O"), ("Mixed 4x50 Medley Relay", "O"), ("Girls/Boys 50 Free", "O"),
            ("50 Freestyle", None), ("", None), (None, None),
        ):
            self.assertEqual(gender_of(value), expected, value)


class GirlsAndBoysEventsOnDifferentDaysTests(unittest.TestCase):
    """A timetable lists "Female 50 Free" on Friday and "Open/Male 50 Free" on
    Saturday: a girl's entry goes on Friday, a boy's on Saturday."""
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        start = date.today() + timedelta(days=4)
        self.boy = models.Swimmer(name="Benedict Example", gender="M", squad="Silver 1", status="active", active=True)
        self.girl = models.Swimmer(name="Harriet Sample", gender="F", squad="Silver 1", status="active", active=True)
        self.db.add_all([self.boy, self.girl])
        self.meet = models.Meet(name="National Winter Champs", date=start, date_to=start + timedelta(days=3))
        self.db.add(self.meet)
        self.db.flush()
        days = []
        # The girls' events come first in each session, so "take the first" would be wrong for boys.
        for offset, name, events in (
            (0, "Thursday AM", [{"name": "Female 50m Butterfly"}, {"name": "Open/Male 100 I.M"}]),
            (1, "Friday AM", [{"name": "Female 50m Freestyle"}, {"name": "Female 100m Backstroke"}]),
            (2, "Saturday AM", [{"name": "Female 100 I.M"}, {"name": "Open/Male 50m Freestyle"},
                                {"name": "Open/Male 100m Backstroke"}]),
            (3, "Sunday AM", [{"name": "Open/Male 50m Butterfly", "gender": "Open/Male"}]),
        ):
            session = models.MeetSession(meet_id=self.meet.id, name=name, date=start + timedelta(days=offset),
                                         order_index=offset, events=events)
            self.db.add(session)
            days.append(session)
        self.db.flush()
        for session in days:
            sync_meet_session_events(session, self.db)
        for event in ("50 Freestyle", "100 Individual Medley", "100 Backstroke", "50 Butterfly"):
            upsert_meet_entry(self.meet.id, self.boy.id, event, self.db)
            upsert_meet_entry(self.meet.id, self.girl.id, event, self.db)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def days_for(self, swimmer):
        entries = self.db.query(models.MeetEntry).filter_by(meet_id=self.meet.id, swimmer_id=swimmer.id).all()
        return {e.event_name: e.meet_event.meet_session.name if e.meet_event else None for e in entries}

    def test_each_swimmer_is_on_their_own_gender_s_day(self):
        self.assertEqual(self.days_for(self.girl), {
            "50 Freestyle": "Friday AM", "100 Individual Medley": "Saturday AM",
            "100 Backstroke": "Friday AM", "50 Butterfly": "Thursday AM",
        })
        self.assertEqual(self.days_for(self.boy), {
            "50 Freestyle": "Saturday AM", "100 Individual Medley": "Thursday AM",
            "100 Backstroke": "Saturday AM", "50 Butterfly": "Sunday AM",
        })

    def test_the_schedule_the_staff_read_has_the_right_days(self):
        result = json.loads(execute_tool("get_meet", {"meet_id": self.meet.id, "swimmer_id": self.boy.id}, self.db))
        races = result["swimmers"][0]["races"]
        self.assertEqual([(r["event"], r["session"]) for r in races], [
            ("100 Individual Medley", "Thursday AM"), ("50 Freestyle", "Saturday AM"),
            ("100 Backstroke", "Saturday AM"), ("50 Butterfly", "Sunday AM"),
        ])

    def test_no_event_for_the_swimmer_s_gender_means_no_day_not_the_wrong_day(self):
        sunday = self.db.query(models.MeetSession).filter_by(name="Sunday AM").one()
        friday = self.db.query(models.MeetSession).filter_by(name="Friday AM").one()
        friday.events = [{"name": "Female 50m Freestyle"}]
        sunday.events = [{"name": "Female 200m Breaststroke"}]
        self.db.flush()
        sync_meet_session_events(friday, self.db)
        sync_meet_session_events(sunday, self.db)
        upsert_meet_entry(self.meet.id, self.boy.id, "200 Breaststroke", self.db)
        self.db.flush()
        self.assertIsNone(self.days_for(self.boy)["200 Breaststroke"])
        self.assertEqual(self.days_for(self.girl)["50 Freestyle"], "Friday AM")

    def test_links_made_by_the_old_rule_are_corrected(self):
        saturday_free = self.db.query(models.MeetEvent).filter_by(name="Open/Male 50m Freestyle").one()
        entry = self.db.query(models.MeetEntry).filter_by(swimmer_id=self.girl.id, event_name="50 Freestyle").one()
        entry.meet_event_id = saturday_free.id
        self.db.commit()
        self.assertGreaterEqual(relink_all_meet_entries(self.db), 1)
        self.db.commit()
        self.assertEqual(self.days_for(self.girl)["50 Freestyle"], "Friday AM")
        self.assertEqual(relink_all_meet_entries(self.db), 0)


class ChatMeetScheduleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        start = date.today() + timedelta(days=4)
        self.bene = models.Swimmer(name="Benedict Example", gender="M", squad="Silver 1", status="active", active=True)
        self.other = models.Swimmer(name="Harriet Sample", gender="F", squad="Silver 1", status="active", active=True)
        self.db.add_all([self.bene, self.other])
        self.meet = models.Meet(name="National Winter Champs", date=start, date_to=start + timedelta(days=3), location="Sheffield")
        self.db.add_all([
            self.meet,
            models.Meet(name="Northampton Winter Festival", date=start + timedelta(days=9)),
            models.Meet(name="National Inter County Championships", date=start - timedelta(days=60)),
        ])
        self.db.flush()
        self.thursday = models.MeetSession(
            meet_id=self.meet.id, name="Thursday AM", date=start, warm_up_time="08:00", start_time="09:00",
            order_index=0, events=[{"name": "Open/Male 100m Breaststroke"}, {"name": "Open/Male 100 I.M"}],
        )
        self.saturday = models.MeetSession(
            meet_id=self.meet.id, name="Saturday AM", date=start + timedelta(days=2), warm_up_time="08:00",
            start_time="09:00", order_index=2, events=[{"name": "Open/Male 50m Freestyle"}],
        )
        self.db.add_all([self.thursday, self.saturday])
        self.db.flush()
        sync_meet_session_events(self.thursday, self.db)
        sync_meet_session_events(self.saturday, self.db)
        for event in ("50 Freestyle", "100 Individual Medley", "200 Butterfly"):
            upsert_meet_entry(self.meet.id, self.bene.id, event, self.db)
        upsert_meet_entry(self.meet.id, self.other.id, "50 Freestyle", self.db)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_a_typo_still_finds_the_only_benedict(self):
        for typed in ("benedcit", "Benedicts", "benedict", "Benedict Example", "example"):
            self.assertEqual([s.id for s in match_swimmers(typed, self.db)], [self.bene.id], typed)
        self.assertEqual(match_swimmers("Zebedee", self.db), [])
        found = json.loads(execute_tool("find_swimmer", {"name": "Benedcit"}, self.db))
        self.assertEqual([m["id"] for m in found["matches"]], [self.bene.id])

    def test_winter_nationals_means_national_winter_champs(self):
        self.assertEqual([m.id for m in match_meets("winter nationals", self.db)], [self.meet.id])
        self.assertEqual([m.id for m in match_meets("Winter Nats", self.db)], [self.meet.id])
        self.assertEqual(match_meets("Zebedee Cup", self.db), [])

    def test_schedule_puts_each_race_on_its_day(self):
        result = json.loads(execute_tool(
            "get_meet", {"meet": "winter nationals", "swimmer": "benedcit"}, self.db,
        ))
        self.assertEqual(result["meet"]["first_day"], self.meet.date.strftime("%A %d %B %Y"))
        self.assertEqual(result["meet"]["last_day"], self.meet.date_to.strftime("%A %d %B %Y"))
        self.assertEqual(len(result["swimmers"]), 1, "only the swimmer asked about")
        bene = result["swimmers"][0]
        self.assertEqual(
            [(r["event"], r["session"], r["warm_up"]) for r in bene["races"]],
            [("100 Individual Medley", "Thursday AM", "08:00"), ("50 Freestyle", "Saturday AM", "08:00")],
            "in date order, the dotted I.M. linked",
        )
        self.assertEqual(bene["not_on_timetable"], ["200 Butterfly"])

        everyone = json.loads(execute_tool("get_meet", {"meet_id": self.meet.id}, self.db))
        self.assertEqual(len(everyone["swimmers"]), 2)

    def test_stored_timetables_are_relinked_after_a_new_spelling(self):
        event = self.db.query(models.MeetEvent).filter(models.MeetEvent.name == "Open/Male 100 I.M").one()
        entry = self.db.query(models.MeetEntry).filter(models.MeetEntry.event_name == "100 Individual Medley").one()
        event.canonical_event, entry.meet_event_id = "100", None   # as saved before the fix
        self.db.commit()
        self.assertTrue(recanonicalise_events(self.db))
        self.db.commit()
        self.db.refresh(entry)
        self.assertEqual(entry.meet_event_id, event.id)
        self.assertEqual(recanonicalise_events(self.db), 0, "nothing left to change")

    def test_a_name_the_register_learned_finds_the_swimmer(self):
        self.db.add(models.SwimmerNameAlias(heard="benny", swimmer_id=self.bene.id))
        self.db.commit()
        self.assertEqual([s.id for s in match_swimmers("Benny", self.db)], [self.bene.id])

    def test_a_past_gala_gives_its_results(self):
        past = models.Meet(name="Winter Regionals", date=date.today() - timedelta(days=30))
        self.db.add(past)
        self.db.flush()
        for days_ago, seconds, meet_id in ((90, 29.10, None), (30, 28.40, past.id)):
            self.db.add(models.SwimTime(
                swimmer_id=self.bene.id, event="50 Freestyle", course="SCM", time_seconds=seconds,
                date=date.today() - timedelta(days=days_ago), meet_id=meet_id,
            ))
        self.db.commit()
        result = json.loads(execute_tool("get_meet", {"meet": "winter regionals"}, self.db))
        self.assertEqual(result["meet"]["name"], "Winter Regionals")
        self.assertEqual([(r["time"], r["personal_best"]) for r in result["results"]], [("28.40", True)])
        listed = json.loads(execute_tool("list_meets", {"days_back": 60}, self.db))
        self.assertIn("Winter Regionals", [m["name"] for m in listed["meets"]])


class ChatReadsTheRestOfTheAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.today = date.today()
        self.bene = models.Swimmer(name="Benedict Example", gender="M", squad="Silver 1", status="active", active=True)
        self.harriet = models.Swimmer(name="Harriet Sample", gender="F", squad="Silver 1", status="active", active=True)
        self.db.add_all([self.bene, self.harriet])
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def call(self, name, args=None):
        return json.loads(execute_tool(name, args or {}, self.db))

    def test_right_now_notes_and_time_away(self):
        from backend.services import current_notes
        current_notes.create(self.db, self.bene.id, "injury", "Left shoulder", impact="No fly")
        self.db.add(models.SwimmerException(
            swimmer_id=self.harriet.id, reason="holiday",
            date_from=self.today + timedelta(days=3), date_to=self.today + timedelta(days=6),
        ))
        self.db.commit()
        squad = self.call("get_right_now")
        self.assertEqual([(n["swimmer"], n["title"]) for n in squad["right_now_notes"]],
                         [("Benedict Example", "Left shoulder")])
        self.assertEqual([a["swimmer"] for a in squad["time_away"]], ["Harriet Sample"])
        summary = self.call("get_swimmer_summary", {"swimmer_id": self.bene.id})
        self.assertEqual(summary["right_now_notes"][0]["impact"], "No fly")

    def test_goals_are_in_the_summary(self):
        self.db.add(models.SwimmerTarget(swimmer_id=self.bene.id, label="Sub 28 in the 50 free",
                                         event="50 Free", target_time_seconds=28.0))
        self.db.commit()
        summary = self.call("get_swimmer_summary", {"swimmer_id": self.bene.id})
        self.assertEqual(summary["goals"][0]["label"], "Sub 28 in the 50 free")

    def test_sessions_still_to_come_with_what_is_written(self):
        from backend.services import session_builder, session_notation as N
        thursday = self.today + timedelta(days=4)
        session = models.Session(date=thursday, squad="Silver 1", start_time="18:00", end_time="19:30", status="active")
        self.db.add(session)
        self.db.flush()
        session_builder.apply_builder(self.db, session, {
            "date": thursday.isoformat(), "slot": "PM", "groups": [],
            "blocks": [{"id": "b1", "name": "Main", "groups": [], "items": N.parse_text("8x100 Free @1:30")}],
        })
        self.db.commit()
        result = self.call("get_sessions", {"date_from": thursday.isoformat()})
        self.assertEqual(len(result["sessions"]), 1)
        found = result["sessions"][0]
        self.assertTrue(found["written"])
        self.assertIn("8", found["session"])
        self.assertFalse(found["ready"])
        empty = self.call("get_sessions", {"date_from": (self.today + timedelta(days=40)).isoformat()})
        self.assertEqual(empty["sessions"], [])

    def test_attendance_puts_the_longest_missing_first(self):
        for days_ago, who, attended in ((3, self.bene, True), (3, self.harriet, False), (12, self.harriet, True)):
            session = models.Session(date=self.today - timedelta(days=days_ago), squad="Silver 1", status="completed")
            self.db.add(session)
            self.db.flush()
            self.db.add(models.SessionEntry(session_id=session.id, swimmer_id=who.id, attended=attended))
        self.db.commit()
        result = self.call("get_attendance", {"days": 14})
        self.assertEqual([r["swimmer"] for r in result["swimmers"]], ["Harriet Sample", "Benedict Example"])
        self.assertEqual(result["swimmers"][0]["days_since_in"], 12)

    def test_open_staff_notes(self):
        self.db.add(models.StaffNote(role="physiologist", kind="concern", message="Load jumped 30% this week",
                                     swimmer_ids=[self.bene.id], status="open"))
        self.db.add(models.StaffNote(role="analyst", kind="observation", message="Settled", status="resolved"))
        self.db.commit()
        result = self.call("get_staff_notes", {"swimmer_id": self.bene.id})
        self.assertEqual([n["message"] for n in result["open_notes"]], ["Load jumped 30% this week"])
        self.assertTrue(result["open_notes"][0]["who"].startswith("Fiona"))


if __name__ == "__main__":
    unittest.main()
