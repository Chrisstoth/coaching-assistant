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


class NewInTheHubTests(PairedSquad):
    """A new swimmer put in one of the coach's squads in the hub shows here, paired, without anyone typing them in."""

    def hub_with_new(self):
        hub = self.hub()
        hub["swimmers"] += [
            {"id": "2000001", "name": "Newly Joined", "dob": "2015-06-06", "gender": "M", "squad": "Zeta", "status": "active"},
            {"id": "T0009", "name": "Fresh Starter", "dob": None, "gender": "F", "squad": "Zeta", "status": "active"},
            {"id": "2000002", "name": "Other Squad", "dob": None, "gender": "F", "squad": "Eta", "status": "active"},
            {"id": "2000003", "name": "Paused Person", "dob": None, "gender": "F", "squad": "Zeta", "status": "paused"},
            {"id": "2000004", "name": "Not Paired", "dob": "2010-01-01", "gender": "F", "squad": "Zeta", "status": "active"},
        ]
        hub["swimmers"] = [h for h in hub["swimmers"] if h["id"] != "104"]
        return hub

    def test_new_swimmers_in_the_coach_s_squads_are_added_and_paired(self):
        self.db.add(models.PoolSlot(day_of_week=0, time="18:00", squad="Zeta", active=True))
        self.db.commit()
        result = club_hub.bring_in(self.db, self.hub_with_new())
        added = {c["swimmer_name"]: c["new"] for c in result["changed"] if c["field"] == "added"}
        self.assertEqual(added, {"Newly Joined": "Zeta", "Fresh Starter": "Zeta"})
        joined = self.db.query(models.Swimmer).filter_by(name="Newly Joined").one()
        self.assertEqual((joined.dob, joined.gender, joined.swimrankings_id, joined.active), (date(2015, 6, 6), "M", "2000001", True))
        self.assertEqual(club_hub.link_for(self.db, joined.id).hub_id, "2000001")
        fresh = self.db.query(models.Swimmer).filter_by(name="Fresh Starter").one()
        self.assertIsNone(fresh.swimrankings_id)       # a temporary ID is not a Tiref
        # Looks like a swimmer here who is not paired: left for the coach, not added twice.
        self.assertEqual([(p["hub_id"], p["like"]) for p in result["to_pair"]], [("2000004", "Not Paired")])
        self.assertEqual(self.db.query(models.Swimmer).filter_by(name="Not Paired").count(), 1)
        self.assertEqual(club_hub.bring_in(self.db, self.hub_with_new())["changed"], [], "added once only")

    def test_nothing_is_added_without_squads_here(self):
        result = club_hub.bring_in(self.db, self.hub_with_new())
        self.assertFalse([c for c in result["changed"] if c["field"] == "added"])

    def test_the_tiref_is_kept_once_the_hub_has_it(self):
        club_hub.bring_in(self.db, self.hub())
        self.db.refresh(self.zed)
        self.assertEqual(self.zed.swimrankings_id, "1234567")   # was T0002, swapped in the hub


class AddFromHereTests(PairedSquad):
    """A swimmer added in this app goes into the hub first, or is paired if they are already in the club."""

    def add(self, **fields):
        from backend.routers import swimmers as swimmer_routes
        body = {"name": "Brand Newjoiner", "dob": date(2015, 2, 2), "gender": "M", "squad": "Zeta", **fields}
        return swimmer_routes.create_swimmer(swimmer_routes.SwimmerCreate(**body), self.db)

    def test_a_new_swimmer_goes_to_the_hub_first(self):
        sent = []
        hub = self.hub()

        def request(method, path, body=None):
            sent.append((path, body))
            return {"ok": True, "id": "T0010", "temporary": True}

        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), \
                mock.patch.object(club_hub, "read_swimmers", return_value=hub), \
                mock.patch.object(club_hub, "_request", side_effect=request):
            out = self.add(strengths="Kicks well", status="occasional")
        self.assertEqual(sent, [("/api/app/swimmer-add", {"name": "Brand Newjoiner", "dob": "2015-02-02", "gender": "M",
                                                         "squad": "Zeta", "no_tiref": True})])
        self.assertEqual((out["club_hub_result"], out["club_hub"]["hub_id"], out["club_hub"]["temporary"]), ("added", "T0010", True))
        swimmer = self.db.get(models.Swimmer, out["id"])
        self.assertEqual((swimmer.squad, swimmer.strengths, swimmer.status, swimmer.swimrankings_id), ("Zeta", "Kicks well", "occasional", None))

    def test_someone_already_in_the_club_is_paired_not_added_twice(self):
        hub = self.hub()
        hub["swimmers"].append({"id": "3000001", "name": "Brand Newjoiner", "dob": "2015-02-02", "gender": "M", "squad": "Zeta", "status": "active"})
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), \
                mock.patch.object(club_hub, "read_swimmers", return_value=hub), \
                mock.patch.object(club_hub, "_request") as request:
            out = self.add(name="Brand  NEWJOINER")
            request.assert_not_called()
        self.assertEqual((out["club_hub_result"], out["club_hub"]["hub_id"], out["name"]), ("paired", "3000001", "Brand Newjoiner"))
        self.assertEqual(self.db.get(models.Swimmer, out["id"]).swimrankings_id, "3000001")

    def test_already_here_is_refused_and_the_hub_saying_no_saves_nothing(self):
        from fastapi import HTTPException
        count = self.db.query(models.Swimmer).count()
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), \
                mock.patch.object(club_hub, "read_swimmers", return_value=self.hub()):
            with self.assertRaises(HTTPException) as caught:
                self.add(name="Someone Else", swimrankings_id="101")        # Anna's Tiref
            self.assertEqual(caught.exception.status_code, 409)
            self.assertIn("Anna Brooks", caught.exception.detail)
            with mock.patch.object(club_hub, "_request", side_effect=club_hub.HubError("That squad is not in the club.", 400)):
                with self.assertRaises(HTTPException) as caught:
                    self.add(squad="Nowhere")
            self.assertEqual((caught.exception.status_code, caught.exception.detail), (400, "That squad is not in the club."))
            with self.assertRaises(HTTPException) as caught:
                self.add(gender=None)
            self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual(self.db.query(models.Swimmer).count(), count)

    def test_without_the_hub_it_adds_here_as_before(self):
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}), mock.patch.object(club_hub, "_request") as request:
            out = self.add(gender=None, dob=None)
            request.assert_not_called()
        self.assertIsNone(out["club_hub"])


