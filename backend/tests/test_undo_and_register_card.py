"""Undo a ticked card, and Erin's register card."""
import os
import unittest
from datetime import date, timedelta

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import staff_actions  # noqa: E402
from backend.services import session_builder as B, session_notation as N  # noqa: E402
from backend.services.staff_room import apply_action, note_out, undo_action  # noqa: E402
from backend.services.undo import UndoError  # noqa: E402
from backend.tests import reset_database  # noqa: E402


class UndoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.today = date.today()
        self.bene = models.Swimmer(name="Benedict Example", gender="M", squad="Silver 1", status="active", active=True)
        self.harriet = models.Swimmer(name="Harriet Sample", gender="F", squad="Silver 1", status="active", active=True)
        self.olive = models.Swimmer(name="Olive Placeholder", gender="F", squad="Silver 1", status="active", active=True)
        self.db.add_all([self.bene, self.harriet, self.olive])
        self.slot = models.PoolSlot(day_of_week=self.today.weekday(), time="18:00", end_time="19:30",
                                    squad="Silver 1", active=True)
        self.db.add(self.slot)
        self.db.flush()
        for swimmer in (self.bene, self.harriet, self.olive):
            self.db.add(models.SwimmerSlot(swimmer_id=swimmer.id, pool_slot_id=self.slot.id))
        self.session = models.Session(date=self.today, squad="Silver 1", start_time="18:00", status="planned",
                                      pool_slot_id=self.slot.id)
        self.db.add(self.session)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def card(self, role, action):
        prepared = staff_actions.prepare(role, action, self.db)
        self.assertNotIn("invalid", prepared or {}, prepared)
        note = models.StaffNote(role=role, message="card", proposed_action=prepared, action_status="proposed")
        self.db.add(note)
        self.db.commit()
        note, _ = apply_action(self.db, note.id)
        self.assertEqual(note.action_status, "applied", note.action_result)
        return note

    def test_a_goal_is_undone(self):
        note = self.card("analyst", {"type": "set_goal", "swimmer_id": self.bene.id, "text": "29.5 in the 50 free",
                                     "event": "50 Free", "target_time": "29.50", "course": "SC"})
        self.assertTrue(note_out(note)["can_undo"])
        self.assertEqual(self.db.query(models.SwimmerTarget).count(), 1)
        undo_action(self.db, note.id)
        self.assertEqual(self.db.query(models.SwimmerTarget).count(), 0)
        note = self.db.get(models.StaffNote, note.id)
        self.assertEqual(note.action_status, "undone")
        self.assertFalse(note_out(note)["can_undo"])
        with self.assertRaises(UndoError):
            undo_action(self.db, note.id)

    def test_mark_ready_is_undone_but_not_over_later_work(self):
        b = B.blank_builder(self.db, self.session)
        b["blocks"] = [{**N.new_block("Main"), "items": N.parse_text("8x100 Free @1:30")}]
        B.apply_builder(self.db, self.session, b)
        self.db.commit()
        note = self.card("sessions", {"type": "mark_ready", "session_id": self.session.id})
        self.db.refresh(self.session)
        self.assertIsNotNone(self.session.plan_ready_at)
        undo_action(self.db, note.id)
        self.db.refresh(self.session)
        self.assertIsNone(self.session.plan_ready_at)

    def test_a_right_now_note_undone_and_a_changed_one_refused(self):
        note = self.card("physiologist", {"type": "add_right_now_note", "swimmer_id": self.bene.id, "kind": "injury",
                                          "title": "Left shoulder", "detail": "sore", "impact": "no fly"})
        row = self.db.query(models.SwimmerCurrentNote).one()
        row.title = "Left shoulder - better"
        self.db.commit()
        # Changing the note the card made doesn't stop undo removing it.
        undo_action(self.db, note.id)
        self.assertEqual(self.db.query(models.SwimmerCurrentNote).count(), 0)

    def test_withdrawing_an_entry_is_undone(self):
        meet = models.Meet(name="County Champs", date=self.today + timedelta(days=10))
        self.db.add(meet)
        self.db.flush()
        from backend.routers.meets import MeetTargetCreate, add_target
        add_target(meet.id, MeetTargetCreate(swimmer_id=self.bene.id, events=["50 Freestyle", "100 Freestyle"]), self.db)
        self.db.commit()
        note = self.card("meets", {"type": "withdraw_entries", "meet_id": meet.id,
                                   "entries": [{"swimmer_id": self.bene.id, "event": "50 Free"}]})
        events = lambda: sorted(e.event_name for e in self.db.query(models.MeetEntry).all())  # noqa: E731
        self.assertEqual(events(), ["100 Freestyle"])
        self.assertTrue(note_out(note)["can_undo"])
        undo_action(self.db, note.id)
        self.assertEqual(events(), ["100 Freestyle", "50 Freestyle"])

    # -- Erin's register card ---------------------------------------------------------

    def test_who_was_off_tonight_and_everyone_else_in(self):
        note = self.card("manager", {"type": "record_attendance", "session_id": self.session.id,
                                     "absent": [{"swimmer_id": self.harriet.id, "reason": "ill"}],
                                     "everyone_else_present": True})
        entries = {e.swimmer_id: e for e in self.db.query(models.SessionEntry).all()}
        self.assertFalse(entries[self.harriet.id].attended)
        self.assertEqual(entries[self.harriet.id].coach_observation, "ill")
        self.assertTrue(entries[self.bene.id].attended)
        self.assertTrue(entries[self.olive.id].attended)
        self.assertIn("2 in, 1 off", note.action_result)
        undo_action(self.db, note.id)
        self.assertEqual(self.db.query(models.SessionEntry).count(), 0)

    def test_the_register_card_says_who_everyone_else_is_before_the_tick(self):
        prepared = staff_actions.prepare("manager", {
            "type": "record_attendance", "session_id": self.session.id,
            "absent": [self.olive.id], "everyone_else_present": True}, self.db)
        text = " ".join(prepared["summary"])
        self.assertIn("Off: Olive Placeholder", text)
        self.assertIn("Benedict Example", text)
        self.assertIn("Harriet Sample", text)
        bad = staff_actions.prepare("manager", {"type": "record_attendance", "session_id": self.session.id,
                                                "absent": [self.olive.id], "present": [self.olive.id]}, self.db)
        self.assertIn("invalid", bad)
