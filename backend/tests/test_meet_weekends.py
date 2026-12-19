"""One gala's paperwork over separate weekends: one meet, one timetable, one set
of entries, but each race on its own weekend. The staff and the app treat the
days between as normal training, and a swimmer as away only on the weekends
they race."""
import os
import unittest
from datetime import date, timedelta

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import gala_tools, meet_days, staff_tools  # noqa: E402
from backend.services.availability import availability_ranges, is_excused  # noqa: E402
from backend.services.event_normalizer import sync_meet_session_events, upsert_meet_entry  # noqa: E402
from backend.services.season_grid import build_grid  # noqa: E402
from backend.services.staff_room import Subject, briefing, _meet_detail, _meets_overview  # noqa: E402
from backend.tests import reset_database  # noqa: E402

# Like a county age-group gala: 16-17 Jan, then 20-21 Feb, then 27-28 Feb.
W1 = (date(2027, 1, 16), date(2027, 1, 17))
W2 = (date(2027, 2, 20), date(2027, 2, 21))
W3 = (date(2027, 2, 27), date(2027, 2, 28))


class MeetWeekendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.swimmer = models.Swimmer(name="Benedict Example", gender="M", squad="Silver", status="active",
                                      active=True, dob=date(2012, 3, 1))
        self.other = models.Swimmer(name="Harriet Sample", gender="F", squad="Silver", status="active",
                                    active=True, dob=date(2012, 5, 1))
        self.db.add_all([self.swimmer, self.other])
        self.meet = models.Meet(name="County Age Groups", date=W1[0], date_to=W3[1], course="LCM")
        self.db.add(self.meet)
        self.db.flush()
        programme = [
            (W1[0], [{"number": 1, "name": "Open/Male 50 Breaststroke"}]),
            (W1[1], [{"number": 2, "name": "Female 400 Freestyle"}]),
            (W2[0], [{"number": 3, "name": "Open/Male 100 Freestyle"}]),
            (W2[1], [{"number": 4, "name": "Open/Male 50 Freestyle"}]),
            (W3[0], [{"number": 5, "name": "Open/Male 100 Butterfly"}]),
            (W3[1], [{"number": 6, "name": "Female 100 Butterfly"}]),
        ]
        for index, (day, events) in enumerate(programme):
            row = models.MeetSession(meet_id=self.meet.id, name=f"Session {index + 1}", date=day,
                                     order_index=index, events=events)
            self.db.add(row)
            self.db.flush()
            sync_meet_session_events(row, self.db)
        # He swims weekends 1 and 3, not 2. She swims weekend 1 only.
        upsert_meet_entry(self.meet.id, self.swimmer.id, "50 Breaststroke", self.db)
        upsert_meet_entry(self.meet.id, self.swimmer.id, "100 Butterfly", self.db)
        upsert_meet_entry(self.meet.id, self.other.id, "400 Freestyle", self.db)
        self.db.commit()
        self.db.refresh(self.meet)

    def tearDown(self):
        self.db.close()

    def test_the_gala_falls_into_its_three_weekends(self):
        found = meet_days.parts(self.meet)
        self.assertEqual([(p["label"], p["first"], p["last"]) for p in found], [
            ("Weekend 1", *W1), ("Weekend 2", *W2), ("Weekend 3", *W3)])
        text = meet_days.describe(self.meet)
        self.assertIn("three separate weekends", text)
        self.assertIn("Sat 16-Sun 17 Jan", text)
        self.assertIn("normal training", text)
        self.assertEqual(len(meet_days.race_days(self.meet)), 6)

    def test_an_ordinary_gala_is_one_part_with_no_labels(self):
        meet = models.Meet(name="Open Meet", date=date(2027, 3, 6), date_to=date(2027, 3, 7))
        self.assertEqual(len(meet_days.parts(meet)), 1)
        self.assertIsNone(meet_days.part_label(meet, date(2027, 3, 6)))
        self.assertEqual(meet_days.describe(meet), "Sat 6-Sun 7 Mar 2027")

    def test_a_swimmer_is_away_only_on_the_weekends_they_race(self):
        ranges = availability_ranges(self.db, [self.swimmer.id, self.other.id], W1[0], W3[1])
        self.assertTrue(is_excused(ranges, self.swimmer.id, W1[0]))
        self.assertFalse(is_excused(ranges, self.swimmer.id, W2[0]))       # not racing weekend 2
        self.assertFalse(is_excused(ranges, self.swimmer.id, date(2027, 2, 1)))  # training between
        self.assertTrue(is_excused(ranges, self.swimmer.id, W3[1]))
        self.assertTrue(is_excused(ranges, self.other.id, W1[1]))
        self.assertFalse(is_excused(ranges, self.other.id, W3[0]))

    def test_the_staff_see_each_race_on_its_weekend(self):
        schedule = staff_tools.meet_schedule(self.meet, self.db, swimmer_id=self.swimmer.id)
        self.assertIn("three separate weekends", schedule["meet"]["when"])
        self.assertEqual([(r["event"], r["weekend"]) for r in schedule["swimmers"][0]["races"]],
                         [("50 Breaststroke", "Weekend 1"), ("100 Butterfly", "Weekend 3")])
        self.assertIn("only away on the weekends they race", schedule["note"])
        sheet = gala_tools.day_sheet(self.meet, self.db, swimmer_id=self.swimmer.id)
        self.assertEqual([d["weekend"] for d in sheet["days"]], ["Weekend 1", "Weekend 3"])
        self.assertIn("three separate weekends", sheet["meet"]["when"])

    def test_the_staff_room_says_how_the_gala_is_spread(self):
        detail = _meet_detail(self.db, self.meet.id)
        self.assertIn("three separate weekends", detail)
        self.assertIn("Weekend 2: Session 3", detail)
        self.assertIn("100 Butterfly [Weekend 3]", detail)
        text = briefing(self.db, Subject(meet_id=self.meet.id))
        self.assertIn("three separate weekends", text)

    def test_the_season_grid_shows_the_gala_in_its_weekends_weeks_only(self):
        macro = models.TrainingMacro(name="Winter", squad="Silver", date_from=date(2027, 1, 4),
                                     date_to=date(2027, 3, 7))
        self.db.add(macro)
        self.db.commit()
        grid = build_grid(self.db, macro.id, today=date(2027, 1, 4))
        with_meet = [(w["week_start"], w["meets"][0]["part"]) for w in grid["weeks"] if w["meets"]]
        self.assertEqual(with_meet, [("2027-01-11", "Weekend 1"), ("2027-02-15", "Weekend 2"),
                                     ("2027-02-22", "Weekend 3")])
        row = next(s for g in grid["groups"] for s in g["swimmers"] if s["id"] == self.swimmer.id)
        weeks = {w["week_start"]: str(i) for i, w in enumerate(grid["weeks"])}
        self.assertEqual(row["cells"][weeks["2027-01-11"]]["meets"][0]["events"], ["50 Breaststroke"])
        self.assertFalse(row["cells"].get(weeks["2027-02-15"], {}).get("meets"))
        self.assertEqual(row["cells"][weeks["2027-02-22"]]["meets"][0]["events"], ["100 Butterfly"])

    def test_the_meet_widens_to_take_in_a_timetabled_weekend(self):
        self.meet.date_to = W1[1]          # the coach typed only the first weekend
        self.db.commit()
        client = TestClient(app)
        token = client.post("/auth/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post(f"/meets/{self.meet.id}/timetable/import", headers=headers, json={
            "replace": False, "sessions": [{"name": "Session 25", "date": "2027-02-28", "events": []}]})
        self.assertEqual(response.status_code, 200, response.text)
        detail = client.get(f"/meets/{self.meet.id}", headers=headers).json()
        self.assertEqual(detail["date_to"], "2027-02-28")
        self.assertEqual([p["label"] for p in detail["parts"]], ["Weekend 1", "Weekend 2", "Weekend 3"])
        target = client.post(f"/meets/{self.meet.id}/targets", headers=headers,
                             json={"swimmer_id": self.swimmer.id, "events": ["50 Breaststroke", "100 Butterfly"]})
        self.assertIn(target.status_code, (200, 201), target.text)
        parts = {e["event"]: e["part"] for e in target.json()["scheduled_entries"]}
        self.assertEqual(parts, {"50 Breaststroke": "Weekend 1", "100 Butterfly": "Weekend 3"})