class ClubOrganiserFromTheHubTests(PairedSquad):
    """The hub's Club Organiser pairing is used here: the same Club Organiser club, so the same numbers."""

    def test_the_hub_s_numbers_are_used_and_win(self):
        self.db.add_all([
            models.ClubOrganiserLink(swimmer_id=self.anna.id, co_user_id="900", co_name="Anna"),      # differs from the hub
            models.ClubOrganiserLink(swimmer_id=self.free.id, co_user_id="902", co_name="Not Paired"),  # the hub gives 902 to Pia
            models.ClubOrganiserLink(swimmer_id=self.zed.id, co_user_id="903", co_name="Zed"),         # the hub has none: kept
        ])
        self.db.commit()
        hub = self.hub()
        hub["swimmers"][0]["club_organiser"] = {"number": "901", "section": "07", "section_label": "Zeta"}
        hub["swimmers"][2]["club_organiser"] = {"number": "902", "section": "07", "section_label": "Zeta"}
        result = club_hub.bring_in(self.db, hub)
        numbers = {l.swimmer_id: l.co_user_id for l in self.db.query(models.ClubOrganiserLink).all()}
        self.assertEqual(numbers, {self.anna.id: "901", self.pia.id: "902", self.zed.id: "903"})
        moves = {(c["swimmer_id"], c["old"], c["new"]) for c in result["changed"] if c["field"] == "club_organiser"}
        self.assertEqual(moves, {(self.anna.id, "900", "901"), (self.pia.id, None, "902")})
        self.assertFalse([c for c in club_hub.bring_in(self.db, hub)["changed"] if c["field"] == "club_organiser"])


class VisitorTests(PairedSquad):
    """A swimmer from another squad on one register: from the hub's list, kept as a visitor, never on every register."""

    def register(self, session_id):
        from backend.routers import sessions as session_routes
        return {r["swimmer_name"]: r for r in session_routes.get_register(session_id, self.db)}

    def test_a_visitor_is_on_the_register_they_were_added_to_only(self):
        hub = self.hub()
        hub["swimmers"].append({"id": "4000001", "name": "Gold Visitor", "dob": "2009-09-09", "gender": "F", "squad": "Eta",
                                "status": "active", "club_organiser": {"number": "955", "section": "08", "section_label": "Eta"}})
        self.db.add(models.PoolSlot(day_of_week=0, time="18:00", squad="Zeta", active=True))
        one, two = models.Session(date=date(2026, 12, 1), squad="Zeta"), models.Session(date=date(2026, 12, 2), squad="Zeta")
        self.db.add_all([one, two])
        self.db.commit()
        with mock.patch.object(club_hub, "read_swimmers", return_value=hub):
            choices = {v["hub_id"]: v for v in club_hub.visitor_choices(self.db)}
            self.assertIn("4000001", choices)
            self.assertNotIn("101", choices)                 # Anna is in the squad here
            self.assertNotIn("103", choices)                 # Pia has left the club
            visitor = club_hub.add_visitor(self.db, "4000001")
            self.assertEqual(club_hub.add_visitor(self.db, "4000001").id, visitor.id, "added once")
        self.assertEqual((visitor.status, visitor.squad), ("visitor", "Eta"))
        self.assertEqual(self.db.query(models.ClubOrganiserLink).filter_by(swimmer_id=visitor.id).one().co_user_id, "955")

        self.assertNotIn("Gold Visitor", self.register(one.id))
        self.db.add(models.SessionEntry(session_id=one.id, swimmer_id=visitor.id, attended=True))
        self.db.commit()
        self.assertTrue(self.register(one.id)["Gold Visitor"]["visitor"])
        self.assertNotIn("Gold Visitor", self.register(two.id))

        # Moved into the coach's squad in the hub: a squad member from then on.
        hub["swimmers"][-1]["squad"] = "Zeta"
        club_hub.bring_in(self.db, hub)
        self.db.refresh(visitor)
        self.assertEqual(visitor.status, "active")
        self.assertIn("Gold Visitor", self.register(two.id))

    def test_the_register_leaves_out_who_has_left_and_keeps_uni_visiting(self):
        self.pia.active = False
        self.free.status = "occasional"
        session = models.Session(date=date(2026, 12, 1), squad="Zeta")
        self.db.add(session)
        self.db.commit()
        names = set(self.register(session.id))
        self.assertNotIn("Pia Marlowe", names)
        self.assertIn("Not Paired", names)


