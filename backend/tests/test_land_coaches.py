"""Land coaches, land goals and the terms (docs/design/swimmer-view.md, Land coaches).
All names here are invented."""
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.auth_dep import swimmer_token  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import land_training  # noqa: E402
from backend.services import swimmer_land as L  # noqa: E402
from backend.services import terms  # noqa: E402
from backend.tests import reset_database  # noqa: E402

TODAY = date.today()
NOW = datetime.now(timezone.utc)
PULL = {"name": "Pull-ups", "measure": "reps", "sets": [{"reps": 5}, {"reps": 4}]}


@mock.patch.dict(os.environ, {"SWIMMER_VIEW_PILOT": "on"})
class LandCoachTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        born = TODAY.replace(year=TODAY.year - 20, day=1)
        with SessionLocal() as db:
            people = [models.Swimmer(name=n, squad="Test Squad", active=True, status="active", dob=born)
                      for n in ("Sam Adult", "Pip Other")]
            db.add_all(people)
            db.flush()
            self.headers = []
            for p in people:
                access = models.SwimmerAccess(swimmer_id=p.id, invite_hash=f"hash-{p.id}", status="active")
                db.add(access)
                db.flush()
                db.add(models.SwimmerRulesAcceptance(access_id=access.id, version=terms.VERSION))
                self.headers.append({"Authorization": f"Bearer {swimmer_token(p.id, access.id)}"})
            db.commit()
            self.sam_id, self.pip_id = (p.id for p in people)
        self.sam, self.pip = self.headers
        self.http = TestClient(app)
        self.http.__enter__()
        token = self.http.post("/auth/login", json={"password": "test-password"}).json()["token"]
        self.coach = {"Authorization": f"Bearer {token}"}

    def tearDown(self):
        self.http.__exit__(None, None, None)
        reset_database()

    # ---- helpers

    def call(self, method, path, headers, body=None, status=200):
        r = self.http.request(method, path, headers=headers, json=body)
        self.assertEqual(r.status_code, status, f"{method} {path}: {r.text}")
        return r.json()

    def coach_terms(self):
        self.call("POST", "/land-coaches/terms/accept", self.coach, {"version": terms.VERSION})

    def sign_in(self, invite, agree=True):
        got = self.call("POST", "/land-coach/sign-in", None, {"invite": invite, "pin": "4826", "confirm": "4826"})
        headers = {"Authorization": f"Bearer {got['token']}"}
        if agree:
            self.call("POST", "/land-coach/terms/accept", headers, {"version": terms.VERSION})
        return headers

    def bring(self, swimmer=None, name="Alex Gym", accept=True):
        """A swimmer's own land coach, signed in, and accepted by the coach."""
        swimmer = swimmer or self.sam
        got = self.call("POST", "/me/land-coaches", swimmer, {"name": name}, 201)
        link = next(x for x in got["links"] if x["name"] == name)
        alex = self.sign_in(got["invite"])
        if accept:
            self.coach_terms()
            self.call("POST", f"/land-coaches/links/{link['id']}/accept", self.coach)
        return alex, link["id"]

    def log(self, headers=None, **body):
        return self.call("POST", "/me/land", headers or self.sam, {"date": str(TODAY), "kind": "gym", "minutes": 40, **body}, 201)

    def set(self, alex, status=201, **body):
        return self.call("POST", "/land-coach/sets", alex, {
            "swimmer_ids": [self.sam_id], "date": str(TODAY), "kind": "gym", "title": "Pull day", "exercises": [PULL], **body}, status)

    def todo(self, headers=None):
        return self.call("GET", "/me/land", headers or self.sam)["sets"]

    # ---- getting in

    def test_nothing_is_seen_until_everyone_agrees(self):
        alex, link = self.bring(accept=False)
        self.assertEqual(self.call("GET", "/land-coach/swimmers", alex), {"swimmers": [], "waiting": 1})
        self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex, status=404)
        r = self.call("POST", f"/land-coaches/links/{link}/accept", self.coach, status=409)
        self.assertEqual(r["detail"], "terms")               # the coach agrees to theirs first
        waiting = self.call("GET", "/swimmer-access", self.coach)["swimmers"][1]
        self.assertEqual((waiting["name"], waiting["sharing_waiting"]), ("Sam Adult", ["Land coach Alex Gym"]))
        self.coach_terms()
        self.call("POST", f"/land-coaches/links/{link}/accept", self.coach)
        self.assertEqual([s["name"] for s in self.call("GET", "/land-coach/swimmers", alex)["swimmers"]], ["Sam Adult"])
        for path in ("", "/week", "/plan"):
            self.call("GET", f"/land-coach/swimmers/{self.sam_id}{path}", alex)
            self.call("GET", f"/land-coach/swimmers/{self.pip_id}{path}", alex, status=404)

    def test_the_terms_come_before_anything_else(self):
        got = self.call("POST", "/me/land-coaches", self.sam, {"name": "Alex Gym"}, 201)
        alex = self.sign_in(got["invite"], agree=False)
        self.assertEqual(self.call("GET", "/land-coach/swimmers", alex, status=403)["detail"], "terms")
        self.call("POST", "/land-coach/terms/accept", alex, {"version": "older"}, 409)
        self.assertTrue(self.call("GET", "/land-coach/terms", alex)["sections"])
        self.assertFalse(self.call("GET", "/land-coach/status", alex)["terms_accepted"])
        for who in terms.TERMS:
            self.assertTrue(all(s["title"] and s["points"] for s in terms.text(who)["sections"]))

    def test_the_sign_ins_dont_open_each_others_sides(self):
        alex, _ = self.bring()
        for path in ("/swimmers", "/swimmer-access", "/land-coaches"):
            self.call("GET", path, alex, status=403)
        for path in ("/me/land", "/me/status"):
            self.call("GET", path, alex, status=401)
        for who in (self.sam, self.coach):
            self.call("GET", "/land-coach/swimmers", who, status=401)
        self.call("GET", "/land-coaches", self.sam, status=403)

    def test_five_wrong_pins_lock_it_and_a_new_link_signs_the_old_one_out(self):
        got = self.call("POST", "/me/land-coaches", self.sam, {"name": "Alex Gym"}, 201)
        alex = self.sign_in(got["invite"])
        for _ in range(5):
            self.call("POST", "/land-coach/sign-in", None, {"invite": got["invite"], "pin": "1111"}, 401)
        self.call("POST", "/land-coach/sign-in", None, {"invite": got["invite"], "pin": "4826"}, 423)
        self.call("GET", "/land-coach/status", alex, status=401)
        person = self.call("GET", "/land-coaches", self.coach)["land_coaches"][0]
        fresh = self.call("POST", f"/land-coaches/{person['id']}/new-link", self.coach)["invite"]
        self.call("GET", "/land-coach/status", alex, status=401)
        self.sign_in(fresh, agree=False)

    def test_the_clubs_own_is_picked_from_a_list(self):
        self.assertEqual(self.call("POST", "/land-coaches", self.coach, {"name": "Club Coach"}, 409)["detail"], "terms")
        self.coach_terms()
        made = self.call("POST", "/land-coaches", self.coach, {"name": "Club Coach"}, 201)
        club = self.sign_in(made["invite"])
        self.assertEqual(self.call("GET", "/land-coach/swimmers", club), {"swimmers": [], "waiting": 0})
        listed = self.call("GET", "/me/land-coaches", self.sam)["club"]
        self.assertEqual([c["name"] for c in listed], ["Club Coach"])
        got = self.call("POST", "/me/land-coaches", self.sam, {"land_coach_id": listed[0]["id"]}, 201)
        self.assertIsNone(got["invite"])
        self.assertEqual(got["club"], [])
        self.call("POST", f"/land-coaches/links/{got['links'][0]['id']}/accept", self.coach)
        self.assertEqual(len(self.call("GET", "/land-coach/swimmers", club)["swimmers"]), 1)
        # Someone's own land coach never shows to anyone else
        self.bring(self.pip, "Private Person")
        self.assertEqual(self.call("GET", "/me/land-coaches", self.sam)["club"], [])
        private = next(c["id"] for c in self.call("GET", "/land-coaches", self.coach)["land_coaches"] if c["kind"] == "personal")
        self.call("POST", "/me/land-coaches", self.sam, {"land_coach_id": private}, 404)

    def test_a_link_can_be_remade_only_until_its_opened(self):
        got = self.call("POST", "/me/land-coaches", self.sam, {"name": "Alex Gym"}, 201)
        link = got["links"][0]["id"]
        self.call("POST", f"/me/land-coaches/{link}/new-link", self.pip, status=404)
        again = self.call("POST", f"/me/land-coaches/{link}/new-link", self.sam)["invite"]
        self.call("POST", "/land-coach/brand", None, {"invite": got["invite"]}, 404)
        self.sign_in(again)
        self.call("POST", f"/me/land-coaches/{link}/new-link", self.sam, status=409)

    def test_a_second_swimmers_link_joins_the_same_sign_in(self):
        alex, _ = self.bring()
        got = self.call("POST", "/me/land-coaches", self.pip, {"name": "Lex"}, 201)
        self.assertEqual(self.call("POST", "/land-coach/join", alex, {"invite": got["invite"]}), {"added": 1})
        self.call("POST", "/land-coach/join", alex, {"invite": got["invite"]}, 404)
        self.call("GET", f"/land-coach/swimmers/{self.pip_id}", alex, status=404)      # the coach is asked about this one too
        link = self.call("GET", "/me/land-coaches", self.pip)["links"][0]
        self.assertEqual(link["name"], "Alex Gym")
        self.call("POST", f"/land-coaches/links/{link['id']}/accept", self.coach)
        self.assertEqual(len(self.call("GET", "/land-coach/swimmers", alex)["swimmers"]), 2)

    # ---- what they see

    def test_only_from_when_the_swimmer_agreed_and_never_just_for_me(self):
        early = self.log(title="Before")["session"]
        with SessionLocal() as db:
            db.get(models.SwimmerLandSession, early["id"]).created_at = NOW - timedelta(days=3)
            db.commit()
        alex, _ = self.bring()
        self.log(title="Shown", exercises=[PULL], ratings={"effort": 3})
        self.log(title="Mine", private=True)
        held = self.log(title="Messagey", notes="text me on 07700 900123")
        self.assertTrue(held["held_because"])
        page = self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex)
        self.assertEqual([s["title"] for s in page["log"]], ["Shown"])
        self.assertEqual((page["weeks"][-1]["land_sessions"], page["weeks"][-1]["land_load"]), (1, 120))
        self.assertEqual([e["name"] for e in page["last_sets"]], ["Pull-ups"])

    def test_words_are_checked_from_asking_not_only_once_accepted(self):
        alex, link = self.bring(accept=False)
        self.assertTrue(self.log(notes="add me on snapchat")["held_because"])
        self.coach_terms()
        self.call("POST", f"/land-coaches/links/{link}/accept", self.coach)
        self.assertEqual(self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex)["log"], [])

    def test_the_week_has_the_pool_beside_the_gym(self):
        with SessionLocal() as db:
            swim = models.Session(date=TODAY, squad="Test Squad", title="Main set", start_time="05:30", end_time="07:00",
                                  plan_ready_at=NOW, coach_notes="Private: watch Pip Other")
            hidden = models.Session(date=TODAY, squad="Test Squad", title="Not out yet", start_time="19:00")
            slot = models.PoolSlot(day_of_week=TODAY.weekday(), time="19:00", active=True)
            db.add_all([swim, hidden, slot])
            db.flush()
            db.add_all([
                models.SessionGroup(session_id=swim.id, group_number=1, volume_breakdown={"aerobic": 2000, "vo2": 600}),
                models.SessionEntry(session_id=swim.id, swimmer_id=self.sam_id, attended=True, group_done=1),
                models.SwimmerSlot(swimmer_id=self.sam_id, pool_slot_id=slot.id),
                models.SwimmerNote(swimmer_id=self.sam_id, subject_kind="session", subject_label="Swim", subject_key=f"session:{swim.id}", text="early",
                                   ratings={"energy_before": 1}, created_at=NOW - timedelta(days=2)),
            ])
            db.commit()
            swim_id, hidden_id = swim.id, hidden.id
        alex, _ = self.bring()
        self.set(alex)
        path = f"/land-coach/swimmers/{self.sam_id}"
        today = lambda: next(d for d in self.call("GET", f"{path}/week", alex)["days"] if d["date"] == str(TODAY))  # noqa: E731
        day = today()
        self.assertEqual([(p["id"], p["metres"], p["hard_metres"], p["hard"], p["energy"]) for p in day["pool"]],
                         [(swim_id, 2600, 600, True, None)])        # the rating from before they agreed stays out
        self.assertEqual([u["time"] for u in day["usual"]], ["19:00"])
        self.assertEqual([s["title"] for s in day["sets"]], ["Pull day"])
        with SessionLocal() as db:
            for private, energy in ((False, 4), (True, 2)):
                db.add(models.SwimmerNote(swimmer_id=self.sam_id, subject_kind="session", subject_label="Swim", subject_key=f"session:{swim_id}",
                                          text="words", ratings={"energy_after": energy, "attitude": 5}, private=private,
                                          created_at=datetime.now(timezone.utc) + timedelta(minutes=1)))  # after the agreement, however long the run
            db.commit()
        self.assertEqual(today()["pool"][0]["energy"], {"energy_after": 4})
        sheet = self.http.get(f"{path}/sessions/{swim_id}", headers=alex)
        self.assertEqual(sheet.status_code, 200)
        self.assertNotIn("Pip Other", sheet.text)
        self.call("GET", f"{path}/sessions/{hidden_id}", alex, status=404)
        self.assertEqual(len(self.call("GET", f"{path}/week?start=2001-01-01", alex)["days"]), 7)

    def test_an_injury_shows_only_if_the_coach_picks_it(self):
        with SessionLocal() as db:
            note = models.SwimmerCurrentNote(swimmer_id=self.sam_id, kind="injury", title="Left shoulder", detail="Private detail",
                                             impact="No pressing", date_from=TODAY)
            other = models.SwimmerCurrentNote(swimmer_id=self.pip_id, kind="injury", title="Someone else", date_from=TODAY)
            db.add_all([note, other])
            db.commit()
            note_id, other_id = note.id, other.id
        alex, link = self.bring()
        path = f"/land-coach/swimmers/{self.sam_id}"
        self.assertEqual(self.call("GET", path, alex)["right_now"], [])
        got = self.call("PUT", f"/land-coaches/links/{link}/notes", self.coach, {"note_ids": [note_id, other_id]})
        self.assertEqual(got["links"][0]["shown_note_ids"], [note_id])
        page = self.http.get(path, headers=alex)
        self.assertEqual(page.json()["right_now"], [{"kind": "injury", "title": "Left shoulder", "impact": "No pressing", "until": None}])
        self.assertNotIn("Private detail", page.text)

    # ---- stopping

    def test_anyone_can_stop_it_and_it_ends_there_and_then(self):
        alex, link = self.bring()
        self.set(alex)
        self.call("POST", f"/land-coach/swimmers/{self.sam_id}/goals", alex, {"label": "Ten pull-ups"}, 201)
        self.call("POST", f"/me/land-coaches/{link}/stop", self.pip, status=404)
        self.call("POST", f"/me/land-coaches/{link}/stop", self.sam)
        self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex, status=401)      # nobody left, so no sign-in left
        self.assertEqual(self.todo(), [])
        self.assertEqual(self.call("GET", "/me/goals", self.sam)["own_goals"], [])
        self.call("POST", f"/land-coaches/links/{link}/accept", self.coach, status=404)

    def test_the_coach_stopping_one_leaves_their_other_swimmers(self):
        self.coach_terms()
        made = self.call("POST", "/land-coaches", self.coach, {"name": "Club Coach"}, 201)
        club = self.sign_in(made["invite"])
        links = []
        for who in (self.sam, self.pip):
            got = self.call("POST", "/me/land-coaches", who, {"land_coach_id": made["id"]}, 201)
            links.append(got["links"][0]["id"])
            self.call("POST", f"/land-coaches/links/{links[-1]}/accept", self.coach)
        self.call("POST", f"/land-coaches/links/{links[0]}/stop", self.coach)
        self.assertEqual([s["id"] for s in self.call("GET", "/land-coach/swimmers", club)["swimmers"]], [self.pip_id])
        self.set(club, 404)
        self.set(club, 404, swimmer_ids=[self.pip_id, self.sam_id])       # all of them, or none
        self.assertEqual(self.todo(self.pip), [])
        self.call("POST", f"/land-coaches/{made['id']}/revoke", self.coach)
        self.call("GET", "/land-coach/swimmers", club, status=401)
        self.assertEqual(self.call("GET", "/me/land-coaches", self.pip)["links"], [])

    def test_a_swimmer_who_leaves_or_loses_their_sign_in_drops_out(self):
        alex, _ = self.bring()
        self.call("POST", f"/swimmer-access/{self.sam_id}/revoke", self.coach)
        self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex, status=404)
        self.assertEqual(self.call("GET", "/land-coach/swimmers", alex), {"swimmers": [], "waiting": 1})

    # ---- setting sessions

    def test_set_do_and_undo(self):
        alex, _ = self.bring()
        loose = {"name": "Squat", "measure": "weight", "sets": [{"reps": 8}] * 3}      # the weight is up to them
        self.set(alex, exercises=[loose], note="Slow on the way down")
        todo = self.todo()[0]
        self.assertEqual((todo["by"], todo["exercises"][0]["sets"][0], todo["note"]), ("Alex Gym", {"reps": 8}, "Slow on the way down"))
        done = self.log(set_id=todo["id"], exercises=[{**loose, "sets": [{"kg": 50, "reps": 8}]}])["session"]
        self.assertEqual(self.todo(), [])
        path = f"/land-coach/swimmers/{self.sam_id}"
        got = self.call("GET", path, alex)["sets"][0]
        self.assertEqual((got["status"], got["done"]["exercises"][0]["sets"]), ("done", [{"kg": 50, "reps": 8}]))
        self.call("DELETE", f"/land-coach/sets/{todo['id']}", alex, status=409)
        self.call("DELETE", f"/me/land/{done['id']}", self.sam)
        self.assertEqual(len(self.todo()), 1)
        self.call("POST", f"/me/land/sets/{todo['id']}/skip", self.pip, status=404)
        self.call("POST", f"/me/land/sets/{todo['id']}/skip", self.sam)
        self.assertEqual(self.call("GET", path, alex)["sets"][0]["status"], "skipped")

    def test_done_but_just_for_me_says_done_and_no_more(self):
        alex, _ = self.bring()
        self.set(alex)
        self.log(set_id=self.todo()[0]["id"], private=True, notes="struggled")
        got = self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex)["sets"][0]
        self.assertEqual((got["status"], got["done"]), ("done", None))

    def test_a_log_still_saves_if_the_set_was_taken_off(self):
        alex, _ = self.bring()
        self.set(alex)
        set_id = self.todo()[0]["id"]
        self.call("DELETE", f"/land-coach/sets/{set_id}", alex)
        self.assertEqual(self.log(set_id=set_id)["session"]["minutes"], 40)

    def test_nothing_that_reads_like_a_message_gets_through(self):
        alex, _ = self.bring()
        self.assertIn("Not sent", self.set(alex, 422, note="Message me after, 07700 900123")["detail"])
        self.set(alex, 422, title="insta @alexgym")
        self.call("POST", f"/land-coach/swimmers/{self.sam_id}/goals", alex, {"label": "call me about it"}, 422)
        self.assertEqual(self.todo(), [])
        with SessionLocal() as db:
            self.assertEqual({b.where.split(":")[0] for b in db.query(models.BorderLog)}, {"land_coach"})
            self.assertEqual(db.query(models.BorderLog).count(), 3)

    def test_days_and_empty_sessions(self):
        alex, _ = self.bring()
        self.set(alex, 422, date=str(TODAY - timedelta(days=9)))
        self.set(alex, 422, date=str(TODAY + timedelta(days=400)))
        self.set(alex, 422, exercises=[], note=None)
        self.set(alex, 422, swimmer_ids=[])
        self.set(alex, date=None)
        row = self.todo()[0]
        self.call("PUT", f"/land-coach/sets/{row['id']}", alex, {"date": None, "kind": "core", "note": "Planks"})
        self.assertEqual((self.todo()[0]["kind"], self.todo()[0]["exercises"]), ("core", []))

    def test_the_coach_sees_it_all_and_can_pause_it(self):
        alex, _ = self.bring()
        self.set(alex)
        seen = self.call("GET", f"/land-coaches/swimmer/{self.sam_id}", self.coach)
        set_id = seen["sets"][0]["id"]
        self.assertEqual((seen["sets"][0]["by"], seen["sets"][0]["title"]), ("Alex Gym", "Pull day"))
        self.call("POST", f"/land-coaches/sets/{set_id}/pause", self.coach, {"on": True})
        self.assertEqual(self.todo(), [])
        self.assertTrue(self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex)["sets"][0]["paused"])
        self.call("POST", f"/land-coaches/sets/{set_id}/pause", self.coach, {"on": False})
        self.assertEqual(len(self.todo()), 1)

    def test_two_land_coaches_see_what_each_other_set_but_cant_change_it(self):
        alex, _ = self.bring()
        blake, _ = self.bring(name="Blake Physio")
        self.set(alex)
        seen = self.call("GET", f"/land-coach/swimmers/{self.sam_id}", blake)["sets"]
        self.assertEqual([s["by"] for s in seen], ["Alex Gym"])
        self.call("DELETE", f"/land-coach/sets/{seen[0]['id']}", blake, status=404)

    # ---- goals

    def test_the_overview_counts_weeks_kinds_and_set_work(self):
        self.assertIsNone(self.call("GET", "/me/land", self.sam)["overview"])       # nothing to show yet
        alex, _ = self.bring()
        self.log(kind="gym", minutes=60, date=str(TODAY - timedelta(days=13)))
        self.log(kind="gym", minutes=30)
        self.log(kind="core", minutes=None, ratings={"effort": 4})
        self.set(alex)                                                              # today's: not late yet
        self.set(alex, date=None)                                                   # any day: never late
        got = self.call("GET", "/me/land/overview", self.sam)["overview"]
        self.assertEqual(got["four_weeks"], {"sessions": 3, "minutes": 90, "a_week": 1.5})
        self.assertEqual([(k["label"], k["sessions"]) for k in got["kinds"]], [("Gym", 2), ("Core", 1)])
        self.assertIsNone(got["sets"])
        self.assertEqual(len(got["weekly"]), 8)
        self.assertEqual(got["weekly"][-1], {"week": str(TODAY - timedelta(days=TODAY.weekday())), "sessions": 2})
        self.assertIsNone(got["weekly"][0]["sessions"])                             # before they started, not a nought
        first, second = (s["id"] for s in self.todo())
        self.log(set_id=first)
        self.call("POST", f"/me/land/sets/{second}/skip", self.sam)
        with SessionLocal() as db:
            for paused in (False, True):
                old = db.query(models.LandSetSession).first()
                db.add(models.LandSetSession(land_coach_id=old.land_coach_id, swimmer_id=self.sam_id, title="Missed", kind="gym",
                                             date=TODAY - timedelta(days=3), exercises=[], paused=paused))
            db.commit()
        got = self.call("GET", "/me/land", self.sam)["overview"]
        self.assertEqual(got["sets"], {"done": 1, "asked": 3})                      # done, skipped and missed; not the paused one

    def test_the_coachs_overview_counts_only_what_was_shared(self):
        self.log(kind="run")                                                        # before sharing
        self.assertIsNone(self.call("GET", f"/swimmer-access/{self.sam_id}/land", self.coach)["overview"])
        self.call("POST", "/me/sharing/land", self.sam, {"on": True})
        self.call("POST", f"/swimmer-access/{self.sam_id}/sharing/land", self.coach, {"on": True})
        self.log(kind="gym", minutes=45)
        self.log(kind="core", private=True)
        got = self.call("GET", f"/swimmer-access/{self.sam_id}/land", self.coach)["overview"]
        self.assertEqual(got["four_weeks"]["sessions"], 1)
        self.assertEqual([k["label"] for k in got["kinds"]], ["Gym"])
        self.assertEqual(self.call("GET", "/me/land", self.sam)["overview"]["four_weeks"]["sessions"], 3)

    def test_a_goal_fills_from_the_log(self):
        target = {"name": "pull-ups", "measure": "reps", "value": 10}
        goal = self.call("POST", "/me/goals", self.sam, {"label": "Ten pull-ups", "kind": "land", "target": target})["goal"]
        self.assertEqual(goal["progress"], {"best": None, "date": None, "percent": 0, "reached": False})
        self.log(exercises=[PULL])
        mine = self.call("GET", "/me/goals", self.sam)["own_goals"][0]
        self.assertEqual((mine["progress"]["best"], mine["progress"]["percent"]), (5, 50))
        theirs = self.call("GET", f"/swimmer-access/{self.sam_id}", self.coach)["own_goals"][0]
        self.assertEqual(theirs["progress"]["best"], None)               # they haven't shared their land training
        self.call("POST", "/me/goals", self.sam, {"label": "x", "kind": "land", "target": {"name": "Row", "measure": "reps"}}, 422)

    def test_a_weight_counts_only_for_the_reps_asked(self):
        logs = [(TODAY, [{"name": "Squat", "measure": "weight", "sets": [{"kg": 90, "reps": 1}, {"kg": 70, "reps": 5}]}])]
        target = L.parse_target({"name": "Squat", "measure": "weight", "value": 80, "reps": 5})
        self.assertEqual(L.goal_progress(target, logs)["best"], 70)
        target["reps"] = 1
        self.assertTrue(L.goal_progress(target, logs)["reached"])

    def test_a_suggested_goal_waits_for_the_swimmer(self):
        alex, _ = self.bring()
        path = f"/land-coach/swimmers/{self.sam_id}/goals"
        self.call("POST", path, alex, {"label": "Ten pull-ups", "target": {"name": "Pull-ups", "measure": "reps", "value": 10}}, 201)
        goal = self.call("GET", "/me/goals", self.sam)["own_goals"][0]
        self.assertEqual((goal["status"], goal["suggested_by"], goal["kind"]), ("suggested", "Alex Gym", "land"))
        self.call("PATCH", f"/me/goals/{goal['id']}", self.sam, {"status": "active"})
        self.call("DELETE", f"{path}/{goal['id']}", alex, status=404)     # it's theirs now
        self.call("POST", path, alex, {"label": "Another"}, 201)
        other = next(g for g in self.call("GET", f"/land-coach/swimmers/{self.sam_id}", alex)["goals"] if g["status"] == "suggested")
        self.assertNotIn("updates", other)
        self.call("DELETE", f"{path}/{other['id']}", alex)

    # ---- the coach's staff

    def test_the_staff_get_the_plan_only_while_they_may(self):
        alex, link = self.bring()
        self.set(alex, note="Slow on the way down", title="Secret title")
        self.call("POST", "/me/goals", self.sam, {"label": "Ten pull-ups", "kind": "land",
                                                  "target": {"name": "Pull-ups", "measure": "reps", "value": 10}})

        def staff():
            with SessionLocal() as db:
                sw = db.get(models.Swimmer, self.sam_id)
                self.assertEqual(land_training.has_shared(db, [sw.id]), bool(land_training.describe(db, sw)))
                return land_training.describe(db, sw) + land_training.summary(db)

        self.assertEqual(staff(), "")
        for kind in ("land", "land_ai"):
            self.call("POST", f"/me/sharing/{kind}", self.sam, {"on": True})
            self.call("POST", f"/swimmer-access/{self.sam_id}/sharing/{kind}", self.coach, {"on": True})
        text = staff()
        for words in ('"Ten pull-ups"', '"Pull-ups" 10 reps', "nothing shared towards it yet", "not done yet", "land goals: 1"):
            self.assertIn(words, text)
        for words in ("Slow on the way", "Secret title", "Alex"):
            self.assertNotIn(words, text)
        self.log(exercises=[PULL])
        self.assertIn("best shared so far 5 reps", staff())
        self.call("POST", f"/me/land-coaches/{link}/stop", self.sam)
        self.assertNotIn("not done yet", staff())
        self.call("POST", "/me/sharing/land_ai", self.sam, {"on": False})
        self.assertEqual(staff(), "")


if __name__ == "__main__":
    unittest.main()
