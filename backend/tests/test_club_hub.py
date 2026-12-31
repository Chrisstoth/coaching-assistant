"""Pairing the swimmers here with the club hub's list: Tiref first, then name and
date of birth, nothing paired until confirmed, pairs follow a temporary ID when
the hub swaps it for a Tiref, and nothing is sent without the key.

Every name here is invented.
"""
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
from backend.tests import no_network, reset_database  # noqa: E402


def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()


def hub(*rows):
    return [{"id": i, "name": n, "dob": d, "squad": "Zeta", "status": "active"} for i, n, d in rows]


def here(*rows):
    return [{"id": i, "name": n, "dob": d, "tiref": t} for i, n, d, t in rows]


class MatchingTests(unittest.TestCase):
    def confidences(self, suggestions):
        return sorted((s["swimmer_id"], s["hub_id"], s["confidence"]) for s in suggestions)

    def test_tiref_wins_over_a_different_name(self):
        suggestions, unmatched = club_hub.match(
            hub(("1234567", "Anna Brooks-Quill", "2012-03-04")),
            here((10, "Anna Brooks", date(2012, 3, 4), "1234567")),
        )
        self.assertEqual(self.confidences(suggestions), [(10, "1234567", "same Tiref")])
        self.assertEqual(unmatched, [])

    def test_name_and_date_of_birth(self):
        suggestions, _ = club_hub.match(
            hub(("111", "ZED QUILL", "2011-01-02"), ("T0001", "Pia Marlowe", None), ("222", "Remy Dove", "2010-05-05")),
            here((1, "Zed  Quill", date(2011, 1, 2), None), (2, "Pia Marlowe", None, None),
                 (3, "Remy Dove", date(2010, 5, 6), None)),
        )
        self.assertEqual(self.confidences(suggestions), [
            (1, "111", "same name and date of birth"),
            (2, "T0001", "same name"),
            (3, "222", "same name, different date of birth"),
        ])
        ticked = {s["swimmer_id"] for s in suggestions if s["confidence"] in club_hub.TICKED}
        self.assertEqual(ticked, {1, 2})

    def test_close_name_uses_the_date_of_birth_to_choose(self):
        suggestions, unmatched = club_hub.match(
            hub(("301", "Ottilie Jane Vance", "2013-07-07"), ("302", "Ottilie Joan Vance", "2014-01-01")),
            here((5, "Ottilie Vance", date(2013, 7, 7), None)),
        )
        self.assertEqual(self.confidences(suggestions), [(5, "301", "close name, same date of birth")])
        self.assertEqual(unmatched, [])

    def test_a_shared_name_is_never_suggested(self):
        suggestions, unmatched = club_hub.match(
            hub(("401", "Sam Reed", "2012-01-01"), ("402", "Sam Reed", "2013-01-01")),
            here((7, "Sam Reed", None, None)),
        )
        self.assertEqual(suggestions, [])
        self.assertEqual(unmatched, [{"swimmer_id": 7, "swimmer_name": "Sam Reed"}])


class StoredLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.anna = models.Swimmer(name="Anna Brooks", dob=date(2012, 3, 4), squad="Zeta")
        self.zed = models.Swimmer(name="Zed Quill", squad="Zeta", swimrankings_id="7654321")
        self.db.add_all([self.anna, self.zed])
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_suggest_save_and_follow_a_new_tiref(self):
        result = club_hub.suggest(self.db, {
            "swimmers": hub(("T0003", "Anna Brooks", "2012-03-04"), ("7654321", "Zed Quill", None),
                            ("555", "Someone Else", None)),
            "id_changes": {},
        })
        self.assertEqual({(s["swimmer_name"], s["confidence"]) for s in result["suggestions"]},
                         {("Anna Brooks", "same name and date of birth"), ("Zed Quill", "same Tiref")})
        self.assertEqual([h["id"] for h in result["free_hub"]], ["555"])
        saved = club_hub.save_links(self.db, [
            {"swimmer_id": s["swimmer_id"], "hub_id": s["hub_id"], "hub_name": s["hub_name"]} for s in result["suggestions"]
        ])
        self.assertEqual(saved, 2)

        # The hub gave Anna her Tiref: the pair follows, and she is not suggested again.
        result = club_hub.suggest(self.db, {
            "swimmers": hub(("1111111", "Anna Brooks", "2012-03-04"), ("7654321", "Zed Quill", None)),
            "id_changes": {"T0003": "1111111"},
        })
        link = self.db.query(models.ClubHubLink).filter_by(swimmer_id=self.anna.id).one()
        self.assertEqual(link.hub_id, "1111111")
        self.assertEqual(result["suggestions"], [])
        self.assertTrue(all(l["in_hub"] for l in result["links"]))

    def test_one_pair_per_swimmer_and_per_hub_id(self):
        with self.assertRaises(club_hub.LinkError):
            club_hub.save_links(self.db, [{"swimmer_id": self.anna.id, "hub_id": "12"},
                                          {"swimmer_id": self.zed.id, "hub_id": "12"}])
        with self.assertRaises(club_hub.LinkError):
            club_hub.save_links(self.db, [{"swimmer_id": self.anna.id, "hub_id": "not-an-id"}])
        club_hub.save_links(self.db, [{"swimmer_id": self.anna.id, "hub_id": "12"}])
        club_hub.save_links(self.db, [{"swimmer_id": self.zed.id, "hub_id": "12"}])   # moves the ID to Zed
        self.assertEqual([(l.swimmer_id, l.hub_id) for l in self.db.query(models.ClubHubLink).all()], [(self.zed.id, "12")])
        self.assertTrue(club_hub.unlink(self.db, self.zed.id))
        self.assertFalse(club_hub.unlink(self.db, self.zed.id))