class SeasonPlannerTests(PairedSquad):
    """The planner places paired swimmers in groups, but their squad and being in the club are the hub's."""

    def test_the_planner_does_not_move_a_paired_swimmer_to_another_squad_or_take_them_off(self):
        from backend.services import season_planner
        with mock.patch.object(season_planner, "load", return_value=mock.Mock(branches=["A"])):
            self.db.add(models.PlanDoc(club=season_planner.CLUB, squad="Eta", key="roster", data={"swimmers": []}))
            self.db.commit()
            with self.assertRaises(ValueError) as caught:
                season_planner.place_swimmer(self.db, "Eta", self.anna, "A")
        self.assertIn("club hub", str(caught.exception))
        self.db.refresh(self.anna)
        self.assertEqual(self.anna.squad, "Zeta")

        before = {"swimmers": [{"id": f"app{self.anna.id}", "name": "Anna Brooks", "branch": "A"},
                               {"id": f"app{self.free.id}", "name": "Not Paired", "branch": "A"}]}
        with mock.patch.object(season_planner, "load", return_value=None):
            season_planner.sync_swimmers(self.db, "Zeta", before, {"swimmers": []})
        self.db.refresh(self.anna)
        self.db.refresh(self.free)
        self.assertTrue(self.anna.active)       # paired: the hub says whether they are in the club
        self.assertFalse(self.free.active)      # not paired: as before


class AskTheHubTests(PairedSquad):
    """Linked swimmers are not deleted or moved here: the coach asks, and leadership decides in the hub."""

    def test_a_linked_swimmer_cannot_be_deleted_here(self):
        from fastapi import HTTPException
        from backend.routers import swimmers as swimmer_routes
        with self.assertRaises(HTTPException) as caught:
            swimmer_routes.delete_swimmer(self.anna.id, self.db)
        self.assertEqual(caught.exception.status_code, 409)
        out = swimmer_routes.bulk_delete_swimmers({"ids": [self.anna.id, self.free.id]}, self.db)
        self.assertEqual((out["deleted"], out["kept_linked"]), (1, ["Anna Brooks"]))
        self.assertIsNotNone(self.db.get(models.Swimmer, self.anna.id))

    def test_ask_then_read_back_what_leadership_decided(self):
        sent = []

        def request(method, path, body=None):
            sent.append((method, path, body))
            if path == "/api/app/swimmer-request":
                return {"ok": True, "request": {"id": 7, "swimmer": "101", "kind": "move", "target": "Eta", "effective": "2027-01-05",
                                                "status": "pending", "asked_by": "Coach (Coaching Assistant)", "note": "Ready"}}
            if path == "/api/app/requests":
                return {"ok": True, "squads": ["Eta", "Zeta"], "requests": [
                    {"id": 7, "swimmer": "101", "kind": "move", "target": "Eta", "effective": "2027-01-05", "status": "declined",
                     "asked_by": "Coach (Coaching Assistant)", "decided_by": "Head Coach", "answer": "Not until after the gala"},
                    {"id": 8, "swimmer": "103", "kind": "leave", "target": "Left", "effective": "2027-01-01", "status": "approved",
                     "asked_by": "Someone in the hub"}]}
            return {"ok": True}

        with mock.patch.object(club_hub, "_request", side_effect=request):
            row = club_hub.ask(self.db, self.anna, "move", "Eta", "2027-01-05", "Ready")
            self.assertEqual(club_hub.pending_for(self.db, self.anna.id)["target"], "Eta")
            self.assertEqual(sent[0][2], {"id": "101", "kind": "move", "squad": "Eta", "effective": "2027-01-05", "note": "Ready"})
            self.assertEqual(club_hub.read_requests(self.db)["squads"], ["Eta", "Zeta"])
        self.db.refresh(row)
        self.assertEqual((row.status, row.answer), ("declined", "Not until after the gala"))
        self.assertIsNone(club_hub.pending_for(self.db, self.anna.id))
        self.assertEqual(self.db.query(models.ClubHubRequest).count(), 1, "only this app's asks are kept")
        decided = [n for n in club_hub.notices(self.db) if n["kind"] == "request"]
        self.assertEqual([(n["type"], n["swimmer_name"]) for n in decided], [("declined", "Anna Brooks")])
        self.assertTrue(club_hub.dismiss(self.db, "request", decided[0]["id"]))
        self.assertFalse([n for n in club_hub.notices(self.db) if n["kind"] == "request"])

    def test_withdraw_only_while_waiting(self):
        with mock.patch.object(club_hub, "_request", return_value={"ok": True, "request": {
                "id": 9, "swimmer": "101", "kind": "leave", "target": "Left", "effective": "2027-01-01", "status": "pending"}}):
            row = club_hub.ask(self.db, self.anna, "leave", None, None, None)
            club_hub.withdraw(self.db, row.id)
            with self.assertRaises(club_hub.HubError):
                club_hub.withdraw(self.db, row.id)
        with self.assertRaises(club_hub.HubError):
            club_hub.ask(self.db, self.free, "leave", None, None, None)      # not paired


