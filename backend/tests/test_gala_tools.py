"""Answers the app works out exactly: day sheet, clashes, entry check, race compare,
the calculator, and the tables the staff put under a reply."""
import os
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import gala_tools, panels, staff_meeting, swim_calculator as calc  # noqa: E402
from backend.services.event_normalizer import sync_meet_session_events, upsert_meet_entry  # noqa: E402
from backend.services.staff_room import Subject  # noqa: E402
from backend.tests import reset_database  # noqa: E402


class CalculatorTests(unittest.TestCase):
    def test_course_conversion_follows_the_british_swimming_method(self):
        self.assertEqual(calc.convert("1:00.00", "100 Free", "LC", "SC")["seconds"], 58.6)
        self.assertEqual(calc.convert("58.6", "100 Freestyle", "SC", "LC")["seconds"], 60.0)
        self.assertEqual(calc.convert("2:20.00", "200 Breast", "SC", "LC")["seconds"], 143.7)
        self.assertIn("error", calc.calculate({"operation": "convert", "time": "1:05", "event": "100 IM",
                                               "from_course": "SC", "to_course": "LC"}))

    def test_splits_percent_sendoff_and_sums(self):
        even = calc.splits("2:10.00", 200)
        self.assertEqual(even["laps"], ["32.50", "32.50", "32.50", "32.50"])
        negative = calc.splits("2:10.00", 200, second_half_faster_by=2)
        self.assertEqual(negative["laps"], ["33.00", "33.00", "32.00", "32.00"])
        self.assertEqual(negative["cumulative"][-1], "2:10.00")
        self.assertEqual(calc.percent_of("1:02.45", 95)["time"], "59.33")
        self.assertEqual(calc.sendoff("1:12", "15")["send_off"], "1:30")
        self.assertEqual(calc.add(["28.10", "30.05"])["total"], "58.15")
        self.assertEqual(calc.difference("1:01.00", "1:00.00")["seconds"], 1.0)
        self.assertEqual(calc.set_distance(8, 100, 2)["metres"], 1600)
        self.assertIn("error", calc.calculate({"operation": "pace"}))

    def test_lap_times_read_running_totals_or_laps(self):
        self.assertEqual(gala_tools.lap_times([30.0, 63.0], 63.0), [30.0, 33.0])
        self.assertEqual(gala_tools.lap_times([30.0, 33.0], 63.0), [30.0, 33.0])
        self.assertIsNone(gala_tools.lap_times([63.0], 63.0))


class GalaToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        start = date.today() + timedelta(days=3)
        self.boy = models.Swimmer(name="Benedict Example", gender="M", squad="Silver 1", status="active",
                                  active=True, dob=date(2010, 3, 1))
        self.girl = models.Swimmer(name="Harriet Sample", gender="F", squad="Silver 1", status="active",
                                   active=True, dob=date(2011, 5, 1))
        self.db.add_all([self.boy, self.girl])
        self.meet = models.Meet(name="National Winter Champs", date=start, date_to=start + timedelta(days=1),
                                course="SCM")
        self.db.add(self.meet)
        self.db.flush()
        self.day1 = models.MeetSession(
            meet_id=self.meet.id, name="Session 1", date=start, warm_up_time="07:30", start_time="09:00",
            order_index=0, events=[
                {"number": 1, "name": "Open/Male 100 Freestyle"}, {"number": 2, "name": "Female 50 Butterfly"},
                {"number": 3, "name": "Open/Male 50 Butterfly"}, {"number": 4, "name": "Female 100 Freestyle"},
                {"number": 5, "name": "Open/Male 200 IM"}, {"number": 6, "name": "Open/Male 100 Backstroke"},
                {"number": 7, "name": "Open/Male 50 Freestyle"},
            ])
        self.day2 = models.MeetSession(
            meet_id=self.meet.id, name="Session 2", date=start + timedelta(days=1), warm_up_time="07:30",
            start_time="09:00", order_index=1, events=[{"number": 8, "name": "Female 200 IM"}])
        self.db.add_all([self.day1, self.day2])
        self.db.flush()
        sync_meet_session_events(self.day1, self.db)
        sync_meet_session_events(self.day2, self.db)
        for event in ("100 Freestyle", "50 Butterfly", "200 Individual Medley", "100 Backstroke", "400 Freestyle"):
            upsert_meet_entry(self.meet.id, self.boy.id, event, self.db, entry_time="1:00.00")
        upsert_meet_entry(self.meet.id, self.girl.id, "200 Individual Medley", self.db)
        self.db.add(models.MeetTarget(meet_id=self.meet.id, swimmer_id=self.boy.id, events=["100 Freestyle"],
                                      target_times={"100 Freestyle": "55.90"}))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_the_day_sheet_puts_each_race_on_its_day_in_event_order(self):
        sheet = gala_tools.day_sheet(self.meet, self.db)
        first, second = sheet["days"]
        races = [(r["event_number"], r["swimmer"], r["event"]) for r in first["sessions"][0]["races"]]
        self.assertEqual(races, [("1", "Benedict Example", "100 Freestyle"), ("3", "Benedict Example", "50 Butterfly"),
                                 ("5", "Benedict Example", "200 Individual Medley"),
                                 ("6", "Benedict Example", "100 Backstroke")])
        self.assertEqual(first["sessions"][0]["races"][0]["target"], "55.90")
        self.assertEqual([(r["swimmer"], r["event"]) for r in second["sessions"][0]["races"]],
                         [("Harriet Sample", "200 Individual Medley")])
        self.assertEqual([r["event"] for r in sheet["not_on_timetable"]], ["400 Freestyle"])
        self.assertEqual(sheet["swimmer_count"], 2)
        self.assertEqual(sheet["race_count"], 6)

    def test_clashes_flag_races_close_together_in_one_session(self):
        found = gala_tools.clashes(self.meet, self.db)
        pairs = [(c["first"], c["second"], c["events_between"]) for c in found["clashes"]]
        self.assertIn(("200 Individual Medley", "100 Backstroke", 0), pairs)
        self.assertIn(("100 Freestyle", "50 Butterfly", 1), pairs)
        self.assertTrue(any(c["back_to_back"] for c in found["clashes"]))
        self.assertEqual(found["busy_sessions"][0]["swimmer"], "Benedict Example")

    def test_the_entry_check_finds_who_qualifies_but_is_not_entered(self):
        standard_set = models.QualificationStandardSet(meet_id=self.meet.id, name="Winter Nationals QTs",
                                                       status="confirmed")
        self.db.add(standard_set)
        self.db.flush()

        def standard(event, seconds):
            row = models.QualificationStandard(standard_set_id=standard_set.id, event_name=event,
                                               canonical_event=event.lower(), course="SCM",
                                               standard_type="qualifying", time_seconds=seconds)
            self.db.add(row)
            self.db.flush()
            return row

        free50 = standard("50 freestyle", 26.0)
        free100 = standard("100 freestyle", 56.0)
        self.db.add_all([
            models.QualificationAssessment(standard_set_id=standard_set.id, standard_id=free50.id,
                                           swimmer_id=self.boy.id, status="achieved", best_time_seconds=25.5),
            models.QualificationAssessment(standard_set_id=standard_set.id, standard_id=free100.id,
                                           swimmer_id=self.boy.id, status="chasing", best_time_seconds=56.8,
                                           gap_seconds=0.8),
        ])
        self.db.commit()
        check = gala_tools.entry_check(self.meet, self.db)
        self.assertEqual([(i["swimmer"], i["event"]) for i in check["qualifies_not_entered"]],
                         [("Benedict Example", "50 freestyle")])
        unbacked = {(i["swimmer"], i["event"]): i["standing"] for i in check["entered_without_a_qualifying_time"]}
        self.assertEqual(unbacked[("Benedict Example", "100 freestyle")], "chasing")
        self.assertEqual(unbacked[("Benedict Example", "50 butterfly")], "no_standard")

    def test_a_race_beside_the_pb_lap_by_lap(self):
        self.db.add_all([
            models.SwimTime(swimmer_id=self.boy.id, event="100 Freestyle SCM", stroke="Freestyle", course="SCM",
                            distance=100, time_seconds=57.0, date=date(2026, 6, 1), splits=[27.5, 57.0]),
            models.SwimTime(swimmer_id=self.boy.id, event="100 Freestyle SCM", stroke="Freestyle", course="SCM",
                            distance=100, time_seconds=58.0, date=date(2026, 11, 1), splits=[27.0, 31.0]),
        ])
        self.db.commit()
        out = gala_tools.race_compare(self.boy, "100 free", self.db)
        self.assertEqual(out["race"]["time"], "58.00")
        self.assertEqual(out["difference"], 1.0)
        self.assertEqual([(lap["to"], lap["difference"]) for lap in out["by_lap"]], [("50m", -0.5), ("100m", 1.5)])

    def test_the_tables_come_straight_from_the_data(self):
        panel, summary = panels.build("gala_by_day", {"meet_id": self.meet.id}, self.db)
        self.assertEqual(panel["link"]["to"], f"/meets/{self.meet.id}/day-sheet")
        self.assertEqual(panel["sections"][0]["rows"][0][1:4], ["1", "100 Freestyle", "Benedict Example"])
        self.assertEqual(panel["sections"][-1]["heading"], "Not on the timetable yet")
        self.assertIn("NOT ON TIMETABLE: Benedict Example 400 Freestyle", summary)
        panel, _ = panels.build("gala_by_swimmer", {"meet": "winter nationals", "swimmer": "harriet"}, self.db)
        self.assertEqual(panel["sections"][0]["rows"][0][3], "200 Individual Medley")
        with self.assertRaises(panels.PanelError):
            panels.build("nonsense", {}, self.db)
        panel, _ = panels.build("message", {"title": "To parents", "text": "Warm-up 07:30."}, self.db)
        self.assertEqual(panel["text"], "Warm-up 07:30.")

    def test_show_puts_the_table_under_the_reply_and_the_model_only_comments(self):
        turn = staff_meeting.Turn(self.db, "meets", "who swims what", None, Subject())
        said = turn.run("show", {"kind": "gala_clashes", "meet_id": self.meet.id})
        self.assertIn("do not list them again", said)
        self.assertEqual(turn.panels[0]["kind"], "gala_clashes")
        self.assertIn("Could not show that", turn.run("show", {"kind": "pbs"}))

        replies = iter([
            SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="show", id="t1",
                                                     input={"kind": "gala_by_day", "meet_id": self.meet.id})],
                            stop_reason="tool_use"),
            SimpleNamespace(content=[SimpleNamespace(type="text", text="Benedict's first day is the busy one.")],
                            stop_reason="end_turn"),
        ])
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: next(replies)))
        with patch("backend.services.claude_service.get_client", return_value=client):
            result = staff_meeting.run_turn(
                self.db, role="meets", text="who's swimming what at winter nationals", thread_id=None,
                messages=[{"role": "user", "content": "who's swimming what at winter nationals"}],
                system_stable="S", system_tail=[], model="m", effort=None, max_tokens=300)
        self.assertEqual(result["panels"][0]["kind"], "gala_by_day")
        self.assertEqual(result["reply"], "Benedict's first day is the busy one.")

    def test_the_day_sheet_page_reads_the_same(self):
        from backend.main import app
        client = TestClient(app)
        token = client.post("/auth/login", json={"password": "test-password"}).json()["token"]
        response = client.get(f"/meets/{self.meet.id}/day-sheet", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["race_count"], 6)
        self.assertTrue(body["clashes"])


class PastGalaNamesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def test_two_past_galas_that_match_equally_are_both_offered(self):
        from backend.services.staff_tools import match_meets
        today = date.today()
        self.db.add_all([models.Meet(name="Regional Qualifier", date=today - timedelta(days=80)),
                         models.Meet(name="Winter Regionals", date=today - timedelta(days=30))])
        self.db.commit()
        self.assertEqual([m.name for m in match_meets("regionals", self.db)], ["Winter Regionals", "Regional Qualifier"])
        self.assertEqual([m.name for m in match_meets("the regional qualifier", self.db)], ["Regional Qualifier"])

    def test_the_coach_s_own_words_win_over_a_gala_the_model_swapped_in(self):
        today = date.today()
        qualifier = models.Meet(name="Regional Qualifier", date=today - timedelta(days=80))
        winter = models.Meet(name="Winter Regionals", date=today - timedelta(days=30))
        self.db.add_all([qualifier, winter])
        self.db.commit()
        turn = staff_meeting.Turn(self.db, "meets", "who's swimming what at the regional qualifier?", None, Subject())
        said = turn.run("show", {"kind": "gala_by_swimmer", "meet_id": winter.id})
        self.assertTrue(said.startswith("CHECK"))
        self.assertIn(f"meet_id {qualifier.id}", said)
        self.assertEqual(turn.panels, [])
        turn.run("show", {"kind": "gala_by_swimmer", "meet_id": qualifier.id})
        self.assertEqual(turn.panels[0]["title"], "Regional Qualifier - who swims what")
        # Said once: if the model still means the other gala, it gets it.
        self.assertFalse(turn.run("get_meet", {"meet_id": winter.id}).startswith("CHECK"))