class PairedSquad(unittest.TestCase):
    """Three swimmers paired with the hub, one not."""

    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.anna = models.Swimmer(name="Anna Brooks", squad="Zeta", status="injury")
        self.zed = models.Swimmer(name="Zed Quill", squad="Zeta", status="sabbatical", dob=date(2011, 1, 2))
        self.pia = models.Swimmer(name="Pia Marlowe", squad="Zeta")
        self.free = models.Swimmer(name="Not Paired", squad="Zeta")
        self.db.add_all([self.anna, self.zed, self.pia, self.free])
        self.db.commit()
        club_hub.save_links(self.db, [{"swimmer_id": self.anna.id, "hub_id": "101"},
                                      {"swimmer_id": self.zed.id, "hub_id": "T0002"},
                                      {"swimmer_id": self.pia.id, "hub_id": "103"}])

    def tearDown(self):
        self.db.close()

    def hub(self):
        return {"swimmers": [
            {"id": "101", "name": "Anna  Brooks-Vale", "dob": "2012-03-04", "gender": "F", "squad": "Eta", "status": "active"},
            {"id": "1234567", "name": "Zed Quill", "dob": None, "gender": "M", "squad": "Zeta", "status": "active"},
            {"id": "103", "name": "Pia Marlowe", "dob": "2013-02-02", "gender": "F", "squad": "Zeta", "status": "left"},
            {"id": "104", "name": "Not Paired", "dob": "2010-01-01", "gender": "F", "squad": "Eta", "status": "paused"},
        ], "id_changes": {"T0002": "1234567"}}


