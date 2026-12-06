"""The chat can answer 'what's X's schedule at <gala>?' from the app's own data."""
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
    canonicalize_event, recanonicalise_events, sync_meet_session_events, upsert_meet_entry,
)
from backend.tests import reset_database  # noqa: E402


class EventSpellingTests(unittest.TestCase):
    def test_dotted_and_slashed_im_are_im(self):
        for name in ("Open/Male 100 I.M", "Female 100m I.M.", "100 I/M", "100 Individual Medley", "100 IM"):
            self.assertEqual(canonicalize_event(name), "100 individual medley", name)
        self.assertEqual(canonicalize_event("Open/Male 50m Butterfly"), "50 butterfly")
        self.assertEqual(canonicalize_event("Mixed 4x50 Medley Relay"), "4x50 medley relay")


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
            "get_meet_schedule", {"meet": "winter nationals", "swimmer": "benedcit"}, self.db,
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

        everyone = json.loads(execute_tool("get_meet_schedule", {"meet_id": self.meet.id}, self.db))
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


if __name__ == "__main__":
    unittest.main()
