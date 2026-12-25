"""The swimmer side pilot (docs/design/swimmer-view.md): over-18s sign in with an
invite link and a PIN, see their own training read-only, and keep goals of their
own. Coach and swimmer can't message each other through it."""
import os
import re
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import swimmer_side as side  # noqa: E402
from backend.tests import reset_database  # noqa: E402

TODAY = date.today()


class MessageCheckTests(unittest.TestCase):
    def test_training_words_pass(self):
        for text in ("100 Free under 58.5 SC by the Winter Open", "5 dolphin kicks off every wall",
                     "Held 1:08 on 8 of 10 x 100 @ 1:20", "Sub 2:10.00 in 200 Free", "Enjoy the meet!",
                     "Felt good at 6:00 on Tue, 4x200 IM 2:45 2:44 2:46 2:43"):
            self.assertEqual(side.message_check(text), [], text)

    def test_messages_are_caught(self):
        for text in ("text me on 07700 900123", "my email is sam@example.com", "see www.example.com",
                     "add me on snap", "@sam_swims", "message me after", "this is between us",
                     "call me", "don't tell anyone"):
            self.assertTrue(side.message_check(text), text)

    def test_pins(self):
        self.assertIsNone(side.pin_problem("4826"))
        for bad in ("12", "abcd", "1111", "1234", "9876", "1234567"):
            self.assertTrue(side.pin_problem(bad), bad)
        stored = side.hash_pin("4826")
        self.assertTrue(side.check_pin("4826", stored))
        self.assertFalse(side.check_pin("4827", stored))

    def test_a_session_that_has_finished_is_not_next(self):
        from backend.routers.me import _still_to_come
        today = date(2026, 12, 21)
        s = models.Session(date=today, start_time="6:00", end_time="7:30")
        self.assertTrue(_still_to_come(s, today, 7 * 60))
        self.assertFalse(_still_to_come(s, today, 8 * 60))
        self.assertTrue(_still_to_come(models.Session(date=date(2026, 12, 22), start_time="6:00"), today, 23 * 60))

    def test_age(self):
        self.assertEqual(side.age_on(date(2000, 6, 2), date(2018, 6, 1)), 17)
        self.assertEqual(side.age_on(date(2000, 6, 2), date(2018, 6, 2)), 18)


