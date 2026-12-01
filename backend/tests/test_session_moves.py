"""A plan written on the wrong session can be moved to the right one, with nothing lost."""
import json
import os
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import session_moves as M  # noqa: E402
from backend.services import session_notation as N  # noqa: E402
from backend.tests import reset_database  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2] / "shared" / "notation" / "sessions"
MON, TUE, NEXT_MON = "2026-10-05", "2026-10-06", "2026-10-12"
d = date.fromisoformat


def sample(name="s-261005-am"):
    return N.normalize_session(json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf8"))["session"])


def _check_keys(connection, *_):
    connection.execute("PRAGMA foreign_keys=ON")


class SessionMoveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)
        # The live database (Postgres) refuses a row left pointing at nothing, so these tests do too.
        engine.dispose()
        event.listen(engine, "connect", _check_keys)

    @classmethod
    def tearDownClass(cls):
        event.remove(engine, "connect", _check_keys)
        engine.dispose()

    def setUp(self):
        reset_database()
        with SessionLocal() as db:
            swimmers = [models.Swimmer(name=n, squad="Silver 1", active=True) for n in ("Ruby", "Ava", "Leo")]
            db.add_all(swimmers)
            slots = [models.PoolSlot(day_of_week=dow, time=t, end_time=e, squad="Silver 1", label=label)
                     for dow, t, e, label in ((0, "05:30", "07:00", "Mon AM"), (0, "18:00", "20:00", "Mon PM"),
                                              (1, "18:00", "20:00", "Tue PM"))]
            db.add_all(slots)
            db.commit()
            self.ruby, self.ava, self.leo = [s.id for s in swimmers]
            self.am, self.pm, self.tue = [s.id for s in slots]
        self.http = TestClient(app)
        token = self.http.post("/auth/login", json={"password": "test-password"}).json()["token"]
        self.h = {"Authorization": f"Bearer {token}"}

    # ------------------------------------------------------------ helpers
    def write(self, on, slot, title, **changes):
        r = self.http.post("/session-builder/sessions", headers=self.h, json={"date": on, "pool_slot_id": slot}).json()
        b = sample()
        b.update(title=title, date=on, start=r["session"]["start"], end=r["session"]["end"], aims=[f"{title} aim", ""])
        b.update(changes)
        for g, ids in zip(b["groups"], ([self.ruby, self.ava], [self.leo])):
            g["swimmer_ids"] = ids
        res = self.http.put(f"/session-builder/sessions/{r['id']}", headers=self.h, json={"session": b})
        self.assertEqual(res.status_code, 200, res.text)
        return r["id"]

    def register(self, sid, groups, complete=True):
        r = self.http.put(f"/sessions/{sid}/register", headers=self.h, json={
            "entries": [{"swimmer_id": i, "attended": True, "group_done": g, "coach_observation": "Strong"} for i, g in groups.items()],
            "run_ai": False, "session_complete": complete, "revision": f"rev-{sid}"})
        self.assertEqual(r.status_code, 200, r.text)

    def move(self, sid, on, slot, **extra):
        with SessionLocal() as db:
            s = db.get(models.Session, sid)
            return {"session_id": sid, "from_date": s.date.isoformat(), "from_slot_id": s.pool_slot_id,
                    "date": on, "pool_slot_id": slot, **extra}

    def send(self, *moves, ok=True):
        review = self.http.post("/session-moves/review", headers=self.h, json={"moves": list(moves)})
        if not ok:
            self.assertEqual(review.status_code, 409, review.text)
            self.assertEqual(self.http.post("/session-moves", headers=self.h, json={"moves": list(moves)}).status_code, 409)
            return review.json()["detail"]
        self.assertEqual(review.status_code, 200, review.text)
        steps = review.json()["steps"]
        r = self.http.post("/session-moves", headers=self.h, json={"moves": list(moves), "reviewed": steps})
        self.assertEqual(r.status_code, 200, r.text)
        with SessionLocal() as db:
            self.assertEqual(db.query(models.Session).filter_by(source="moving").count(), 0, "no stand-in left behind")
            self.assertEqual(db.query(models.SessionGroup).filter(
                ~models.SessionGroup.session_id.in_(db.query(models.Session.id))).count(), 0)
        return steps

    def at(self, on, slot):
        """The one session on an occurrence, as a plain dict (None if it has no row)."""
        with SessionLocal() as db:
            rows = db.query(models.Session).filter_by(date=d(on), pool_slot_id=slot).all()
            self.assertLessEqual(len(rows), 1, "never two sessions on one occurrence")
            if not rows:
                return None
            s = rows[0]
            return {"id": s.id, "title": s.title, "status": s.status, "start": s.start_time, "end": s.end_time,
                    "builder": s.builder, "ready": bool(s.plan_ready_at), "intent": s.coach_intent,
                    "register": sorted(e.swimmer_id for e in s.entries if e.attended), "saved": bool(s.register_saved_at),
                    "groups": len(s.groups), "done": {e.swimmer_id: e.group_done for e in s.entries if e.attended},
                    "loads": {x.swimmer_id: (x.session_date.isoformat(), x.volume_breakdown) for x in
                              db.query(models.SwimmerSessionLoad).filter_by(session_id=s.id)},
                    "volumes": {g.group_number: g.volume_breakdown for g in s.groups}}

    def calendar(self, week):
        return {(x["date"], i["label"]): (i["title"], i["time"]) for x in
                self.http.get(f"/sessions/calendar?week_start={week}", headers=self.h).json() for i in x["items"]}

    def rows(self):
        return {r["id"]: r for r in self.http.get("/session-moves", headers=self.h).json()["sessions"]}

    # ------------------------------------------------------------ the table
    def test_the_table_lists_written_sessions_only(self):
        sid = self.write(MON, self.am, "Aerobic")
        self.http.post("/session-builder/sessions", headers=self.h, json={"date": MON, "pool_slot_id": self.pm})
        rows = self.rows()
        self.assertEqual(list(rows), [sid], "an opened but unwritten session isn't a plan")
        self.assertEqual((rows[sid]["metres"], rows[sid]["place"]), (3400, "Mon 5 Oct, Mon AM 05:30"))
        self.assertIsNone(rows[sid]["suggestion"])

    def test_a_changed_time_or_date_suggests_the_session_it_belongs_to(self):
        a = self.write(MON, self.am, "Evening set", start="18:00", end="20:00")
        self.assertEqual(self.rows()[a]["suggestion"]["pool_slot_id"], self.pm)
        b = self.write(NEXT_MON, self.am, "Tuesday set", date="2026-10-13", start="18:00", end="20:00")
        row = self.rows()[b]
        self.assertTrue(row["lost"], "attached to a Monday session but dated Tuesday")
        self.assertEqual(row["suggestion"], {"date": "2026-10-13", "pool_slot_id": self.tue, "place": "Tue 13 Oct, Tue PM 18:00"})
        c = self.write("2026-10-19", self.am, "Late start", start="05:45")
        self.assertIsNone(self.rows()[c]["suggestion"], "a small change of time is not another session")

    # ------------------------------------------------------------ moving a plan
    def test_a_plan_moves_whole_and_the_session_it_left_is_free(self):
        sid = self.write(MON, self.am, "Evening set", start="18:00", end="19:45")
        self.http.put(f"/sessions/{sid}/ready", headers=self.h, json={"ready": True})
        with SessionLocal() as db:
            db.add(models.StaffNote(role="planner", message="On this line", session_id=sid, trigger="builder"))
            s = db.get(models.Session, sid)
            s.targets = [{"target_set_id": 3, "note": "Main set"}]
            db.commit()
            before = s.builder
        steps = self.send(self.move(sid, MON, self.pm))
        self.assertEqual([(s["from"], s["to"], s["warnings"]) for s in steps],
                         [("Mon 5 Oct, Mon AM 05:30", "Mon 5 Oct, Mon PM 18:00", [])])
        self.assertIsNone(self.at(MON, self.am), "nothing left on the old session")
        now = self.at(MON, self.pm)
        self.assertEqual((now["title"], now["ready"], now["groups"], now["status"]), ("Evening set", True, 2, "active"))
        self.assertEqual((now["start"], now["end"]), ("18:00", "19:45"), "the coach's own times are kept")
        self.assertEqual(now["builder"]["blocks"], before["blocks"], "every set exactly as written")
        self.assertEqual(now["builder"]["groups"], before["groups"])
        self.assertEqual((now["builder"]["date"], now["builder"]["slot"]), (MON, "PM"))
        with SessionLocal() as db:
            self.assertEqual(db.query(models.StaffNote).one().session_id, now["id"], "comments go with the plan")
            self.assertEqual(db.get(models.Session, now["id"]).targets[0]["target_set_id"], 3)
        cal = self.calendar(MON)
        self.assertEqual(cal[(MON, "Mon PM")], ("Evening set", "18:00"))
        self.assertEqual(cal[(MON, "Mon AM")], (None, "05:30"))

    def test_a_plan_the_calendar_lost_is_found_again(self):
        sid = self.write(MON, self.am, "Tuesday set", date=TUE, start="18:00", end="20:00")
        self.assertNotIn("Tuesday set", [t for t, _ in self.calendar(MON).values()])
        self.send(self.move(sid, TUE, self.tue))
        self.assertEqual(self.calendar(MON)[(TUE, "Tue PM")], ("Tuesday set", "18:00"))
        self.assertEqual(len(self.rows()), 1)

    def test_a_plan_can_go_to_a_session_already_opened_but_not_written(self):
        sid = self.write(MON, self.am, "Plan")
        opened = self.http.post("/session-builder/sessions", headers=self.h, json={"date": TUE, "pool_slot_id": self.tue}).json()["id"]
        self.send(self.move(sid, TUE, self.tue))
        now = self.at(TUE, self.tue)
        self.assertEqual((now["id"], now["title"], now["groups"], now["start"]), (opened, "Plan", 2, "18:00"))

    def test_two_plans_swap(self):
        a, b = self.write(MON, self.am, "A"), self.write(MON, self.pm, "B")
        steps = self.send(self.move(a, MON, self.pm))
        self.assertEqual([(s["title"], s["swapped"]) for s in steps], [("A", False), ("B", True)])
        am, pm = self.at(MON, self.am), self.at(MON, self.pm)
        self.assertEqual((am["title"], pm["title"], am["intent"], pm["intent"]), ("B", "A", "B aim", "A aim"))
        self.assertEqual((am["start"], pm["start"], am["groups"], pm["groups"]), ("05:30", "18:00", 2, 2))

    def test_three_plans_move_round_at_once(self):
        a, b, c = self.write(MON, self.am, "A"), self.write(MON, self.pm, "B"), self.write(TUE, self.tue, "C")
        self.send(self.move(a, MON, self.pm), self.move(b, TUE, self.tue), self.move(c, MON, self.am))
        self.assertEqual([self.at(MON, self.am)["title"], self.at(MON, self.pm)["title"], self.at(TUE, self.tue)["title"]],
                         ["C", "A", "B"])

    def test_an_older_free_text_session_moves_with_its_groups(self):
        with SessionLocal() as db:
            s = models.Session(date=d(MON), pool_slot_id=self.am, title="Old", status="active", start_time="05:30",
                               energy_system_focus="aerobic", squad="Silver 1")
            db.add(s)
            db.flush()
            g = models.SessionGroup(session_id=s.id, group_number=1, sets={"raw": "8x100"}, volume_breakdown={"aerobic": 800})
            db.add(g)
            db.flush()
            db.add(models.SessionSubGroup(session_group_id=g.id, label="A", volume_breakdown={"aerobic": 700}))
            db.commit()
            sid = s.id
        self.send(self.move(sid, TUE, self.tue))
        with SessionLocal() as db:
            s = db.query(models.Session).filter_by(date=d(TUE)).one()
            self.assertEqual((s.title, s.energy_system_focus, s.groups[0].sets, s.groups[0].sub_groups[0].label),
                             ("Old", "aerobic", {"raw": "8x100"}, "A"))
            self.assertEqual(db.query(models.Session).count(), 1)

    # ------------------------------------------------------------ what can't be done
    def test_two_plans_cannot_go_to_the_same_session(self):
        a, b = self.write(MON, self.am, "A"), self.write(MON, self.pm, "B")
        self.assertIn("both going to", self.send(self.move(a, TUE, self.tue), self.move(b, TUE, self.tue), ok=False))
        self.assertEqual(self.at(MON, self.am)["title"], "A")

    def test_a_plan_is_not_swapped_onto_a_session_the_calendar_cannot_show(self):
        a = self.write(MON, self.am, "Lost", date=TUE, start="18:00")
        self.write(TUE, self.tue, "Already here")
        self.assertIn("Choose where it should go as well", self.send(self.move(a, TUE, self.tue), ok=False))

    def test_cancelled_sessions_and_wrong_days_are_refused(self):
        a = self.write(MON, self.am, "A")
        self.http.post("/sessions/calendar/cancel", headers=self.h, json={"date": TUE, "pool_slot_id": self.tue, "reason": "Pool"})
        self.assertIn("is cancelled", self.send(self.move(a, TUE, self.tue), ok=False))
        self.assertIn("isn't on a Tuesday", self.send(self.move(a, TUE, self.pm), ok=False))

    def test_a_plan_can_leave_a_cancelled_session(self):
        a = self.write(MON, self.am, "A")
        self.http.post("/sessions/calendar/cancel", headers=self.h, json={"date": MON, "session_id": a, "reason": "Pool"})
        self.send(self.move(a, MON, self.pm))
        self.assertEqual((self.at(MON, self.am)["status"], self.at(MON, self.am)["title"]), ("cancelled", None))
        self.assertEqual((self.at(MON, self.pm)["status"], self.at(MON, self.pm)["title"]), ("active", "A"))

    def test_a_table_out_of_date_moves_nothing(self):
        a = self.write(MON, self.am, "A")
        old = self.move(a, MON, self.pm)
        self.send(old)
        self.assertIn("Reload", self.send({**old, "date": TUE, "pool_slot_id": self.tue}, ok=False))

    def test_what_was_reviewed_is_what_happens(self):
        a = self.write(MON, self.am, "A")
        m = self.move(a, MON, self.pm)
        steps = self.http.post("/session-moves/review", headers=self.h, json={"moves": [m]}).json()["steps"]
        self.write(MON, self.pm, "Written meanwhile")
        r = self.http.post("/session-moves", headers=self.h, json={"moves": [m], "reviewed": steps})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.at(MON, self.am)["title"], "A")

    def test_nothing_is_kept_if_part_of_it_fails(self):
        a, b = self.write(MON, self.am, "A"), self.write(MON, self.pm, "B")
        with SessionLocal() as db:
            steps = M.resolve(db, [{"session_id": a, "from_date": d(MON), "from_slot_id": self.am,
                                    "date": d(MON), "pool_slot_id": self.pm}])
            with mock.patch.object(M, "_nothing_left", side_effect=RuntimeError), \
                    mock.patch.object(M, "what_happened", side_effect=RuntimeError("broke")):
                with self.assertRaises(RuntimeError):
                    M.apply(db, steps)
        self.assertEqual((self.at(MON, self.am)["title"], self.at(MON, self.pm)["title"]), ("A", "B"))
        self.assertEqual((self.at(MON, self.am)["groups"], self.at(MON, self.pm)["groups"]), (2, 2))

    def test_an_open_copy_of_a_moved_plan_cannot_save_over_it(self):
        a, b = self.write(MON, self.am, "A"), self.write(MON, self.pm, "B")
        open_copy = self.http.get(f"/session-builder/sessions/{b}", headers=self.h).json()["session"]
        self.send(self.move(a, MON, self.pm))
        r = self.http.put(f"/session-builder/sessions/{b}", headers=self.h, json={"session": open_copy})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.at(MON, self.pm)["title"], "A")
        fresh = self.http.get(f"/session-builder/sessions/{b}", headers=self.h).json()["session"]
        self.assertEqual(self.http.put(f"/session-builder/sessions/{b}", headers=self.h, json={"session": fresh}).status_code, 200)

    # ------------------------------------------------------------ registers
    def test_the_register_goes_with_the_plan(self):
        a = self.write(MON, self.am, "A")
        self.register(a, {self.ruby: 1, self.leo: 2})
        with SessionLocal() as db:
            db.add(models.SessionNote(session_id=a, text="Good turns"))
            db.add(models.SessionDebrief(session_id=a, date=d(MON), status="committed"))
            db.commit()
        before = self.at(MON, self.am)
        steps = self.send(self.move(a, TUE, self.tue))
        self.assertTrue(steps[0]["register_goes"])
        self.assertIsNone(self.at(MON, self.am))
        now = self.at(TUE, self.tue)
        self.assertEqual((now["register"], now["status"], now["saved"], now["done"]),
                         ([self.ruby, self.leo], "completed", True, before["done"]))
        self.assertEqual({k: v for k, (_, v) in now["loads"].items()}, {k: v for k, (_, v) in before["loads"].items()})
        self.assertEqual({v for v, _ in now["loads"].values()}, {TUE}, "loads count on the day it was swum")
        with SessionLocal() as db:
            for model in (models.SessionNote, models.SessionDebrief, models.SwimmerObservation):
                self.assertEqual({x.session_id for x in db.query(model)}, {now["id"]})
            self.assertEqual({x.date for x in db.query(models.SwimmerObservation)}, {d(TUE)})

    def test_the_register_can_stay_where_it_was_taken(self):
        a = self.write(MON, self.am, "A")
        self.register(a, {self.ruby: 1})
        steps = self.send(self.move(a, TUE, self.tue, with_register=False))
        self.assertEqual((steps[0]["register_goes"], steps[0]["register_can_go"]), (False, True))
        stayed, now = self.at(MON, self.am), self.at(TUE, self.tue)
        self.assertEqual((stayed["register"], stayed["title"], stayed["loads"]), ([self.ruby], None, {}),
                         "no plan there now, so no metres are counted for it")
        self.assertEqual((now["title"], now["register"], now["status"]), ("A", [], "active"))

    def test_a_plan_arriving_at_a_register_gives_everyone_their_group_and_metres(self):
        a = self.write(MON, self.am, "A")
        shell = self.http.post("/sessions/calendar/start", headers=self.h, json={"date": MON, "pool_slot_id": self.pm}).json()["id"]
        self.register(shell, {self.ruby: None, self.leo: None})
        steps = self.send(self.move(a, MON, self.pm))
        self.assertIn("keeps its own register", " ".join(steps[0]["warnings"]))
        now = self.at(MON, self.pm)
        self.assertEqual((now["title"], now["status"], now["done"]), ("A", "completed", {self.ruby: 1, self.leo: 2}))
        self.assertEqual(now["loads"], {self.ruby: (MON, now["volumes"][1]), self.leo: (MON, now["volumes"][2])})

    def test_when_both_sessions_have_a_register_each_keeps_its_own(self):
        a, b = self.write(MON, self.am, "A"), self.write(MON, self.pm, "B")
        self.register(a, {self.ruby: 1})
        self.register(b, {self.leo: 2})
        steps = self.send(self.move(a, MON, self.pm))
        self.assertFalse(steps[0]["register_can_go"])
        am, pm = self.at(MON, self.am), self.at(MON, self.pm)
        self.assertEqual((am["title"], am["register"], pm["title"], pm["register"]), ("B", [self.ruby], "A", [self.leo]))
        self.assertEqual((list(am["loads"]), list(pm["loads"])), ([self.ruby], [self.leo]))

    def test_two_registers_for_the_same_swimmers_can_change_places(self):
        a, b = self.write(MON, self.am, "A"), self.write(MON, self.pm, "B")
        self.register(a, {self.ruby: 1, self.leo: 2})
        self.register(b, {self.ruby: 1})
        self.send(self.move(a, MON, self.pm), self.move(b, MON, self.am))
        am, pm = self.at(MON, self.am), self.at(MON, self.pm)
        self.assertEqual((am["title"], am["register"], pm["title"], pm["register"]),
                         ("B", [self.ruby], "A", [self.ruby, self.leo]))
        self.assertEqual((len(am["loads"]), len(pm["loads"])), (1, 2))

    def test_an_extra_session_marks_its_swimmers_in_where_it_goes(self):
        a = self.write(MON, self.am, "Extra")
        self.http.put(f"/session-builder/sessions/{a}/audience", headers=self.h,
                      json={"kind": "swimmer", "label": "Ruby", "swimmer_ids": [self.ruby]})
        steps = self.send(self.move(a, TUE, self.tue))
        self.assertEqual(steps[0]["happened"], "", "picks marked in by the app are part of the plan")
        self.assertIsNone(self.at(MON, self.am))
        self.assertEqual(self.at(TUE, self.tue)["register"], [self.ruby])
        with SessionLocal() as db:
            s = db.query(models.Session).one()
            self.assertEqual((s.extra_session, s.audience["swimmer_ids"]), (True, [self.ruby]))

    def test_a_hidden_session_comes_back_and_someone_elses_session_stays_theirs(self):
        a = self.write(MON, self.am, "A")
        self.http.post("/sessions/calendar/dismiss", headers=self.h, json={"date": MON, "pool_slot_id": self.pm})
        with SessionLocal() as db:
            s = db.get(models.Session, a)
            s.taken_by_other, s.taken_by = True, "Sam"
            db.commit()
        self.send(self.move(a, MON, self.pm))
        self.assertEqual(self.at(MON, self.pm)["status"], "active")
        with SessionLocal() as db:
            rows = {s.pool_slot_id: s.taken_by for s in db.query(models.Session)}
        self.assertEqual(rows, {self.am: "Sam", self.pm: None})


if __name__ == "__main__":
    unittest.main()
