"""Pairing Club Organiser swimmers with the squad: names matched carefully,
nothing paired until confirmed, a number or swimmer only ever in one pair.

Every name here is invented.
"""
import os
import unittest

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend.database import SessionLocal, engine  # noqa: E402
from backend import models  # noqa: E402
from backend.services import club_organiser_links as links  # noqa: E402
from backend.services.club_organiser_links import LinkError  # noqa: E402
from backend.tests import no_network, reset_database  # noqa: E402

def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()



def people(*pairs):
    return [{"id": str(i), "name": n} for i, n in pairs]


class MatchingTests(unittest.TestCase):
    def test_capitals_hyphens_and_spacing_are_ignored(self):
        roster = people((1, "ANNA  BROOKS"), (2, "Pia - Marlowe Quent"), (3, "Zed  Quill"))
        swimmers = [{"id": 10, "name": "Anna Brooks"}, {"id": 11, "name": "Pia-Marlowe Quent"}, {"id": 12, "name": "Zed Quill"}]
        suggestions, unmatched = links.match(roster, swimmers)
        self.assertEqual(sorted((s["co_user_id"], s["swimmer_id"], s["confidence"]) for s in suggestions),
                         [("1", 10, "same name"), ("2", 11, "same name"), ("3", 12, "same name")])
        self.assertEqual(unmatched, [])

    def test_a_middle_name_is_close_not_the_same(self):
        suggestions, unmatched = links.match(people((1, "Mara Ines Voss")), [{"id": 10, "name": "Mara Voss"}])
        self.assertEqual([(s["swimmer_id"], s["confidence"]) for s in suggestions], [(10, "close name")])

    def test_a_one_letter_slip_is_close(self):
        suggestions, _ = links.match(people((1, "Jonas Pickford")), [{"id": 10, "name": "Jonas Pickfrod"}])
        self.assertEqual(suggestions[0]["confidence"], "close name")

    def test_different_people_are_not_suggested(self):
        suggestions, unmatched = links.match(people((1, "Harry Dunmore")), [{"id": 10, "name": "Harry Wickes"}])
        self.assertEqual(suggestions, [])
        self.assertEqual(unmatched, [{"co_user_id": "1", "co_name": "Harry Dunmore"}])

    def test_a_shared_name_is_left_for_the_coach(self):
        swimmers = [{"id": 10, "name": "Sam Hart"}, {"id": 11, "name": "Sam Hart"}]
        suggestions, unmatched = links.match(people((1, "Sam Hart")), swimmers)
        self.assertEqual(suggestions, [])
        self.assertEqual(len(unmatched), 1)
        # and the same name twice on the Club Organiser side
        suggestions, unmatched = links.match(people((1, "Sam Hart"), (2, "Sam Hart")), [{"id": 10, "name": "Sam Hart"}])
        self.assertEqual(suggestions, [])
        self.assertEqual(len(unmatched), 2)

    def test_two_close_candidates_is_a_choice_for_the_coach(self):
        swimmers = [{"id": 10, "name": "Mara Voss"}, {"id": 11, "name": "Mara Ann Voss"}]
        suggestions, unmatched = links.match(people((1, "Mara Ines Voss")), swimmers)
        self.assertEqual(suggestions, [])
        self.assertEqual(len(unmatched), 1)

    def test_a_swimmer_is_suggested_for_one_person_only(self):
        roster = people((1, "Kit Larkin"), (2, "Kit Larkin Jr"))
        suggestions, _ = links.match(roster, [{"id": 10, "name": "Kit Larkin"}])
        self.assertEqual([s["co_user_id"] for s in suggestions], ["1"])


class StoredLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.anna = models.Swimmer(name="Anna Brooks", squad="Silver 1", active=True)
        self.mara = models.Swimmer(name="Mara Voss", squad="Silver 1", active=True)
        self.left = models.Swimmer(name="Retired Person", squad="Silver 1", active=False)
        self.db.add_all([self.anna, self.mara, self.left])
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_suggest_then_save_then_next_read_has_nothing_left_to_do(self):
        roster = people((501, "Anna  BROOKS"), (502, "Mara Ines Voss"), (503, "Someone New"))
        first = links.suggest(self.db, roster)
        self.assertEqual({s["swimmer_name"]: s["confidence"] for s in first["suggestions"]},
                         {"Anna Brooks": "same name", "Mara Voss": "close name"})
        self.assertEqual([u["co_name"] for u in first["unmatched"]], ["Someone New"])
        self.assertEqual(first["free_swimmers"], [])  # both active swimmers have a suggestion; the inactive one is never offered
        self.assertEqual(first["links"], [])
        self.assertEqual(self.db.query(models.ClubOrganiserLink).count(), 0)  # a suggestion saves nothing

        links.save_links(self.db, [
            {"swimmer_id": self.anna.id, "co_user_id": "501", "co_name": "Anna  BROOKS"},
            {"swimmer_id": self.mara.id, "co_user_id": "502", "co_name": "Mara Ines Voss"},
        ])
        second = links.suggest(self.db, roster)
        self.assertEqual(second["suggestions"], [])
        self.assertEqual([u["co_name"] for u in second["unmatched"]], ["Someone New"])
        self.assertEqual({l["swimmer_name"]: l["on_sheet"] for l in second["links"]}, {"Anna Brooks": True, "Mara Voss": True})

    def test_a_pair_whose_person_left_the_sheet_is_flagged(self):
        links.save_links(self.db, [{"swimmer_id": self.anna.id, "co_user_id": "501", "co_name": "Anna Brooks"}])
        result = links.suggest(self.db, people((999, "Other Person")))
        self.assertFalse(result["links"][0]["on_sheet"])
        self.assertIsNone(links.current_links(self.db)[0]["on_sheet"])  # not read this time

    def test_repairing_replaces_rather_than_duplicates(self):
        links.save_links(self.db, [{"swimmer_id": self.anna.id, "co_user_id": "501"}])
        links.save_links(self.db, [{"swimmer_id": self.mara.id, "co_user_id": "501"}])  # the number moves
        rows = self.db.query(models.ClubOrganiserLink).all()
        self.assertEqual([(r.swimmer_id, r.co_user_id) for r in rows], [(self.mara.id, "501")])

    def test_a_number_or_swimmer_twice_in_one_save_is_refused_and_nothing_is_kept(self):
        with self.assertRaises(LinkError):
            links.save_links(self.db, [
                {"swimmer_id": self.anna.id, "co_user_id": "501"},
                {"swimmer_id": self.mara.id, "co_user_id": "501"},
            ])
        self.db.rollback()
        self.assertEqual(self.db.query(models.ClubOrganiserLink).count(), 0)

    def test_nonsense_is_refused(self):
        with self.assertRaises(LinkError):
            links.save_links(self.db, [{"swimmer_id": self.anna.id, "co_user_id": "5x1"}])
        with self.assertRaises(LinkError):
            links.save_links(self.db, [{"swimmer_id": 99999, "co_user_id": "501"}])

    def test_unlink(self):
        links.save_links(self.db, [{"swimmer_id": self.anna.id, "co_user_id": "501"}])
        self.assertTrue(links.unlink(self.db, self.anna.id))
        self.assertFalse(links.unlink(self.db, self.anna.id))


if __name__ == "__main__":
    unittest.main()