class NoticeTests(PairedSquad):
    """The home page: a new swimmer to put in a group, and who has left or moved away (dismissable)."""

    def test_left_and_moved_away_show_until_dismissed_and_moving_away_makes_a_visitor(self):
        self.db.add(models.PoolSlot(day_of_week=0, time="18:00", squad="Zeta", active=True))
        self.db.commit()
        hub = self.hub()
        hub["swimmers"][0]["squad"] = "Eta"          # Anna (Zeta here) moved to Eta in the hub
        club_hub.bring_in(self.db, hub)
        self.db.refresh(self.anna)
        self.assertEqual((self.anna.squad, self.anna.status), ("Eta", "injury"), "an injury is the coach's: kept")
        types = {(n["type"], n["swimmer_name"]) for n in club_hub.notices(self.db)}
        self.assertIn(("moved", "Anna Brooks-Vale"), types)      # the hub's name for her, too
        self.assertIn(("left", "Pia Marlowe"), types)
        left = next(n for n in club_hub.notices(self.db) if n["type"] == "left")
        club_hub.dismiss(self.db, "change", left["id"])
        self.assertNotIn("left", {n["type"] for n in club_hub.notices(self.db)})

        self.zed.squad = "Zeta"
        self.db.commit()
        hub["swimmers"][1]["squad"] = "Eta"          # Zed moves away too, and is active: a visitor from now on
        club_hub.bring_in(self.db, hub)
        self.db.refresh(self.zed)
        self.assertEqual((self.zed.squad, self.zed.status), ("Eta", "visitor"))

    def test_a_new_swimmer_to_put_in_a_group_only_when_the_squad_uses_groups(self):
        from backend.services import season_planner
        self.db.add(models.PoolSlot(day_of_week=0, time="18:00", squad="Zeta", active=True))
        self.db.commit()
        hub = self.hub()
        hub["swimmers"].append({"id": "2000001", "name": "Newly Joined", "dob": None, "gender": "M", "squad": "Zeta", "status": "active"})
        club_hub.bring_in(self.db, hub)
        with mock.patch.object(season_planner, "swimmer_week", return_value={"on_plan": False, "groups": [{"id": "A"}]}):
            self.assertEqual([n["swimmer_name"] for n in club_hub.notices(self.db) if n["type"] == "new_swimmer"], ["Newly Joined"])
        with mock.patch.object(season_planner, "swimmer_week", return_value={"on_plan": True, "groups": [{"id": "A"}]}):
            self.assertFalse([n for n in club_hub.notices(self.db) if n["type"] == "new_swimmer"])
        with mock.patch.object(season_planner, "swimmer_week", return_value=None):      # no groups: nothing to do
            self.assertFalse([n for n in club_hub.notices(self.db) if n["type"] == "new_swimmer"])

    def test_a_uni_boarding_swimmer_from_the_hub_is_added_as_uni_not_as_a_new_squad_member(self):
        from backend.services import season_planner
        self.db.add(models.PoolSlot(day_of_week=0, time="18:00", squad="Zeta", active=True))
        self.db.commit()
        hub = self.hub()
        hub["swimmers"].append({"id": "2000001", "name": "Term Away", "dob": None, "gender": "F", "squad": "Zeta",
                                "status": "active", "board": True})
        club_hub.bring_in(self.db, hub)
        away = self.db.query(models.Swimmer).filter_by(name="Term Away").one()
        self.assertEqual((away.squad, away.status, away.active), ("Zeta", "occasional", True))
        with mock.patch.object(season_planner, "swimmer_week", return_value={"on_plan": False, "groups": [{"id": "A"}]}):
            self.assertFalse([n for n in club_hub.notices(self.db) if n["type"] == "new_swimmer"], "not planned for: no group to pick")

    def test_board_follows_the_hub_both_ways_but_never_overrides_the_coach(self):
        self.zed.status = "active"
        self.db.commit()
        hub = self.hub()
        zed, anna = hub["swimmers"][1], hub["swimmers"][0]
        zed["board"] = anna["board"] = True
        club_hub.bring_in(self.db, hub)
        for s in (self.zed, self.anna):
            self.db.refresh(s)
        self.assertEqual(self.zed.status, "occasional")
        self.assertEqual(self.anna.status, "injury", "the coach's own status is kept")
        zed["board"] = False                                # back in the squad
        club_hub.bring_in(self.db, hub)
        self.db.refresh(self.zed)
        self.assertEqual(self.zed.status, "active")
        self.zed.status = "occasional"                      # set by the coach, not the hub: board false leaves it
        self.db.commit()
        club_hub.bring_in(self.db, hub)
        self.db.refresh(self.zed)
        self.assertEqual(self.zed.status, "occasional")


class CheckTests(PairedSquad):
    """Opening the register or the swimmers reads the hub, but not again moments later, and never gets in the way."""

    def test_check_reads_once_then_waits(self):
        club_hub._last["read_clock"] = None
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), \
                mock.patch.object(club_hub, "read_swimmers", return_value=self.hub()) as read, \
                mock.patch.object(club_hub, "read_requests") as asks:
            first = club_hub.check(self.db)
            second = club_hub.check(self.db)
        self.assertTrue(first["checked"])
        self.assertGreater(first["changed"], 0)
        self.assertFalse(second["checked"])
        self.assertEqual((read.call_count, asks.call_count), (1, 1))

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


