"""The main chat as a staff meeting: who answers, their tools, cards and buttons, and the new actions."""
import os
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import current_notes, staff_actions, staff_meeting  # noqa: E402
from backend.services import session_builder as B, session_notation as N  # noqa: E402
from backend.services.staff_room import Subject, apply_action, convene  # noqa: E402
from backend.tests import reset_database  # noqa: E402


def text_reply(text):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn")


def tool_call(name, args, call_id="t1"):
    return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name=name, input=args, id=call_id)],
                           stop_reason="tool_use")


class StaffMeetingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.today = date.today()
        self.bene = models.Swimmer(name="Benedict Example", gender="M", squad="Silver 1", status="active", active=True)
        self.db.add(self.bene)
        self.meet = models.Meet(name="National Winter Champs", date=self.today + timedelta(days=5),
                                date_to=self.today + timedelta(days=8))
        self.db.add(self.meet)
        self.db.flush()
        self.db.add(models.MeetTarget(meet_id=self.meet.id, swimmer_id=self.bene.id,
                                      events=["50 Freestyle", "200 Butterfly"]))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def turn(self, role="meets", text="coach said"):
        return staff_meeting.Turn(self.db, role, text, None, Subject(swimmer_ids=[self.bene.id]))

    def add_session(self, day, start="18:00", text=None, slot_id=None):
        session = models.Session(date=day, squad="Silver 1", start_time=start, status="active", pool_slot_id=slot_id)
        self.db.add(session)
        self.db.flush()
        b = B.blank_builder(self.db, session)
        if text:
            b["blocks"] = [{**N.new_block("Main"), "items": N.parse_text(text)}]
        B.apply_builder(self.db, session, b)
        self.db.commit()
        return session

    # -- who answers -------------------------------------------------------------

    def test_named_staff_answer_without_asking_the_chair(self):
        with patch("backend.services.staff_meeting._ask") as chair:
            self.assertEqual(staff_meeting.choose_lead(self.db, "Rhys, is Benedict entered?", [], None), "meets")
        chair.assert_not_called()

    def test_the_chair_picks_by_meaning_and_falls_back_to_whoever_was_leading(self):
        with patch("backend.services.staff_meeting._ask", return_value={"lead": "physiologist"}):
            self.assertEqual(staff_meeting.choose_lead(self.db, "he looked cooked tonight", [], None), "physiologist")
        with patch("backend.services.staff_meeting._ask", return_value={"lead": "nonsense"}):
            self.assertEqual(staff_meeting.choose_lead(self.db, "and the 100?", [], "meets"), "meets")
        with patch("backend.services.staff_meeting._ask", return_value=None):
            self.assertEqual(staff_meeting.choose_lead(self.db, "hello", [], None), staff_meeting.DESK)

    # -- cards, buttons, colleagues -------------------------------------------------

    def test_a_proposal_becomes_a_card_and_a_bad_one_is_explained(self):
        turn = self.turn()
        said = turn.run("propose", {"action": {"type": "withdraw_entries", "meet_id": self.meet.id,
                                               "entries": [{"swimmer_id": self.bene.id, "event": "200 fly"}]},
                                    "note": "Taking the 200 fly out as asked."})
        self.assertIn("Take these out", said)
        self.assertEqual(len(turn.notes), 1)
        self.assertEqual(turn.notes[0].action_status, "proposed")

        bad = turn.run("propose", {"action": {"type": "withdraw_entries", "meet_id": self.meet.id,
                                              "entries": [{"swimmer_id": self.bene.id, "event": "400 IM"}]},
                                   "note": "x"})
        self.assertIn("could not be made", bad)
        self.assertIn("isn't entered", bad)
        not_mine = turn.run("propose", {"action": {"type": "mark_ready", "session_id": 1}, "note": "x"})
        self.assertIn("Not one of your actions", not_mine)
        self.assertEqual(len(turn.notes), 1)
        self.assertEqual(self.db.query(models.StaffNote).count(), 1, "nothing left behind by the bad ones")

    def test_buttons_check_the_page_exists(self):
        turn = self.turn()
        self.assertEqual(turn.run("open_page", {"page": "meet", "id": self.meet.id, "label": "The gala"}), "Button added.")
        self.assertIn("no meet", turn.run("open_page", {"page": "meet", "id": 9999, "label": "x"}))
        turn.run("open_page", {"page": "season_planner", "label": "Season Planner"})
        self.assertEqual(turn.links, [{"label": "The gala", "to": f"/meets/{self.meet.id}"},
                                      {"label": "Season Planner", "to": "/season"}])

    def test_asking_a_colleague_puts_their_answer_in_their_name_once(self):
        turn = self.turn()
        answer = {"speak": True, "kind": "observation", "message": "His 50 free is well inside the time.",
                  "swimmer_ids": [self.bene.id]}
        with patch("backend.services.staff_meeting._ask", return_value=answer):
            said = turn.run("ask_colleague", {"role": "analyst", "question": "Is the 50 realistic?"})
            again = turn.run("ask_colleague", {"role": "physiologist", "question": "and load?"})
        self.assertIn("well inside", said)
        self.assertIn("already brought someone in", again)
        self.assertEqual([(n.role, n.addressed_to) for n in turn.notes], [("analyst", "meets")])

    def test_jess_drafts_into_a_timetabled_slot_as_a_card(self):
        thursday = self.today + timedelta(days=(3 - self.today.weekday()) % 7 or 7)
        slot = models.PoolSlot(day_of_week=3, time="18:00", end_time="19:30", squad="Silver 1", active=True)
        self.db.add(slot)
        self.db.commit()
        draft = {"title": "Aerobic with kick", "aims": ["Kick"], "note": "Kick before the main set.", "flagged": [],
                 "blocks": [{**N.new_block("Main"), "items": N.parse_text("8x100 Free @1:30")}]}
        turn = self.turn(role="sessions")
        with patch("backend.services.builder_staff.draft", return_value=draft):
            said = turn.run("draft_session", {"date": thursday.isoformat(), "brief": "aerobic, some kick"})
        self.assertIn("Write it in", said)
        session = self.db.query(models.Session).filter(models.Session.date == thursday).one()
        self.assertEqual(turn.links, [{"label": f"Open {thursday.strftime('%A')}'s session", "to": f"/builder/{session.id}"}])
        note = turn.notes[0]
        self.assertFalse(B.builder_for(self.db, session)["blocks"][0].get("items"), "nothing written before the tick")
        apply_action(self.db, note.id)
        self.db.refresh(session)
        written = B.builder_for(self.db, session)
        self.assertEqual(written["title"], "Aerobic with kick")
        self.assertTrue(any(b.get("items") for b in written["blocks"]))

    # -- a whole turn ------------------------------------------------------------------

    def test_a_turn_looks_things_up_then_answers(self):
        replies = iter([
            tool_call("get_meet", {"meet": "winter nationals", "swimmer": "benedcit"}),
            text_reply("Rhys, Meet Manager: He swims the 50 free and the 200 fly."),
        ])
        seen = []

        def fake_create(**kwargs):
            seen.append(kwargs)
            return next(replies)

        client = SimpleNamespace(messages=SimpleNamespace(create=fake_create))
        with patch("backend.services.claude_service.get_client", return_value=client):
            result = staff_meeting.run_turn(
                self.db, role="meets", text="what's benedcit swimming at winter nationals",
                thread_id=None, messages=[{"role": "user", "content": "what's benedcit swimming at winter nationals"}],
                system_stable="STABLE", system_tail=["TODAY: x"], model="m", effort=None, max_tokens=500,
            )
        self.assertEqual(result["reply"], "He swims the 50 free and the 200 fly.")
        self.assertEqual(result["speaker"], "meets")
        self.assertEqual(result["tools_called"], ["get_meet"])
        tool_result = seen[1]["messages"][-1]["content"][0]["content"]
        self.assertIn("National Winter Champs", tool_result)

    def test_a_turn_that_keeps_calling_tools_is_made_to_answer(self):
        def fake_create(**kwargs):
            if kwargs.get("tool_choice") == {"type": "none"}:
                return text_reply("Here's what I found.")
            return tool_call("list_meets", {"days_ahead": len(kwargs["messages"]) + 30}, call_id=f"t{len(kwargs['messages'])}")

        client = SimpleNamespace(messages=SimpleNamespace(create=fake_create))
        with patch("backend.services.claude_service.get_client", return_value=client):
            result = staff_meeting.run_turn(
                self.db, role=staff_meeting.DESK, text="hi", thread_id=None,
                messages=[{"role": "user", "content": "hi"}], system_stable="S", system_tail=[],
                model="m", effort=None, max_tokens=300,
            )
        self.assertEqual(result["reply"], "Here's what I found.")
        self.assertIsNone(result["speaker"])

    def test_the_rest_of_the_staff_leave_out_whoever_answered(self):
        with patch("backend.services.staff_room.choose_speakers", return_value=[("meets", "x")]), \
                patch("backend.services.staff_room._ask") as specialist:
            notes = convene(self.db, topic="Coach: hi", subject=Subject(), exclude=["meets"])
        self.assertEqual(notes, [])
        specialist.assert_not_called()

    # -- the new actions -----------------------------------------------------------------

    def act(self, role, action):
        prepared = staff_actions.prepare(role, action, self.db)
        self.assertNotIn("invalid", prepared or {}, prepared)
        result, _ = staff_actions.execute(prepared, role, self.db)
        return result

    def test_withdrawing_keeps_the_other_swims_and_the_last_one_takes_them_off(self):
        self.act("meets", {"type": "withdraw_entries", "meet_id": self.meet.id,
                           "entries": [{"swimmer_id": self.bene.id, "event": "200 Fly"}]})
        target = self.db.query(models.MeetTarget).filter_by(meet_id=self.meet.id).one()
        self.assertEqual(target.events, ["50 Freestyle"])
        self.act("meets", {"type": "withdraw_entries", "meet_id": self.meet.id,
                           "entries": [{"swimmer_id": self.bene.id, "event": "50 free"}]})
        self.assertEqual(self.db.query(models.MeetTarget).filter_by(meet_id=self.meet.id).count(), 0)

    def test_right_now_notes_are_added_and_cleared(self):
        self.act("physiologist", {"type": "add_right_now_note", "swimmer_id": self.bene.id, "kind": "injury",
                                  "title": "Left shoulder", "impact": "No fly"})
        note = current_notes.active_notes(self.db, [self.bene.id])[0]
        self.assertEqual(note.title, "Left shoulder")
        self.act("manager", {"type": "clear_right_now_note", "note_id": note.id, "why": "back fully"})
        self.assertEqual(current_notes.active_notes(self.db, [self.bene.id]), [])
        again = staff_actions.prepare("manager", {"type": "clear_right_now_note", "note_id": note.id}, self.db)
        self.assertIn("already cleared", again["invalid"])

    def test_a_goal_joins_the_one_list(self):
        self.act("analyst", {"type": "set_goal", "swimmer_id": self.bene.id, "text": "Sub 28",
                             "event": "50 Free", "target_time": "27.99", "meet_id": self.meet.id})
        goal = self.db.query(models.SwimmerTarget).filter_by(swimmer_id=self.bene.id).one()
        self.assertEqual((goal.label, goal.event, goal.meet_id), ("Sub 28", "50 Free", self.meet.id))
        self.assertEqual(goal.deadline, self.meet.date_to, "a meet sets the date")

    def test_ready_needs_something_written(self):
        empty = self.add_session(self.today + timedelta(days=1))
        refused = staff_actions.prepare("sessions", {"type": "mark_ready", "session_id": empty.id}, self.db)
        self.assertIn("Nothing is written", refused["invalid"])
        written = self.add_session(self.today + timedelta(days=2), text="400 Free easy")
        self.act("sessions", {"type": "mark_ready", "session_id": written.id})
        self.db.refresh(written)
        self.assertIsNotNone(written.plan_ready_at)

    def test_copying_a_week_leaves_alone_a_slot_already_planned(self):
        monday = self.today - timedelta(days=self.today.weekday()) + timedelta(days=14)
        tuesday = self.add_session(monday + timedelta(days=1), "18:00", text="400 Free easy")
        thursday = self.add_session(monday + timedelta(days=3), "18:00", text="200 Back")
        self.add_session(thursday.date + timedelta(days=7), "18:00")       # next Thursday is already there
        prepared = staff_actions.prepare("sessions", {"type": "copy_week", "week_start": monday.isoformat()}, self.db)
        self.assertEqual(prepared["payload"]["session_ids"], [tuesday.id])
        self.assertEqual(prepared["payload"]["skipped_ids"], [thursday.id])
        staff_actions.execute(prepared, "sessions", self.db)
        copied = self.db.query(models.Session).filter(models.Session.date == tuesday.date + timedelta(days=7)).one()
        self.assertTrue(any(b.get("items") for b in B.builder_for(self.db, copied)["blocks"]))


if __name__ == "__main__":
    unittest.main()
