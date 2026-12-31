"""Registers kept in step with the club hub: a register saved here goes to the hub (which sends it to Club
Organiser), and a register changed in the hub or on Club Organiser comes back, workloads and all.

Everything here is invented: the swimmers, the hub, the key. No network: the hub is a fake."""
import os
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend.database import SessionLocal, engine  # noqa: E402
from backend import models  # noqa: E402
from backend.services import club_hub  # noqa: E402
from backend.services import club_hub_registers as regs  # noqa: E402
from backend.services import club_organiser_connection as connection  # noqa: E402
from backend.services import club_organiser_send as co_send  # noqa: E402
from backend.services.club_hub import HubError  # noqa: E402
from backend.tests import no_network, reset_database  # noqa: E402

TODAY = date(2026, 12, 31)
KEY = "k" * 40


def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()


class FakeHub:
    """Answers like the hub's /api/app/register and /api/app/registers."""

    def __init__(self):
        self.calls = []
        self.changes = []          # what GET /api/app/registers gives, oldest first
        self.answer = None         # what POST /api/app/register gives
        self.fail = None

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.fail:
            raise self.fail
        if method == "POST":
            return self.answer or {"ok": True, "session": "s1", "date": body["date"], "revision": 9,
                                   "origin": "coaching-assistant", "present": body["present"], "absent": body["absent"],
                                   "club_organiser": {"status": "queued", "message": "Waiting to send to Club Organiser.", "local": []}}
        since = int(path.split("since=")[1])
        newer = [c for c in self.changes if c["revision"] > since]
        return {"ok": True, "registers": newer, "latest": max([c["revision"] for c in self.changes] + [0]), "more": False}


def change(revision, origin, present, absent, *, day="2026-12-30", start="17:00", squads=("Blue Hats",), co=None):
    return {"session": "s1", "date": day, "start": start, "end": "18:00", "squads": list(squads), "present": present,
            "absent": absent, "visitors": [], "revision": revision, "origin": origin, "changed_by": "A Coach",
            "club_organiser": co}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.patches = [mock.patch.object(club_hub, "_key", return_value=KEY),
                        mock.patch.object(regs, "_today", return_value=TODAY)]
        for p in self.patches:
            p.start()
        self.db = SessionLocal()
        self.hub = FakeHub()
        self.sw = {}
        for n, hub_id in [("Ann", "1001"), ("Bea", "1002"), ("Cal", "1003"), ("Dee", None)]:
            s = models.Swimmer(name=f"{n} Testington", active=True, squad="Blue Hats")
            self.db.add(s)
            self.db.flush()
            self.sw[n] = s
            if hub_id:
                self.db.add(models.ClubHubLink(swimmer_id=s.id, hub_id=hub_id, hub_name=s.name))
        self.session = models.Session(date=date(2026, 12, 30), squad="Blue Hats", start_time="17:05", title="Wed PM",
                                      status="completed")
        self.db.add(self.session)
        self.db.flush()
        self.group = models.SessionGroup(session_id=self.session.id, group_number=1, volume_breakdown={"aerobic": 2000},
                                         target_swimmer_ids=[])
        self.db.add(self.group)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        for p in self.patches:
            p.stop()

    def mark(self, **marks):
        for name, here in marks.items():
            self.db.add(models.SessionEntry(session_id=self.session.id, swimmer_id=self.sw[name].id, attended=here,
                                            group_done=1 if here else None))
        self.db.commit()

    def entry(self, name):
        self.db.expire_all()
        return self.db.query(models.SessionEntry).filter_by(session_id=self.session.id, swimmer_id=self.sw[name].id).first()

    def load(self, name):
        return self.db.query(models.SwimmerSessionLoad).filter_by(session_id=self.session.id, swimmer_id=self.sw[name].id).first()