class LevelNamesTests(PairedSquad):
    """On its own the coach names squads, groups and sub groups; linked, the hub's names win and can't be changed here."""

    def test_the_coach_s_own_names_until_the_hub_sends_some(self):
        from fastapi import HTTPException
        from backend.routers import session_presentation as routes
        from backend.services import level_names

        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}):
            self.assertEqual(routes.get_settings(self.db)["level_names"], level_names.DEFAULTS)
            out = routes.update_level_names({"squad": "group", "group": "Sub group", "sub_group": "Lane"}, self.db)
            self.assertEqual(out["level_names"], {"squad": "Group", "group": "Sub group", "sub_group": "Lane"})
            self.assertFalse(out["level_names_from_hub"])
            self.assertTrue(out["terminology_levels"], "a new settings row keeps the usual zone names")
            with self.assertRaises(HTTPException) as caught:
                routes.update_level_names({"squad": "Squad", "group": "squad", "sub_group": "Lane"}, self.db)
            self.assertEqual(caught.exception.status_code, 422)
            self.assertIn("sub groups", level_names.staff_note(self.db).lower())

        hub = self.hub()
        hub["level_names"] = {"squad": "Squad", "group": "Pod", "sub_group": "Lane group"}
        club_hub.bring_in(self.db, hub)
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}):
            out = routes.get_settings(self.db)
            self.assertEqual(out["level_names"]["group"], "Pod")
            self.assertTrue(out["level_names_from_hub"])
            with self.assertRaises(HTTPException) as caught:
                routes.update_level_names({"squad": "Squad", "group": "Group", "sub_group": "Sub group"}, self.db)
            self.assertEqual(caught.exception.status_code, 409)
            self.assertIn('"pods"', level_names.staff_note(self.db))
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}):
            self.assertEqual(routes.get_settings(self.db)["level_names"]["squad"], "Group", "unlinked: the coach's own again")

    def test_the_names_survive_reading_the_swimmer_list(self):
        sent = {"ok": True, "swimmers": [], "id_changes": {}, "level_names": {"squad": "Group", "group": "Sub group", "sub_group": "Lane"}}
        with mock.patch.object(club_hub, "_request", return_value=sent):
            self.assertEqual(club_hub.read_swimmers()["level_names"]["squad"], "Group")
        with mock.patch.object(club_hub, "_request", return_value={"swimmers": []}):
            self.assertIsNone(club_hub.read_swimmers()["level_names"])

    def test_an_old_hub_without_names_changes_nothing(self):
        from backend.services import level_names
        club_hub.bring_in(self.db, self.hub())
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}):
            self.assertEqual(level_names.current(self.db), (level_names.DEFAULTS, False))
            self.assertEqual(level_names.staff_note(self.db), "")


class QualifyingFromTheHubTests(PairedSquad):
    """Linked, the hub's Qualifying page is the club's qualifying times: read in, attached to the meet, never edited here."""

    def payload(self, fifty_free=31.8):
        return [{
            "key": "regional", "name": "East Regionals 2027", "builtin": True, "kind": "qualifying",
            "course": "LC", "long_course_converted": False, "year": 2027,
            "window_from": "2026-04-06", "window_to": "2027-04-06", "entry_deadline": None, "source": "",
            "columns": [{"label": "11/12", "age_min": 11, "age_max": 12}, {"label": "13", "age_min": 13, "age_max": 13},
                        {"label": "17+", "age_min": 17, "age_max": None}],
            "times": {"50 Freestyle": {"F": [fifty_free, 30.3, None], "M": [31.8, 30.0, 25.25]},
                      "1500 Freestyle": {"F": [None, None, 1130.0], "M": [None, None, None]}},
        }]

    def test_the_hub_s_times_come_in_and_follow_the_hub(self):
        from backend.services import club_hub_qualifying as qualifying
        meet = models.Meet(name="East Regionals 2027")
        self.db.add(meet)
        self.db.commit()

        self.assertEqual(qualifying.bring_in(self.db, self.payload()), {"added": 1, "updated": 0, "removed": 0})
        row = self.db.query(models.QualificationStandardSet).one()
        self.assertEqual((row.hub_key, row.status, row.meet_id), ("regional", "confirmed", meet.id))
        self.assertEqual(row.rules["age_as_of_date"], "2027-12-31")
        times = {(s.canonical_event, s.gender, s.age_label, s.course, s.age_max): s.time_display for s in row.standards}
        self.assertEqual(len(times), 6, "a blank time is no standard")
        self.assertEqual(times[("1500 freestyle", "female", "17+", "LCM", None)], "18:50.00")
        self.assertEqual(times[("50 freestyle", "male_open", "13", "LCM", 13)], "30.00")

        self.assertEqual(qualifying.bring_in(self.db, self.payload()), {"added": 0, "updated": 0, "removed": 0})
        self.assertEqual(qualifying.bring_in(self.db, self.payload(31.5))["updated"], 1)
        self.db.expire_all()
        changed = self.db.query(models.QualificationStandard).filter_by(gender="female", age_label="11/12").one()
        self.assertEqual(changed.time_display, "31.50")
        self.assertEqual(qualifying.bring_in(self.db, [])["removed"], 1)
        self.assertEqual(self.db.query(models.QualificationStandardSet).count(), 0)

    def test_linked_the_times_are_changed_in_the_hub_only(self):
        from fastapi import HTTPException
        from backend.routers import qualification_standards as routes
        from backend.services import club_hub_qualifying as qualifying
        meet = models.Meet(name="Spring Open")
        own = models.QualificationStandardSet(name="Our own", status="draft")
        self.db.add_all([meet, own])
        self.db.commit()
        qualifying.bring_in(self.db, self.payload())
        hub_set = self.db.query(models.QualificationStandardSet).filter_by(hub_key="regional").one()
        self.assertIsNone(hub_set.meet_id, "no meet of that name here")

        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), mock.patch.object(qualifying, "check"):
            self.assertTrue(routes.ownership(self.db)["from_hub"])
            self.assertEqual(routes.update_set(hub_set.id, {"meet_id": meet.id}, self.db)["meet_id"], meet.id)
            for call in (lambda: routes.update_set(hub_set.id, {"rules": {}}, self.db),
                         lambda: routes.replace_standards(hub_set.id, [], self.db),
                         lambda: routes.confirm_set(hub_set.id, self.db),
                         lambda: routes.delete_set(hub_set.id, self.db)):
                with self.assertRaises(HTTPException) as caught:
                    call()
                self.assertEqual(caught.exception.status_code, 409)
            self.assertTrue(routes.list_sets(None, self.db)[0]["name"])
            routes.delete_set(own.id, self.db)          # the coach's own set is still theirs
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}):
            self.assertFalse(routes.ownership(self.db)["from_hub"])
            # Unlinked, the hub's set is the coach's own: nothing locked, nothing deleted.
            self.assertFalse(routes.get_set(hub_set.id, self.db)["from_hub"])
            routes.update_set(hub_set.id, {"status": "draft"}, self.db)
            routes.delete_set(hub_set.id, self.db)