class AgeGroupMatchingTests(unittest.TestCase):
    """The same event swum by different age groups on different weekends: each
    entry goes to its own age group's race."""

    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def test_programme_shorthand_reads_ages_and_genders(self):
        from backend.services.event_normalizer import age_band, gender_of
        self.assertEqual(age_band("O/M 14+ 50m Breaststroke"), (14, 99))
        self.assertEqual(age_band("F 10 -13 200m Breaststroke (HDW)"), (10, 13))
        self.assertEqual(age_band("O/M 12 100m Butterfly"), (12, 12))
        self.assertEqual(age_band("Girls 11 & Under 50 Free"), (0, 11))
        self.assertIsNone(age_band("Open/Male 100 Freestyle"))
        self.assertEqual(age_band("O/M 9 -10 4x50m Medley relay"), (9, 10))    # not the 4x50
        self.assertEqual(gender_of("O/M 14+ 50m Breaststroke"), "M")
        self.assertEqual(gender_of("F 14+ 50m Backstroke"), "F")
        self.assertIsNone(gender_of("M 12-13 800m Freestyle (HDW)"))     # mixed in some programmes
        self.assertIsNone(gender_of("50m Freestyle"))

    def test_each_age_group_is_sent_to_its_own_weekend(self):
        meet = models.Meet(name="County Age Groups", date=W1[0], date_to=W3[1])
        self.db.add(meet)
        self.db.flush()
        for index, (day, events) in enumerate([
            (W1[1], [{"name": "O/M 14+ 100m Butterfly"}, {"name": "F 14+ 100m Butterfly"}]),
            (W3[0], [{"name": "O/M 10 -13 100m Butterfly"}, {"name": "F 10 -13 100m Butterfly"}]),
        ]):
            row = models.MeetSession(meet_id=meet.id, name=f"Session {index + 1}", date=day,
                                     order_index=index, events=events)
            self.db.add(row)
            self.db.flush()
            sync_meet_session_events(row, self.db)
        young = models.Swimmer(name="Young Boy", gender="M", active=True, dob=date(2015, 6, 1))   # 12 in 2027
        older = models.Swimmer(name="Older Girl", gender="F", active=True, dob=date(2012, 6, 1))  # 15 in 2027
        self.db.add_all([young, older])
        self.db.flush()
        a = upsert_meet_entry(meet.id, young.id, "100 Butterfly", self.db)
        b = upsert_meet_entry(meet.id, older.id, "100 Butterfly", self.db)
        self.db.flush()
        self.assertEqual((a.meet_event.name, a.meet_event.meet_session.date), ("O/M 10 -13 100m Butterfly", W3[0]))
        self.assertEqual((b.meet_event.name, b.meet_event.meet_session.date), ("F 14+ 100m Butterfly", W1[1]))


if __name__ == "__main__":
    unittest.main()