class BringInTests(PairedSquad):
    def test_the_hub_s_details_come_in_and_each_change_is_recorded(self):
        result = club_hub.bring_in(self.db, self.hub())
        for s in (self.anna, self.zed, self.pia, self.free):
            self.db.refresh(s)
        self.assertEqual((self.anna.name, self.anna.dob, self.anna.gender, self.anna.squad, self.anna.status),
                         ("Anna Brooks-Vale", date(2012, 3, 4), "F", "Eta", "injury"))   # the injury is the coach's
        self.assertEqual(self.zed.status, "active")            # back from the pause
        self.assertEqual(self.zed.dob, date(2011, 1, 2))      # the hub has none: kept
        self.assertFalse(self.pia.active)                      # left
        self.assertEqual((self.free.squad, self.free.status), ("Zeta", "active"))   # not paired: untouched
        fields = {(c["swimmer_id"], c["field"]) for c in result["changed"]}
        self.assertIn((self.anna.id, "squad"), fields)
        self.assertIn((self.pia.id, "active"), fields)
        self.assertEqual(len(club_hub.recent_changes(self.db)), len(result["changed"]))
        self.assertEqual(club_hub.bring_in(self.db, self.hub())["changed"], [], "a second read changes nothing")

    def test_paused_in_the_hub_is_a_sabbatical_here(self):
        hub = self.hub()
        hub["swimmers"][0]["status"] = "paused"
        club_hub.bring_in(self.db, hub)
        self.db.refresh(self.anna)
        self.assertEqual(self.anna.status, "sabbatical")
        self.assertTrue(self.anna.active)

    def test_edits_here_go_to_the_hub_first_and_squad_and_pause_stay_there(self):
        from fastapi import HTTPException
        from backend.routers import swimmers as swimmer_routes

        sent = []
        with mock.patch.object(club_hub, "_request", side_effect=lambda m, p, b=None: sent.append((p, b)) or {"ok": True, "changed": ["name"]}):
            out = swimmer_routes.update_swimmer(self.pia.id, swimmer_routes.SwimmerUpdate(name="Pia Marlowe-Quent", profile_notes="x"), self.db)
        self.assertEqual(sent, [("/api/app/swimmer-edit", {"id": "103", "name": "Pia Marlowe-Quent"})])
        self.assertEqual(out["name"], "Pia Marlowe-Quent")
        self.assertEqual(out["club_hub"]["url"], f"{club_hub.HUB_URL}/#swimmer/103?from=squads")

        with mock.patch.object(club_hub, "_request", side_effect=club_hub.HubError("Enter a name.", 400)):
            with self.assertRaises(HTTPException) as caught:
                swimmer_routes.update_swimmer(self.pia.id, swimmer_routes.SwimmerUpdate(name="Somebody Else"), self.db)
        self.assertEqual(caught.exception.status_code, 400)
        self.db.refresh(self.pia)
        self.assertEqual(self.pia.name, "Pia Marlowe-Quent", "the hub said no, so nothing changed here")

        for change in ({"squad": "Eta"}, {"status": "sabbatical"}, {"active": False}):
            with self.assertRaises(HTTPException) as caught:
                swimmer_routes.update_swimmer(self.pia.id, swimmer_routes.SwimmerUpdate(**change), self.db)
            self.assertEqual(caught.exception.status_code, 409)
        with mock.patch.object(club_hub, "_request") as request:
            swimmer_routes.update_swimmer(self.pia.id, swimmer_routes.SwimmerUpdate(status="injury"), self.db)
            swimmer_routes.update_swimmer(self.free.id, swimmer_routes.SwimmerUpdate(squad="Eta", name="Changed Here"), self.db)
            request.assert_not_called()


class CheckTests(PairedSquad):
    """Opening the register or the swimmers reads the hub, but not again moments later, and never gets in the way."""

    def test_check_reads_once_then_waits(self):
        club_hub._last["read_clock"] = None
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), \
                mock.patch.object(club_hub, "read_swimmers", return_value=self.hub()) as read:
            first = club_hub.check(self.db)
            second = club_hub.check(self.db)
        self.assertTrue(first["checked"])
        self.assertGreater(first["changed"], 0)
        self.assertFalse(second["checked"])
        self.assertEqual(read.call_count, 1)

    def test_check_is_quiet_when_the_hub_cannot_be_read_or_is_not_set_up(self):
        club_hub._last["read_clock"] = None
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), \
                mock.patch.object(club_hub, "read_swimmers", side_effect=club_hub.HubError("Could not reach the club hub.", 502)):
            result = club_hub.check(self.db)
        self.assertEqual((result["checked"], result["error"]), (False, "Could not reach the club hub."))
        club_hub._last["read_clock"] = None
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}), \
                mock.patch.object(club_hub, "read_swimmers") as read:
            self.assertFalse(club_hub.check(self.db)["checked"])
            read.assert_not_called()

    def test_nothing_paired_means_no_read(self):
        self.db.query(models.ClubHubLink).delete()
        self.db.commit()
        club_hub._last["read_clock"] = None
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), mock.patch.object(club_hub, "read_swimmers") as read:
            self.assertFalse(club_hub.check(self.db)["checked"])
            read.assert_not_called()


class KeyTests(unittest.TestCase):
    def test_nothing_is_sent_without_the_key(self):
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}):
            self.assertFalse(club_hub.configured())
            with mock.patch("httpx.Client") as client:
                with self.assertRaises(club_hub.HubError) as caught:
                    club_hub.read_swimmers()
                client.assert_not_called()
        self.assertEqual(caught.exception.status, 503)

    def test_the_hub_s_own_name_for_the_key_works_here_too(self):
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": "k" * 40}):
            self.assertTrue(club_hub.configured())

    def test_a_short_key_does_not_count(self):
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "short"}):
            self.assertFalse(club_hub.configured())


if __name__ == "__main__":
    unittest.main()