class MeetsFromTheHubTests(PairedSquad):
    """Linked, the hub's competition calendar is the meets list: paired with the same meet here, read-only where the hub owns it."""

    def calendar(self, name="Spring Open Meet", level="Regional", entry="qualifying"):
        return [
            {"id": "7", "name": name, "venue": "Marsh Pool", "level": level, "entry": entry, "league": False,
             "date_from": "2027-03-06", "date_to": "2027-03-14",
             "days": [{"date": d} for d in ("2027-03-06", "2027-03-07", "2027-03-13", "2027-03-14")]},
            {"id": "8", "name": "Winter League Round 3", "venue": "", "level": "Club", "entry": "selected", "league": True,
             "date_from": "2027-01-23", "date_to": "2027-01-23", "days": [{"date": "2027-01-23"}]},
            {"id": "9", "name": "Long Gone Gala", "venue": "", "level": "Club", "entry": "open", "league": False,
             "date_from": "2026-09-01", "date_to": "2026-09-01", "days": []},
        ]

    def test_the_calendar_comes_in_and_pairs_with_the_same_meet(self):
        from backend.services import club_hub_meets, meet_days
        mine = models.Meet(name="Spring Open", date=date(2027, 3, 6), course="SCM")
        self.db.add(mine)
        self.db.commit()
        result = club_hub_meets.bring_in(self.db, self.calendar(), today=date(2026, 12, 31))
        self.assertEqual(result["added"], 1, "the league round is new; the long-gone gala is not added")
        self.db.refresh(mine)
        self.assertEqual((mine.hub_meet_id, mine.name, mine.location, mine.level, mine.entry_rule, mine.course),
                         ("7", "Spring Open Meet", "Marsh Pool", "regional", "qualifying", "SCM"))
        self.assertEqual(len(meet_days.parts(mine)), 2, "two weekends, from the hub's days")
        league = self.db.query(models.Meet).filter_by(hub_meet_id="8").one()
        self.assertEqual((league.level, league.entry_rule), ("club", "selected"))
        self.assertEqual(club_hub_meets.bring_in(self.db, self.calendar(), today=date(2026, 12, 31))["updated"], 0)
        club_hub_meets.bring_in(self.db, self.calendar()[1:], today=date(2026, 12, 31))
        self.db.refresh(mine)
        self.assertIsNone(mine.hub_meet_id, "gone from the hub: it stays here as the coach's own")

    def test_the_hub_s_fields_are_changed_there(self):
        from fastapi import HTTPException
        from backend.routers import meets as routes
        from backend.services import club_hub_meets
        club_hub_meets.bring_in(self.db, self.calendar(), today=date(2026, 12, 31))
        meet = self.db.query(models.Meet).filter_by(hub_meet_id="7").one()
        linked = mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40})
        linked.start()
        self.addCleanup(linked.stop)
        same = {"name": meet.name, "date": "2027-03-06", "date_to": "2027-03-14", "location": "Marsh Pool",
                "level": "regional", "entry_rule": "qualifying"}
        out = routes.update_meet(meet.id, {**same, "course": "LCM", "notes": "Kit: club caps"}, self.db)
        self.assertEqual((out["course"], out["notes"]), ("LCM", "Kit: club caps"), "the coach's own fields")
        for change in ({"name": "Renamed"}, {"date": "2027-03-07"}, {"entry_rule": "open"}):
            with self.assertRaises(HTTPException) as caught:
                routes.update_meet(meet.id, {**same, **change}, self.db)
            self.assertEqual(caught.exception.status_code, 409)
        with self.assertRaises(HTTPException):
            routes.delete_meet(meet.id, self.db)
        from backend.services import club_hub_results
        with mock.patch.object(club_hub_meets, "check"), mock.patch.object(club_hub_results, "check"):
            routes.hide_meet(meet.id, {"hidden": True}, self.db)
            self.assertNotIn(meet.id, [m["id"] for m in routes.list_meets(False, self.db)])
            self.assertIn(meet.id, [m["id"] for m in routes.list_meets(True, self.db)])
        own = models.Meet(name="Uni Gala", date=date(2027, 2, 2))
        self.db.add(own)
        self.db.commit()
        with self.assertRaises(HTTPException):
            routes.hide_meet(own.id, {"hidden": True}, self.db)
        routes.update_meet(own.id, {"name": "Uni Gala 2"}, self.db)
        linked.stop()
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}):
            # Unlinked, the hub's meet is the coach's own.
            self.assertEqual(routes.update_meet(meet.id, {"name": "Renamed"}, self.db)["name"], "Renamed")
            routes.delete_meet(meet.id, self.db)