@mock.patch.dict(os.environ, {"SWIMMER_VIEW_PILOT": "on"})
class SwimmerSideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        with SessionLocal() as db:
            adult = models.Swimmer(name="Sam Adult", squad="Test Squad", active=True,
                                   dob=TODAY.replace(year=TODAY.year - 20) - timedelta(days=3))
            young = models.Swimmer(name="Kit Young", squad="Test Squad", active=True,
                                   dob=TODAY.replace(year=TODAY.year - 16))
            nodob = models.Swimmer(name="Ash Nodate", squad="Test Squad", active=True)
            db.add_all([adult, young, nodob])
            db.flush()
            past = models.Session(date=TODAY - timedelta(days=2), squad="Test Squad", title="Aerobic", start_time="17:30",
                                  end_time="19:00", coach_intent="Test their resilience after the hard week",
                                  individual_mods={"Kit Young": "easy on the shoulder"}, status="completed")
            ahead_ready = models.Session(date=TODAY + timedelta(days=1), squad="Test Squad", title="Kick focus",
                                         start_time="17:30", plan_ready_at=datetime.now(timezone.utc), status="active")
            ahead_draft = models.Session(date=TODAY + timedelta(days=2), squad="Test Squad", title="Draft", status="active")
            just_kit = models.Session(date=TODAY - timedelta(days=2), squad="Test Squad", title="Kit only",
                                      audience={"kind": "swimmer", "swimmer_ids": [young.id]}, status="completed")
            db.add_all([past, ahead_ready, ahead_draft, just_kit])
            db.flush()
            db.add(models.SessionGroup(session_id=past.id, group_number=1, sets=["400 swim", "8 x 100 @ 1:30"],
                                       target_swimmer_ids=[young.id], volume_breakdown={"aerobic": 1200}))
            db.add(models.SessionGroup(session_id=past.id, group_number=2, sets=["400 swim", "6 x 100 @ 1:40"],
                                       target_swimmer_ids=[adult.id], volume_breakdown={"aerobic": 1000}))
            db.add(models.SessionEntry(session_id=past.id, swimmer_id=adult.id, attended=True, group_done=2,
                                       coach_observation="looked flat, chat to them", response="flat"))
            db.add(models.SwimmerTarget(swimmer_id=adult.id, label="100 Free under 58.5", description="private reasoning"))
            db.add(models.SwimTime(swimmer_id=adult.id, event="100 Freestyle SCM", course="SCM", time_seconds=60.1,
                                   date=TODAY - timedelta(days=60), meet="Autumn Open"))
            db.add(models.SwimTime(swimmer_id=adult.id, event="100 Freestyle SCM", course="SCM", time_seconds=59.4,
                                   date=TODAY - timedelta(days=9), meet="Club Champs"))
            db.add(models.SwimTime(swimmer_id=adult.id, event="200 Freestyle SCM", course="SCM", time_seconds=131.0,
                                   date=TODAY - timedelta(days=8), meet="Club Champs"))
            db.commit()
            self.adult, self.young, self.nodob = adult.id, young.id, nodob.id
            self.past, self.ahead_ready, self.ahead_draft = past.id, ahead_ready.id, ahead_draft.id
        self.http = TestClient(app)
        self.http.__enter__()
        token = self.http.post("/auth/login", json={"password": "test-password"}).json()["token"]
        self.coach = {"Authorization": f"Bearer {token}"}

    def tearDown(self):
        self.http.__exit__(None, None, None)
        reset_database()

    def signed_in(self, rules=True):
        invite = self.http.post(f"/swimmer-access/{self.adult}/invite", headers=self.coach).json()["invite"]
        first = self.http.post("/me/sign-in", json={"invite": invite, "pin": "4826"})
        self.assertEqual((first.status_code, first.json()["detail"]), (409, "new-pin"))     # asked to type it again
        self.assertEqual(self.http.post("/me/sign-in", json={"invite": invite, "pin": "4826", "confirm": "4827"}).status_code, 422)
        r = self.http.post("/me/sign-in", json={"invite": invite, "pin": "4826", "confirm": "4826"})
        self.assertEqual(r.status_code, 200, r.text)
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        if rules:
            self.assertEqual(self.http.post("/me/rules/accept", json={"version": side.RULES_VERSION}, headers=h).status_code, 200)
        return invite, h

    def test_only_adults_get_an_invite(self):
        self.assertEqual(self.http.post(f"/swimmer-access/{self.young}/invite", headers=self.coach).status_code, 422)
        self.assertEqual(self.http.post(f"/swimmer-access/{self.nodob}/invite", headers=self.coach).status_code, 422)
        state = self.http.get(f"/swimmer-access/{self.young}", headers=self.coach).json()
        self.assertFalse(state["eligible"])

    def test_links_for_the_whole_pilot_each_open_their_own_swimmer(self):
        with SessionLocal() as db:
            other = models.Swimmer(name="Jo Second", squad="Test Squad", active=True,
                                   dob=TODAY.replace(year=TODAY.year - 25))
            db.add(other)
            db.commit()
            other_id = other.id
        squad = self.http.get("/swimmer-access", headers=self.coach).json()
        self.assertEqual({r["id"] for r in squad["swimmers"]}, {self.adult, other_id})   # under-18s left out
        self.assertEqual([s["id"] for s in squad["no_dob"]], [self.nodob])
        made = self.http.post("/swimmer-access/invite-all", json={}, headers=self.coach).json()["made"]
        self.assertEqual({m["id"] for m in made}, {self.adult, other_id})
        # Nobody who has a link is changed by a second go
        self.assertEqual(self.http.post("/swimmer-access/invite-all", json={}, headers=self.coach).json()["made"], [])
        for m in made:
            self.http.post("/me/sign-in", json={"invite": m["invite"], "pin": "4826"})
            r = self.http.post("/me/sign-in", json={"invite": m["invite"], "pin": "4826", "confirm": "4826"})
            h = {"Authorization": f"Bearer {r.json()['token']}"}
            self.http.post("/me/rules/accept", json={"version": side.RULES_VERSION}, headers=h)
            self.assertEqual(self.http.get("/me/home", headers=h).json()["first_name"], m["name"].split()[0])
        squad = self.http.get("/swimmer-access", headers=self.coach).json()
        self.assertEqual({r["status"] for r in squad["swimmers"]}, {"signed_in"})

    def test_one_event_however_the_import_spelled_it(self):
        with SessionLocal() as db:
            db.add(models.SwimTime(swimmer_id=self.adult, event="100 Freestyle LCM", course="LCM", time_seconds=61.0,
                                   date=TODAY - timedelta(days=40), meet="Summer LC"))
            db.add(models.SwimTime(swimmer_id=self.adult, event="50 100 Freestyle L", stroke="100 Freestyle",
                                   distance=50, course="L", time_seconds=60.5, date=TODAY - timedelta(days=1),
                                   meet="Spring LC"))
            db.commit()
        _, h = self.signed_in()
        lc = [t for t in self.http.get("/me/times", headers=h).json()["times"] if t["race_course"] == "LCM"]
        self.assertEqual({(t["race"], t["event_name"]) for t in lc}, {("100 Freestyle", "100 Freestyle LCM")})
        last = self.http.get("/me/home", headers=h).json()["last_meet"]
        self.assertEqual(last["name"], "Spring LC")
        self.assertEqual((last["swims"][0]["event_name"], last["swims"][0]["vs_best"]), ("100 Freestyle LCM", -0.5))
        swim = lc[0]["id"]
        about = self.http.post("/me/notes/subject", json={"kind": "swim", "ref": {"swim_id": swim}}, headers=h).json()
        self.assertTrue(about["label"].startswith("100 Freestyle LCM"))

    def test_a_gala_with_no_pool_length_shows_no_false_pbs(self):
        with SessionLocal() as db:
            meet = models.Meet(name="Winter Nationals", date=TODAY - timedelta(days=1))
            db.add(meet)
            db.flush()
            for rnd, secs in (("H", 58.9), ("F", 59.2)):
                db.add(models.SwimTime(swimmer_id=self.adult, event="100 Freestyle", time_seconds=secs, round=rnd,
                                       date=TODAY - timedelta(days=1), meet="Winter Nationals", meet_id=meet.id,
                                       source="meet_results"))
            db.commit()
            meet_id = meet.id
        _, h = self.signed_in()
        last = self.http.get("/me/home", headers=h).json()["last_meet"]
        self.assertEqual([(s["round"], s["pb"]) for s in last["swims"]], [("H", None), ("F", None)])

        # Setting the gala's course moves its swims into that pool's history
        r = self.http.put(f"/meets/{meet_id}", json={"course": "SCM"}, headers=self.coach)
        self.assertEqual(r.status_code, 200, r.text)
        last = self.http.get("/me/home", headers=h).json()["last_meet"]
        self.assertEqual([(s["event_name"], s["round"], s["pb"], s["vs_best"]) for s in last["swims"]],
                         [("100 Freestyle SCM", "H", True, -0.5), ("100 Freestyle SCM", "F", False, 0.3)])

    def test_typed_results_need_a_pool_length(self):
        with SessionLocal() as db:
            meet = models.Meet(name="County Champs", date=TODAY - timedelta(days=3))
            db.add(meet)
            db.commit()
            meet_id = meet.id
        row = {"swimmer_id": self.adult, "event": "100 Freestyle", "time": "59.00"}
        r = self.http.post(f"/meets/{meet_id}/results", json={"results": [row]}, headers=self.coach)
        self.assertEqual(r.status_code, 400)
        r = self.http.post(f"/meets/{meet_id}/results", json={"results": [row], "course": "LCM"}, headers=self.coach)
        self.assertEqual(r.status_code, 200, r.text)
        with SessionLocal() as db:
            self.assertEqual(db.get(models.Meet, meet_id).course, "LCM")
            t = db.query(models.SwimTime).filter(models.SwimTime.meet_id == meet_id).one()
            self.assertEqual((t.event, t.course), ("100 Freestyle LCM", "LCM"))

    def test_pool_length_from_the_gala_name(self):
        from backend.services.target_times import course_from_meet_name, fill_missing_courses
        self.assertEqual(course_from_meet_name("BUCS Short Course Championships"), "SCM")
        self.assertEqual(course_from_meet_name("Swim England East Region S/C Champs"), "SCM")
        self.assertEqual(course_from_meet_name("Arena League Finals (50m)"), "LCM")
        self.assertIsNone(course_from_meet_name("Basildon & Phoenix SC National Qualifier"))
        self.assertIsNone(course_from_meet_name("National Winter Champs"))
        with SessionLocal() as db:
            meet = models.Meet(name="Regional Long Course Champs", date=TODAY - timedelta(days=30))
            db.add(meet)
            db.flush()
            db.add(models.SwimTime(swimmer_id=self.adult, event="200 Freestyle", time_seconds=130.0,
                                   date=TODAY - timedelta(days=30), meet=meet.name, meet_id=meet.id, source="meet_results"))
            db.commit()
            self.assertEqual(fill_missing_courses(db), 1)
            self.assertEqual(fill_missing_courses(db), 0)
            self.assertEqual(db.query(models.SwimTime).filter(models.SwimTime.meet_id == meet.id).one().course, "LCM")

    def test_sessions_as_cards_and_the_coaches_pdf(self):
        with SessionLocal() as db:
            s = db.get(models.Session, self.ahead_ready)
            s.builder = {"title": "Kick focus", "aims": ["Push them hard, they've been coasting"], "effSys": "effort20",
                         "groups": [{"id": "g1", "name": "Group 1", "swimmer_ids": [self.young]}],
                         "blocks": [{"id": "b1", "name": "Main", "groups": [], "items": [
                                        {"id": "i1", "t": "line", "reps": 4, "dist": 100, "desc": "kick", "eff": "14"}]},
                                    {"id": "b2", "kind": "notes", "name": "Notes", "groups": [], "text": "Kit: shoulder, keep it easy"}]}
            db.commit()
        _, h = self.signed_in()
        cards = self.http.get("/me/session-list", headers=h).json()
        ids = [c["id"] for c in cards["sessions"]]
        self.assertIn(self.ahead_ready, ids)
        self.assertIn(self.past, ids)
        self.assertNotIn(self.ahead_draft, ids)              # not marked ready
        mine = next(c for c in cards["sessions"] if c["id"] == self.past)
        self.assertEqual((mine["my_group"], mine["metres"], mine["attended"]), (2, 1000, True))
        sheet = self.http.get(f"/me/sessions/{self.past}", headers=h).json()
        self.assertNotIn("coach_intent", sheet)
        self.assertEqual(self.http.get(f"/me/sessions/{self.ahead_draft}", headers=h).status_code, 404)

        pdf = self.http.get(f"/me/sessions/{self.ahead_ready}/pdf", headers=h)
        self.assertEqual(pdf.status_code, 200, pdf.text)
        body = pdf.json()
        # The sheet the coach exports and prints, aims and notes and all ...
        self.assertEqual(body["session"]["aims"], ["Push them hard, they've been coasting"])
        self.assertEqual([b["name"] for b in body["session"]["blocks"]], ["Main", "Notes"])
        # ... but not who is in which group
        self.assertEqual(body["session"]["groups"], [{"id": "g1", "name": "Group 1"}])
        self.assertIsNone(body["my_group_id"])           # one group: the whole sheet
        self.assertNotIn("staff_notes", body)

    def test_rating_a_session_and_changing_it(self):
        _, h = self.signed_in()
        home = self.http.get("/me/home", headers=h).json()
        self.assertIn(self.past, [s["id"] for s in home["to_assess"]])
        self.assertNotIn(self.ahead_ready, [s["id"] for s in home["to_assess"]])     # not swum yet
        review = {"kind": "session", "ref": {"session_id": self.past}, "review": True,
                  "ratings": {"attitude": 4, "execution": 3.46, "energy_before": None}, "text": "Legs gone by the main set"}
        first = self.http.post("/me/notes", json=review, headers=h)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["note"]["ratings"], {"attitude": 4.0, "execution": 3.5})
        again = self.http.post("/me/notes", json={**review, "ratings": {"attitude": 5}, "text": "Better than I thought"}, headers=h).json()
        self.assertEqual(again["note"]["id"], first.json()["note"]["id"])          # the review is replaced, not doubled
        mine = next(s for s in self.http.get("/me/home", headers=h).json()["to_assess"] if s["id"] == self.past)
        self.assertEqual((mine["assessment"]["ratings"], mine["assessment"]["text"]), ({"attitude": 5.0}, "Better than I thought"))
        bad = {**review, "ratings": {"feel": 3}}
        self.assertEqual(self.http.post("/me/notes", json=bad, headers=h).status_code, 422)     # a race rating, not a session one
        self.assertEqual(self.http.post("/me/notes", json={**review, "ratings": {"attitude": 6}}, headers=h).status_code, 422)
        only = self.http.post("/me/notes", json={"kind": "session", "ref": {"session_id": self.past}, "ratings": {"discipline": 2}}, headers=h)
        self.assertEqual(only.status_code, 200, only.text)                         # ratings alone are enough

    def test_swimmers_put_themselves_down_for_a_gala(self):
        with SessionLocal() as db:
            meet = models.Meet(name="Spring Open", date=TODAY + timedelta(days=30), course="LCM")
            db.add(meet)
            db.flush()
            session = models.MeetSession(meet_id=meet.id, name="Sat AM", date=meet.date)
            db.add(session)
            db.flush()
            for name, gender in (("100 freestyle", None), ("200 backstroke", "Girls"), ("50 butterfly", "Boys")):
                db.add(models.MeetEvent(meet_id=meet.id, meet_session_id=session.id, name=name, canonical_event=name, gender=gender))
            db.commit()
            meet_id = meet.id
            gender = db.get(models.Swimmer, self.adult).gender
        _, h = self.signed_in()
        cal = {m["id"]: m for m in self.http.get("/me/meets", headers=h).json()["meets"]}
        self.assertIsNone(cal[meet_id]["my_plan"])
        self.assertIn("100 Freestyle", cal[meet_id]["programme"])
        if gender == "M":
            self.assertNotIn("200 Backstroke", cal[meet_id]["programme"])
        r = self.http.put(f"/me/meets/{meet_id}/plan", json={"going": True, "priority": "b", "events": ["100 Freestyle", "100 Freestyle", " 50 Fly "]}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["plan"], {"going": True, "priority": "B", "events": ["100 Freestyle", "50 Fly"]})
        cal = {m["id"]: m for m in self.http.get("/me/meets", headers=h).json()["meets"]}
        self.assertTrue(cal[meet_id]["my_target"])
        self.assertEqual(cal[meet_id]["my_plan"]["priority"], "B")
        coach = {m["id"]: m for m in self.http.get(f"/swimmers/{self.adult}/overview", headers=self.coach).json()["meets"]}
        self.assertFalse(coach[meet_id]["my_target"])            # the coach's overview (and staff) never reads it
        seen = self.http.get(f"/swimmer-access/{self.adult}/meet-plans", headers=self.coach).json()["plans"]
        self.assertEqual(seen, [{"meet_id": meet_id, "going": True, "priority": "B", "events": ["100 Freestyle", "50 Fly"]}])
        self.assertEqual(self.http.put(f"/swimmer-access/{self.adult}/meet-plans", json={}, headers=self.coach).status_code, 405)
        self.assertEqual(self.http.put(f"/me/meets/{meet_id}/plan", json={"priority": "D"}, headers=h).status_code, 422)
        self.assertEqual(self.http.put(f"/me/meets/{meet_id}/plan", json={"going": False}, headers=h).json()["plan"], None)

    def test_rating_a_gala_and_a_race(self):
        _, h = self.signed_in()
        with SessionLocal() as db:
            meet = models.Meet(name="Winter Open", date=TODAY - timedelta(days=3), course="SCM")
            db.add(meet)
            db.flush()
            swim = models.SwimTime(swimmer_id=self.adult, event="100 Freestyle SCM", time_seconds=60.1, date=meet.date,
                                   meet=meet.name, meet_id=meet.id, course="SCM", source="meet_results")
            db.add(swim)
            db.commit()
            meet_id, swim_id = meet.id, swim.id
        gala = self.http.post("/me/notes", json={"kind": "meet", "ref": {"meet_id": meet_id}, "review": True,
                                                 "ratings": {"overall": 3.7}}, headers=h)
        self.assertEqual(gala.status_code, 200, gala.text)
        race = self.http.post("/me/notes", json={"kind": "swim", "ref": {"swim_id": swim_id}, "review": True,
                                                 "ratings": {"plan": 4.1, "nerves": 2, "feel": 3}, "text": "Went out too hard"}, headers=h)
        self.assertEqual(race.status_code, 200, race.text)
        self.assertEqual(race.json()["note"]["ratings"], {"plan": 4.1, "nerves": 2.0, "feel": 3.0})
        self.assertEqual(self.http.post("/me/notes", json={"kind": "meet", "ref": {"meet_id": meet_id},
                                                           "ratings": {"feel": 3}}, headers=h).status_code, 422)

    def test_attendance_and_load_as_the_coach_sees_them(self):
        _, h = self.signed_in()
        mine = self.http.get("/me/attendance", headers=h).json()
        coach = self.http.get(f"/swimmers/{self.adult}/attendance-stats", headers=self.coach).json()
        self.assertEqual(mine, coach)
        week = next(w for w in self.http.get("/me/load?weeks=2", headers=h).json()["weeks"] if w["session_list"])
        self.assertEqual(week["session_list"][0]["session_id"], self.past)
        self.assertIn("uw_focus", week["session_list"][0])

    def test_galas_coming_up_with_their_priority(self):
        with SessionLocal() as db:
            near = models.Meet(name="County Champs", date=TODAY + timedelta(days=20), course="SCM")
            far = models.Meet(name="Nationals", date=TODAY + timedelta(days=90), course="LCM")
            other = models.Meet(name="Open Meet", date=TODAY + timedelta(days=40))
            db.add_all([near, far, other])
            db.flush()
            db.add(models.MeetTarget(meet_id=far.id, swimmer_id=self.adult, priority="A", events=["100 Freestyle"]))
            db.add(models.MeetEntry(meet_id=near.id, swimmer_id=self.adult, event_name="100 Freestyle",
                                    canonical_event="100 freestyle", priority="C"))
            db.commit()
            near_id, far_id, other_id = near.id, far.id, other.id
        ov = self.http.get(f"/swimmers/{self.adult}/overview", headers=self.coach).json()
        by = {m["id"]: m for m in ov["meets"]}
        self.assertEqual((by[near_id]["priority"], by[near_id]["entered"]), ("C", True))
        self.assertEqual((by[far_id]["priority"], by[far_id]["targeted"]), ("A", True))
        self.assertFalse(by[other_id]["entered"] or by[other_id]["targeted"])
        self.assertEqual(ov["next_meet"]["id"], near_id)
        self.assertIn("this_week", ov)

        _, h = self.signed_in()
        r = self.http.post("/me/goals", json={"kind": "meet", "meet_id": other_id}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["goal"]["kind"], r.json()["goal"]["label"]), ("meet", "Open Meet"))
        again = self.http.post("/me/goals", json={"kind": "meet", "meet_id": other_id}, headers=h).json()
        self.assertEqual(again["goal"]["id"], r.json()["goal"]["id"])          # once only
        mine = {m["id"]: m for m in self.http.get("/me/meets", headers=h).json()["meets"]}
        self.assertTrue(mine[other_id]["my_target"])
        self.assertEqual(self.http.post("/me/goals", json={"label": "Fast turns", "kind": "racing"}, headers=h).json()["goal"]["kind"], "racing")
        self.assertIn("week_key", self.http.get("/me/home", headers=h).json())

    def test_swimmers_set_their_usual_sessions(self):
        with SessionLocal() as db:
            mon = models.PoolSlot(day_of_week=0, time="06:00", label="Mon AM", squad="Test Squad", active=True)
            wed = models.PoolSlot(day_of_week=2, time="18:00", label="Wed PM", squad="Test Squad", active=True)
            db.add_all([mon, wed])
            db.commit()
            mon_id, wed_id = mon.id, wed.id
        _, h = self.signed_in()
        r = self.http.put("/me/slots", json={"slot_ids": [wed_id, 99999]}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual({s["id"] for s in r.json()["slots"] if s["attending"]}, {wed_id})
        coach = self.http.get(f"/schedule/swimmers/{self.adult}", headers=self.coach).json()
        self.assertEqual({s["id"] for s in coach if s["attending"]}, {wed_id})
        self.assertNotIn(mon_id, {s["id"] for s in coach if s["attending"]})

    def test_a_paired_lanewatch_race_has_a_link(self):
        with SessionLocal() as db:
            t = db.query(models.SwimTime).filter(models.SwimTime.swimmer_id == self.adult).first()
            t.lanewatch_log_id, t.lanewatch_paired_by = "abc123", "coach"
            t.splits = [28.9, 30.5]
            db.commit()
            swim_id = t.id
        coach = {t["id"]: t for t in self.http.get(f"/swimmers/{self.adult}/times", headers=self.coach).json()}
        self.assertTrue(coach[swim_id]["lanewatch_url"].endswith("abc123"))
        _, h = self.signed_in()
        mine = {t["id"]: t for t in self.http.get("/me/times", headers=h).json()["times"]}
        self.assertTrue(mine[swim_id]["lanewatch_url"].endswith("abc123"))
        self.assertEqual(mine[swim_id]["splits"], [28.9, 30.5])

    def test_switched_off_means_no_invites_and_no_sign_ins(self):
        invite, h = self.signed_in()
        with mock.patch.dict(os.environ, {"SWIMMER_VIEW_PILOT": ""}):
            self.assertEqual(self.http.post(f"/swimmer-access/{self.adult}/invite", headers=self.coach).status_code, 503)
            self.assertEqual(self.http.get("/me/home", headers=h).status_code, 503)

    def test_tokens_stay_on_their_own_side(self):
        _, h = self.signed_in()
        for path in ("/swimmers", f"/swimmers/{self.adult}", "/sessions", "/staff/notes", f"/swimmer-access/{self.adult}"):
            self.assertEqual(self.http.get(path, headers=h).status_code, 403, path)
        self.assertEqual(self.http.get("/me/status", headers=self.coach).status_code, 401)

    def test_rules_first_then_home(self):
        _, h = self.signed_in(rules=False)
        self.assertFalse(self.http.get("/me/status", headers=h).json()["rules_accepted"])
        r = self.http.get("/me/home", headers=h)
        self.assertEqual((r.status_code, r.json()["detail"]), (403, "rules"))
        self.http.post("/me/rules/accept", json={"version": side.RULES_VERSION}, headers=h)
        home = self.http.get("/me/home", headers=h).json()
        self.assertEqual(home["first_name"], "Sam")
        self.assertEqual(home["next_session"]["id"], self.ahead_ready)
        self.assertEqual(home["last_meet"]["name"], "Club Champs")
        self.assertEqual([s["pb"] for s in home["last_meet"]["swims"]], [True, True])
        self.assertEqual(home["last_meet"]["swims"][0]["vs_best"], -0.7)
        self.assertEqual(home["attendance"]["four_weeks"], {"in": 1, "of": 1})

    def test_the_clubs_colour_and_logo_reach_the_swimmer_side(self):
        self.http.put("/session-presentation", headers=self.coach, json={"club_name": "Test Club", "club_colour": "#c8102e"})
        want = {"club_name": "Test Club", "logo_data_url": None, "club_colour": "#c8102e"}
        invite, h = self.signed_in(rules=False)                        # on the rules page too
        self.assertEqual(self.http.get("/me/brand", headers=h).json(), want)
        self.assertEqual(self.http.post("/me/brand", json={"invite": invite}).json(), want)      # the sign-in page
        self.assertEqual(self.http.post("/me/brand", json={"invite": "made-up"}).status_code, 404)
        self.assertEqual(self.http.get("/me/brand").status_code, 401)
        self.http.post(f"/swimmer-access/{self.adult}/revoke", headers=self.coach)
        self.assertEqual(self.http.post("/me/brand", json={"invite": invite}).status_code, 404)

    def test_revoking_stops_the_next_request(self):
        _, h = self.signed_in()
        self.assertEqual(self.http.get("/me/home", headers=h).status_code, 200)
        self.http.post(f"/swimmer-access/{self.adult}/revoke", headers=self.coach)
        self.assertEqual(self.http.get("/me/home", headers=h).status_code, 401)

    def test_a_new_invite_replaces_the_old_one(self):
        old, h = self.signed_in()
        self.http.post(f"/swimmer-access/{self.adult}/invite", headers=self.coach)
        self.assertEqual(self.http.post("/me/sign-in", json={"invite": old, "pin": "4826"}).status_code, 401)
        self.assertEqual(self.http.get("/me/home", headers=h).status_code, 401)

    def test_wrong_pins_lock_the_link(self):
        invite, _ = self.signed_in()
        for _ in range(side.MAX_FAILED_PINS):
            self.assertEqual(self.http.post("/me/sign-in", json={"invite": invite, "pin": "9999"}).status_code, 401)
        self.assertEqual(self.http.post("/me/sign-in", json={"invite": invite, "pin": "4826"}).status_code, 423)

    def test_session_sheet_leaves_out_the_coach_side(self):
        _, h = self.signed_in()
        day = self.http.get(f"/me/sessions?day={TODAY - timedelta(days=2)}", headers=h).json()
        self.assertEqual([s["title"] for s in day["sessions"]], ["Aerobic"])   # not Kit's own session
        sheet = day["sessions"][0]
        self.assertEqual(sheet["my_group"], 2)
        self.assertEqual(len(sheet["groups"]), 2)                               # every group, for openness
        text = str(sheet)
        for hidden in ("resilience", "Kit Young", "shoulder", "flat", "chat to them", "target_swimmer_ids",
                       "coach_intent", "individual_mods", "coach_observation"):
            self.assertNotIn(hidden, text)
        days = self.http.get(f"/me/sessions?day={TODAY}", headers=h).json()["days"]
        self.assertIn(str(TODAY + timedelta(days=1)), days)                    # Ready
        self.assertNotIn(str(TODAY + timedelta(days=2)), days)                 # not Ready yet

    def test_a_session_builder_session_shows_its_sets(self):
        from backend.services import session_notation as N
        builder = {"aims": ["Test their resilience"], "blocks": [
            {"name": "Main", "groups": [], "items": N.parse_text("4x100 Free @1:30")},
            {"kind": "notes", "name": "Notes", "text": "Kit Young: easy on the shoulder"},
        ]}
        s = models.Session(id=999, date=TODAY, squad="Test Squad", builder=builder, coach_intent="Test their resilience")
        g = models.SessionGroup(group_number=1, sets={"builder": True, "text": "whole text, aims and notes included"},
                                volume_breakdown={"aerobic": 400})
        sheet = side.session_sheet(s, [g])
        lines = sheet["groups"][0]["sets"]["raw"]
        self.assertEqual(lines[0], {"heading": "Main"})
        self.assertIn("4x100", lines[1])
        for hidden in ("resilience", "shoulder", "whole text"):
            self.assertNotIn(hidden, str(sheet))
        # Typed and imported sets keep their lines and parsed rows
        self.assertEqual(side._sets({"raw": "4x100", "items": [{"a": 1}], "other": 1}), {"raw": "4x100", "items": [{"a": 1}]})

    def test_the_coach_can_preview_a_swimmer_read_only(self):
        _, h = self.signed_in()
        goal = self.http.post("/me/goals", json={"label": "Hold 1:10s"}, headers=h).json()["goal"]
        self.http.post(f"/me/goals/{goal['id']}/updates", json={"rating": 4, "text": "text me 07700 900123"}, headers=h)
        self.assertEqual(self.http.post(f"/swimmer-access/{self.adult}/preview").status_code, 401)    # coaches only
        token = self.http.post(f"/swimmer-access/{self.adult}/preview", headers=self.coach).json()["token"]
        p = {"Authorization": f"Bearer {token}"}
        status = self.http.get("/me/status", headers=p).json()
        self.assertEqual((status["first_name"], status["preview"], status["rules_accepted"]), ("Sam", True, True))
        for path in ("/me/home", "/me/sessions", "/me/plan", "/me/load?weeks=2", "/me/times"):
            self.assertEqual(self.http.get(path, headers=p).status_code, 200, path)
        self.assertNotIn("07700", str(self.http.get("/me/goals", headers=p).json()))                # held text stays hidden
        self.assertEqual(self.http.post("/me/goals", json={"label": "x"}, headers=p).status_code, 403)
        self.assertEqual(self.http.patch(f"/me/goals/{goal['id']}", json={"status": "dropped"}, headers=p).status_code, 403)
        self.assertEqual(self.http.post(f"/me/goals/{goal['id']}/updates", json={"rating": 1}, headers=p).status_code, 403)
        self.assertEqual(self.http.get("/swimmers", headers=p).status_code, 403)                       # not a coach token
        # Previewing works for anyone, and before the pilot is switched on
        with mock.patch.dict(os.environ, {"SWIMMER_VIEW_PILOT": ""}):
            young = self.http.post(f"/swimmer-access/{self.young}/preview", headers=self.coach).json()["token"]
            self.assertEqual(self.http.get("/me/home", headers={"Authorization": f"Bearer {young}"}).status_code, 200)

    def test_the_guide_shows_until_put_away(self):
        _, h = self.signed_in()
        self.assertFalse(self.http.get("/me/settings", headers=h).json()["guide_seen"])
        token = self.http.post(f"/swimmer-access/{self.adult}/preview", headers=self.coach).json()["token"]
        p = {"Authorization": f"Bearer {token}"}
        self.http.post("/me/guide/seen", headers=p)                         # the coach looking doesn't count
        self.assertFalse(self.http.get("/me/settings", headers=h).json()["guide_seen"])
        self.http.post("/me/guide/seen", headers=h)
        s = self.http.get("/me/settings", headers=h).json()
        self.assertTrue(s["guide_seen"])
        self.assertEqual({k: v["active"] for k, v in s["sharing"].items()}, {"notes": False, "trackers": False, "land": False, "land_ai": False})   # off by default

    def test_notes_go_on_anything_and_stay_private(self):
        _, h = self.signed_in()
        with SessionLocal() as db:
            meet = models.Meet(name="Winter Open", date=TODAY + timedelta(days=20))
            again = models.Session(date=TODAY - timedelta(days=1), squad="Test Squad", title="Aerobic again", status="completed")
            db.add_all([meet, again])
            db.commit()
            meet_id, again_id = meet.id, again.id
            swim = db.query(models.SwimTime).filter_by(swimmer_id=self.adult, time_seconds=59.4).one().id
            other = db.query(models.SwimTime).filter_by(swimmer_id=self.adult, time_seconds=60.1).one().id
        post = lambda body: self.http.post("/me/notes", json=body, headers=h)
        for body in ({"kind": "line", "ref": {"session_id": self.past, "text": "8 × 100 @ 1:30"}, "text": "held 1:12s"},
                     {"kind": "line", "ref": {"session_id": again_id, "text": "8  x  100 @ 1:30".replace("x", "×")}, "text": "held 1:10s"},
                     {"kind": "session", "ref": {"session_id": self.past}, "text": "tired"},
                     {"kind": "swim", "ref": {"swim_id": swim}, "text": "went out too fast"},
                     {"kind": "swim", "ref": {"swim_id": other}, "text": "flat"},
                     {"kind": "meet", "ref": {"meet_id": meet_id}, "text": "nervous"},
                     {"kind": "week", "ref": {"date": str(TODAY)}, "text": "big week"},
                     {"kind": "day", "ref": {"date": str(TODAY)}, "text": "slept badly"}):
            r = post(body)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertFalse(r.json()["note"]["shared"])
        self.assertEqual(post({"kind": "session", "ref": {"session_id": self.ahead_draft}, "text": "x"}).status_code, 404)  # not Ready
        self.assertEqual(post({"kind": "session", "ref": {"session_id": self.past}}).status_code, 422)                       # empty
        on_session = self.http.get(f"/me/notes?session={self.past}", headers=h).json()["notes"]
        self.assertEqual(sorted(n["kind"] for n in on_session), ["line", "session"])
        line = next(n for n in on_session if n["kind"] == "line")
        described = self.http.post("/me/notes/subject", json={"kind": "line", "ref": {"session_id": self.past, "text": "8 × 100 @ 1:30"}},
                                   headers=h).json()
        alike = self.http.get("/me/notes", params={"key": line["key"], "match": described["match"]}, headers=h).json()
        self.assertEqual([n["text"] for n in alike["alike"]], ["held 1:10s"])       # the same set another day
        race = self.http.get("/me/notes", params={"kind": "swim"}, headers=h).json()["notes"]
        self.assertEqual(len(race), 2)
        self.assertEqual(self.http.get(f"/swimmer-access/{self.adult}", headers=self.coach).json()["shared"]["notes"], [])

    def test_sharing_needs_both_and_stops_new_notes_only(self):
        _, h = self.signed_in()
        note = lambda text, **kw: self.http.post("/me/notes", json={"kind": "session", "ref": {"session_id": self.past},
                                                                    "text": text, **kw}, headers=h).json()
        self.assertEqual(self.http.post(f"/swimmer-access/{self.adult}/sharing/notes", json={"on": True},
                                        headers=self.coach).status_code, 409)             # the swimmer starts it
        state = self.http.post("/me/sharing/notes", json={"on": True}, headers=h).json()["sharing"]["notes"]
        self.assertFalse(state["active"])                                                # waiting for the coach
        note("before the coach agreed")
        state = self.http.post(f"/swimmer-access/{self.adult}/sharing/notes", json={"on": True}, headers=self.coach).json()
        self.assertTrue(state["sharing"]["notes"]["active"])
        shared = note("shoulder sore on fly")
        self.assertTrue(shared["note"]["shared"])
        self.assertFalse(note("just mine", private=True)["note"]["shared"])
        held = note("text me on 07700 900123")
        self.assertTrue(held["held_because"])
        self.assertFalse(held["note"]["shared"])
        self.http.post("/me/sharing/notes", json={"on": False}, headers=h)               # the swimmer stops it
        note("after it stopped")
        self.http.delete(f"/me/notes/{shared['note']['id']}", headers=h)
        coach = self.http.get(f"/swimmer-access/{self.adult}", headers=self.coach).json()
        self.assertEqual([n["text"] for n in coach["shared"]["notes"]], ["shoulder sore on fly"])   # kept, even deleted
        self.assertFalse(coach["sharing"]["notes"]["active"])
        self.assertIsNone(coach["sharing"]["notes"]["coach_at"])                          # everyone agrees again to restart
        mine = [n["text"] for n in self.http.get("/me/notes", headers=h).json()["notes"]]
        self.assertNotIn("shoulder sore on fly", mine)
        with SessionLocal() as db:
            self.assertEqual(db.query(models.SwimmerSharingEvent).count(), 3)
            self.assertEqual(db.query(models.BorderLog).filter_by(where="note").count(), 1)

    def test_trackers_and_what_the_coach_sees_of_them(self):
        _, h = self.signed_in()
        first = self.http.get("/me/trackers", headers=h).json()
        self.assertEqual([p["name"] for p in first["presets"]], ["Times held", "Effort", "Strokes per length"])
        made = {}
        for name, kind in (("Times held", "time"), ("Effort", "scale"), ("Shoulder ok", "yesno"), ("Feel", "words")):
            r = self.http.post("/me/trackers", json={"name": name, "kind": kind}, headers=h)
            self.assertEqual(r.status_code, 200, r.text)
            made[name] = r.json()["tracker"]["id"]
        self.assertEqual(self.http.post("/me/trackers", json={"name": "effort", "kind": "scale"}, headers=h).status_code, 409)
        self.assertEqual(self.http.post("/me/trackers", json={"name": "snap me", "kind": "words"}, headers=h).status_code, 422)
        self.http.patch(f"/me/trackers/{made['Shoulder ok']}", json={"private": True}, headers=h)
        log = lambda values, text=None: self.http.post("/me/notes", json={
            "kind": "line", "ref": {"session_id": self.past, "text": "8 × 100 @ 1:30"}, "text": text,
            "values": [{"tracker_id": made[k], "value": v} for k, v in values.items()]}, headers=h)
        self.assertEqual(log({"Effort": 11}).status_code, 422)
        self.assertEqual(log({"Times held": "soon"}).status_code, 422)
        self.assertEqual(log({"Times held": "1:12.5", "Effort": 8}).status_code, 200)       # before sharing
        self.http.post("/me/sharing/trackers", json={"on": True}, headers=h)
        self.http.post(f"/swimmer-access/{self.adult}/sharing/trackers", json={"on": True}, headers=self.coach)
        r = log({"Times held": "71.9", "Effort": "7", "Shoulder ok": "no", "Feel": "smooth"}, text="words stay mine")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual({v["tracker"]: v["value"] for v in r.json()["note"]["values"]},
                         {"Times held": "1:11.90", "Effort": "7/10", "Shoulder ok": "no", "Feel": "smooth"})
        mine = {t["name"]: [v["value"] for v in t["values"]] for t in self.http.get("/me/trackers", headers=h).json()["trackers"]}
        self.assertEqual(mine["Times held"], ["1:12.50", "1:11.90"])
        shared = self.http.get(f"/swimmer-access/{self.adult}", headers=self.coach).json()["shared"]
        self.assertEqual({t["name"]: [v["value"] for v in t["values"]] for t in shared["trackers"]},
                         {"Times held": ["1:11.90"], "Effort": ["7/10"], "Feel": ["smooth"]})    # not the private one
        self.assertEqual([n["text"] for n in shared["notes"]], [None])                           # notes sharing is off
        self.assertNotIn("words stay mine", str(shared))

    def test_under_18s_need_a_parent_too(self):
        from backend.services import swimmer_notes as notes
        with SessionLocal() as db:
            young = db.get(models.Swimmer, self.young)
            notes.set_sharing(db, young, "notes", "swimmer", True)
            state = notes.set_sharing(db, young, "notes", "coach", True)
            self.assertTrue(state["notes"]["needs_parent"])
            self.assertFalse(state["notes"]["active"])
            self.assertTrue(notes.set_sharing(db, young, "notes", "parent", True)["notes"]["active"])

    def test_the_preview_cannot_write_notes(self):
        _, h = self.signed_in()
        self.http.post("/me/notes", json={"kind": "day", "ref": {"date": str(TODAY)}, "text": "text me 07700 900123"}, headers=h)
        token = self.http.post(f"/swimmer-access/{self.adult}/preview", headers=self.coach).json()["token"]
        p = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.http.post("/me/notes", json={"kind": "day", "ref": {"date": str(TODAY)}, "text": "x"}, headers=p).status_code, 403)
        self.assertEqual(self.http.post("/me/sharing/notes", json={"on": True}, headers=p).status_code, 403)
        self.assertEqual(self.http.post("/me/trackers", json={"name": "x", "kind": "number"}, headers=p).status_code, 403)
        self.assertEqual(self.http.get("/me/notes", headers=p).json()["notes"], [])     # private: not for the coach
        self.http.post("/me/sharing/notes", json={"on": True}, headers=h)
        self.http.post(f"/swimmer-access/{self.adult}/sharing/notes", json={"on": True}, headers=self.coach)
        self.http.post("/me/notes", json={"kind": "day", "ref": {"date": str(TODAY)}, "text": "shared one"}, headers=h)
        self.assertEqual([n["text"] for n in self.http.get("/me/notes", headers=p).json()["notes"]], ["shared one"])
        self.assertEqual(self.http.get("/me/trackers", headers=p).json()["trackers"], [])

    def test_goals_two_lists_and_updates(self):
        _, h = self.signed_in()
        g = self.http.get("/me/goals", headers=h).json()
        self.assertEqual([x["label"] for x in g["coach_goals"]], ["100 Free under 58.5"])
        self.assertNotIn("private reasoning", str(g))
        goal = self.http.post("/me/goals", json={"label": "5 kicks off every wall", "by_when": "Winter Open"},
                              headers=h).json()["goal"]
        self.http.post(f"/me/goals/{goal['id']}/updates", json={"rating": 3, "text": "Managed it in the kick set"}, headers=h)
        held = self.http.post(f"/me/goals/{goal['id']}/updates", json={"rating": 4, "text": "text me 07700 900123"},
                              headers=h).json()
        self.assertTrue(held["held_because"])
        mine = self.http.get("/me/goals", headers=h).json()["own_goals"][0]
        self.assertEqual([u["held"] for u in mine["updates"]], [True, False])
        coach_view = self.http.get(f"/swimmer-access/{self.adult}", headers=self.coach).json()["own_goals"]
        self.assertEqual([u["text"] for u in coach_view[0]["updates"]], ["Managed it in the kick set"])
        with SessionLocal() as db:
            self.assertEqual(db.query(models.BorderLog).count(), 1)

    def test_season_plan_is_just_their_line(self):
        import json
        folder = Path(__file__).resolve().parents[2] / "shared" / "planner"
        with SessionLocal() as db:
            db.get(models.Swimmer, self.adult).swimrankings_id = "s1"
            db.add(models.PlanDoc(club="default", squad="Test Squad", key="plan", revision=1,
                                  data=json.loads((folder / "sample-plan.json").read_text(encoding="utf8"))))
            db.add(models.PlanDoc(club="default", squad="Test Squad", key="roster", revision=1,
                                  data=json.loads((folder / "sample-roster.json").read_text(encoding="utf8"))))
            db.commit()
            start = date(2026, 8, 24)
            swum = models.Meet(name="Swum Gala", date=start + timedelta(days=20))
            missed = models.Meet(name="Missed Gala", date=start + timedelta(days=40))
            soon = models.Meet(name="Soon Gala", date=TODAY + timedelta(days=30))
            later = models.Meet(name="Later Gala", date=TODAY + timedelta(days=120))
            db.add_all([swum, missed, soon, later])
            db.flush()
            db.add(models.SwimTime(swimmer_id=self.adult, event="50 Freestyle SCM", course="SCM", time_seconds=27.0,
                                   date=swum.date, meet="Swum Gala", meet_id=swum.id))
            db.commit()
        _, h = self.signed_in()
        plan = self.http.get("/me/plan", headers=h).json()
        self.assertTrue(plan["available"])
        meets = {m["name"]: m for m in plan["meets"]}
        self.assertEqual({n: (m["when"], m["swam"]) for n, m in meets.items()},
                         {"Swum Gala": ("past", True), "Missed Gala": ("past", False),
                          "Soon Gala": ("soon", False), "Later Gala": ("future", False)})
        self.assertEqual(set(plan["weeks"][0]["parts"]), {"aer", "ana", "spd"})
        self.assertEqual(len(plan["weeks"]), 12)
        self.assertEqual(plan["weeks"][0]["week_start"], "2026-08-24")
        for hidden in ("Bo Test", "Cam Test", "Dee Test"):
            self.assertNotIn(hidden, str(plan))

    def test_load_and_times_are_their_own(self):
        _, h = self.signed_in()
        load = self.http.get("/me/load?weeks=2", headers=h).json()
        sessions = [s for w in load["weeks"] for s in w["session_list"]]
        self.assertEqual([s["metres"] for s in sessions], [1000])
        times = self.http.get("/me/times", headers=h).json()["times"]
        self.assertEqual(len(times), 3)


