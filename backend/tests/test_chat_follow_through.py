"""The chat follows through: the staff see what was put up on the screen, an
answer to a colleague's question is about what that question was about, a new
swimmer's empty record is not read as missing data, and the colleagues who join
in keep to the subject and ask one thing at a time.

Built from a real conversation (names changed): a new swimmer added from the
chat, then the staff contradicting the card they had just ticked, asking twice
for times that could not exist yet, and answering a question about one swimmer
as if it were about another.
"""
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import staff_meeting, staff_room  # noqa: E402
from backend.services.staff_room import Subject, convene, new_swimmer_lines, note_out, strip_ids  # noqa: E402
from backend.tests import reset_database  # noqa: E402


def text_reply(text):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn")


def tool_call(name, args, call_id="t1"):
    return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name=name, input=args, id=call_id)],
                           stop_reason="tool_use")


class _Scripted:
    """The staff room's model, replying by operation name."""

    def __init__(self, script):
        self.script, self.calls, self.messages = script, [], self

    def create(self, **kwargs):
        op = kwargs.get("operation")
        self.calls.append((op, kwargs))
        reply = self.script.get(op, {"speak": False})
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(reply))],
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))


class PureTests(unittest.TestCase):
    def test_id_numbers_never_reach_the_coach(self):
        self.assertEqual(strip_ids("She is already in the system - id 46, Silver 1."),
                         "She is already in the system - Silver 1.")
        self.assertEqual(strip_ids("Vera (id 46) is new."), "Vera is new.")
        self.assertEqual(strip_ids("I'd paid 40 for it."), "I'd paid 40 for it.")

    def test_staff_named_in_turn_answer_in_that_order(self):
        self.assertEqual(staff_room.addressed_roles("To Erin, yes please. To Tom, later."), ["manager", "analyst"])


class FollowThroughTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.vera = models.Swimmer(name="Vera Example", gender="F", squad="Silver 1", status="active", active=True)
        self.esme = models.Swimmer(name="Esme Sample", gender="F", squad="Silver 1", status="active", active=True,
                                   created_at=datetime.now(timezone.utc) - timedelta(days=400))
        self.db.add_all([self.vera, self.esme])
        self.thread = models.AIThread(name="New swimmer")
        self.db.add(self.thread)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def at(self, minutes):
        return datetime(2026, 12, 14, 18, 0) + timedelta(minutes=minutes)

    def message(self, role, text, minutes, speaker=None, note_ids=None):
        row = models.CoachAIMessage(role=role, message=text, thread_id=self.thread.id, speaker=speaker,
                                    note_ids=note_ids, created_at=self.at(minutes))
        self.db.add(row)
        self.db.commit()
        return row

    def note(self, role, message, minutes, question=None, action=None, status=None, result=None):
        row = models.StaffNote(role=role, kind="question" if question else "observation", message=message,
                               question=question, thread_id=self.thread.id, status="open",
                               proposed_action=action, action_status=status, action_result=result,
                               swimmer_ids=[self.vera.id], created_at=self.at(minutes))
        self.db.add(row)
        self.db.commit()
        return row

    # -- what the staff see ---------------------------------------------------------

    def test_a_ticked_card_and_a_colleagues_question_are_in_the_conversation(self):
        card = self.note("manager", "Adding her now.", 2,
                         action={"type": "add_swimmer", "summary": ["New swimmer: Vera Example"], "payload": {}},
                         status="applied", result="Vera Example is added to the squad.")
        self.message("user", "Add Vera Example, girls group.", 1)
        self.message("assistant", "Card's up.", 3, speaker="manager", note_ids=[card.id])
        self.note("analyst", "No times for her yet.", 4, question="Do we have her PBs?")
        self.message("user", "Not yet, she's coming from another club.", 5)
        rows = self.db.query(models.CoachAIMessage).order_by(models.CoachAIMessage.id).all()

        turns = staff_meeting.conversation_for_model(self.db, self.thread.id, rows)

        self.assertEqual([t["role"] for t in turns], ["user", "assistant", "user"], "turns still alternate")
        self.assertIn("the coach ticked it and it is done", turns[1]["content"])
        self.assertIn("Vera Example is added to the squad.", turns[1]["content"])
        self.assertIn("Asked the coach: Do we have her PBs?", turns[1]["content"],
                      "a colleague's question sits after the reply it followed")

    def test_a_new_swimmers_empty_record_is_said_to_be_expected(self):
        lines = new_swimmer_lines(self.db, [self.vera, self.esme])
        self.assertEqual(len(lines), 1)
        self.assertIn("NEW TO THE SQUAD: Vera Example", lines[0])
        self.db.add(models.SwimmerSessionLoad(swimmer_id=self.vera.id, session_id=1,
                                              session_date=self.at(0).date()))
        self.db.commit()
        self.assertEqual(new_swimmer_lines(self.db, [self.vera]), [], "once she has trained she is not new")

    # -- answering a question on the screen -----------------------------------------

    def test_an_answer_in_the_main_box_goes_with_the_question_it_answers(self):
        from fastapi.testclient import TestClient
        from backend.main import app

        self.message("user", "Add Vera Example to the girls group.", -10)
        self.message("assistant", "Done - she's in.", -9, speaker="manager")
        question = self.note("manager", "Esme Sample has an illness note on file and has missed sessions.", -8,
                             question="Is Esme cleared to train, or still restricted?")
        seen = []

        def model(**kw):
            seen.append(kw)
            return text_reply("Good - I'll keep an eye on her load.")

        client = SimpleNamespace(messages=SimpleNamespace(create=model))
        with TestClient(app) as http, patch("backend.services.claude_service.get_client", return_value=client), \
                patch("backend.services.staff_meeting._ask",
                      return_value={"lead": "physiologist", "answering": "manager"}) as chair:
            h = {"Authorization": f"Bearer {http.post('/auth/login', json={'password': 'test-password'}).json()['token']}"}
            reply = http.post("/ai-chat/messages", headers=h, json={
                "message": "She's cleared to train. She raced at nationals. I need to keep monitoring it.",
                "thread_id": self.thread.id}).json()

        self.assertEqual(reply["speaker"], "physiologist")
        self.assertIn("OPEN QUESTIONS", chair.call_args[0][1], "the chair is shown the question")
        system = json.dumps(seen[0]["system"])
        self.assertIn("ANSWERING A QUESTION", system)
        self.assertIn("about Esme Sample, not whoever was discussed before", system)
        self.db.refresh(question)
        self.assertEqual(question.status, "resolved")
        self.assertTrue(question.coach_reply.startswith("She's cleared to train."))

    # -- the colleagues who join in -------------------------------------------------

    def test_an_off_topic_concern_goes_on_the_job_list_and_one_question_is_asked(self):
        client = _Scripted({
            "staff_manager": {"speak": True, "kind": "concern", "message": "Esme Sample has missed six sessions.",
                              "question_for_coach": "Is Esme cleared?"},
            "staff_analyst": {"speak": True, "kind": "question", "message": "Nothing on Vera Example yet.",
                              "question_for_coach": "Where are her times?"},
            "staff_physiologist": {"speak": True, "kind": "question", "message": "Vera Example has no load history.",
                                   "question_for_coach": "Any injuries in her past?"},
        })
        speakers = [("analyst", ""), ("physiologist", ""), ("manager", "")]
        with patch.object(staff_room, "get_client", return_value=client), \
                patch.object(staff_room, "choose_speakers", return_value=speakers):
            notes = convene(self.db, topic="The coach added Vera Example to the girls group.",
                            subject=Subject(), thread_id=self.thread.id)

        self.assertEqual([n.role for n in notes], ["analyst", "physiologist"], "Esme's concern is not in the chat")
        self.assertEqual([n.question for n in notes], ["Where are her times?", None], "one question per meeting")
        job = self.db.query(models.Job).one()
        self.assertEqual(job.owner, "manager")
        self.assertIn("Is Esme cleared?", job.title)
        user = next(kw for op, kw in client.calls if op == "staff_analyst")["messages"][0]["content"]
        self.assertNotIn("THE CONVERSATION SO FAR", user, "nothing said yet, so nothing to show")

    def test_the_colleagues_read_what_has_already_been_asked(self):
        self.message("user", "Add Vera Example.", 1)
        self.message("assistant", "Card's up.", 2, speaker="manager")
        self.note("analyst", "No times for Vera Example yet.", 3, question="Do we have her PBs?")
        client = _Scripted({})
        with patch.object(staff_room, "get_client", return_value=client), \
                patch.object(staff_room, "choose_speakers", return_value=[("analyst", "")]):
            convene(self.db, topic="The coach said Vera Example's times are coming.", subject=Subject(),
                    thread_id=self.thread.id)
        user = next(kw for op, kw in client.calls if op == "staff_analyst")["messages"][0]["content"]
        self.assertIn("THE CONVERSATION SO FAR", user)
        self.assertIn("Asked the coach: Do we have her PBs?", user)

    # -- a session read out loud ------------------------------------------------------

    def test_naming_someone_else_still_gets_the_session_written(self):
        """The real one: the coach read a session out to Jess, then said "That's it. Fiona, you've
        misunderstood. I'd like to see it written down." It went to Fiona, who said it was written
        down - and nothing was."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.services import session_builder as B

        session = models.Session(date=self.at(0).date(), squad="Silver 1", start_time="05:30", status="active")
        self.db.add(session)
        self.db.flush()
        B.apply_builder(self.db, session, B.blank_builder(self.db, session))
        self.db.commit()
        self.message("user", "Read the session as I speak it out.", -10)
        self.message("assistant", "Go ahead - this morning's 5:30.", -9, speaker="sessions")
        self.message("user", "Warm up 300 easy, 300 kick steady.", -8)
        self.message("assistant", "Got it. What's next?", -7, speaker="sessions")
        seen = []

        def model(**kw):
            seen.append(kw)
            if kw["operation"] == "staff_meeting_physiologist":
                return text_reply("Fair - I read the rest on its own. The session's written down now, "
                                  "you'll see it on the page.")
            if kw["operation"] == "staff_meeting_sessions":
                return tool_call("propose", {"coach_asked": True, "note": "This morning's session as read out.",
                                             "action": {"type": "write_session", "session_id": session.id,
                                                        "blocks": [{"name": "Warm up",
                                                                    "text": "300 easy\n300 kick steady"}]}})
            return text_reply("It's on the card for this morning's 5:30.")

        client = SimpleNamespace(messages=SimpleNamespace(create=model))
        with TestClient(app) as http, patch("backend.services.claude_service.get_client", return_value=client), \
                patch("backend.services.staff_meeting._ask",
                      return_value={"also": "sessions", "task": "write the session down"}) as chair:
            h = {"Authorization": f"Bearer {http.post('/auth/login', json={'password': 'test-password'}).json()['token']}"}
            reply = http.post("/ai-chat/messages", headers=h, json={
                "message": "That's it. Fiona, I see your concern, you've misunderstood it. "
                           "But I'd like to see it written down, please.",
                "thread_id": self.thread.id}).json()

        chair.assert_called_once()
        self.assertEqual((reply["speaker"], reply["also_speaker"]), ("physiologist", "sessions"))
        self.assertIn("Jess, the Session Writer will do this straight after you", json.dumps(seen[0]["system"]))
        self.assertIn("To be clear, nothing has been written or saved yet.", reply["reply"],
                      "Fiona's claim is corrected")
        cards = [n for n in reply["staff_notes"] if n["proposed_action"]]
        self.assertEqual([c["proposed_action"]["type"] for c in cards], ["write_session"])
        self.assertEqual(cards[0]["link"], {"label": "Open the session", "to": f"/builder/{session.id}"})
        speakers = [m.speaker for m in self.db.query(models.CoachAIMessage).order_by(models.CoachAIMessage.id)]
        self.assertEqual(speakers[-2:], ["physiologist", "sessions"])

    def test_naming_whoever_is_already_leading_needs_no_chair(self):
        with patch("backend.services.staff_meeting._ask") as chair:
            route = staff_meeting.lead_and_answer(self.db, "Jess, next is the main set", [], "sessions")
        chair.assert_not_called()
        self.assertEqual((route.lead, route.also), ("sessions", None))

    # -- where a session went -------------------------------------------------------

    def test_a_session_card_opens_the_session_it_writes(self):
        card = self.note("sessions", "Draft for Tuesday.", 1, status="applied", result="Written into Tue 15 Dec.",
                         action={"type": "write_session", "summary": ["Write into Tue 15 Dec 17:30"],
                                 "payload": {"session_id": 40, "blocks": []}})
        self.assertEqual(note_out(card)["link"], {"label": "Open the session", "to": "/builder/40"})
        card.action_status = "declined"
        self.assertIsNone(note_out(card)["link"], "nothing was written, so nothing to open")


if __name__ == "__main__":
    unittest.main()
