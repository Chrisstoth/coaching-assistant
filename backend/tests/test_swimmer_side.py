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

    ALLOWED = {"models.py", "routers/me.py", "routers/swimmer_access.py", "services/swimmer_side.py"}
    NAMES = re.compile(r"\b(SwimmerAccess|SwimmerRulesAcceptance|SwimmerOwnGoal|SwimmerGoalUpdate|BorderLog|"
                       r"swimmer_own_goals|swimmer_goal_updates|border_log|swimmer_access)\b")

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