class TimetableFromTheHubTests(PairedSquad):
    """Linked, the hub's Timetable builder is the timetable: slots for the coach's squads, paired with the ones here."""

    def setUp(self):
        super().setUp()
        self.monday = models.PoolSlot(day_of_week=0, time="06:00", end_time="07:00", squad="Zeta", label="Mon AM", has_blocks=True, active=True)
        self.tuesday = models.PoolSlot(day_of_week=1, time="18:00", squad="Zeta", label="Tue PM", active=True)
        self.other = models.PoolSlot(day_of_week=4, time="17:00", squad="Theta", label="Theta Fri", active=True)
        self.db.add_all([self.monday, self.tuesday, self.other])
        self.db.commit()

    def timetable(self, cancelled=True):
        return {"slots": [
            {"id": "61", "day": 0, "start": "05:30", "end": "07:00", "label": "Zeta Mon AM", "venue": "Marsh LC",
             "course": "LC", "lanes": 3, "squads": ["Zeta"]},
            {"id": "62", "day": 2, "start": "18:00", "end": "19:00", "label": "Zeta Wed PM", "venue": "Marsh SC Deep End",
             "course": "SC", "lanes": 4, "squads": ["Eta", "Zeta"]},
            {"id": "63", "day": 3, "start": "18:00", "end": "19:00", "label": "Eta Thu", "venue": "", "course": "SC",
             "lanes": 4, "squads": ["Eta"]},
        ], "changes": [{"slot": "61", "date": "2027-01-04", "cancelled": cancelled, "note": "Pool closed", "coach": None}]}

    def test_the_hub_s_slots_come_in_and_dates_cancelled_there_are_cancelled_here(self):
        from backend.services import club_hub_timetable as timetable
        result = timetable.bring_in(self.db, self.timetable())
        self.assertEqual((result["added"], result["retired"], result["cancelled"]), (1, 1, 1))
        for slot in (self.monday, self.tuesday, self.other):
            self.db.refresh(slot)
        self.assertEqual((self.monday.hub_slot_id, self.monday.time, self.monday.label, self.monday.course, self.monday.lanes),
                         ("61", "05:30", "Zeta Mon AM", "LCM", 3))
        self.assertTrue(self.monday.has_blocks, "blocks are the coach's")
        self.assertFalse(self.tuesday.active, "the hub's timetable replaces the coach's own slot for that squad")
        self.assertTrue(self.other.active, "a squad the hub has no slots for keeps its own")
        wed = self.db.query(models.PoolSlot).filter_by(hub_slot_id="62").one()
        self.assertEqual((wed.squad, wed.pool_config), ("Zeta", "deep_end"))
        self.assertFalse(self.db.query(models.PoolSlot).filter_by(hub_slot_id="63").first(), "not one of the coach's squads")
        cancelled = self.db.query(models.Session).filter_by(pool_slot_id=self.monday.id, date=date(2027, 1, 4)).one()
        self.assertEqual((cancelled.status, cancelled.cancel_reason), ("cancelled", "Club hub: Pool closed"))

        again = timetable.bring_in(self.db, self.timetable())
        self.assertEqual((again["added"], again["updated"], again["retired"], again["cancelled"]), (0, 0, 0, 0))
        timetable.bring_in(self.db, self.timetable(cancelled=False))
        self.db.refresh(cancelled)
        self.assertEqual(cancelled.status, "active", "the hub took the cancellation back")

    def test_linked_slots_are_changed_in_the_hub(self):
        from fastapi import HTTPException
        from backend.routers import schedule as routes
        from backend.services import club_hub_timetable as timetable
        timetable.bring_in(self.db, self.timetable())
        self.db.refresh(self.monday)
        linked = mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40})
        linked.start()
        self.addCleanup(linked.stop)
        body = dict(day_of_week=0, time="05:30", end_time="07:00", squad="Zeta", label="Zeta Mon AM", course="LCM",
                    lanes=3, has_blocks=False, pool_config="full_pool", alternate_ends=True)
        out = routes.update_slot(self.monday.id, routes.PoolSlotCreate(**body), self.db)
        self.assertEqual((out["has_blocks"], out["alternate_ends"], out["from_hub"]), (False, True, True))
        for change in ({"time": "06:00"}, {"squad": None}, {"lanes": 8}):
            with self.assertRaises(HTTPException) as caught:
                routes.update_slot(self.monday.id, routes.PoolSlotCreate(**{**body, **change}), self.db)
            self.assertEqual(caught.exception.status_code, 409)
        with self.assertRaises(HTTPException):
            routes.delete_slot(self.monday.id, self.db)
        with self.assertRaises(HTTPException):
            routes.create_slot(routes.PoolSlotCreate(day_of_week=5, time="08:00", squad="Zeta"), self.db)
        routes.update_slot(self.other.id, routes.PoolSlotCreate(day_of_week=4, time="17:30", squad="Theta"), self.db)
        # A squad the hub has no slots for (private swimmers, say) keeps its own timetable here.
        own = routes.create_slot(routes.PoolSlotCreate(day_of_week=5, time="09:00", squad="Private 1:1"), self.db)
        self.assertFalse(own["from_hub"])
        with self.assertRaises(HTTPException):
            routes.update_slot(own["id"], routes.PoolSlotCreate(day_of_week=5, time="09:00", squad="Zeta"), self.db)
        linked.stop()
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "", "BPSC_APP_KEY": ""}):
            # Unlinked, the hub's slots are the coach's own.
            out = routes.update_slot(self.monday.id, routes.PoolSlotCreate(**{**body, "time": "06:15"}), self.db)
            self.assertEqual((out["time"], out["from_hub"]), ("06:15", False))
            routes.create_slot(routes.PoolSlotCreate(day_of_week=6, time="08:00", squad="Zeta"), self.db)

    def test_bronze_covers_bronze_one_and_two(self):
        from backend.services.club_hub_timetable import covers
        self.assertTrue(covers("Bronze", "Bronze 1"))
        self.assertTrue(covers("Junior Pathway", "Pathway"))
        self.assertFalse(covers("Bronze 1", "Bronze"))
        self.assertFalse(covers("Gold", "Gold Masters"))


