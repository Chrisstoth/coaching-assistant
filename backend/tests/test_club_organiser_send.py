"""A saved register going to Club Organiser: only the boxes that differ are changed, the sheet
is read back to confirm, and a refused password is never tried again.

Everything here is invented: the swimmers, the site, the password."""
import os
import unittest
from datetime import date

import httpx

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend.database import SessionLocal, engine  # noqa: E402
from backend import models  # noqa: E402
from backend.services import club_organiser_connection as connection  # noqa: E402
from backend.services import club_organiser_send as sender  # noqa: E402
from backend.services import ai_operations  # noqa: E402
from backend.services.club_organiser_ticks import Site  # noqa: E402
from backend.tests import no_network, reset_database  # noqa: E402
from backend.tests.test_club_organiser import PASSWORD  # noqa: E402
from backend.tests.test_club_organiser_ticks import TickingSite  # noqa: E402

TODAY = date(2026, 12, 25)

def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()



class SendSite(TickingSite):
    def __init__(self, **flags):
        super().__init__(**flags)
        self.refuse_users = set(flags.get("refuse_users", ()))
        self.requests_seen = 0

    def __call__(self, request):
        self.requests_seen += 1
        if self.flags.get("down"):
            raise httpx.ConnectTimeout("slow")
        if self.flags.get("reject_login") and request.url.path == "/login.php" and request.method == "POST":
            return httpx.Response(200, text='<form><input type="password" name="password"></form> Wrong password')
        if request.url.path == "/sections/attendanceshow2.php" and request.method == "POST":
            from urllib.parse import parse_qs
            if int(parse_qs(request.content.decode())["user"][0]) in self.refuse_users:
                return httpx.Response(200, json={"ok": False})
        return super().__call__(request)


class SendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.fake = SendSite()
        self.pool = models.PoolSlot(day_of_week=3, time="05:30", label="Thursday AM", active=True)
        self.db.add(self.pool)
        self.db.flush()
        self.db.add(models.ClubOrganiserSlot(pool_slot_id=self.pool.id, co_slot_id="5805"))
        names = ["Ann", "Bea", "Cal", "Dee", "Eli", "Fay"]
        self.sw = {n: models.Swimmer(name=f"{n} Testington", active=True) for n in names}
        self.db.add_all(self.sw.values())
        self.db.flush()
        for name, number in [("Ann", "101"), ("Bea", "102"), ("Cal", "103"), ("Dee", "100"), ("Eli", "203")]:
            self.db.add(models.ClubOrganiserLink(swimmer_id=self.sw[name].id, co_user_id=number, co_name=name))
        self.session = models.Session(date=date(2026, 12, 24), title="Thu AM", pool_slot_id=self.pool.id)
        self.db.add(self.session)
        self.db.flush()
        # Ann, Bea, Eli were there; Cal was not (and is unticked); Dee was not but IS ticked on the site; Fay was there, unpaired
        for name, attended in [("Ann", True), ("Bea", True), ("Cal", False), ("Dee", False), ("Eli", True), ("Fay", True)]:
            self.db.add(models.SessionEntry(session_id=self.session.id, swimmer_id=self.sw[name].id, attended=attended))
        self.db.commit()
        self.factory = lambda u, p, c, s: Site(u, p, c, s, transport=httpx.MockTransport(self.fake), base_url="https://example.test")
        connection.connect(self.db, "COACH", PASSWORD, "13", "07", site_factory=self.factory)

    def tearDown(self):
        self.db.close()

    def send(self, **kw):
        return sender.run_send(self.db, self.session.id, site_factory=self.factory, today=TODAY, **kw)

    def record(self):
        self.db.expire_all()
        return self.db.query(models.ClubOrganiserSend).filter_by(session_id=self.session.id).one()

    def test_only_the_boxes_that_differ_are_changed_and_it_is_confirmed(self):
        self.send()
        rec = self.record()
        self.assertEqual(rec.status, "sent", rec.message)
        self.assertEqual(self.fake.ticked, {101, 102, 203})            # Dee unticked; Ann, Bea, Eli ticked
        self.assertEqual(sorted(self.fake.toggles), [100, 101, 102, 203])   # Cal was already right: not touched
        self.assertEqual((rec.detail["ticked"], rec.detail["unticked"], rec.detail["already_right"]), (3, 1, 1))
        self.assertEqual(rec.detail["unpaired"], [self.sw["Fay"].id])   # listed, not silently dropped
        self.assertIn("1 not paired", rec.message)

    def test_sending_again_changes_nothing(self):
        self.send()
        before = list(self.fake.toggles)
        self.send()
        self.assertEqual(self.fake.toggles, before)
        self.assertEqual(self.record().status, "sent")
        self.assertEqual(self.record().detail["already_right"], 5)

    def test_one_swimmer_that_cannot_be_ticked_does_not_stop_the_rest(self):
        self.fake.refuse_users = {102}
        self.send()
        rec = self.record()
        self.assertEqual(rec.status, "partial")
        self.assertEqual(rec.detail["failed"], [{"swimmer_id": self.sw["Bea"].id, "reason": "Club Organiser refused the tick"}])
        self.assertEqual(self.fake.ticked, {101, 203})

    def test_a_refused_password_stops_everything_and_is_never_tried_again(self):
        self.fake.flags["reject_login"] = True
        self.send()
        self.assertEqual(self.record().status, "needs_login")
        self.assertEqual(connection.status(self.db)["status"], "refused")
        seen = self.fake.requests_seen
        self.send()                                                      # a later save must not touch the site
        self.assertEqual(self.fake.requests_seen, seen)
        self.assertEqual(self.record().status, "needs_login")
        self.assertEqual(self.fake.toggles, [])

    def test_a_future_session_is_skipped_without_touching_the_site(self):
        self.session.date = date(2026, 12, 31)
        self.db.commit()
        seen = self.fake.requests_seen
        self.send()
        self.assertEqual(self.record().status, "skipped")
        self.assertIn("not happened yet", self.record().message)
        self.assertEqual(self.fake.requests_seen, seen)

    def test_a_session_whose_slot_is_not_paired_is_skipped(self):
        self.db.query(models.ClubOrganiserSlot).delete()
        self.db.commit()
        self.send()
        self.assertEqual(self.record().status, "skipped")
        self.assertIn("not one of the timetable sessions", self.record().message)

    def test_a_session_club_organiser_does_not_list_is_skipped(self):
        self.session.date = date(2026, 12, 17)    # not in the made-up site's list
        self.db.commit()
        self.send()
        self.assertEqual(self.record().status, "skipped")
        self.assertEqual(self.fake.toggles, [])

    def test_a_site_that_is_down_is_retried(self):
        self.fake.flags["down"] = True
        with self.assertRaises(sender.SendRetry):
            self.send()
        self.assertEqual(self.record().status, "sending")                # the queue will try again
        self.assertEqual(connection.status(self.db)["status"], "ok")     # a timeout is not a bad password

    def operation(self, attempts):
        return models.AIOperation(operation_type=sender.OPERATION_TYPE, title="x", entity_id=self.session.id,
                                  attempts=attempts, max_attempts=3, payload={})

    def test_a_retry_is_asked_for_until_the_last_attempt_then_it_is_recorded_as_failed(self):
        self.fake.flags["down"] = True
        with self.assertRaises(sender.SendRetry):
            sender.run_operation(self.operation(1), self.db, site_factory=self.factory)
        message = sender.run_operation(self.operation(3), self.db, site_factory=self.factory)
        self.assertEqual(self.record().status, "failed")
        self.assertIn("Could not send", message)

    def test_a_wrong_password_is_not_mistaken_for_a_signed_in_one_just_because_the_home_page_is_public(self):
        self.fake.flags["reject_login"] = True
        site = self.factory("COACH", "wrong", "13", "07")
        with self.assertRaises(sender.StepFailed) as caught:
            site.sign_in()
        self.assertEqual(caught.exception.kind, "credentials")


class ConnectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.fake = SendSite()
        self.factory = lambda u, p, c, s: Site(u, p, c, s, transport=httpx.MockTransport(self.fake), base_url="https://example.test")

    def tearDown(self):
        self.db.close()

    def test_the_password_is_only_kept_once_a_sign_in_with_it_works(self):
        with self.assertRaises(connection.ConnectionError_):
            connection.connect(self.db, "COACH", "wrong", "13", "07", site_factory=self.factory)
        self.assertEqual(connection.status(self.db), {"connected": False})
        connection.connect(self.db, "COACH", PASSWORD, "13", "07", site_factory=self.factory)
        self.assertTrue(connection.status(self.db)["connected"])

    def test_the_password_is_encrypted_and_never_in_the_status(self):
        connection.connect(self.db, "COACH", PASSWORD, "13", "07", site_factory=self.factory)
        stored = self.db.query(models.ClubOrganiserConnection).one().password_encrypted
        self.assertNotIn(PASSWORD, stored)
        self.assertNotIn(PASSWORD, repr(connection.status(self.db)))
        self.assertEqual(connection.credentials(self.db)["password"], PASSWORD)

    def test_a_stored_password_that_cannot_be_read_is_treated_as_not_connected(self):
        connection.connect(self.db, "COACH", PASSWORD, "13", "07", site_factory=self.factory)
        row = self.db.query(models.ClubOrganiserConnection).one()
        row.password_encrypted = "not-a-real-token"
        self.db.commit()
        self.assertIsNone(connection.credentials(self.db))

    def test_reconnecting_replaces_and_clears_a_refusal(self):
        connection.connect(self.db, "COACH", PASSWORD, "13", "07", site_factory=self.factory)
        connection.mark_refused(self.db)
        self.assertEqual(connection.status(self.db)["status"], "refused")
        connection.connect(self.db, "COACH", PASSWORD, "13", "07", site_factory=self.factory)
        self.assertEqual(connection.status(self.db)["status"], "ok")
        self.assertEqual(self.db.query(models.ClubOrganiserConnection).count(), 1)

    def test_disconnect_forgets_everything(self):
        connection.connect(self.db, "COACH", PASSWORD, "13", "07", site_factory=self.factory)
        self.assertTrue(connection.disconnect(self.db))
        self.assertIsNone(connection.credentials(self.db))


class QueueingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.session = models.Session(date=date(2026, 12, 24), title="Thu AM")
        self.db.add(self.session)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def queue(self, revision="r1"):
        return sender.queue_for_register(self.db, self.session, revision, enqueue=ai_operations.enqueue_operation)

    def connect(self, status="ok"):
        self.db.add(models.ClubOrganiserConnection(username="COACH", password_encrypted=connection.encrypt("x"), status=status))
        self.db.commit()

    def test_not_connected_means_nothing_is_queued_and_nothing_is_said(self):
        self.assertIsNone(self.queue())
        self.assertEqual(self.db.query(models.AIOperation).count(), 0)

    def test_connected_queues_one_send_per_register_revision(self):
        self.connect()
        self.assertEqual(self.queue()["status"], "queued")
        self.queue()                                                       # the same revision again
        self.assertEqual(self.db.query(models.AIOperation).filter_by(operation_type=sender.OPERATION_TYPE).count(), 1)
        self.queue("r2")                                                   # a re-saved register
        self.assertEqual(self.db.query(models.AIOperation).filter_by(operation_type=sender.OPERATION_TYPE).count(), 2)

    def test_a_refused_login_queues_nothing(self):
        self.connect("refused")
        self.assertEqual(self.queue()["status"], "needs_login")
        self.assertEqual(self.db.query(models.AIOperation).count(), 0)

    def test_a_future_session_queues_nothing(self):
        self.connect()
        self.session.date = date(2099, 1, 1)
        self.db.commit()
        self.assertEqual(self.queue()["status"], "skipped")
        self.assertEqual(self.db.query(models.AIOperation).count(), 0)


class RegisterSaveTests(unittest.TestCase):
    """Saving a register through the real route queues the send, and never fails because of it."""

    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        import time as _time
        import jwt
        from fastapi.testclient import TestClient
        from backend.main import app
        self.client = TestClient(app)
        self.headers = {"Authorization": "Bearer " + jwt.encode(
            {"iat": int(_time.time()), "exp": int(_time.time()) + 600}, os.environ["SECRET_KEY"], algorithm="HS256")}
        self.db = SessionLocal()
        self.swimmer = models.Swimmer(name="Ann Testington", active=True)
        self.session = models.Session(date=date(2026, 12, 24), title="Thu AM")
        self.db.add_all([self.swimmer, self.session])
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def save(self):
        return self.client.put(f"/sessions/{self.session.id}/register", headers=self.headers, json={
            "entries": [{"swimmer_id": self.swimmer.id, "attended": True}], "run_ai": False, "revision": "rev-1"})

    def test_not_connected_the_register_saves_and_says_nothing_about_club_organiser(self):
        body = self.save().json()
        self.assertTrue(body["saved"])
        self.assertIsNone(body["club_organiser"])

    def test_connected_the_register_saves_and_the_send_is_queued(self):
        self.db.add(models.ClubOrganiserConnection(username="COACH", password_encrypted=connection.encrypt("x"), status="ok"))
        self.db.commit()
        response = self.save()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["club_organiser"]["status"], "queued")
        self.assertEqual(self.db.query(models.AIOperation).filter_by(operation_type=sender.OPERATION_TYPE).count(), 1)

    def test_a_problem_queueing_the_send_never_loses_the_register(self):
        from unittest.mock import patch
        self.db.add(models.ClubOrganiserConnection(username="COACH", password_encrypted=connection.encrypt("x"), status="ok"))
        self.db.commit()
        with patch.object(sender, "queue_for_register", side_effect=RuntimeError("boom")):
            response = self.save()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["saved"])
        self.assertIsNone(response.json()["club_organiser"])
        self.db.expire_all()
        self.assertTrue(self.db.query(models.SessionEntry).filter_by(session_id=self.session.id).one().attended)


if __name__ == "__main__":
    unittest.main()
