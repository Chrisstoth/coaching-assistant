"""Pairing Club Organiser's weekly slots with the pool timetable."""
import os
import unittest

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend.database import SessionLocal, engine  # noqa: E402
from backend import models  # noqa: E402
from backend.services import club_organiser as co  # noqa: E402
from backend.services import club_organiser_slots as slots  # noqa: E402
from backend.services.club_organiser_links import LinkError  # noqa: E402
from backend.tests import no_network, reset_database  # noqa: E402

def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()



def opt(value, label):
    return f"<option value='{value}'>{label}</option>"


SESSIONS = co.parse_sessions("".join([
    opt("5802,2026-11-09", "Mon 9th Nov 2026 8:30PM at The Pool"),
    opt("5805,2026-11-12", "Thu 12th Nov 2026 5:30AM at The Pool"),
    opt("5805,2026-11-19", "Thu 19th Nov 2026 5:30AM at The Pool"),   # the same slot, a week on
    opt("5806,2026-11-12", "Thu 12th Nov 2026 6:15PM at LT - The Pool"),
    opt("5808,2026-11-08", "Sun 8th Nov 2026 6:00AM at The Pool"),
    opt("5810,2026-11-13", "Fri 13th Nov 2026 12:30PM at The Pool"),
    opt("5811,2026-11-14", "Sat 14th Nov 2026 12:05AM at The Pool"),
]))


class ReadingSlotsTests(unittest.TestCase):
    def test_weekly_slots_come_from_the_dated_session_list(self):
        found = {s["co_slot_id"]: (s["weekday"], s["time"]) for s in co.slots_from_sessions(SESSIONS)}
        self.assertEqual(found, {
            "5802": (0, "20:30"), "5805": (3, "05:30"), "5806": (3, "18:15"), "5808": (6, "06:00"),
            "5810": (4, "12:30"), "5811": (5, "00:05"),   # noon and just after midnight read right
        })

    def test_a_label_with_no_time_is_skipped(self):
        odd = co.parse_sessions(opt("1,2026-11-09", "Mon 9th Nov 2026 sometime"))
        self.assertEqual(co.slots_from_sessions(odd), [])


class SlotPairingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.mon_pm = models.PoolSlot(day_of_week=0, time="20:30", label="Monday PM", active=True)
        self.thu_am = models.PoolSlot(day_of_week=3, time="05:30", label="Thursday AM", active=True)
        self.tue = models.PoolSlot(day_of_week=1, time="20:00", label="Tuesday PM", active=True)
        self.off = models.PoolSlot(day_of_week=6, time="06:00", label="Sunday AM", active=False)
        self.db.add_all([self.mon_pm, self.thu_am, self.tue, self.off])
        self.db.commit()
        self.co = co.slots_from_sessions(SESSIONS)

    def tearDown(self):
        self.db.close()

    def test_same_weekday_and_time_is_suggested_and_the_rest_left_over(self):
        result = slots.suggest(self.db, self.co)
        self.assertEqual({(s["pool_slot_id"], s["co_slot_id"]) for s in result["suggestions"]},
                         {(self.mon_pm.id, "5802"), (self.thu_am.id, "5805")})
        self.assertEqual({u["co_slot_id"] for u in result["unmatched"]}, {"5806", "5808", "5810", "5811"})
        self.assertEqual([p["pool_slot_id"] for p in result["free_pool_slots"]], [self.tue.id])  # inactive ones never offered
        self.assertEqual(self.db.query(models.ClubOrganiserSlot).count(), 0)  # suggesting saves nothing

    def test_two_pool_slots_at_one_time_is_a_choice_for_the_coach(self):
        twin = models.PoolSlot(day_of_week=3, time="05:30", label="Thursday AM again", active=True)
        self.db.add(twin)
        self.db.commit()
        result = slots.suggest(self.db, self.co)
        self.assertNotIn("5805", {s["co_slot_id"] for s in result["suggestions"]})
        self.assertIn("5805", {u["co_slot_id"] for u in result["unmatched"]})

    def test_save_then_nothing_left_to_suggest(self):
        slots.save_slots(self.db, [
            {"pool_slot_id": self.mon_pm.id, "co_slot_id": "5802", "co_label": "Mon 20:30 at The Pool"},
            {"pool_slot_id": self.tue.id, "co_slot_id": "5806"},   # a manual pick
        ])
        again = slots.suggest(self.db, self.co)
        self.assertEqual([s["co_slot_id"] for s in again["suggestions"]], ["5805"])
        self.assertEqual({s["co_slot_id"]: s["on_site"] for s in again["slots"]}, {"5802": True, "5806": True})
        self.assertNotIn("5802", {u["co_slot_id"] for u in again["unmatched"]})

    def test_a_slot_that_has_gone_from_club_organiser_is_flagged(self):
        slots.save_slots(self.db, [{"pool_slot_id": self.tue.id, "co_slot_id": "9999"}])
        self.assertFalse(slots.suggest(self.db, self.co)["slots"][0]["on_site"])
        self.assertIsNone(slots.current_slots(self.db)[0]["on_site"])

    def test_one_to_one_and_nonsense_refused(self):
        with self.assertRaises(LinkError):
            slots.save_slots(self.db, [
                {"pool_slot_id": self.mon_pm.id, "co_slot_id": "5802"},
                {"pool_slot_id": self.tue.id, "co_slot_id": "5802"},
            ])
        with self.assertRaises(LinkError):
            slots.save_slots(self.db, [{"pool_slot_id": self.mon_pm.id, "co_slot_id": "58a2"}])
        with self.assertRaises(LinkError):
            slots.save_slots(self.db, [{"pool_slot_id": 99999, "co_slot_id": "5802"}])

    def test_repairing_replaces_and_unlink_works(self):
        slots.save_slots(self.db, [{"pool_slot_id": self.mon_pm.id, "co_slot_id": "5802"}])
        slots.save_slots(self.db, [{"pool_slot_id": self.tue.id, "co_slot_id": "5802"}])  # the number moves
        rows = self.db.query(models.ClubOrganiserSlot).all()
        self.assertEqual([(r.pool_slot_id, r.co_slot_id) for r in rows], [(self.tue.id, "5802")])
        self.assertTrue(slots.unlink(self.db, self.tue.id))
        self.assertFalse(slots.unlink(self.db, self.tue.id))


if __name__ == "__main__":
    unittest.main()