class SavedHere(Base):
    def test_not_in_use_leaves_it_to_the_club_organiser_send(self):
        self.db.query(models.ClubHubLink).delete()
        self.db.commit()
        enqueue = mock.Mock()
        self.assertIsNone(regs.queue_for_register(self.db, self.session, "r1", enqueue=enqueue))
        enqueue.assert_not_called()

    def test_a_private_session_is_not_the_hub_s(self):
        self.sw["Dee"].private_swimmer = True
        self.mark(Dee=True)
        enqueue = mock.Mock()
        self.assertIsNone(regs.queue_for_register(self.db, self.session, "r1", enqueue=enqueue))
        enqueue.assert_not_called()
        self.mark(Ann=True)                 # a club swimmer on it too: the hub's register
        self.assertEqual(regs.queue_for_register(self.db, self.session, "r2", enqueue=enqueue)["status"], "queued")

    def test_queued_for_the_hub_not_club_organiser(self):
        enqueue = mock.Mock()
        out = regs.queue_for_register(self.db, self.session, "r1", enqueue=enqueue)
        self.assertEqual(out["status"], "queued")
        self.assertIn("club hub", out["message"])
        self.assertEqual(enqueue.call_args.kwargs["operation_type"], regs.OPERATION_TYPE)

    def test_sent_by_hub_id_with_squad_date_and_start(self):
        self.mark(Ann=True, Bea=False, Dee=True)
        message = regs.run_send(self.db, self.session.id, request=self.hub)
        method, path, body = self.hub.calls[0]
        self.assertEqual((method, path), ("POST", "/api/app/register"))
        self.assertEqual((body["date"], body["squad"], body["start"]), ("2026-12-30", "Blue Hats", "17:05"))
        self.assertEqual((body["present"], body["absent"]), (["1001"], ["1002"]))
        record = self.db.query(models.ClubOrganiserSend).filter_by(session_id=self.session.id).one()
        self.assertEqual(record.status, "queued")                  # the hub's send to Club Organiser, still to go
        self.assertIn("1 here is not paired", message)              # Dee has no hub pairing
        self.assertEqual(record.detail["unpaired"], [self.sw["Dee"].id])

    def test_hub_down_is_tried_again_and_a_refusal_is_not(self):
        self.mark(Ann=True)
        self.hub.fail = HubError("Could not reach the club hub.", 502)
        with self.assertRaises(co_send.SendRetry):
            regs.run_send(self.db, self.session.id, request=self.hub)
        self.hub.fail = HubError("The hub has no Blue Hats session at 17:05 on 2026-12-30.", 400)
        message = regs.run_send(self.db, self.session.id, request=self.hub)
        self.assertIn("did not take", message)
        self.assertEqual(self.db.query(models.ClubOrganiserSend).filter_by(session_id=self.session.id).one().status, "failed")

    def test_changed_in_the_hub_since_the_hub_keeps_its_own(self):
        self.mark(Ann=True, Bea=True)
        self.hub.answer = {**change(12, "hub", ["1001"], ["1002", "1003"]), "ok": True, "kept": "hub"}
        regs.run_send(self.db, self.session.id, request=self.hub)
        self.assertFalse(self.entry("Bea").attended)
        self.assertIsNone(self.load("Bea"))