class PrivateSwimmerTests(PairedSquad):
    """A coach can coach club swimmers (paired with the hub) and private ones (theirs alone) side by side."""

    def test_a_private_swimmer_stays_here_and_out_of_pairing(self):
        from backend.routers import swimmers as routes
        with mock.patch.dict(os.environ, {"CLUB_HUB_KEY": "k" * 40}), mock.patch.object(club_hub, "add_swimmer") as to_hub:
            out = routes.create_swimmer(routes.SwimmerCreate(name="Uma Private", squad="Private 1:1", private_swimmer=True), self.db)
        to_hub.assert_not_called()
        self.assertTrue(out["private_swimmer"])
        self.assertIsNone(out["club_hub"])
        hub = {"swimmers": [{"id": "105", "name": "Uma Private", "dob": None, "gender": "F", "squad": "Eta", "status": "active"}],
               "id_changes": {}}
        offered = club_hub.suggest(self.db, hub)
        names = [s.get("swimmer_name") or s.get("name") for s in [*offered["suggestions"], *offered["unmatched"]]]
        self.assertNotIn("Uma Private", names, "a private swimmer is not offered for pairing with the club")
        club_hub.save_links(self.db, [{"swimmer_id": out["id"], "hub_id": "105"}])
        self.assertFalse(self.db.get(models.Swimmer, out["id"]).private_swimmer, "paired by hand: a club swimmer now")

    def test_a_paired_swimmer_cannot_be_made_private(self):
        from fastapi import HTTPException
        from backend.routers import swimmers as routes
        with self.assertRaises(HTTPException) as caught:
            routes.update_swimmer(self.pia.id, routes.SwimmerUpdate(private_swimmer=True), self.db)
        self.assertEqual(caught.exception.status_code, 409)
        out = routes.update_swimmer(self.free.id, routes.SwimmerUpdate(private_swimmer=True), self.db)
        self.assertTrue(out["private_swimmer"])


class ResultsFromTheHubTests(PairedSquad):
    """Linked, the hub's results are the club's results: they come in as swims, never twice."""

    def rows(self):
        return [
            {"n": 11, "swimmer": "101", "event": "100 Freestyle", "course": "SC", "swum": "2026-11-21", "meet": "Winter Open",
             "seconds": 61.234, "points": 512, "round": "H", "splits": [29.5, 31.73], "unlicensed": False},
            {"n": 12, "swimmer": "101", "event": "50 Butterfly", "course": "LC", "swum": "2026-10-03", "meet": "League R1",
             "seconds": 33.1, "points": None, "round": "", "splits": [], "unlicensed": True},
            {"n": 13, "swimmer": "999", "event": "50 Freestyle", "course": "SC", "swum": "2026-10-03", "meet": "x",
             "seconds": 30.0, "points": None, "round": "F", "splits": [], "unlicensed": False},
        ]

    def test_results_come_in_once_and_fill_what_is_missing(self):
        from backend.services import club_hub_results as results
        already = models.SwimTime(swimmer_id=self.anna.id, event="100 Freestyle SCM", course="SCM", time_seconds=61.23,
                                  date=date(2026, 11, 21), source="csv")
        self.db.add(already)
        self.db.commit()
        links = {"101": self.anna.id}
        out = results.bring_in(self.db, self.rows(), links)
        self.assertEqual((out["added"], out["matched"], out["splits_added"], out["skipped"]), (1, 1, 1, 1))
        self.db.refresh(already)
        self.assertEqual((already.hub_result_id, already.splits, already.wa_points, already.source), (11, [29.5, 31.73], 512.0, "csv"))
        league = self.db.query(models.SwimTime).filter_by(hub_result_id=12).one()
        self.assertEqual((league.event, league.course, league.distance, league.stroke, league.level, league.source, league.round),
                         ("50 Butterfly LCM", "LCM", 50, "Butterfly", "Unlicensed", "club_hub", None))
        again = results.bring_in(self.db, self.rows(), links)
        self.assertEqual((again["added"], again["matched"]), (0, 0))
        self.assertEqual(self.db.query(models.SwimTime).count(), 2)

    def test_reads_what_is_new_and_the_whole_history_of_anyone_just_paired(self):
        from backend.services import club_hub_results as results
        self.db.add(models.SwimTime(swimmer_id=self.anna.id, event="50 Freestyle SCM", course="SCM", time_seconds=30.5,
                                    date=date(2026, 9, 1), source="club_hub", hub_result_id=500))
        self.db.commit()
        calls = []

        def hub(method, path, body):
            calls.append((path, tuple(body["swimmers"]), body["after"]))
            return {"results": [], "last": body["after"], "more": False}
        with mock.patch.object(club_hub, "_request", side_effect=hub), \
                mock.patch.object(results, "_after_new_swims", return_value={}):
            results.refresh(self.db, full=False)
            self.assertEqual(calls, [("/api/app/results", ("103", "T0002"), 0), ("/api/app/results", ("101",), 500)])
            calls.clear()
            results.refresh(self.db)                # the daily read: everything again
            self.assertEqual(calls, [("/api/app/results", ("101", "103", "T0002"), 0)])

    def test_pages_are_followed(self):
        from backend.services import club_hub_results as results
        pages = iter([{"results": self.rows()[:1], "last": 11, "more": True}, {"results": self.rows()[1:2], "last": 12, "more": False}])
        afters = []
        with mock.patch.object(club_hub, "_request", side_effect=lambda m, p, b: (afters.append(b["after"]), next(pages))[1]), \
                mock.patch.object(results, "_after_new_swims", return_value={}):
            out = results.refresh(self.db)
        self.assertEqual((afters, out["added"]), ([0, 11], 2))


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