class NothingCoachSideReadsTheSwimmerSide(unittest.TestCase):
    """The coach's staff (the AI workers) never read what swimmers write."""

    ALLOWED = {"models.py", "routers/me.py", "routers/me_notes.py", "routers/me_land.py", "routers/swimmer_access.py",
               "services/swimmer_side.py", "services/swimmer_notes.py", "services/swimmer_land.py",
               "routers/land_coach.py", "routers/land_coaches.py", "services/land_coaches.py", "services/terms.py"}
    NAMES = re.compile(r"\b(SwimmerAccess|SwimmerRulesAcceptance|SwimmerOwnGoal|SwimmerGoalUpdate|BorderLog|"
                       r"SwimmerGuideSeen|SwimmerSharing|SwimmerSharingEvent|SwimmerNote|SwimmerTracker|SwimmerTrackerValue|SwimmerMeetPlan|SwimmerLandSession|SwimmerLandRoutine|"
                       r"LandCoach|LandCoachLink|LandSetSession|land_coach_links|land_set_sessions|"
                       r"swimmer_own_goals|swimmer_goal_updates|border_log|swimmer_access|swimmer_guides_seen|"
                       r"swimmer_sharing|swimmer_sharing_events|swimmer_notes|swimmer_trackers|swimmer_tracker_values|swimmer_meet_plans|swimmer_land_sessions|swimmer_land_routines)\b")

    def test_only_the_swimmer_side_touches_its_tables(self):
        root = Path(__file__).resolve().parents[1]
        found = []
        for path in root.rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            if rel.startswith("tests/") or rel in self.ALLOWED or rel == "main.py":
                continue
            if self.NAMES.search(path.read_text(encoding="utf-8", errors="ignore")):
                found.append(rel)
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
