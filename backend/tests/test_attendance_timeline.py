import os
import unittest
from datetime import date, timedelta

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import models
from backend.database import Base
from backend.services import attendance_timeline as T

TODAY = date(2027, 1, 20)


class SeasonTimelineTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.swimmer = models.Swimmer(name="Test Swimmer")
        self.db.add(models.Season(name="2026-27", date_from=date(2026, 9, 1), date_to=date(2027, 8, 31), is_current=True))
        self.db.add(self.swimmer)
        self.db.flush()

    def session(self, day, start, attended, **kw):
        s = models.Session(date=day, start_time=start, status=kw.pop("status", "completed"), **kw)
        self.db.add(s)
        self.db.flush()
        self.db.add(models.SessionEntry(session_id=s.id, swimmer_id=self.swimmer.id, attended=attended))
        self.db.commit()
        return s

    def test_covers_the_whole_season_not_eight_weeks(self):
        self.session(date(2026, 9, 3), "06:00", True)
        self.session(date(2027, 1, 18), "17:30", False)
        got = T.build(self.db, self.swimmer.id, today=TODAY)
        self.assertEqual((got["from"], got["to"]), ("2026-09-01", "2027-08-31"))
        self.assertEqual([(m["date"], m["part"], m["attended"]) for m in got["pool"]],
                         [("2026-09-03", "am", True), ("2027-01-18", "pm", False)])

    def test_cancelled_future_and_unmarked_sessions_are_left_out(self):
        self.session(date(2026, 10, 1), "06:00", True, status="cancelled")
        self.session(date(2026, 10, 2), "06:00", None)
        self.session(TODAY + timedelta(days=2), "06:00", True)
        self.assertEqual(T.build(self.db, self.swimmer.id, today=TODAY)["pool"], [])

    def test_missing_an_extra_session_is_not_shown_but_being_there_is(self):
        self.session(date(2026, 10, 1), "06:00", False, extra_session=True)
        self.session(date(2026, 10, 2), "06:00", True, extra_session=True)
        self.assertEqual([m["date"] for m in T.build(self.db, self.swimmer.id, today=TODAY)["pool"]], ["2026-10-02"])

    def test_an_absence_while_excused_is_marked_excused(self):
        self.session(date(2026, 12, 20), "06:00", False)
        self.db.add(models.SwimmerException(swimmer_id=self.swimmer.id, reason="holiday",
                                            date_from=date(2026, 12, 19), date_to=date(2026, 12, 31)))
        self.db.commit()
        mark = T.build(self.db, self.swimmer.id, today=TODAY)["pool"][0]
        self.assertTrue(mark["excused"])

    def test_land_is_only_what_it_is_given_and_evening_counts_as_pm(self):
        land = [{"date": date(2026, 11, 2), "part": "am", "kind": "gym", "minutes": 45},
                {"date": date(2026, 11, 3), "part": "eve", "kind": "core", "minutes": 20},
                {"date": date(2026, 11, 4), "part": None, "kind": "gym", "minutes": 30},
                {"date": date(2025, 1, 1), "part": "am", "kind": "gym", "minutes": 30}]   # before the season
        got = T.build(self.db, self.swimmer.id, land=land, today=TODAY)
        self.assertEqual([(m["date"], m["part"]) for m in got["land"]],
                         [("2026-11-02", "am"), ("2026-11-03", "pm"), ("2026-11-04", None)])
        self.assertIsNone(T.build(self.db, self.swimmer.id, today=TODAY)["land"])     # not shared: nothing at all

    def test_galas_carry_the_swimmers_grade(self):
        a = models.Meet(name="County Champs", date=date(2026, 11, 14), date_to=date(2026, 11, 15))
        c = models.Meet(name="Club Night", date=date(2026, 12, 5))
        other = models.Meet(name="Not theirs", date=date(2026, 12, 12))
        old = models.Meet(name="Last season", date=date(2026, 3, 1))
        self.db.add_all([a, c, other, old])
        self.db.flush()
        self.db.add_all([models.MeetTarget(meet_id=a.id, swimmer_id=self.swimmer.id, priority="A"),
                         models.MeetEntry(meet_id=c.id, swimmer_id=self.swimmer.id, event_name="100 Free",
                                          canonical_event="100 Freestyle", priority="C"),
                         models.MeetEntry(meet_id=old.id, swimmer_id=self.swimmer.id, event_name="100 Free",
                                          canonical_event="100 Freestyle", priority="A")])
        self.db.commit()
        got = T.build(self.db, self.swimmer.id, today=TODAY)["meets"]
        self.assertEqual([(m["name"], m["priority"], m["date_to"]) for m in got],
                         [("County Champs", "A", "2026-11-15"), ("Club Night", "C", "2026-12-05")])

    def test_a_season_not_set_up_shows_the_last_year(self):
        self.db.query(models.Season).delete()
        self.db.commit()
        got = T.build(self.db, self.swimmer.id, today=TODAY)
        self.assertEqual(got["to"], TODAY.isoformat())
        self.assertEqual(got["from"], (TODAY - timedelta(days=365)).isoformat())


if __name__ == "__main__":
    unittest.main()
