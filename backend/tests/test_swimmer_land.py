"""The swimmer's own land training log (docs/design/swimmer-view.md, Land training).
All names here are invented."""
import os
import unittest
from datetime import date, timedelta
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.auth_dep import swimmer_token  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import swimmer_land as L  # noqa: E402
from backend.services import swimmer_side as side  # noqa: E402
from backend.tests import reset_database  # noqa: E402

TODAY = date.today()


def squat(*sets):
    return {"name": "Squat", "measure": "weight", "sets": [{"kg": kg, "reps": reps} for kg, reps in sets]}


class ParsingTests(unittest.TestCase):
    def refused(self, call, *args):
        with self.assertRaises(HTTPException) as caught:
            call(*args)
        self.assertEqual(caught.exception.status_code, 422)
        return caught.exception.detail

    def test_blank_sets_go_and_half_sets_are_asked_about(self):
        got = L.parse_exercises([{"name": " Squat ", "measure": "weight",
                                  "sets": [{"kg": "62.5", "reps": "5"}, {"kg": "", "reps": ""}]}])
        self.assertEqual(got, [{"name": "Squat", "measure": "weight", "sets": [{"kg": 62.5, "reps": 5}]}])
        self.assertIn("missing the weight", self.refused(L.parse_exercises, [
            {"name": "Squat", "measure": "weight", "sets": [{"reps": 5}]}]))
        self.assertIn("take it out", self.refused(L.parse_exercises, [{"name": "Squat", "measure": "weight", "sets": [{}]}]))

    def test_numbers_that_make_no_sense(self):
        for bad in ("abc", -5, 9999, "nan", "inf", True, [1]):
            self.refused(L.parse_exercises, [squat((bad, 5))])
        self.refused(L.parse_exercises, [squat((60, 0))])
        self.assertEqual(L.parse_exercises([squat((0, 8))])[0]["sets"], [{"kg": 0, "reps": 8}])   # just the body

    def test_a_distance_can_go_without_a_time(self):
        rows = [{"name": "Run", "measure": "distance", "sets": [{"metres": 5000}, {"metres": 5000, "seconds": 1500}]}]
        self.assertEqual(L.parse_exercises(rows)[0]["sets"], [{"metres": 5000}, {"metres": 5000, "seconds": 1500}])

    def test_ratings_and_soreness(self):
        self.assertEqual(L.parse_ratings({"effort": 3.46, "power": None}), {"effort": 3.5})
        self.assertIsNone(L.parse_ratings({}))
        self.refused(L.parse_ratings, {"effort": 6})
        self.refused(L.parse_ratings, {"discipline": 3})
        self.assertEqual(L.parse_soreness([{"area": "knee", "level": 2}]), [{"area": "knee", "side": None, "level": 2}])
        self.refused(L.parse_soreness, [{"area": "soul", "level": 2}])
        self.refused(L.parse_soreness, [{"area": "knee", "level": 9}])
        self.refused(L.parse_soreness, [{"area": "knee", "level": 2}, {"area": "knee", "level": 3}])