class FromTheHub(Base):
    def test_a_correction_on_club_organiser_changes_marks_and_workloads(self):
        self.mark(Ann=True, Bea=False)
        self.db.add(models.SwimmerSessionLoad(swimmer_id=self.sw["Ann"].id, session_id=self.session.id,
                                              session_date=self.session.date, group_number=1, volume_breakdown={"aerobic": 2000}))
        self.db.commit()
        self.hub.changes = [change(5, "club-organiser-correction", ["1002"], ["1001"])]
        counts = regs.pull(self.db, request=self.hub)
        self.assertEqual(counts["applied"], 1)
        self.assertFalse(self.entry("Ann").attended)
        self.assertIsNone(self.load("Ann"))                         # Out now: no workload
        self.assertTrue(self.entry("Bea").attended)
        self.assertEqual(self.load("Bea").volume_breakdown, {"aerobic": 2000})   # the only group
        row = self.db.query(models.ClubHubRegister).one()
        self.assertEqual((row.revision, row.session_id), (5, self.session.id))
        self.assertIn("a correction on Club Organiser", row.note)

    def test_the_next_read_starts_after_the_last(self):
        self.hub.changes = [change(5, "hub", ["1001"], [])]
        regs.pull(self.db, request=self.hub)
        self.hub.changes.append(change(7, "hub", ["1001", "1003"], []))
        regs.pull(self.db, request=self.hub)
        self.assertEqual(self.hub.calls[-1][1], "/api/app/registers?since=5")
        self.assertTrue(self.entry("Cal").attended)

    def test_with_two_groups_and_nothing_to_go_by_no_workload_is_guessed(self):
        self.db.add(models.SessionGroup(session_id=self.session.id, group_number=2, volume_breakdown={"aerobic": 3000},
                                        target_swimmer_ids=[self.sw["Cal"].id]))
        self.db.commit()
        self.hub.changes = [change(5, "hub", ["1001", "1003"], [])]
        regs.pull(self.db, request=self.hub)
        self.assertTrue(self.entry("Ann").attended)
        self.assertIsNone(self.load("Ann"))
        self.assertEqual(self.load("Cal").group_number, 2)            # the group Cal was picked for
        self.assertIn("1 with no group", self.db.query(models.ClubHubRegister).one().note)

    def test_not_finished_here_no_workloads(self):
        self.session.status = "active"
        self.db.commit()
        self.hub.changes = [change(5, "hub", ["1001"], [])]
        regs.pull(self.db, request=self.hub)
        self.assertTrue(self.entry("Ann").attended)
        self.assertIsNone(self.load("Ann"))

    def test_our_own_register_coming_back_only_updates_the_send(self):
        self.mark(Ann=True)
        record = co_send._record(self.db, self.session.id)
        record.status, record.detail = "queued", {"via_hub": True}
        self.db.commit()
        self.hub.changes = [change(5, "coaching-assistant", [], ["1001"],
                                   co={"status": "partial", "message": "Sent to Club Organiser: 1 could not be sent.", "local": []})]
        counts = regs.pull(self.db, request=self.hub)
        self.assertEqual(counts["status"], 1)
        self.assertTrue(self.entry("Ann").attended)                  # never undone by an older copy of itself
        self.db.expire_all()
        self.assertEqual(self.db.query(models.ClubOrganiserSend).one().status, "partial")

    def test_while_a_send_is_waiting_the_marks_here_stay(self):
        self.mark(Ann=True)
        self.db.add(models.AIOperation(operation_type=regs.OPERATION_TYPE, title="x", entity_type="session",
                                       entity_id=self.session.id, status="queued", payload={}))
        self.db.commit()
        self.hub.changes = [change(5, "hub", [], ["1001"])]
        regs.pull(self.db, request=self.hub)
        self.assertTrue(self.entry("Ann").attended)

    def test_matching_by_squad_and_start(self):
        self.hub.changes = [change(5, "hub", ["1001"], [], start="19:00"),           # too far from 17:05
                            change(6, "hub", ["1002"], [], squads=("Red Hats",)),
                            change(7, "hub", ["1003"], [], squads=("Blue Hats 1",), start="16:50")]
        counts = regs.pull(self.db, request=self.hub)
        self.assertEqual(counts["no_session"], 2)
        self.assertIsNone(self.entry("Ann"))
        self.assertTrue(self.entry("Cal").attended)

    def test_a_session_moved_in_the_hub_is_found_at_its_usual_slot_first(self):
        # Moved in the hub from Wednesday 17:00 to Thursday 19:00. Here it is still on Wednesday, and Thursday 19:00 has
        # another Blue Hats session: the register belongs to Wednesday's.
        other = models.Session(date=date(2026, 12, 31), squad="Blue Hats", start_time="19:00", title="Thu", status="completed")
        self.db.add(other)
        self.db.commit()
        moved = {**change(5, "hub", ["1001"], [], day="2026-12-31", start="19:00"),
                 "usual_date": "2026-12-30", "usual_start": "17:00"}
        self.hub.changes = [moved]
        regs.pull(self.db, request=self.hub)
        self.assertTrue(self.entry("Ann").attended)
        self.assertIsNone(self.db.query(models.SessionEntry).filter_by(session_id=other.id).first())

    def test_a_moved_session_that_moved_here_too_is_found_where_it_is_held(self):
        self.session.date, self.session.start_time = date(2026, 12, 31), "19:00"
        self.db.commit()
        moved = {**change(5, "hub", ["1001"], [], day="2026-12-31", start="19:00"),
                 "usual_date": "2026-12-30", "usual_start": "17:00"}
        self.hub.changes = [moved]
        regs.pull(self.db, request=self.hub)
        self.assertTrue(self.entry("Ann").attended)

    def test_the_first_read_leaves_old_registers_alone(self):
        self.session.date = date(2026, 10, 1)
        self.db.commit()
        self.hub.changes = [change(5, "hub", ["1001"], [], day="2026-10-01")]
        counts = regs.pull(self.db, request=self.hub)
        self.assertEqual(counts["old"], 1)
        self.assertIsNone(self.entry("Ann"))


class Routes(Base):
    def setUp(self):
        super().setUp()
        import time as _time
        import jwt
        from fastapi.testclient import TestClient
        from backend.main import app
        self.client = TestClient(app)
        self.headers = {"Authorization": "Bearer " + jwt.encode(
            {"iat": int(_time.time()), "exp": int(_time.time()) + 600}, os.environ["SECRET_KEY"], algorithm="HS256")}

    def test_saving_a_register_goes_to_the_hub_even_with_a_club_organiser_login(self):
        self.db.add(models.ClubOrganiserConnection(username="COACH", password_encrypted=connection.encrypt("x"), status="ok"))
        self.db.commit()
        response = self.client.put(f"/sessions/{self.session.id}/register", headers=self.headers, json={
            "entries": [{"swimmer_id": self.sw["Ann"].id, "attended": True}], "run_ai": False, "revision": "rev-1"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("club hub", response.json()["club_organiser"]["message"])
        kinds = {o.operation_type for o in self.db.query(models.AIOperation).all()}
        self.assertIn(regs.OPERATION_TYPE, kinds)
        self.assertNotIn(co_send.OPERATION_TYPE, kinds)

    def test_the_register_does_not_read_club_organiser_by_itself(self):
        response = self.client.post(f"/club-organiser/register/{self.session.id}/read?auto=1", headers=self.headers)
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
