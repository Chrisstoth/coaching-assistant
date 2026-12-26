"""Reading a register that was taken on Club Organiser: who was there, as our swimmers, and
nothing changed on either side. Everything here is invented."""
import unittest
from datetime import date, datetime, timedelta, timezone

from backend import models
from backend.services import club_organiser_connection as connection
from backend.services import club_organiser_import as importer
from backend.tests import no_network
from backend.tests import test_club_organiser_send as base


def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()


class ImportTests(unittest.TestCase):
    """The same made-up squad as the send tests: Ann 101, Bea 102, Cal 103, Dee 100, Eli 203; Fay unpaired."""
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=base.engine)

    setUp = base.SendTests.setUp
    tearDown = base.SendTests.tearDown

    def read(self):
        return importer.read_register(self.db, self.session, site_factory=self.factory, today=base.TODAY)

    def problem(self):
        with self.assertRaises(importer.ImportProblem) as caught:
            self.read()
        return caught.exception

    def ids(self, *names):
        return sorted(self.sw[n].id for n in names)

    def test_who_was_there_across_both_pages_and_nothing_is_changed(self):
        self.fake.ticked = {101, 203, 105}
        got = self.read()
        self.assertEqual(sorted(got["present"]), self.ids("Ann", "Eli"))
        self.assertEqual(sorted(got["absent"]), self.ids("Bea", "Cal", "Dee"))
        self.assertEqual(got["unknown"], ["Test Swimmer 105"])          # ticked there, paired with nobody here
        self.assertNotIn(self.sw["Fay"].id, got["present"] + got["absent"])
        self.assertEqual(self.fake.toggles, [])
        here = {e.swimmer_id: e.attended for e in self.db.query(models.SessionEntry)}
        self.assertTrue(here[self.sw["Bea"].id])                         # ours is untouched until the coach saves

    def test_a_refused_password_is_never_tried_again(self):
        self.fake.flags["reject_login"] = True
        self.assertEqual(self.problem().status, importer.NEEDS_SIGN_IN)
        self.assertEqual(connection.status(self.db)["status"], "refused")
        seen = self.fake.requests_seen
        self.problem()
        self.assertEqual(self.fake.requests_seen, seen)

    def test_passing_trouble_is_not_mistaken_for_a_refusal(self):
        self.fake.flags["down"] = True
        self.assertEqual(self.problem().status, 502)
        self.assertEqual(connection.status(self.db)["status"], "ok")

    def test_what_cannot_be_read_says_why_without_touching_the_site(self):
        seen = self.fake.requests_seen
        self.session.date = date(2026, 12, 31)
        self.assertIn("hasn't happened", str(self.problem()))
        self.session.date = date(2026, 12, 24)
        self.session.pool_slot_id = None
        self.assertIn("paired", str(self.problem()))
        self.db.rollback()
        connection.disconnect(self.db)
        problem = self.problem()
        self.assertEqual((problem.status, "not signed in" in str(problem)), (importer.NEEDS_SIGN_IN, True))
        self.assertEqual(self.fake.requests_seen, seen)

    def test_a_day_club_organiser_does_not_list(self):
        self.session.date = date(2026, 1, 1)
        self.assertIn("doesn't list", str(self.problem()))

    def test_it_waits_while_our_own_save_is_going_there(self):
        row = models.ClubOrganiserSend(session_id=self.session.id, status="sending", updated_at=datetime.now(timezone.utc))
        self.db.add(row)
        self.db.commit()
        self.assertIn("still being sent", str(self.problem()))
        row.updated_at = datetime.now(timezone.utc) - timedelta(minutes=30)      # stalled: don't block for ever
        self.db.commit()
        self.read()