@mock.patch.dict(os.environ, {"SWIMMER_VIEW_PILOT": "on"})
class LandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        born = TODAY.replace(year=TODAY.year - 20, day=1)
        with SessionLocal() as db:
            people = [models.Swimmer(name=n, squad="Test Squad", active=True, dob=born) for n in ("Sam Adult", "Pip Other")]
            db.add_all(people)
            db.flush()
            self.headers = []
            for p in people:
                access = models.SwimmerAccess(swimmer_id=p.id, invite_hash=f"hash-{p.id}", status="active")
                db.add(access)
                db.flush()
                db.add(models.SwimmerRulesAcceptance(access_id=access.id, version=side.RULES_VERSION))
                self.headers.append({"Authorization": f"Bearer {swimmer_token(p.id, access.id)}"})
            db.commit()
            self.sam_id = people[0].id
        self.sam, self.pip = self.headers
        self.http = TestClient(app)
        self.http.__enter__()
        token = self.http.post("/auth/login", json={"password": "test-password"}).json()["token"]
        self.coach = {"Authorization": f"Bearer {token}"}

    def tearDown(self):
        self.http.__exit__(None, None, None)
        reset_database()

    def add(self, headers=None, status=201, **body):
        r = self.http.post("/me/land", headers=headers or self.sam, json={"date": str(TODAY), "kind": "gym", **body})
        self.assertEqual(r.status_code, status, r.text)
        return r.json().get("session") or r.json()

    def land(self, headers=None):
        r = self.http.get("/me/land", headers=headers or self.sam)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_log_change_and_delete(self):
        s = self.add(title="Legs", minutes=45, part="eve", set_by="gym_coach", exercises=[squat((60, 5), (65, 3))],
                     ratings={"effort": 4, "energy_before": 3.5}, soreness=[{"area": "knee", "side": "left", "level": 2}],
                     notes="Text me about it")            # their own words, never checked: nobody else reads them
        self.assertEqual((s["load"], s["notes"]), (180, "Text me about it"))
        changed = self.http.put(f"/me/land/{s['id']}", headers=self.sam, json={"date": str(TODAY), "kind": "gym", "minutes": 30}).json()
        self.assertEqual((changed["session"]["exercises"], changed["session"]["load"]), ([], None))
        self.assertEqual(self.http.delete(f"/me/land/{s['id']}", headers=self.sam).status_code, 200)
        self.assertEqual(self.land()["sessions"], [])

    def test_a_change_that_fails_leaves_it_as_it_was(self):
        s = self.add(minutes=45)
        r = self.http.put(f"/me/land/{s['id']}", headers=self.sam,
                          json={"date": str(TODAY), "kind": "run", "minutes": 20, "ratings": {"effort": 9}})
        self.assertEqual(r.status_code, 422)
        self.assertEqual((self.land()["sessions"][0]["kind"], self.land()["sessions"][0]["minutes"]), ("gym", 45))

    def test_empty_and_wrong_days_are_refused(self):
        self.add(status=422)
        self.add(status=422, minutes=30, date=str(TODAY + timedelta(days=3)))
        self.add(status=422, minutes=30, kind="nap")

    def test_nobody_elses(self):
        s = self.add(minutes=45, exercises=[squat((60, 5))])
        self.assertEqual(self.land(self.pip)["sessions"], [])
        self.assertEqual(self.http.put(f"/me/land/{s['id']}", headers=self.pip,
                                       json={"date": str(TODAY), "kind": "gym", "minutes": 1}).status_code, 404)
        self.assertEqual(self.http.delete(f"/me/land/{s['id']}", headers=self.pip).status_code, 404)
        self.assertEqual(self.http.post("/me/land/routines", headers=self.pip,
                                        json={"name": "Legs", "session_id": s["id"]}).status_code, 404)
        self.assertEqual(self.http.get("/me/land", headers=self.coach).status_code, 401)

    def test_the_coachs_preview_is_sent_none_of_it(self):
        s = self.add(title="Private legs", minutes=45, exercises=[squat((60, 5))])
        token = self.http.post(f"/swimmer-access/{self.sam_id}/preview", headers=self.coach).json()["token"]
        preview = {"Authorization": f"Bearer {token}"}
        for path in ("/me/land", "/me/land/progress"):
            self.assertEqual(self.http.get(path, headers=preview).json(), {"hidden": True})
        self.assertEqual(self.http.delete(f"/me/land/{s['id']}", headers=preview).status_code, 403)
        for path in (f"/swimmer-access/{self.sam_id}", f"/swimmers/{self.sam_id}"):
            self.assertNotIn("Private legs", self.http.get(path, headers=self.coach).text)

    def agree(self, kind, on=True, coach=True):
        r = self.http.post(f"/me/sharing/{kind}", headers=self.sam, json={"on": on})
        self.assertEqual(r.status_code, 200, r.text)
        if on and coach:
            r = self.http.post(f"/swimmer-access/{self.sam_id}/sharing/{kind}", headers=self.coach, json={"on": True})
            self.assertEqual(r.status_code, 200, r.text)

    def coach_sees(self):
        return self.http.get(f"/swimmer-access/{self.sam_id}/land", headers=self.coach).json()["sessions"]

    def staff_copies(self):
        with SessionLocal() as db:
            return [r.facts for r in db.query(models.LandTrainingShared).order_by(models.LandTrainingShared.source_id)]

    def change(self, session, **body):
        r = self.http.put(f"/me/land/{session['id']}", headers=self.sam, json={"date": str(TODAY), "kind": "gym", **body})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_nothing_goes_until_both_agree(self):
        self.add(title="Before", minutes=30)
        self.agree("land", coach=False)
        self.add(title="Waiting", minutes=30)
        self.assertEqual(self.coach_sees(), [])
        self.agree("land")
        self.assertEqual(self.add(title="Legs", minutes=30, notes="felt strong")["shared"], "now")
        self.assertIsNone(self.add(title="Mine", minutes=30, private=True)["shared"])
        self.assertEqual([(s["title"], s["notes"]) for s in self.coach_sees()], [("Legs", "felt strong")])
        self.assertEqual(self.staff_copies(), [])                         # the staff weren't agreed to

    def test_the_season_chart_shows_only_shared_land(self):
        def chart():
            r = self.http.get(f"/swimmer-access/{self.sam_id}/attendance-timeline", headers=self.coach)
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()
        self.add(title="Before", minutes=30, part="am")
        self.assertIsNone(chart()["land"])                                # not shared: the chart has no land at all
        self.agree("land")
        self.add(title="Legs", minutes=30, part="pm")
        self.add(title="Mine", minutes=30, private=True)
        self.assertEqual([(m["date"], m["part"], m["minutes"]) for m in chart()["land"]], [(str(TODAY), "pm", 30)])

    def test_their_own_season_chart_has_all_their_land_and_their_own_gala_grade(self):
        self.add(title="Mine", minutes=30, private=True, part="am")          # private still shows to them
        self.add(title="Legs", minutes=30, part="pm")
        with SessionLocal() as db:
            db.add(models.Season(name="This season", date_from=TODAY - timedelta(days=100), date_to=TODAY + timedelta(days=100), is_current=True))
            meet = models.Meet(name="Open Meet", date=TODAY + timedelta(days=10))
            db.add(meet)
            db.flush()
            db.add(models.MeetTarget(meet_id=meet.id, swimmer_id=self.sam_id, priority="C"))
            db.add(models.SwimmerMeetPlan(swimmer_id=self.sam_id, meet_id=meet.id, going=True, priority="A"))
            db.commit()
        got = self.http.get("/me/attendance-timeline", headers=self.sam).json()
        self.assertEqual(sorted((m["part"], m["minutes"]) for m in got["land"]), [("am", 30), ("pm", 30)])
        self.assertEqual([(m["name"], m["priority"]) for m in got["meets"]], [("Open Meet", "A")])   # theirs, not the coach's C
        preview = self.http.post(f"/swimmer-access/{self.sam_id}/preview", headers=self.coach).json()["token"]
        seen = self.http.get("/me/attendance-timeline", headers={"Authorization": f"Bearer {preview}"}).json()
        self.assertIsNone(seen["land"])                                       # a coach's preview never sees land

    def test_staff_get_the_facts_and_never_the_words(self):
        r = self.http.post("/me/sharing/land_ai", headers=self.sam, json={"on": True})
        self.assertEqual(r.status_code, 409)                              # it builds on sharing with the coach
        self.agree("land", coach=False)
        self.http.post("/me/sharing/land_ai", headers=self.sam, json={"on": True})
        r = self.http.post(f"/swimmer-access/{self.sam_id}/sharing/land_ai", headers=self.coach, json={"on": True})
        self.assertEqual(r.status_code, 409)
        self.agree("land")
        self.agree("land_ai")
        s = self.add(title="Secret name", notes="Secret words", minutes=40, ratings={"effort": 3},
                     exercises=[squat((60, 5))], soreness=[{"area": "knee", "level": 2}])
        facts = self.staff_copies()
        self.assertEqual((len(facts), facts[0]["load"], facts[0]["exercises"][0]["name"]), (1, 120, "Squat"))
        self.assertNotIn("Secret", str(facts))
        self.change(s, minutes=20, private=True)
        self.assertEqual(self.staff_copies(), [])                         # private now: theirs goes, the coach's stays
        self.assertEqual(self.coach_sees()[0]["minutes"], 40)

    def test_stopping_clears_the_staff_copy_and_keeps_the_coachs(self):
        for who, headers, path in (("swimmer", self.sam, "/me/sharing"),
                                   ("coach", self.coach, f"/swimmer-access/{self.sam_id}/sharing")):
            for kind in ("land", "land_ai"):
                self.agree("land")
                self.agree("land_ai")
                self.add(minutes=30)
                self.assertEqual(len(self.staff_copies()), 1, (who, kind))
                state = self.http.post(f"{path}/{kind}", headers=headers, json={"on": False}).json()["sharing"]
                self.assertEqual(self.staff_copies(), [], (who, kind))
                self.assertFalse(state["land_ai"]["active"] or state["land_ai"]["swimmer_at"])
                self.assertEqual(state["land"]["active"], kind == "land_ai")
        self.assertEqual(len(self.coach_sees()), 4)

    def test_changes_after_stopping_never_reach_the_coach(self):
        self.agree("land")
        s = self.add(title="Legs", minutes=30)
        self.agree("land", on=False)
        got = self.change(s, title="Changed", minutes=99, private=False)
        self.assertEqual(got["session"]["shared"], "earlier")
        self.assertEqual([(x["title"], x["minutes"]) for x in self.coach_sees()], [("Legs", 30)])
        self.assertTrue(self.http.delete(f"/me/land/{s['id']}", headers=self.sam).json()["was_shared"])
        self.assertEqual(self.land()["sessions"], [])
        self.assertEqual(self.http.put(f"/me/land/{s['id']}", headers=self.sam,
                                       json={"date": str(TODAY), "kind": "gym", "minutes": 1}).status_code, 404)
        self.assertEqual([x["title"] for x in self.coach_sees()], ["Legs"])      # what they had, they keep
        with SessionLocal() as db:
            self.assertIsNone(db.get(models.SwimmerLandSession, s["id"]).title)  # the changed words are gone

    def test_an_old_session_is_not_shared_by_a_small_change(self):
        s = self.add(title="Old", minutes=30)
        self.agree("land")
        self.assertIsNone(self.change(s, title="Old", minutes=35)["session"]["shared"])
        self.assertEqual(self.change(s, title="Old", minutes=35, private=False)["session"]["shared"], "now")

    def test_words_that_read_like_a_message_hold_it_back(self):
        self.agree("land")
        self.agree("land_ai")
        for body in ({"notes": "text me on 07700 900123"}, {"title": "add me on snap"},
                     {"exercises": [{**squat((60, 5)), "name": "message me"}]}):
            r = self.http.post("/me/land", headers=self.sam, json={"date": str(TODAY), "kind": "gym", "minutes": 30, **body}).json()
            self.assertTrue(r["held_because"] and r["session"]["held"], body)
        self.assertEqual((self.coach_sees(), self.staff_copies()), ([], []))

    def test_under_18s_need_a_parent_for_each(self):
        from backend.services import swimmer_notes as notes
        with SessionLocal() as db:
            young = models.Swimmer(name="Kit Young", squad="Test Squad", active=True, dob=TODAY.replace(year=TODAY.year - 15, day=1))
            db.add(young)
            db.commit()
            for kind in ("land", "land_ai"):
                notes.set_sharing(db, young, kind, "swimmer", True)
                state = notes.set_sharing(db, young, kind, "coach", True)
                self.assertFalse(state[kind]["active"])
            self.assertTrue(notes.set_sharing(db, young, "land", "parent", True)["land"]["active"])
            self.assertFalse(notes.sharing_active(db, young, "land_ai"))
            self.assertTrue(notes.set_sharing(db, young, "land_ai", "parent", True)["land_ai"]["active"])

    def test_routines(self):
        s = self.add(minutes=40, exercises=[squat((60, 5))])
        first = self.http.post("/me/land/routines", headers=self.sam, json={"name": "Leg day", "session_id": s["id"]}).json()["routine"]
        again = self.http.post("/me/land/routines", headers=self.sam, json={"name": "leg day", "session_id": s["id"]}).json()["routine"]
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(len(self.land()["routines"]), 1)
        bare = self.add(minutes=20)
        self.assertEqual(self.http.post("/me/land/routines", headers=self.sam, json={"name": "x", "session_id": bare["id"]}).status_code, 422)
        self.assertEqual(self.http.delete(f"/me/land/routines/{first['id']}", headers=self.pip).status_code, 404)
        self.assertEqual(self.http.delete(f"/me/land/routines/{first['id']}", headers=self.sam).status_code, 200)

    def test_last_time_and_progress(self):
        self.add(date=str(TODAY - timedelta(days=9)), exercises=[squat((60, 5), (60, 8), (50, 10))])
        self.add(date=str(TODAY - timedelta(days=2)), exercises=[{**squat((65, 3)), "name": "squat"}])
        last = self.land()["last_sets"]
        self.assertEqual([(e["name"], e["sets"]) for e in last], [("squat", [{"kg": 65, "reps": 3}])])
        got = self.http.get("/me/land/progress", headers=self.sam).json()["exercises"]
        self.assertEqual(len(got), 1)
        self.assertEqual([p["set"] for p in got[0]["points"]], [{"kg": 60, "reps": 8}, {"kg": 65, "reps": 3}])

    def test_weeks_and_the_next_gala(self):
        self.add(minutes=40, ratings={"effort": 3})
        self.add(minutes=30)                                # no effort, so no load
        with SessionLocal() as db:
            meets = [models.Meet(name=n, date=TODAY + timedelta(days=d)) for n, d in (("Not going", 5), ("Spring Open", 12), ("Been", -3))]
            db.add_all(meets)
            db.flush()
            db.add_all([models.SwimmerMeetPlan(swimmer_id=self.sam_id, meet_id=meets[0].id, going=False),
                        models.SwimmerMeetPlan(swimmer_id=self.sam_id, meet_id=meets[1].id, going=True, priority="A"),
                        models.SwimmerMeetPlan(swimmer_id=self.sam_id, meet_id=meets[2].id, going=True)])
            db.commit()
        data = self.land()
        self.assertEqual(len(data["weeks"]), 10)
        self.assertEqual({k: data["weeks"][-1][k] for k in ("sessions", "minutes", "load", "unrated")},
                         {"sessions": 2, "minutes": 70, "load": 120, "unrated": 1})
        self.assertEqual((data["next_gala"]["name"], data["next_gala"]["priority"], data["next_gala"]["days"]), ("Spring Open", "A", 12))

    def test_the_swim_after_it(self):
        day = TODAY - timedelta(days=5)
        with SessionLocal() as db:
            swims = [models.Session(date=day, squad="Test Squad", title="Same evening", start_time="20:30"),
                     models.Session(date=day + timedelta(days=1), squad="Test Squad", title="Missed", start_time="05:30"),
                     models.Session(date=day + timedelta(days=2), squad="Test Squad", title="Two days on", start_time="05:30")]
            db.add_all(swims)
            db.flush()
            for s, there in zip(swims, (True, False, True)):
                db.add(models.SessionEntry(session_id=s.id, swimmer_id=self.sam_id, attended=there))
            db.commit()
            evening = swims[0].id
        self.http.post("/me/notes", headers=self.sam, json={"kind": "session", "ref": {"session_id": evening}, "review": True,
                                                            "ratings": {"energy_before": 2.5}})
        ids = {part: self.add(date=str(day), minutes=30, part=part)["id"] for part in ("am", "eve", None)}
        got = {s["id"]: s["next_swim"] for s in self.land()["sessions"]}
        self.assertEqual((got[ids["am"]]["title"], got[ids["am"]]["energy_before"]), ("Same evening", 2.5))
        self.assertEqual(got[ids["eve"]]["title"], "Two days on")
        self.assertEqual(got[ids[None]]["title"], "Two days on")     # no idea which came first that day


if __name__ == "__main__":
    unittest.main()
