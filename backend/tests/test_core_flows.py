import os
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import pandas as pd
from openpyxl import Workbook


_db_file = tempfile.NamedTemporaryFile(prefix="deckxtra-test-", suffix=".db", delete=False)
_db_file.close()
Path(_db_file.name).unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_db_file.name).as_posix()}"
os.environ["APP_PASSWORD"] = "test-password"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient
from backend.main import app
from backend.database import engine
from backend.database import SessionLocal
from backend.database import _portable_column_type
from backend import models
from backend.routers.ai_chat import (
    ATHLETE_HISTORY, GENERAL_HISTORY, MAX_HISTORY,
    _conversation_action, _extract_register_date, _history_limit_for_thread, _thread_memory,
)
from backend.services.claude_service import (
    COACHING_CONTEXT_CHAR_LIMIT, FAST_MODEL,
    _coaching_context_for_prompt, create_message, detect_topics, execute_tool, get_athlete_plan_system_prompt,
    get_season_plan_system_prompt, get_system_prompt, record_ai_usage,
)
from backend.services.terminology import coach_terminology_context
from backend.services.ai_operations import process_operation
from backend.tests import reset_database


class CoreFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()
        login = cls.client.post("/auth/login", json={"password": "test-password"})
        assert login.status_code == 200, login.text
        cls.headers = {"Authorization": f"Bearer {login.json()['token']}"}

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)
        engine.dispose()
        Path(_db_file.name).unlink(missing_ok=True)

    def tearDown(self):
        # Each test creates the data it needs, and most clean up on their final
        # lines — which is skipped when an assertion fails. Resetting here keeps
        # a failure contained to the test that caused it.
        reset_database()

    def test_session_presentation_settings_and_ai_equivalency_check(self):
        payload = {
            "club_name": "Test Swimming Club",
            "logo_data_url": "data:image/png;base64,aGVsbG8=",
            "terminology_name": "Club colours",
            "terminology_levels": [{
                "id": "red",
                "label": "Red",
                "description": "Short high-aerobic-power repeats with deliberate recovery.",
                "colour": "#dc2626",
                "canonical_zone": "vo2",
            }],
        }
        saved = self.client.put("/session-presentation", headers=self.headers, json=payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["club_name"], "Test Swimming Club")
        self.assertEqual(saved.json()["terminology_levels"][0]["canonical_zone"], "vo2")

        restored = self.client.get("/session-presentation", headers=self.headers)
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertEqual(restored.json()["terminology_name"], "Club colours")

        with SessionLocal() as db:
            terminology_context = coach_terminology_context(db)
            self.assertIn('"Red" = internal `vo2`', terminology_context)
            self.assertIn("natural-language replies", terminology_context)
            general_prompt = get_system_prompt(
                db,
                include_squad_snapshot=False,
                include_recent_sessions=False,
                include_active_notes=False,
                include_approaching_targets=False,
            )
            self.assertIn("COACH INTENSITY / ENERGY LANGUAGE: Club colours", general_prompt)
            self.assertIn("COACH INTENSITY / ENERGY LANGUAGE: Club colours", get_season_plan_system_prompt(db))
            self.assertIn("COACH INTENSITY / ENERGY LANGUAGE: Club colours", get_athlete_plan_system_prompt(db))

        ai_response = SimpleNamespace(content=[SimpleNamespace(
            type="text",
            text='[{"id":"red","canonical_zone":"vo2","reason":"High aerobic power.","confidence":"high"}]',
        )])
        with patch("backend.routers.session_presentation.create_message", return_value=ai_response):
            checked = self.client.post(
                "/session-presentation/check-equivalencies",
                headers=self.headers,
                json=payload,
            )
        self.assertEqual(checked.status_code, 200, checked.text)
        self.assertEqual(checked.json()["mappings"][0]["canonical_zone"], "vo2")

        with SessionLocal() as db:
            db.query(models.SessionPresentationSettings).delete()
            db.commit()

    def test_club_colour_is_kept_checked_and_left_alone_when_not_sent(self):
        base = {"club_name": "Test Swimming Club", "terminology_levels": [{
            "id": "red", "label": "Red", "colour": "#dc2626", "canonical_zone": "vo2"}]}

        fresh = self.client.get("/session-presentation", headers=self.headers).json()
        self.assertIsNone(fresh["club_colour"], "No colour until the club picks one: LaneWatch blue.")

        saved = self.client.put("/session-presentation", headers=self.headers, json={**base, "club_colour": "C8102E"})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["club_colour"], "#c8102e")
        self.assertEqual(self.client.put("/session-presentation", headers=self.headers,
                                         json={**base, "club_colour": "#abc"}).json()["club_colour"], "#aabbcc")

        bad = self.client.put("/session-presentation", headers=self.headers, json={**base, "club_colour": "red; x"})
        self.assertEqual(bad.status_code, 422)

        # A save that doesn't mention the colour keeps it; an empty one clears it.
        kept = self.client.put("/session-presentation", headers=self.headers, json=base)
        self.assertEqual(kept.json()["club_colour"], "#aabbcc")
        cleared = self.client.put("/session-presentation", headers=self.headers, json={**base, "club_colour": ""})
        self.assertIsNone(cleared.json()["club_colour"])

        # The club page and the coach's intensity page each save only their own fields.
        club_only = self.client.put("/session-presentation", headers=self.headers,
                                    json={"club_name": "Renamed Club", "logo_data_url": None, "club_colour": "#123456"})
        self.assertEqual(club_only.status_code, 200, club_only.text)
        self.assertEqual(club_only.json()["terminology_levels"][0]["label"], "Red", "The club page kept the coach's zone names.")
        names_only = self.client.put("/session-presentation", headers=self.headers, json={
            "terminology_name": "Maglischo energy systems",
            "terminology_levels": [{"id": "en2", "label": "EN2", "colour": "#d97706", "canonical_zone": "threshold"}]})
        self.assertEqual(names_only.status_code, 200, names_only.text)
        self.assertEqual(names_only.json()["club_name"], "Renamed Club", "The zone names kept the club's name.")
        self.assertEqual(names_only.json()["club_colour"], "#123456")
        self.assertEqual(names_only.json()["terminology_name"], "Maglischo energy systems")

        with SessionLocal() as db:
            db.query(models.SessionPresentationSettings).delete()
            db.commit()

    def test_blank_programme_groups_do_not_create_narrow_print_columns(self):
        created = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "date": "2026-08-27",
                "title": "Whole squad print test",
                "groups": {
                    "1": {"sets": "8 x 100 @ 1:30"},
                    "2": {"sets": ""},
                    "3": {"sets": "", "volume_breakdown": {"aerobic": 0}},
                },
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["register_group_count"], 1)
        self.assertEqual(len(created.json()["groups"]), 1)
        deleted = self.client.delete(f"/sessions/{created.json()['id']}", headers=self.headers)
        self.assertEqual(deleted.status_code, 204, deleted.text)

    def test_planner_reads_back_a_saved_occurrence_and_only_overwrites_on_request(self):
        with SessionLocal() as db:
            slot = models.PoolSlot(day_of_week=0, time="05:30", label="Planner Monday AM", squad="Test", active=True)
            db.add(slot)
            db.commit()
            slot_id = slot.id

        first = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "date": "2026-08-24",
                "title": "Original threshold set",
                "pool_slot_id": slot_id,
                "status": "planned",
                "groups": {"1": {"description": "Whole squad", "sets": "6 x 400 @ 5:30"}},
            },
        )
        self.assertEqual(first.status_code, 201, first.text)
        session_id = first.json()["id"]

        # The planner asks for exactly the occurrences on screen and learns which
        # already hold a plan, so it can show a record rather than a blank page.
        listed = self.client.get(
            "/sessions",
            headers=self.headers,
            params={"date_from": "2026-08-24", "date_to": "2026-08-24", "pool_slot_id": slot_id},
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row["id"] for row in listed.json()], [session_id])
        self.assertTrue(listed.json()[0]["has_plan"])

        # A shell with no plan is not a record; it is something to fill in.
        with SessionLocal() as db:
            shell = models.Session(date=date(2026, 8, 31), pool_slot_id=slot_id, status="active")
            db.add(shell)
            db.commit()
            shell_id = shell.id
        shell_row = self.client.get(
            "/sessions", headers=self.headers,
            params={"date_from": "2026-08-31", "date_to": "2026-08-31"},
        )
        self.assertFalse(shell_row.json()[0]["has_plan"])

        # Saving again without asking to replace leaves the original untouched.
        duplicate = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "date": "2026-08-24",
                "title": "Accidental second save",
                "pool_slot_id": slot_id,
                "groups": {"1": {"sets": "something else"}},
            },
        )
        self.assertEqual(duplicate.status_code, 201, duplicate.text)
        self.assertNotEqual(duplicate.json()["id"], session_id)
        self.assertEqual(
            self.client.get(f"/sessions/{session_id}", headers=self.headers).json()["title"],
            "Original threshold set",
        )
        self.client.delete(f"/sessions/{duplicate.json()['id']}", headers=self.headers)

        # A deliberate replace rewrites the same row instead of adding another.
        replaced = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "date": "2026-08-24",
                "title": "Replanned speed set",
                "pool_slot_id": slot_id,
                "replace_session_id": session_id,
                "groups": {"1": {"description": "Whole squad", "sets": "12 x 50 max"}},
            },
        )
        self.assertEqual(replaced.status_code, 201, replaced.text)
        self.assertEqual(replaced.json()["id"], session_id)
        self.assertEqual(replaced.json()["title"], "Replanned speed set")
        self.assertEqual(len(replaced.json()["groups"]), 1)
        self.assertEqual(replaced.json()["groups"][0]["sets"], {"raw": "12 x 50 max"})

        # Replacing across occurrences is refused rather than silently applied.
        wrong_target = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "date": "2026-08-31",
                "title": "Wrong day",
                "pool_slot_id": slot_id,
                "replace_session_id": session_id,
                "groups": {"1": {"sets": "nope"}},
            },
        )
        self.assertEqual(wrong_target.status_code, 409, wrong_target.text)

        for stale_id in (session_id, shell_id):
            self.client.delete(f"/sessions/{stale_id}", headers=self.headers)

    def test_register_commits_before_ai_and_protects_against_stale_retries(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Reliable Register Swimmer", squad="Test")
            session = models.Session(date=date(2032, 1, 8), title="Reliable Register", status="active")
            db.add_all([swimmer, session])
            db.commit()
            swimmer_id, session_id = swimmer.id, session.id

        first_payload = {
            "revision": "register-revision-one",
            "client_saved_at": "2032-01-08T18:00:00Z",
            "session_complete": False,
            "run_ai": True,
            "register_group_count": 2,
            "entries": [{"swimmer_id": swimmer_id, "attended": True}],
        }
        with patch(
            "backend.routers.sessions.claude_service.generate_session_predictions",
            side_effect=AssertionError("AI must not run inside the register request"),
        ):
            saved = self.client.put(
                f"/sessions/{session_id}/register", headers=self.headers, json=first_payload,
            )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()["saved"])
        self.assertEqual(saved.json()["revision"], first_payload["revision"])
        self.assertEqual(saved.json()["ai_operation"]["status"], "queued")
        first_operation_id = saved.json()["ai_operation"]["id"]

        repeated = self.client.put(
            f"/sessions/{session_id}/register", headers=self.headers, json=first_payload,
        )
        self.assertEqual(repeated.status_code, 200, repeated.text)
        self.assertEqual(repeated.json()["ai_operation"]["id"], first_operation_id)

        newer_payload = {
            **first_payload,
            "revision": "register-revision-two",
            "client_saved_at": "2032-01-08T18:01:00Z",
        }
        newer = self.client.put(
            f"/sessions/{session_id}/register", headers=self.headers, json=newer_payload,
        )
        second_operation_id = newer.json()["ai_operation"]["id"]
        stale = self.client.put(
            f"/sessions/{session_id}/register", headers=self.headers,
            json={
                **first_payload,
                "revision": "delayed-older-revision",
                "client_saved_at": "2032-01-08T17:59:00Z",
                "entries": [{"swimmer_id": swimmer_id, "attended": False}],
            },
        )
        self.assertEqual(stale.status_code, 200, stale.text)
        self.assertTrue(stale.json()["stale_ignored"])
        with SessionLocal() as db:
            entry = db.query(models.SessionEntry).filter(
                models.SessionEntry.session_id == session_id,
                models.SessionEntry.swimmer_id == swimmer_id,
            ).one()
            self.assertTrue(entry.attended)
            session_row = db.query(models.Session).filter(models.Session.id == session_id).one()
            self.assertEqual(session_row.register_group_count, 2)
            operation = db.query(models.AIOperation).filter(models.AIOperation.id == second_operation_id).one()
            operation.max_attempts = 1
            db.commit()

        with patch(
            "backend.services.ai_operations.claude_service.generate_session_predictions",
            side_effect=RuntimeError("Temporary provider failure"),
        ):
            self.assertTrue(process_operation(second_operation_id))
        operations = self.client.get("/ai-operations", headers=self.headers)
        failed = next(item for item in operations.json()["items"] if item["id"] == second_operation_id)
        self.assertEqual(failed["status"], "failed")
        self.assertIn("Temporary provider failure", failed["error"])
        retried = self.client.post(
            f"/ai-operations/{second_operation_id}/retry", headers=self.headers,
        )
        self.assertEqual(retried.status_code, 200, retried.text)
        self.assertEqual(retried.json()["status"], "queued")
        self.assertEqual(retried.json()["attempts"], 0)

        with SessionLocal() as db:
            db.query(models.AIOperation).filter(models.AIOperation.entity_id == session_id).delete()
            db.query(models.SessionEntry).filter(models.SessionEntry.session_id == session_id).delete()
            db.query(models.Session).filter(models.Session.id == session_id).delete()
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_foreground_ai_calls_are_visible_in_operations_history(self):
        fake_response = SimpleNamespace(
            content=[SimpleNamespace(type="text", text="Visible response")],
            usage=SimpleNamespace(input_tokens=12, output_tokens=4),
        )
        fake_client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: fake_response))
        with patch("backend.services.claude_service._get_raw_client", return_value=fake_client):
            response = create_message(
                model=FAST_MODEL,
                operation="foreground_visibility_test",
                max_tokens=20,
                messages=[{"role": "user", "content": "test"}],
            )
        self.assertEqual(response.content[0].text, "Visible response")
        with SessionLocal() as db:
            operation = db.query(models.AIOperation).filter(
                models.AIOperation.operation_type == "foreground_visibility_test",
            ).order_by(models.AIOperation.id.desc()).first()
            self.assertIsNotNone(operation)
            self.assertEqual(operation.status, "completed")
            self.assertEqual(operation.payload["execution"], "foreground")
            db.delete(operation)
            db.query(models.AIUsageLog).filter(
                models.AIUsageLog.operation == "foreground_visibility_test",
            ).delete()
            db.commit()

    def test_profile_wizard_draft_is_recoverable_without_duplicate_ai_call(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Recoverable Interview Swimmer", squad="Test")
            db.add(swimmer)
            db.commit()
            swimmer_id = swimmer.id

        opening_response = SimpleNamespace(content=[SimpleNamespace(text="Opening question?")])
        with patch("backend.services.claude_service.get_client") as client:
            client.return_value.messages.create.return_value = opening_response
            opening = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/chat",
                headers=self.headers,
                json={"messages": []},
            )
        self.assertEqual(opening.status_code, 200, opening.text)

        history = [
            {"role": "assistant", "content": "Opening question?"},
            {"role": "user", "content": "A detailed coach answer."},
        ]
        reply_response = SimpleNamespace(content=[SimpleNamespace(text="Tailored follow-up?")])
        with patch("backend.services.claude_service.get_client") as client:
            client.return_value.messages.create.return_value = reply_response
            reply = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/chat",
                headers=self.headers,
                json={"messages": history},
            )
        self.assertEqual(reply.status_code, 200, reply.text)

        restored = self.client.get(
            f"/swimmers/{swimmer_id}/profile-wizard/draft",
            headers=self.headers,
        )
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertEqual(restored.json()["messages"][-1]["content"], "Tailored follow-up?")
        self.assertFalse(restored.json()["awaiting_reply"])

        with patch("backend.services.claude_service.get_client") as client:
            recovered = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/chat",
                headers=self.headers,
                json={"messages": history},
            )
            client.assert_not_called()
        self.assertTrue(recovered.json()["recovered"])
        self.assertEqual(recovered.json()["reply"], "Tailored follow-up?")

        discarded = self.client.delete(
            f"/swimmers/{swimmer_id}/profile-wizard/draft",
            headers=self.headers,
        )
        self.assertEqual(discarded.status_code, 204, discarded.text)

        profile_json = {
            "physical": {
                "aerobic_base": "Holds aerobic pace and stroke shape across sustained work.",
                "strengths": "This non-foundation field must be ignored.",
            },
            "psychological": {
                "motivation_style": "Engages most when progress is made visible.",
                "notes": "This non-foundation field must be ignored.",
            },
        }
        save_response = SimpleNamespace(content=[SimpleNamespace(text=json.dumps(profile_json))])
        with patch("backend.services.claude_service.get_client") as client:
            client.return_value.messages.create.return_value = save_response
            saved = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/save",
                headers=self.headers,
                json={"messages": history},
            )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertIn("API interview", saved.json()["change_summary"])
        with SessionLocal() as db:
            swimmer = db.get(models.Swimmer, swimmer_id)
            self.assertEqual(
                swimmer.physical_profile["aerobic_base"],
                "Holds aerobic pace and stroke shape across sustained work.",
            )
            self.assertNotIn("strengths", swimmer.physical_profile)
            self.assertEqual(
                swimmer.psychological_profile["motivation_style"],
                "Engages most when progress is made visible.",
            )
            self.assertNotIn("notes", swimmer.psychological_profile)
            self.assertEqual(db.query(models.ProfileWizardDraft).filter(
                models.ProfileWizardDraft.swimmer_id == swimmer_id,
            ).count(), 0)

    def test_profile_interview_brings_in_the_staff(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Staff Interview Swimmer", squad="Test")
            db.add(swimmer)
            db.commit()
            swimmer_id = swimmer.id

        agenda_prompts = []

        def staff(system, user, max_tokens, operation):
            if operation.startswith("interview_agenda_"):
                agenda_prompts.append(system)
            if operation == "interview_agenda_physiologist":
                return {"questions": [{"area": "fatigue and recovery",
                                       "question": "How does she look by Friday in a heavy week?",
                                       "why": "load rose 20% in the last fortnight"}]}
            if operation == "interview_hear_physiologist":
                return {"note": "That fits the load jump in her last fortnight.",
                        "follow_up": "Does she sleep badly in those weeks?"}
            if operation == "interview_hear_analyst":
                return {"note": "Her 200 back half has slowed at the last two meets.", "follow_up": None}
            return None

        opening = SimpleNamespace(content=[SimpleNamespace(
            text="The physiologist wants to know: how does she look by Friday in a heavy week?\n[[ASKING_FOR s1]]",
        )])
        with patch("backend.services.interview_staff._ask", side_effect=staff), \
                patch("backend.services.claude_service.get_client") as client:
            client.return_value.messages.create.return_value = opening
            started = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/chat",
                headers=self.headers, json={"messages": []},
            )
        self.assertEqual(started.status_code, 200, started.text)
        body = started.json()
        self.assertNotIn("[[ASKING_FOR", body["reply"])
        self.assertEqual(body["messages"][-1]["asks_for"], "s1")
        self.assertEqual(body["staff_questions"][0]["role"], "physiologist")
        self.assertEqual(body["staff_questions"][0]["status"], "asked")
        system_prompt = client.return_value.messages.create.call_args.kwargs["system"]
        self.assertIn("How does she look by Friday in a heavy week?", system_prompt)
        self.assertIn("[[ASKING_FOR <id>]]", system_prompt)
        # The foundation is background, not a review of the season.
        self.assertIn("Never ask about attendance, how many sessions they have done, yardage", system_prompt)
        self.assertNotIn("recent_session_observations", system_prompt)
        self.assertEqual(len(agenda_prompts), 3)
        for prompt in agenda_prompts:
            self.assertIn("Never ask about this season's attendance", prompt)
            self.assertNotIn("Ground each question in your data", prompt)

        # The coach answers the physiologist and asks the analyst directly.
        history = [*body["messages"], {"role": "user", "content": "Flat by Friday. What does the analyst think?"}]
        follow = SimpleNamespace(content=[SimpleNamespace(text="Next question?")])
        with patch("backend.services.interview_staff._ask", side_effect=staff), \
                patch("backend.services.claude_service.get_client") as client:
            client.return_value.messages.create.return_value = follow
            answered = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/chat",
                headers=self.headers, json={"messages": history},
            )
        self.assertEqual(answered.status_code, 200, answered.text)
        body = answered.json()
        speakers = [m.get("speaker") for m in body["messages"] if m.get("speaker")]
        self.assertEqual(speakers, ["physiologist", "analyst"])
        statuses = {q["id"]: q["status"] for q in body["staff_questions"]}
        self.assertEqual(statuses, {"s1": "answered", "s2": "open"})
        # Colleagues' messages reach the interviewer as one assistant turn, labelled.
        sent = client.return_value.messages.create.call_args.kwargs["messages"]
        self.assertEqual([m["role"] for m in sent], ["assistant", "user"])
        system_prompt = client.return_value.messages.create.call_args.kwargs["system"]
        self.assertIn("Does she sleep badly in those weeks?", system_prompt)

        # Replaying the same history recovers the staff's messages too.
        with patch("backend.services.claude_service.get_client") as client:
            recovered = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/chat",
                headers=self.headers, json={"messages": history},
            )
            client.assert_not_called()
        self.assertEqual(recovered.json()["messages"], body["messages"])

        saved_json = {"physical": {"fatigue_profile": "Flat by Friday in heavy weeks."}, "psychological": {}}
        with patch("backend.services.claude_service.get_client") as client:
            client.return_value.messages.create.return_value = SimpleNamespace(
                content=[SimpleNamespace(text=json.dumps(saved_json))])
            saved = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/save",
                headers=self.headers, json={"messages": body["messages"]},
            )
        self.assertEqual(saved.status_code, 200, saved.text)
        with SessionLocal() as db:
            notes = db.query(models.StaffNote).filter(
                models.StaffNote.trigger == "profile_interview",
            ).all()
            kept = [n for n in notes if swimmer_id in (n.swimmer_ids or [])]
            self.assertEqual(sorted(n.role for n in kept), ["analyst", "physiologist"])

    def test_live_interview_turn_streams_staff_then_sentences_and_saves(self):
        from unittest.mock import MagicMock
        from backend.services.interview_live import Sentences

        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Live Interview Swimmer", squad="Test")
            db.add(swimmer)
            db.commit()
            swimmer_id = swimmer.id

        def staff(system, user, max_tokens, operation):
            if operation == "interview_agenda_physiologist":
                return {"questions": [{"area": "fatigue and recovery",
                                       "question": "How does she cope with a hard week?", "why": "recovery"}]}
            if operation == "interview_hear_physiologist":
                return {"note": "I'll watch her recovery after hard days.", "follow_up": None}
            return None

        class FakeStream:
            def __init__(self, chunks):
                self.chunks = chunks

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            @property
            def text_stream(self):
                return iter(self.chunks)

            def get_final_message(self):
                return SimpleNamespace(usage=None)

        def live(history, chunks, spoken=True):
            raw = MagicMock()
            raw.messages.stream.side_effect = lambda **kwargs: FakeStream(chunks)
            with patch("backend.services.interview_staff._ask", side_effect=staff), \
                    patch("backend.services.claude_service._get_raw_client", return_value=raw):
                response = self.client.post(
                    f"/swimmers/{swimmer_id}/profile-wizard/chat-live",
                    headers=self.headers, json={"messages": history, "spoken": spoken},
                )
            self.assertEqual(response.status_code, 200, response.text)
            events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
            return events, raw.messages.stream.call_args.kwargs

        events, call = live([], ["Hi, I'm Sam. Fiona, our physiologist, ",
                                 "wants to know: how does she cope with a hard week?\n[[ASKING_FOR s1]]"])
        self.assertEqual([e["type"] for e in events], ["sentence", "sentence", "done"])
        self.assertEqual(events[0]["text"], "Hi, I'm Sam.")
        self.assertEqual(events[1]["text"],
                         "Fiona, our physiologist, wants to know: how does she cope with a hard week?")
        done = events[-1]
        self.assertEqual(done["messages"][-1]["asks_for"], "s1")
        self.assertNotIn("[[", done["reply"])
        self.assertIn("SPOKEN CONVERSATION", call["system"])

        history = [*done["messages"], {"role": "user", "content": "She's flat by Friday."}]
        events, call = live(history, ["Mm. ", "So by Friday she's flat. ", "How does she race at the weekend?"])
        types = [e["type"] for e in events]
        # The physiologist's note was ready in time, so it is heard first.
        self.assertEqual(types[0], "staff")
        self.assertFalse(events[0]["late"])
        self.assertEqual(events[0]["message"]["speaker"], "physiologist")
        self.assertEqual(types[-1], "done")
        self.assertEqual([e["text"] for e in events if e["type"] == "sentence"],
                         ["Mm.", "So by Friday she's flat.", "How does she race at the weekend?"])
        saved = events[-1]["messages"]
        self.assertEqual([m.get("speaker") for m in saved[-2:]], ["physiologist", None])
        self.assertEqual({q["id"]: q["status"] for q in events[-1]["staff_questions"]}, {"s1": "answered"})

        restored = self.client.get(f"/swimmers/{swimmer_id}/profile-wizard/draft", headers=self.headers).json()
        self.assertFalse(restored["awaiting_reply"])
        self.assertEqual(restored["messages"], saved)

        # A time is never split at its decimal point; a marker is held until it closes.
        cut = Sentences()
        self.assertEqual(cut.feed("Her best is 2:15.4 at county. Next"), ["Her best is 2:15.4 at county."])
        self.assertEqual(cut.feed(" question? Then [[READY_TO"), ["Next question?"])
        self.assertEqual(cut.feed("_SAVE]] done. Last"), ["Then done."])
        self.assertEqual(cut.flush(), ["Last"])

    def test_staff_answer_to_their_first_names_unless_a_swimmer_has_it(self):
        from backend.services.staff_room import ROSTER, addressed_roles
        names = [role.name for role in ROSTER.values()]
        self.assertEqual(len(set(names)), len(names), "every member of staff has their own name")
        self.assertTrue(all(names))
        with SessionLocal() as db:
            self.assertEqual(addressed_roles("Fiona, what do you make of that?", db), ["physiologist"])
            swimmer = models.Swimmer(name="Fiona Clash", squad="Test")
            db.add(swimmer)
            db.commit()
            try:
                self.assertEqual(addressed_roles("Fiona was flat today", db), [])
                self.assertEqual(addressed_roles("What does the physio think about Fiona?", db), ["physiologist"])
            finally:
                db.delete(swimmer)
                db.commit()

    def test_each_member_of_staff_speaks_in_their_own_voice(self):
        from backend.services import staff_voice
        staff_voice._cache.clear()
        audio = SimpleNamespace(read=lambda: b"mp3-bytes")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), \
                patch("openai.OpenAI") as openai_client:
            openai_client.return_value.audio.speech.create.return_value = audio
            first = self.client.post("/staff/speak", headers=self.headers,
                                     json={"text": "Her load jumped **20%**. [[ASKING_FOR s1]]",
                                           "speaker": "physiologist"})
            again = self.client.post("/staff/speak", headers=self.headers,
                                     json={"text": "Her load jumped **20%**. [[ASKING_FOR s1]]",
                                           "speaker": "physiologist"})
            analyst = self.client.post("/staff/speak", headers=self.headers,
                                       json={"text": "Her back half slowed.", "speaker": "analyst"})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.headers["content-type"], "audio/mpeg")
        self.assertEqual(first.content, b"mp3-bytes")
        self.assertEqual(again.content, b"mp3-bytes")
        calls = openai_client.return_value.audio.speech.create.call_args_list
        self.assertEqual(len(calls), 2, "a line already spoken is served from the cache")
        self.assertEqual(calls[0].kwargs["voice"], staff_voice.VOICES["physiologist"].base)
        self.assertEqual(calls[0].kwargs["input"], "Her load jumped 20% .")
        self.assertIn("Scottish", calls[0].kwargs["extra_body"]["instructions"])
        self.assertNotEqual(calls[1].kwargs["voice"], calls[0].kwargs["voice"])
        self.assertEqual(analyst.status_code, 200)

        voices = {voice.base for voice in staff_voice.VOICES.values()}
        self.assertEqual(len(voices), len(staff_voice.VOICES), "no two of the staff share a voice")

        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            unavailable = self.client.post("/staff/speak", headers=self.headers,
                                           json={"text": "Something new.", "speaker": "planner"})
        self.assertEqual(unavailable.status_code, 503)

    def test_chat_register_resolves_exact_recurring_slot_without_ai_guessing(self):
        target_date = date.today()
        day_name = target_date.strftime("%A")
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Register Flow Swimmer", squad="Register Test")
            unassigned = models.Swimmer(name="Full Squad Unassigned", squad="Register Test")
            inactive = models.Swimmer(
                name="Inactive Register Swimmer", squad="Register Test",
                active=False, status="inactive",
            )
            pm_slot = models.PoolSlot(
                day_of_week=target_date.weekday(), time="20:30", end_time="21:30",
                squad="Register Test", label=f"{day_name} PM", active=True,
            )
            am_slot = models.PoolSlot(
                day_of_week=target_date.weekday(), time="05:30", end_time="07:00",
                squad="Register Test", label=f"{day_name} AM", active=True,
            )
            db.add_all([swimmer, unassigned, inactive, pm_slot, am_slot])
            db.flush()
            swimmer_id = swimmer.id
            unassigned_id = unassigned.id
            inactive_id = inactive.id
            pm_slot_id, am_slot_id = pm_slot.id, am_slot.id
            db.add(models.SwimmerSlot(swimmer_id=swimmer_id, pool_slot_id=pm_slot_id))
            db.add(models.SwimmerException(
                swimmer_id=unassigned_id, reason="holiday",
                date_from=target_date, date_to=target_date,
                notes="Still shown on the register",
            ))
            db.commit()

        message = f"Can I do a register for {day_name} PM {target_date.strftime('%d %B %Y')}"
        with patch("backend.routers.ai_chat.get_client") as ai_client:
            response = self.client.post(
                "/ai-chat/messages", headers=self.headers,
                json={"message": message, "thread_id": None},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["topics_detected"], ["register"])
        self.assertEqual(payload["model_route"]["tier"], "deterministic")
        self.assertIn(f"{day_name} PM", payload["reply"])
        self.assertNotIn("Tuesday PM", payload["reply"] if day_name != "Tuesday" else "")
        self.assertEqual(payload["register_data"]["session_time"], "20:30")
        attendee_map = {row["id"]: row for row in payload["register_data"]["attendees"]}
        self.assertIn(swimmer_id, attendee_map)
        self.assertIn(unassigned_id, attendee_map)
        self.assertNotIn(inactive_id, attendee_map)
        self.assertTrue(attendee_map[swimmer_id]["usual_for_slot"])
        self.assertFalse(attendee_map[unassigned_id]["usual_for_slot"])
        self.assertEqual(attendee_map[unassigned_id]["exception_reason"], "holiday")
        self.assertIsNone(attendee_map[unassigned_id]["attended"])
        self.assertTrue(payload["register_data"]["created_from_slot"])
        ai_client.assert_not_called()

        register_response = self.client.get(
            f"/sessions/{payload['register_data']['session_id']}/register",
            headers=self.headers,
        )
        self.assertEqual(register_response.status_code, 200, register_response.text)
        register_map = {row["swimmer_id"]: row for row in register_response.json()}
        self.assertIn(unassigned_id, register_map)
        self.assertNotIn(inactive_id, register_map)
        self.assertFalse(register_map[unassigned_id]["usual_for_slot"])
        self.assertEqual(register_map[unassigned_id]["exception_reason"], "holiday")

        second = self.client.post(
            "/ai-chat/start-register", headers=self.headers,
            json={"message": message},
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["session_id"], payload["register_data"]["session_id"])
        self.assertFalse(second.json()["created_from_slot"])

        with SessionLocal() as db:
            sessions = db.query(models.Session).filter(
                models.Session.pool_slot_id == pm_slot_id,
                models.Session.date == target_date,
            ).all()
            self.assertEqual(len(sessions), 1)
            db.query(models.CoachAIMessage).filter(
                models.CoachAIMessage.message.in_([message, payload["reply"]]),
            ).delete(synchronize_session=False)
            db.query(models.Session).filter(models.Session.id == sessions[0].id).delete()
            db.query(models.SwimmerSlot).filter(
                models.SwimmerSlot.pool_slot_id.in_([pm_slot_id, am_slot_id]),
            ).delete(synchronize_session=False)
            db.query(models.SwimmerException).filter(
                models.SwimmerException.swimmer_id == unassigned_id,
            ).delete(synchronize_session=False)
            db.query(models.PoolSlot).filter(
                models.PoolSlot.id.in_([pm_slot_id, am_slot_id]),
            ).delete(synchronize_session=False)
            db.query(models.Swimmer).filter(
                models.Swimmer.id.in_([swimmer_id, unassigned_id, inactive_id]),
            ).delete(synchronize_session=False)
            db.commit()

    def test_chat_cancellation_resolves_then_requires_calendar_confirmation(self):
        target_date = date.today()
        day_name = target_date.strftime("%A")
        with SessionLocal() as db:
            slot = models.PoolSlot(
                day_of_week=target_date.weekday(), time="04:41", end_time="05:41",
                squad="Cancellation Test", label=f"{day_name} AM cancellation test", active=True,
            )
            db.add(slot)
            db.commit()
            slot_id = slot.id

        message = f"Cancel the {day_name} AM session {target_date.strftime('%d %B %Y')} because it is a bank holiday"
        try:
            with patch("backend.routers.ai_chat.get_client") as ai_client:
                response = self.client.post(
                    "/ai-chat/messages", headers=self.headers,
                    json={"message": message, "thread_id": None},
                )
            self.assertEqual(response.status_code, 200, response.text)
            payload = response.json()
            self.assertEqual(payload["topics_detected"], ["session_cancellation"])
            self.assertEqual(payload["cancellation_data"]["slot_id"], slot_id)
            self.assertEqual(payload["cancellation_data"]["suggested_reason"], "Public holiday")
            ai_client.assert_not_called()

            with SessionLocal() as db:
                self.assertIsNone(db.query(models.Session).filter(
                    models.Session.pool_slot_id == slot_id,
                    models.Session.date == target_date,
                ).first())

            confirmed = self.client.post(
                "/sessions/calendar/cancel", headers=self.headers,
                json={
                    "date": target_date.isoformat(), "pool_slot_id": slot_id,
                    "reason": "Public holiday",
                },
            )
            self.assertEqual(confirmed.status_code, 201, confirmed.text)
            self.assertEqual(confirmed.json()["cancel_reason"], "Public holiday")

            session_log = self.client.get("/sessions?limit=30", headers=self.headers)
            self.assertEqual(session_log.status_code, 200, session_log.text)
            cancelled_row = next(
                row for row in session_log.json()
                if row["pool_slot_id"] == slot_id and row["date"] == target_date.isoformat()
            )
            self.assertEqual(cancelled_row["status"], "cancelled")
            self.assertEqual(cancelled_row["title"], f"{day_name} AM cancellation test")
            self.assertEqual(cancelled_row["cancel_reason"], "Public holiday")

            with SessionLocal() as db:
                occurrence = db.query(models.Session).filter(
                    models.Session.pool_slot_id == slot_id,
                    models.Session.date == target_date,
                ).one()
                self.assertEqual(occurrence.status, "cancelled")
                self.assertEqual(occurrence.cancel_reason, "Public holiday")
                self.assertTrue(db.query(models.PoolSlot).filter(models.PoolSlot.id == slot_id).one().active)
        finally:
            with SessionLocal() as db:
                db.query(models.CoachAIMessage).filter(
                    models.CoachAIMessage.message == message,
                ).delete(synchronize_session=False)
                db.query(models.Session).filter(models.Session.pool_slot_id == slot_id).delete()
                db.query(models.PoolSlot).filter(models.PoolSlot.id == slot_id).delete()
                db.commit()

    def test_session_occurrence_can_be_dismissed_from_home_and_reopened(self):
        target_date = date.today()
        with SessionLocal() as db:
            slot = models.PoolSlot(
                day_of_week=target_date.weekday(), time="04:47", end_time="05:47",
                squad="Dismiss Test", label="Dismiss test slot", active=True,
            )
            db.add(slot)
            db.commit()
            slot_id = slot.id

        try:
            dismissed = self.client.post(
                "/sessions/calendar/dismiss", headers=self.headers,
                json={"date": target_date.isoformat(), "pool_slot_id": slot_id},
            )
            self.assertEqual(dismissed.status_code, 201, dismissed.text)
            session_id = dismissed.json()["session_id"]
            self.assertEqual(dismissed.json()["status"], "dismissed")

            calendar = self.client.get("/sessions/calendar", headers=self.headers)
            item = next(
                item for day in calendar.json() for item in day["items"]
                if item.get("slot_id") == slot_id
            )
            self.assertEqual(item["status"], "dismissed")

            reopened = self.client.post(
                "/sessions/calendar/start", headers=self.headers,
                json={"date": target_date.isoformat(), "pool_slot_id": slot_id},
            )
            self.assertEqual(reopened.status_code, 201, reopened.text)
            self.assertEqual(reopened.json()["id"], session_id)
            self.assertEqual(reopened.json()["status"], "active")
        finally:
            with SessionLocal() as db:
                db.query(models.Session).filter(models.Session.pool_slot_id == slot_id).delete()
                db.query(models.PoolSlot).filter(models.PoolSlot.id == slot_id).delete()
                db.commit()

    def test_register_date_parser_accepts_compact_ordinal_month(self):
        parsed = _extract_register_date("Monday PM 24thaugust", today=date(2026, 8, 24))
        self.assertEqual(parsed, date(2026, 8, 24))

    def test_session_context_uses_named_weekday_without_index_ambiguity(self):
        with SessionLocal() as db:
            monday = models.PoolSlot(
                day_of_week=0, time="20:30", end_time="21:30",
                label="Named Monday PM", active=True,
            )
            tuesday = models.PoolSlot(
                day_of_week=1, time="20:00", end_time="21:00",
                label="Named Tuesday PM", active=True,
            )
            swimmer = models.Swimmer(name="Context Assignment Swimmer", squad="Context Test")
            unregistered_session = models.Session(
                date=date.today(), start_time="20:30", end_time="21:30",
                title="Unregistered context occurrence", status="active",
            )
            db.add_all([monday, tuesday, swimmer, unregistered_session])
            db.flush()
            db.add(models.SwimmerSlot(swimmer_id=swimmer.id, pool_slot_id=monday.id))
            db.commit()
            monday_id, tuesday_id = monday.id, tuesday.id
            swimmer_id, session_id = swimmer.id, unregistered_session.id

            context = execute_tool(
                "get_session_context", {"day": "Monday", "time_period": "PM"}, db,
            )
            self.assertIn("Named Monday PM", context)
            self.assertNotIn("Named Tuesday PM", context)
            self.assertIn("planning hint only, not attendance", context)
            occurrence_line = next(
                line for line in context.splitlines()
                if "Unregistered context occurrence" in line
            )
            self.assertIn("NO REGISTER SUBMITTED", occurrence_line)

            db.query(models.SwimmerSlot).filter(models.SwimmerSlot.swimmer_id == swimmer_id).delete()
            db.query(models.Session).filter(models.Session.id == session_id).delete()
            db.query(models.PoolSlot).filter(
                models.PoolSlot.id.in_([monday_id, tuesday_id]),
            ).delete(synchronize_session=False)
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_agent_read_tools_return_compact_stored_evidence(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Agent Tool Swimmer", squad="Agent Test")
            db.add(swimmer)
            db.flush()
            db.add(models.SwimTime(
                swimmer_id=swimmer.id,
                event="100 Freestyle SCM",
                course="SCM",
                distance=100,
                stroke="Freestyle",
                time_seconds=64.25,
                date=__import__('datetime').date(2026, 8, 10),
            ))
            db.add_all([
                models.SwimTime(
                    swimmer_id=swimmer.id, event="50 Butterfly SCM", course="SCM",
                    distance=50, stroke="Butterfly", time_seconds=30.53,
                    date=__import__('datetime').date(2026, 7, 11),
                ),
                models.SwimTime(
                    swimmer_id=swimmer.id, event="100 Butterfly SCM", course="SCM",
                    distance=100, stroke="Butterfly", time_seconds=69.36,
                    date=__import__('datetime').date(2026, 7, 11),
                ),
            ])
            db.commit()

            found = json.loads(execute_tool("find_swimmer", {"name": "Agent Tool"}, db))
            self.assertEqual(found["matches"][0]["id"], swimmer.id)
            times = json.loads(execute_tool(
                "get_swim_times",
                {"swimmer_id": swimmer.id, "event": "100 Free"},
                db,
            ))
            self.assertEqual(times["times"][0]["time_seconds"], 64.25)
            fly_times = json.loads(execute_tool(
                "get_swim_times",
                {"swimmer_id": swimmer.id, "event": "50/100 fly"},
                db,
            ))
            self.assertEqual(
                {item["event"] for item in fly_times["times"]},
                {"50 Butterfly SCM", "100 Butterfly SCM"},
            )
            self.assertTrue(all(item["is_personal_best"] for item in fly_times["times"]))
            db.query(models.SwimTime).filter(models.SwimTime.swimmer_id == swimmer.id).delete()
            db.delete(swimmer)
            db.commit()

    def test_delete_swimmer_clears_all_linked_records(self):
        today = date.today()
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Cascade Delete Test Swimmer", squad="Test")
            session = models.Session(date=today, title="Cascade test")
            meet = models.Meet(name="Cascade Test Meet", date=today)
            macro = models.TrainingMacro(
                name="Cascade Test Macro", date_from=today, date_to=today,
            )
            db.add_all([swimmer, session, meet, macro])
            db.flush()
            pathway = models.PlanningPathway(macro_id=macro.id, name="Cascade Test Pathway")
            standard_set = models.QualificationStandardSet(
                meet_id=meet.id, name="Cascade Test Standards",
            )
            db.add_all([pathway, standard_set])
            db.flush()
            standard = models.QualificationStandard(
                standard_set_id=standard_set.id,
                event_name="100 Freestyle SCM", canonical_event="100 Freestyle SCM",
                course="SCM", standard_type="qualifying", time_seconds=60.0,
            )
            swim_time = models.SwimTime(
                swimmer_id=swimmer.id, event="100 Freestyle SCM",
                time_seconds=59.5, date=today,
            )
            recommendation = models.PlanningRecommendation(
                swimmer_id=swimmer.id, kind="swimmer_flag", title="Cascade flag",
                detail="Delete with swimmer", fingerprint=f"cascade-{swimmer.id}",
            )
            db.add_all([standard, swim_time, recommendation])
            db.flush()
            linked_rows = [
                models.SwimmerSessionLoad(
                    swimmer_id=swimmer.id, session_id=session.id, session_date=today,
                ),
                models.MeetEntry(
                    meet_id=meet.id, swimmer_id=swimmer.id,
                    event_name="100 Freestyle", canonical_event="100 Freestyle SCM",
                ),
                models.QualificationAssessment(
                    standard_set_id=standard_set.id, standard_id=standard.id,
                    swimmer_id=swimmer.id, best_time_id=swim_time.id, status="achieved",
                ),
                models.BenchmarkLog(
                    swimmer_id=swimmer.id, distance=100, stroke="free", effort="max",
                    time_seconds=59.5, date=today,
                ),
                models.SwimmerTarget(swimmer_id=swimmer.id, label="Cascade target"),
                models.SkillOutput(
                    skill_type="adaptation_review", swimmer_id=swimmer.id,
                    full_output="Cascade output",
                ),
                models.PathwayMembership(pathway_id=pathway.id, swimmer_id=swimmer.id),
                models.PlanningSnapshot(
                    macro_id=macro.id, pathway_id=pathway.id, swimmer_id=swimmer.id,
                    as_of_date=today,
                ),
                models.PlanningRecommendationEvent(
                    recommendation_id=recommendation.id, event_type="created",
                ),
            ]
            db.add_all(linked_rows)
            db.commit()
            swimmer_id = swimmer.id
            session_id = session.id
            meet_id = meet.id
            macro_id = macro.id
            recommendation_id = recommendation.id

        deleted = self.client.delete(f"/swimmers/{swimmer_id}", headers=self.headers)
        self.assertEqual(deleted.status_code, 204, deleted.text)

        with SessionLocal() as db:
            self.assertIsNone(db.get(models.Swimmer, swimmer_id))
            linked_models = (
                models.SwimTime, models.SwimmerSessionLoad, models.MeetEntry,
                models.QualificationAssessment, models.BenchmarkLog, models.SwimmerTarget,
                models.SkillOutput, models.PathwayMembership, models.PlanningSnapshot,
                models.PlanningRecommendation,
            )
            for model in linked_models:
                self.assertEqual(
                    db.query(model).filter(model.swimmer_id == swimmer_id).count(), 0,
                    f"{model.__name__} survived swimmer deletion",
                )
            self.assertEqual(
                db.query(models.PlanningRecommendationEvent).filter(
                    models.PlanningRecommendationEvent.recommendation_id == recommendation_id,
                ).count(),
                0,
            )
            db.delete(db.get(models.Session, session_id))
            db.delete(db.get(models.TrainingMacro, macro_id))
            db.delete(db.get(models.Meet, meet_id))
            db.commit()

    def test_availability_excuses_holidays_competitions_and_taper_rest(self):
        today = date.today()
        competition_day = today + timedelta(days=1)
        cancel_day = today + timedelta(days=2)
        taper_day = today + timedelta(days=3)
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Availability Test Swimmer", squad="Silver 1")
            slot = models.PoolSlot(
                day_of_week=today.weekday(), time="05:55", end_time="07:00",
                squad="Availability Test", label="Availability slot", active=True,
            )
            db.add_all([swimmer, slot])
            db.flush()
            swimmer_id, slot_id = swimmer.id, slot.id
            db.add(models.SwimmerSlot(swimmer_id=swimmer_id, pool_slot_id=slot_id))
            session = models.Session(
                date=today, squad="Availability Test", start_time="05:55",
                status="completed", pool_slot_id=slot_id,
            )
            db.add(session)
            db.flush()
            db.add(models.SessionEntry(
                session_id=session.id, swimmer_id=swimmer_id, attended=False,
            ))
            cancel_session = models.Session(
                date=cancel_day, squad="Availability Test", start_time="05:55",
                status="planned",
            )
            db.add(cancel_session)
            db.commit()
            session_id = session.id
            cancel_session_id = cancel_session.id

        holiday = self.client.post(
            f"/schedule/swimmers/{swimmer_id}/exceptions", headers=self.headers,
            json={
                "reason": "holiday", "date_from": today.isoformat(),
                "date_to": today.isoformat(), "notes": "Start-of-season holiday",
            },
        )
        self.assertEqual(holiday.status_code, 201, holiday.text)
        holiday_id = holiday.json()["id"]

        invalid_update = self.client.put(
            f"/schedule/swimmers/{swimmer_id}/exceptions/{holiday_id}", headers=self.headers,
            json={
                "reason": "holiday", "date_from": (today + timedelta(days=1)).isoformat(),
                "date_to": today.isoformat(), "notes": "Invalid range",
            },
        )
        self.assertEqual(invalid_update.status_code, 422, invalid_update.text)
        updated_holiday = self.client.put(
            f"/schedule/swimmers/{swimmer_id}/exceptions/{holiday_id}", headers=self.headers,
            json={
                "reason": "holiday", "date_from": (today - timedelta(days=1)).isoformat(),
                "date_to": (today + timedelta(days=1)).isoformat(), "notes": "Corrected holiday dates",
            },
        )
        self.assertEqual(updated_holiday.status_code, 200, updated_holiday.text)
        self.assertEqual(updated_holiday.json()["date_from"], (today - timedelta(days=1)).isoformat())
        self.assertEqual(updated_holiday.json()["date_to"], (today + timedelta(days=1)).isoformat())
        self.assertEqual(updated_holiday.json()["notes"], "Corrected holiday dates")

        expected = self.client.get(
            f"/schedule/expected/{today.isoformat()}?squad=Availability%20Test",
            headers=self.headers,
        )
        self.assertEqual(expected.status_code, 200, expected.text)
        expected_row = next(row for row in expected.json() if row["id"] == swimmer_id)
        self.assertFalse(expected_row["expected"])
        self.assertEqual(expected_row["availability"]["label"], "Holiday")

        stats = self.client.get(
            f"/swimmers/{swimmer_id}/attendance-stats", headers=self.headers,
        )
        self.assertEqual(stats.status_code, 200, stats.text)
        self.assertEqual(stats.json()["overall_total"], 0)
        self.assertEqual(stats.json()["overall_excused"], 1)

        meet = self.client.post(
            "/meets", headers=self.headers,
            json={"name": "Availability Test Meet", "date": competition_day.isoformat()},
        )
        self.assertEqual(meet.status_code, 201, meet.text)
        meet_id = meet.json()["id"]
        target = self.client.post(
            f"/meets/{meet_id}/targets", headers=self.headers,
            json={"swimmer_id": swimmer_id, "events": ["100 Freestyle"], "priority": "B"},
        )
        self.assertEqual(target.status_code, 201, target.text)

        report = self.client.get("/dashboard/availability?days=7", headers=self.headers)
        self.assertEqual(report.status_code, 200, report.text)
        swimmer_items = [item for item in report.json()["items"] if item["swimmer_id"] == swimmer_id]
        self.assertTrue(any(item["reason"] == "holiday" and item["is_current"] for item in swimmer_items))
        competition = next(item for item in swimmer_items if item["reason"] == "competition")
        self.assertEqual(competition["detail"], "Availability Test Meet")
        self.assertEqual(competition["source"], "meet_entry")

        with SessionLocal() as tool_db:
            cancelled = execute_tool(
                "cancel_session",
                {"session_id": cancel_session_id, "reason": "Public holiday"},
                tool_db,
            )
        self.assertIn("Cancelled session", cancelled)
        with SessionLocal() as db:
            row = db.get(models.Session, cancel_session_id)
            self.assertEqual(row.status, "cancelled")
            self.assertEqual(row.cancel_reason, "Public holiday")

        with SessionLocal() as tool_db:
            saved = execute_tool(
                "add_swimmer_availability",
                {
                    "swimmer_id": swimmer_id, "reason": "taper_rest",
                    "date_from": taper_day.isoformat(), "date_to": taper_day.isoformat(),
                    "notes": "Planned pre-meet rest",
                },
                tool_db,
            )
        self.assertIn("taper rest", saved)

        with SessionLocal() as db:
            db.query(models.SessionEntry).filter(models.SessionEntry.session_id == session_id).delete()
            db.query(models.Session).filter(models.Session.id.in_([session_id, cancel_session_id])).delete(
                synchronize_session=False,
            )
            db.query(models.SwimmerSlot).filter(models.SwimmerSlot.swimmer_id == swimmer_id).delete()
            db.query(models.SwimmerException).filter(models.SwimmerException.swimmer_id == swimmer_id).delete()
            db.query(models.SwimmerLoadEvent).filter(models.SwimmerLoadEvent.swimmer_id == swimmer_id).delete()
            db.query(models.MeetEntry).filter(models.MeetEntry.swimmer_id == swimmer_id).delete()
            db.query(models.MeetTarget).filter(models.MeetTarget.swimmer_id == swimmer_id).delete()
            db.query(models.Meet).filter(models.Meet.id == meet_id).delete()
            db.query(models.PoolSlot).filter(models.PoolSlot.id == slot_id).delete()
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_raw_migration_types_are_portable_to_postgres(self):
        self.assertEqual(
            _portable_column_type("DATETIME", "postgresql"),
            "TIMESTAMP WITH TIME ZONE",
        )
        self.assertEqual(
            _portable_column_type("BOOLEAN DEFAULT 0", "postgresql"),
            "BOOLEAN DEFAULT FALSE",
        )
        self.assertEqual(_portable_column_type("DATETIME", "sqlite"), "DATETIME")

    def test_conversation_action_suggests_confirmed_profile_update_locally(self):
        swimmer = SimpleNamespace(id=42, name="Test Swimmer")
        action = _conversation_action(
            "She responds well to aerobic work but needs encouragement late in the week.",
            {"biological"},
            [
                {"role": "user", "content": "Let's discuss Test Swimmer."},
                {"role": "assistant", "content": "What have you noticed?"},
                {"role": "user", "content": "She responds well to aerobic work."},
            ],
            [swimmer],
        )
        self.assertEqual(action["intent"], "athlete_profile_update")
        self.assertEqual(action["swimmer_id"], 42)

    def test_conversation_action_routes_explicit_targets_to_formal_review(self):
        swimmer = SimpleNamespace(id=42, name="Test Swimmer")
        topics = detect_topics(
            "Set Test Swimmer a target of 56.75 for 100 back by 7 November.",
            [],
        )
        self.assertIn("benchmark", topics)
        action = _conversation_action(
            "Set Test Swimmer a target of 56.75 for 100 back by 7 November.",
            topics,
            [{"role": "user", "content": "Let's set Test Swimmer a race target."}],
            [swimmer],
        )
        self.assertEqual(action["intent"], "formal_target_capture")
        self.assertEqual(action["swimmer_id"], 42)
        self.assertIn("Review formal target", action["suggested_action"])

    def test_chat_target_preview_requires_confirmation_before_saving(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Target Chat Swimmer", squad="Agent Test")
            db.add(swimmer)
            db.commit()
            swimmer_id = swimmer.id

        extracted = [{
            "type": "target",
            "swimmer_id": swimmer_id,
            "label": "100m backstroke race target",
            "description": "Winter regional target",
            "distance": 100,
            "stroke": "back",
            "effort": "race",
            "target_time_seconds": 56.75,
            "deadline": "2026-11-07",
        }]
        with patch(
            "backend.routers.ai_chat.extract_benchmark_items_from_conversation",
            return_value=extracted,
        ):
            preview = self.client.post(
                "/ai-chat/actions/preview-target",
                headers=self.headers,
                json={
                    "swimmer_id": swimmer_id,
                    "conversation": "Set a 56.75 target for 100 back by 7 November.",
                },
            )
        with patch(
            "backend.services.claude_service.extract_benchmark_items_from_conversation",
            return_value=extracted,
        ):
            wrong_action = self.client.post(
                "/ai-chat/actions/save-benchmark",
                headers=self.headers,
                json={"swimmer_id": swimmer_id, "conversation": "This is a target, not an observed time."},
            )

        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(wrong_action.status_code, 200, wrong_action.text)
        self.assertEqual(wrong_action.json()["saved"], [])
        draft = preview.json()["target"]
        self.assertEqual(draft["swimmer_id"], swimmer_id)
        self.assertEqual(draft["target_time_seconds"], 56.75)
        self.assertEqual(draft["deadline"], "2026-11-07")
        with SessionLocal() as db:
            self.assertEqual(
                db.query(models.SwimmerTarget).filter(
                    models.SwimmerTarget.swimmer_id == swimmer_id,
                ).count(),
                0,
            )

        saved = self.client.post(
            "/benchmarks/targets",
            headers=self.headers,
            json={key: value for key, value in draft.items() if key != "swimmer_name"},
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        target_id = saved.json()["id"]

        with patch(
            "backend.routers.ai_chat.extract_benchmark_items_from_conversation",
            return_value=extracted,
        ):
            duplicate_preview = self.client.post(
                "/ai-chat/actions/preview-target",
                headers=self.headers,
                json={"swimmer_id": swimmer_id, "conversation": "Repeat the same target."},
            )
        self.assertEqual(duplicate_preview.json()["possible_duplicate_id"], target_id)

        with SessionLocal() as db:
            db.query(models.SwimmerTarget).filter(models.SwimmerTarget.id == target_id).delete()
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_existing_profile_evidence_is_previewed_before_confirmed_foundation_save(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(
                name="Foundation Carryover Swimmer",
                squad="Agent Test",
                physical_profile={"aerobic_base": "Coach-confirmed aerobic foundation"},
            )
            db.add(swimmer)
            db.flush()
            swimmer_id = swimmer.id
            db.add(models.SwimmerProfileVersion(
                swimmer_id=swimmer_id,
                profile_type="technical",
                data={
                    "race_execution": "Even early pacing with a late technical fade.",
                    "coachability": "Responds quickly to concise technical cues.",
                },
                change_summary="Existing technical evidence",
                obs_count=1,
            ))
            db.add(models.SwimmerProfileVersion(
                swimmer_id=swimmer_id,
                profile_type="training",
                data={
                    "aerobic": "Strong aerobic base across sustained work.",
                    "speed": "Strong kick and raw speed",
                    "fatigue_markers": "Stroke length shortens late in hard sets.",
                    "predictive_notes": "Responds best to short quality speed supported by aerobic work.",
                },
                change_summary="Existing training evidence",
                obs_count=2,
            ))
            db.add(models.SwimmerObservation(
                swimmer_id=swimmer_id,
                obs_type="general",
                date=date.today(),
                content="Responds quickly to concise technical cues.",
            ))
            db.add(models.CoachingNote(
                title="Carryover test note",
                body="Keep speed work technically clean.",
                swimmer_ids=[swimmer_id],
                swimmer_names=[swimmer.name],
                date_from=date.today(),
                date_to=date.today() + timedelta(days=7),
                active=True,
            ))
            db.commit()

        with patch("backend.services.claude_service.get_client") as ai_client:
            preview = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/draft-existing",
                headers=self.headers,
            )
        ai_client.assert_not_called()

        self.assertEqual(preview.status_code, 200, preview.text)
        draft = preview.json()
        self.assertEqual(
            draft["physical"]["aerobic_base"]["value"],
            "Coach-confirmed aerobic foundation",
        )
        self.assertEqual(draft["physical"]["aerobic_base"]["confidence"], "confirmed")
        self.assertEqual(draft["physical"]["sprint_tendency"]["value"], "Strong kick and raw speed")
        self.assertEqual(draft["physical"]["sprint_tendency"]["confidence"], "supported")
        self.assertEqual(
            draft["physical"]["race_pattern"]["value"],
            "Even early pacing with a late technical fade.",
        )
        self.assertEqual(
            draft["physical"]["fatigue_profile"]["value"],
            "Stroke length shortens late in hard sets.",
        )
        self.assertEqual(
            draft["psychological"]["coachability"]["value"],
            "Responds quickly to concise technical cues.",
        )
        self.assertEqual(draft["psychological"]["motivation_style"]["confidence"], "missing")
        self.assertFalse(draft["uses_ai"])
        self.assertEqual(draft["method"], "direct_profile_carryover")
        self.assertEqual(draft["source_counts"]["living_profiles"], 2)
        self.assertEqual(draft["source_counts"]["observations"], 1)
        self.assertEqual(draft["source_counts"]["coaching_notes"], 1)

        fake_response = SimpleNamespace(content=[SimpleNamespace(
            text="Given the late-set stroke shortening already observed, what recovery pattern do you see before technique returns?",
        )])
        with patch("backend.services.claude_service.get_client") as client:
            client.return_value.messages.create.return_value = fake_response
            tailored = self.client.post(
                f"/swimmers/{swimmer_id}/profile-wizard/chat",
                headers=self.headers,
                json={"messages": [
                    {"role": "assistant", "content": "What happens to stroke length when fatigue arrives?"},
                    {"role": "user", "content": "It shortens late in threshold sets."},
                ]},
            )
        self.assertEqual(tailored.status_code, 200, tailored.text)
        system_prompt = client.return_value.messages.create.call_args.kwargs["system"]
        self.assertIn("Foundation Carryover Swimmer", system_prompt)
        self.assertIn("Stroke length shortens late in hard sets", system_prompt)
        self.assertIn("QUESTIONS ALREADY ASKED", system_prompt)
        self.assertIn("What happens to stroke length when fatigue arrives?", system_prompt)
        self.assertIn("Do not ask a question that is semantically equivalent", system_prompt)

        repeated_response = SimpleNamespace(content=[SimpleNamespace(
            text="What happens to stroke length when fatigue arrives?",
        )])
        corrected_response = SimpleNamespace(content=[SimpleNamespace(
            text="Their technical cues appear to land quickly; what type of progress feedback keeps them most engaged?",
        )])
        with SessionLocal() as db:
            swimmer = db.get(models.Swimmer, swimmer_id)
            with patch("backend.services.claude_service.get_client") as client:
                client.return_value.messages.create.side_effect = [repeated_response, corrected_response]
                from backend.services import claude_service
                corrected = claude_service.wizard_chat(swimmer, [
                    {"role": "assistant", "content": "What happens to stroke length when fatigue arrives?"},
                    {"role": "user", "content": "It shortens late in threshold sets."},
                ], db)
            self.assertEqual(client.return_value.messages.create.call_count, 2)
            self.assertIn("progress feedback", corrected)

        with SessionLocal() as db:
            swimmer = db.get(models.Swimmer, swimmer_id)
            self.assertEqual(
                swimmer.physical_profile,
                {"aerobic_base": "Coach-confirmed aerobic foundation"},
            )

        saved = self.client.post(
            f"/swimmers/{swimmer_id}/profile-wizard/save-draft",
            headers=self.headers,
            json={
                "physical": {
                    "aerobic_base": "Coach-confirmed aerobic foundation",
                    "sprint_tendency": "Strong kick and raw speed",
                },
                "psychological": {
                    "coachability": "Responds quickly to concise technical cues",
                },
            },
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["profile_status"]["completed_areas"], 4)

        with SessionLocal() as db:
            swimmer = db.get(models.Swimmer, swimmer_id)
            self.assertEqual(swimmer.physical_profile["sprint_tendency"], "Strong kick and raw speed")
            self.assertEqual(
                swimmer.psychological_profile["coachability"],
                "Responds quickly to concise technical cues",
            )
            db.query(models.CoachingNote).filter(
                models.CoachingNote.title == "Carryover test note",
            ).delete()
            db.query(models.SwimmerObservation).filter(
                models.SwimmerObservation.swimmer_id == swimmer_id,
            ).delete()
            db.query(models.SwimmerProfileVersion).filter(
                models.SwimmerProfileVersion.swimmer_id == swimmer_id,
            ).delete()
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_profile_builder_json_import_previews_and_fills_blanks_without_overwriting(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(
                name="JSON Profile Swimmer",
                squad="Agent Test",
                physical_profile={"aerobic_base": "Existing coach-confirmed aerobic value"},
            )
            draft_swimmer = models.Swimmer(name="Draft JSON Swimmer", squad="Agent Test")
            db.add_all([swimmer, draft_swimmer])
            db.commit()
            swimmer_id = swimmer.id

        package = {
            "schema_version": 1,
            "source": "lanewatch-profile-builder",
            "generated_at": date.today().isoformat(),
            "profiles": [
                {
                    "swimmer_name": "  JSON   Profile Swimmer ",
                    "review_status": "coach_confirmed",
                    "physical": {
                        "aerobic_base": "Incoming value must not overwrite",
                        "sprint_tendency": "Sharp first 15m with speed drop-off after 25m.",
                    },
                    "psychological": {
                        "coachability": "Applies concise feedback quickly and retains it.",
                    },
                    "notes": "Reviewed in the dedicated profile interview.",
                },
                {
                    "swimmer_name": "Draft JSON Swimmer",
                    "review_status": "draft",
                    "physical": {"aerobic_base": "Not yet approved"},
                    "psychological": {},
                },
                {
                    "swimmer_name": "Not On Roster",
                    "review_status": "coach_confirmed",
                    "physical": {"aerobic_base": "Cannot safely match"},
                    "psychological": {},
                },
            ],
        }

        preview = self.client.post(
            "/swimmers/profile-foundations/import/preview",
            headers=self.headers,
            json=package,
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        data = preview.json()
        self.assertEqual(data["summary"]["ready"], 1)
        self.assertEqual(data["summary"]["unmatched_or_invalid"], 2)
        self.assertEqual(data["summary"]["with_conflicts"], 1)
        self.assertEqual(data["summary"]["fields_to_add"], 3)
        row = data["rows"][0]
        self.assertEqual(row["matched_swimmer_id"], swimmer_id)
        self.assertEqual(row["conflicts"], ["physical.aerobic_base"])
        self.assertEqual(
            row["fillable_fields"],
            ["physical.sprint_tendency", "psychological.coachability"],
        )

        confirmed = self.client.post(
            "/swimmers/profile-foundations/import/confirm",
            headers=self.headers,
            json=package,
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(confirmed.json()["imported_count"], 1)
        self.assertEqual(confirmed.json()["skipped_count"], 2)
        self.assertEqual(confirmed.json()["fields_added"], 2)

        with SessionLocal() as db:
            swimmer = db.get(models.Swimmer, swimmer_id)
            self.assertEqual(
                swimmer.physical_profile["aerobic_base"],
                "Existing coach-confirmed aerobic value",
            )
            self.assertEqual(
                swimmer.physical_profile["sprint_tendency"],
                "Sharp first 15m with speed drop-off after 25m.",
            )
            self.assertEqual(
                swimmer.psychological_profile["coachability"],
                "Applies concise feedback quickly and retains it.",
            )
            version = db.query(models.SwimmerProfileVersion).filter(
                models.SwimmerProfileVersion.swimmer_id == swimmer_id,
                models.SwimmerProfileVersion.profile_type == "wizard",
            ).one()
            self.assertIn("lanewatch-profile-builder", version.change_summary)
            db.query(models.SwimmerProfileVersion).filter(
                models.SwimmerProfileVersion.swimmer_id == swimmer_id,
            ).delete()
            db.query(models.Swimmer).filter(
                models.Swimmer.name.in_(["JSON Profile Swimmer", "Draft JSON Swimmer"]),
            ).delete(synchronize_session=False)
            db.commit()

    def test_confirmed_chat_profile_update_uses_one_incremental_synthesis(self):
        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Profile Chat Swimmer", squad="Agent Test")
            db.add(swimmer)
            db.commit()
            swimmer_id = swimmer.id

        with patch(
            "backend.routers.ai_chat.save_wizard_profile",
            return_value={"id": 99, "profile_type": "wizard"},
        ) as save_profile:
            response = self.client.post(
                "/ai-chat/actions/update-athlete-profile",
                headers=self.headers,
                json={
                    "swimmer_id": swimmer_id,
                    "messages": [
                        {"role": "user", "content": "She responds well to aerobic work."},
                        {"role": "assistant", "content": "I'll remember that once you confirm."},
                    ],
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(save_profile.call_args.kwargs["preserve_existing"])

        with SessionLocal() as db:
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_the_main_chat_is_answered_by_the_member_of_staff_whose_job_it_is(self):
        calls = []

        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Resolver Alice", squad="Agent Test")
            db.add(swimmer)
            db.commit()
            swimmer_id = swimmer.id

        def fake_create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="[Tom, Performance Analyst] Her latest was 31.20.")],
                stop_reason="end_turn",
            )

        fake_client = SimpleNamespace(messages=SimpleNamespace(create=fake_create))
        with patch("backend.services.claude_service.get_client", return_value=fake_client),                 patch("backend.services.staff_meeting._ask", return_value={"lead": "analyst"}) as chair:
            response = self.client.post(
                "/ai-chat/messages",
                headers=self.headers,
                json={"message": "What was Resolver Alice's latest time?"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        chair.assert_called_once()
        self.assertEqual(body["speaker"], "analyst")
        self.assertEqual(body["reply"], "Her latest was 31.20.", "the copied name tag is dropped")
        self.assertEqual(body["model_route"]["reason"], "staff_meeting:analyst")
        captured = calls[0]
        self.assertEqual(captured["operation"], "staff_meeting_analyst")
        tool_names = {tool["name"] for tool in captured["tools"]}
        self.assertTrue({"get_meet", "propose", "open_page", "ask_colleague", "analyse_gala"} <= tool_names)
        # The system prompt is sent as cacheable blocks: a stable prefix
        # carrying the cache breakpoint, then the per-turn tail.
        blocks = captured["system"]
        self.assertIsInstance(blocks, list)
        self.assertEqual(blocks[0]["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("cache_control", blocks[-1])
        tail = blocks[-1]["text"]
        self.assertIn("Tom, the Performance Analyst", tail)
        self.assertIn("TODAY:", tail)
        self.assertNotIn("Tom, the Performance Analyst", blocks[0]["text"], "who answers changes per turn")

        with SessionLocal() as db:
            stored = db.query(models.CoachAIMessage).filter(models.CoachAIMessage.role == "assistant")                 .order_by(models.CoachAIMessage.id.desc()).first()
            self.assertEqual(stored.speaker, "analyst")
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_adaptive_history_and_compact_context_preserve_planning_depth(self):
        self.assertEqual(_history_limit_for_thread(None), GENERAL_HISTORY)
        self.assertEqual(
            _history_limit_for_thread(SimpleNamespace(thread_type="athlete_planning")),
            ATHLETE_HISTORY,
        )
        self.assertEqual(
            _history_limit_for_thread(SimpleNamespace(thread_type="season_plan")),
            MAX_HISTORY,
        )

        long_text = "Detailed coaching context. " * 500
        profile = SimpleNamespace(
            summary=(
                long_text
                + "\n**Motivations & Coaching Identity**\nHelping young people grow through the sport."
                + "\n**Communication & Relationships**\nDirect, calm and curious."
                + "\n**Session Style & Preferences**\nThree practical training groups."
                + "\n**Intensity & Terminology**\nThreshold means controlled repeatability."
                + "\n**Decision-making & Growth Edges**\nReview assumptions against observed response."
            ),
            ethos="Develop the athlete before chasing short-term results. " * 20,
            squad_state="The squad is rebuilding aerobic consistency. " * 20,
            targets="Regional and national qualification pathways. " * 20,
            current_focus="Aerobic base with technical quality under fatigue. " * 20,
        )
        compact = _coaching_context_for_prompt(profile)
        self.assertLessEqual(len(compact), COACHING_CONTEXT_CHAR_LIMIT)
        self.assertIn("Coaching Philosophy & Ethos", compact)
        self.assertIn("Session Style & Preferences", compact)
        self.assertIn("Decision-making & Growth Edges", compact)
        self.assertNotIn("Squad state", compact)
        self.assertNotIn("Current focus", compact)
        self.assertNotIn("Detailed coaching context", _coaching_context_for_prompt(profile, full=True))

    def test_coach_checkins_follow_milestones_and_reminder_mode(self):
        block_start = date(2031, 3, 1)
        block_end = date(2031, 3, 28)
        midpoint = date(2031, 3, 14)
        with SessionLocal() as db:
            macro = models.TrainingMacro(
                name="Check-in test macro", date_from=block_start, date_to=date(2031, 6, 1),
            )
            db.add(macro)
            db.flush()
            block = models.SeasonBlock(
                macro_id=macro.id, name="Check-in test meso", phase_type="build",
                date_from=block_start, date_to=block_end,
            )
            db.add(block)
            db.commit()
            macro_id = macro.id
            block_id = block.id

        settings = self.client.get("/coach-checkins/settings", headers=self.headers)
        self.assertEqual(settings.status_code, 200, settings.text)
        self.assertEqual(settings.json()["mode"], "scheduled")

        due = self.client.get(
            "/coach-checkins/due", headers=self.headers, params={"as_of": midpoint.isoformat()},
        )
        self.assertEqual(due.status_code, 200, due.text)
        milestone_key = f"meso_midpoint:meso:{block_id}"
        target = next(item for item in due.json()["items"] if item["milestone_key"] == milestone_key)

        started = self.client.post("/coach-checkins/start", headers=self.headers, json=target)
        self.assertEqual(started.status_code, 201, started.text)
        repeated = self.client.post("/coach-checkins/start", headers=self.headers, json=target)
        self.assertEqual(repeated.status_code, 201, repeated.text)
        self.assertEqual(repeated.json()["id"], started.json()["id"])

        skipped = self.client.post(
            f"/coach-checkins/{started.json()['id']}/skip", headers=self.headers,
        )
        self.assertEqual(skipped.status_code, 200, skipped.text)
        after_skip = self.client.get(
            "/coach-checkins/due", headers=self.headers, params={"as_of": midpoint.isoformat()},
        )
        self.assertNotIn(milestone_key, {item["milestone_key"] for item in after_skip.json()["items"]})

        monthly = self.client.put(
            "/coach-checkins/settings", headers=self.headers, json={"mode": "monthly_reminder"},
        )
        self.assertEqual(monthly.status_code, 200, monthly.text)
        monthly_due = self.client.get(
            "/coach-checkins/due", headers=self.headers, params={"as_of": midpoint.isoformat()},
        )
        self.assertEqual(monthly_due.json()["items"][0]["milestone_key"], "monthly:2031-03")

        disabled = self.client.put(
            "/coach-checkins/settings", headers=self.headers, json={"mode": "off"},
        )
        self.assertEqual(disabled.status_code, 200, disabled.text)
        off_due = self.client.get(
            "/coach-checkins/due", headers=self.headers, params={"as_of": midpoint.isoformat()},
        )
        self.assertEqual(off_due.json(), {"mode": "off", "items": []})

        adhoc = self.client.post(
            "/coach-checkins/start", headers=self.headers,
            json={"checkin_type": "adhoc", "title": "A difficult coaching thought"},
        )
        self.assertEqual(adhoc.status_code, 201, adhoc.text)
        adhoc_id = adhoc.json()["id"]
        with patch("backend.routers.coach_checkins.get_client") as ai_client:
            ai_client.return_value.messages.create.side_effect = [
                SimpleNamespace(content=[SimpleNamespace(type="text", text="What makes that feel difficult?")]),
                SimpleNamespace(content=[SimpleNamespace(type="text", text="The coach identified a useful next step.")]),
            ]
            reflected = self.client.post(
                f"/coach-checkins/{adhoc_id}/chat", headers=self.headers,
                json={"message": "I am uncertain whether my feedback is landing."},
            )
            self.assertEqual(reflected.status_code, 200, reflected.text)
            self.assertEqual(reflected.json()["reply"], "What makes that feel difficult?")
            completed = self.client.post(
                f"/coach-checkins/{adhoc_id}/complete", headers=self.headers,
            )
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(completed.json()["status"], "completed")
        self.assertIn("useful next step", completed.json()["summary"])

        with SessionLocal() as db:
            db.query(models.CoachCheckIn).filter(
                (models.CoachCheckIn.milestone_key.in_([milestone_key, "monthly:2031-03"]))
                | (models.CoachCheckIn.id == adhoc_id)
            ).delete(synchronize_session=False)
            db.query(models.CoachCheckInSettings).delete()
            db.query(models.SeasonBlock).filter(models.SeasonBlock.id == block_id).delete()
            db.query(models.TrainingMacro).filter(models.TrainingMacro.id == macro_id).delete()
            db.commit()

    def test_season_session_and_register_flows(self):
        swimmer = self.client.post(
            "/swimmers",
            headers=self.headers,
            json={"name": "Test Swimmer", "squad": "Performance"},
        )
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        swimmer_id = swimmer.json()["id"]

        macro = self.client.post(
            "/season/macros",
            headers=self.headers,
            json={
                "name": "2026/27 season",
                "squad": "Performance",
                "date_from": "2026-09-01",
                "date_to": "2027-07-31",
                "mesos": [{
                    "name": "Foundation",
                    "phase_type": "base",
                    "date_from": "2026-09-01",
                    "date_to": "2026-10-18",
                    "emphasis": {"aerobic": 60},
                }],
            },
        )
        self.assertEqual(macro.status_code, 201, macro.text)
        self.assertEqual(len(macro.json()["mesos"]), 1)
        self.assertEqual(macro.json()["mesos"][0]["date_from"], "2026-09-01")
        macro_id = macro.json()["id"]
        block_id = macro.json()["mesos"][0]["id"]

        micro = self.client.post(
            "/season/microcycles",
            headers=self.headers,
            json={
                "macro_id": macro_id,
                "block_id": block_id,
                "squad": "Performance",
                "week_start": "2026-09-07",
                "label": "Week 2 - Base loading",
                "sessions": [{"date": "2026-09-07", "day": "Monday", "session_type": "aerobic"}],
            },
        )
        self.assertEqual(micro.status_code, 201, micro.text)
        self.assertEqual(micro.json()["week_end"], "2026-09-13")
        micros = self.client.get(
            f"/season/microcycles?block_id={block_id}", headers=self.headers,
        )
        self.assertEqual(len(micros.json()), 1)

        meet = self.client.post(
            "/meets",
            headers=self.headers,
            json={"name": "Autumn Open", "date": "2026-09-19", "date_to": "2026-09-20"},
        )
        self.assertEqual(meet.status_code, 201, meet.text)
        meet_id = meet.json()["id"]
        timetable = self.client.post(
            f"/meets/{meet_id}/timetable",
            headers=self.headers,
            json={
                "name": "Saturday AM", "date": "2026-09-19",
                "warm_up_time": "08:00", "start_time": "09:00",
                "events": [{"number": "1", "name": "400 Freestyle"}],
            },
        )
        self.assertEqual(timetable.status_code, 201, timetable.text)
        meet_detail = self.client.get(f"/meets/{meet_id}", headers=self.headers)
        self.assertEqual(meet_detail.json()["timetable"][0]["events"][0]["name"], "400 Freestyle")

        session = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "date": "2026-09-07",
                "title": "Aerobic development",
                "squad": "Performance",
                "status": "active",
                "groups": {
                    "1": {
                        "description": "Main group",
                        "sets": "3 x 800 aerobic",
                        "volume_breakdown": {"aerobic": 2400},
                    }
                },
            },
        )
        self.assertEqual(session.status_code, 201, session.text)
        session_id = session.json()["id"]
        self.assertEqual(session.json()["register_group_count"], 1)

        changed_groups = self.client.put(
            f"/sessions/{session_id}", headers=self.headers,
            json={"register_group_count": 2},
        )
        self.assertEqual(changed_groups.status_code, 200, changed_groups.text)
        self.assertEqual(changed_groups.json()["register_group_count"], 2)
        invalid_groups = self.client.put(
            f"/sessions/{session_id}", headers=self.headers,
            json={"register_group_count": 9},
        )
        self.assertEqual(invalid_groups.status_code, 422, invalid_groups.text)
        restored_groups = self.client.put(
            f"/sessions/{session_id}", headers=self.headers,
            json={"register_group_count": 1},
        )
        self.assertEqual(restored_groups.status_code, 200, restored_groups.text)

        register = self.client.put(
            f"/sessions/{session_id}/register",
            headers=self.headers,
            json={
                "run_ai": False,
                "entries": [{
                    "swimmer_id": swimmer_id,
                    "attended": True,
                    "group_done": 1,
                    "coach_observation": "Held form throughout.",
                }],
            },
        )
        self.assertEqual(register.status_code, 200, register.text)
        saved = self.client.get(f"/sessions/{session_id}/register", headers=self.headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        entry = next(row for row in saved.json() if row["swimmer_id"] == swimmer_id)
        self.assertTrue(entry["attended"])
        self.assertEqual(entry["coach_observation"], "Held form throughout.")
        completed_session = self.client.get(f"/sessions/{session_id}", headers=self.headers)
        self.assertEqual(completed_session.json()["status"], "completed")

        record_ai_usage(
            "anthropic", "claude-haiku-4-5-20251001", "test_call",
            input_tokens=1000, output_tokens=100,
        )
        usage = self.client.get("/ai-chat/usage?days=30", headers=self.headers)
        self.assertEqual(usage.status_code, 200, usage.text)
        self.assertIn("estimated_cost_usd", usage.json()["totals"])
        self.assertGreaterEqual(usage.json()["totals"]["calls"], 1)
        self.assertGreater(usage.json()["totals"]["estimated_cost_usd"], 0)
        self.assertTrue(any(
            row["operation"] == "test_call" for row in usage.json()["by_operation"]
        ))
        self.assertEqual(
            sum(row["calls"] for row in usage.json()["by_model"]),
            usage.json()["totals"]["calls"],
        )
        self.assertEqual(
            sum(row["calls"] for row in usage.json()["by_operation"]),
            usage.json()["totals"]["calls"],
        )
        self.assertEqual(usage.json()["configuration"]["planning_effort"], "high")
        self.assertEqual(
            usage.json()["configuration"]["history_limits"]["general"],
            GENERAL_HISTORY,
        )

    def test_confirmed_microcycle_materialises_stable_session_codes(self):
        slot_ids = []
        session_ids = []
        macro_id = None
        macro = self.client.post(
            "/season/macros", headers=self.headers,
            json={
                "sequence_index": 7,
                "name": "Cycle code test macro", "squad": "Cycle Code Squad",
                "date_from": "2028-01-01", "date_to": "2028-03-31",
                "mesos": [{
                    "sequence_index": 2,
                    "name": "Cycle code meso", "squad": "Cycle Code Squad",
                    "phase_type": "build", "date_from": "2028-01-01", "date_to": "2028-02-15",
                }],
            },
        )
        self.assertEqual(macro.status_code, 201, macro.text)
        macro_id = macro.json()["id"]
        block_id = macro.json()["mesos"][0]["id"]

        with SessionLocal() as db:
            monday = models.PoolSlot(
                day_of_week=0, time="06:00", end_time="07:30", squad="Cycle Code Squad",
                label="Monday AM Cycle", active=True,
            )
            wednesday = models.PoolSlot(
                day_of_week=2, time="18:00", end_time="19:30", squad="Cycle Code Squad",
                label="Wednesday PM Cycle", active=True,
            )
            db.add_all([monday, wednesday])
            db.commit()
            slot_ids = [monday.id, wednesday.id]

        micro = self.client.post(
            "/season/microcycles", headers=self.headers,
            json={
                "macro_id": macro_id, "block_id": block_id, "sequence_index": 3,
                "squad": "Cycle Code Squad", "week_start": "2028-01-03",
                "label": "Cycle code week", "status": "draft",
                "sessions": [
                    {"date": "2028-01-03", "day": "Monday", "slot_label": "Monday AM Cycle", "session_type": "aerobic", "energy_focus": "aerobic", "key_emphasis": "Aerobic quality"},
                    {"date": "2028-01-05", "day": "Wednesday", "slot_label": "Wednesday PM Cycle", "session_type": "threshold", "energy_focus": "threshold", "key_emphasis": "Threshold durability"},
                ],
            },
        )
        self.assertEqual(micro.status_code, 201, micro.text)
        self.assertEqual([row["cycle_code"] for row in micro.json()["sessions"]], ["7.2.3.1", "7.2.3.2"])

        confirmed = self.client.patch(
            f"/season/microcycles/{micro.json()['id']}", headers=self.headers,
            json={"status": "confirmed"},
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        planned = confirmed.json()["sessions"]
        session_ids = [row["session_id"] for row in planned]
        self.assertEqual([row["cycle_code"] for row in planned], ["7.2.3.1", "7.2.3.2"])

        detail = self.client.get(f"/sessions/{session_ids[1]}", headers=self.headers)
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["cycle_code"], "7.2.3.2")
        self.assertEqual(detail.json()["cycle_context"]["phase_type"], "build")
        self.assertEqual(detail.json()["cycle_context"]["microcycle_label"], "Cycle code week")

        imported = self.client.post(
            "/sessions/import/excel/confirm", headers=self.headers,
            json={
                "target_session_id": session_ids[1],
                "draft": {
                    "date": "2028-01-05", "start_time": "18:00", "end_time": "19:30",
                    "title": "Imported threshold plan", "groups": {"1": {"sets": "8x100 threshold", "total_metres": 800}},
                },
            },
        )
        self.assertEqual(imported.status_code, 201, imported.text)
        self.assertEqual(imported.json()["cycle_code"], "7.2.3.2")

        calendar = self.client.get("/sessions/calendar?week_start=2028-01-03", headers=self.headers)
        codes = {item.get("cycle_code") for day in calendar.json() for item in day["items"]}
        self.assertIn("7.2.3.1", codes)
        self.assertIn("7.2.3.2", codes)

        with SessionLocal() as db:
            for session_id in session_ids:
                session = db.query(models.Session).filter(models.Session.id == session_id).first()
                if session:
                    db.delete(session)
            macro_row = db.query(models.TrainingMacro).filter(models.TrainingMacro.id == macro_id).first()
            if macro_row:
                db.delete(macro_row)
            for slot_id in slot_ids:
                slot = db.query(models.PoolSlot).filter(models.PoolSlot.id == slot_id).first()
                if slot:
                    db.delete(slot)
            db.commit()
    def test_season_rollover_builds_attendance_baseline_without_erasing_history(self):
        start = date.today() - timedelta(days=3)
        end = start.replace(year=start.year + 1)
        with SessionLocal() as db:
            original_macro_seasons = {
                macro.id: macro.season_id for macro in db.query(models.TrainingMacro).all()
            }
            original_current_season_ids = {
                season.id for season in db.query(models.Season).filter(models.Season.is_current.is_(True)).all()
            }
            swimmer = models.Swimmer(name="Rollover Baseline Swimmer", squad="Silver 1")
            db.add(swimmer)
            db.flush()
            swimmer_id = swimmer.id
            historical_time = models.SwimTime(
                swimmer_id=swimmer_id, event="100 Freestyle SCM", course="SCM",
                distance=100, stroke="Freestyle", time_seconds=70.0,
                date=start - timedelta(days=30),
            )
            old_macro = models.TrainingMacro(
                name="Old season macro", date_from=start - timedelta(days=100),
                date_to=start - timedelta(days=1),
            )
            current_macro = models.TrainingMacro(
                name="New season macro", date_from=start, date_to=end,
            )
            db.add_all([historical_time, old_macro, current_macro])
            db.flush()
            old_recommendation = models.PlanningRecommendation(
                macro_id=old_macro.id, kind="old_test", severity="warning",
                title="Old concern", detail="Belongs to the old season",
                fingerprint=f"rollover-test-{swimmer_id}", status="open",
            )
            historical_session = models.Session(
                date=start - timedelta(days=1), squad="Silver 1", status="completed",
            )
            db.add_all([old_recommendation, historical_session])
            db.flush()
            db.add(models.SessionEntry(
                session_id=historical_session.id, swimmer_id=swimmer_id, attended=False,
            ))
            db.commit()
            old_macro_id = old_macro.id
            current_macro_id = current_macro.id
            old_recommendation_id = old_recommendation.id
            historical_time_id = historical_time.id

        before = self.client.get("/dashboard/squad-pulse", headers=self.headers)
        self.assertEqual(before.status_code, 200, before.text)
        row = next(item for item in before.json() if item["id"] == swimmer_id)
        self.assertEqual(row["attendance_state"], "season_not_started")
        self.assertEqual(row["sessions_expected"], 0)

        started = self.client.post(
            "/planning-agent/seasons/start", headers=self.headers,
            json={
                "name": "Rollover Test Season", "squad": "Silver 1",
                "date_from": start.isoformat(), "date_to": end.isoformat(),
                "narrative": "Build a clean opening baseline.", "is_current": True,
            },
        )
        self.assertEqual(started.status_code, 201, started.text)
        self.assertGreaterEqual(started.json()["linked_macros"], 1)
        self.assertGreaterEqual(started.json()["resolved_old_recommendations"], 1)
        season_id = started.json()["id"]

        with SessionLocal() as db:
            self.assertIsNotNone(db.get(models.SwimTime, historical_time_id))
            self.assertEqual(db.get(models.TrainingMacro, current_macro_id).season_id, season_id)
            recommendation = db.get(models.PlanningRecommendation, old_recommendation_id)
            self.assertEqual(recommendation.status, "resolved")
            self.assertTrue(any(event.event_type == "season_rollover_resolved" for event in recommendation.events))
            db.add(models.SwimmerException(
                swimmer_id=swimmer_id, reason="holiday",
                date_from=start, date_to=start, notes="Excused opening-day absence",
            ))
            excused_session = models.Session(
                date=start, squad="Silver 1", status="completed",
            )
            db.add(excused_session)
            db.flush()
            db.add(models.SessionEntry(
                session_id=excused_session.id, swimmer_id=swimmer_id, attended=False,
            ))
            for index in range(3):
                session = models.Session(
                    date=start + timedelta(days=index), squad="Silver 1", status="completed",
                )
                db.add(session)
                db.flush()
                db.add(models.SessionEntry(
                    session_id=session.id, swimmer_id=swimmer_id, attended=index == 0,
                ))
            db.commit()

        building = self.client.get("/dashboard/squad-pulse", headers=self.headers).json()
        row = next(item for item in building if item["id"] == swimmer_id)
        self.assertEqual(row["attendance_state"], "building_baseline")
        self.assertEqual(row["sessions_expected"], 3)
        self.assertEqual(row["sessions_attended"], 1)
        self.assertEqual(row["sessions_excused"], 1)

        with SessionLocal() as db:
            session = models.Session(date=date.today(), squad="Silver 1", status="completed")
            db.add(session)
            db.flush()
            db.add(models.SessionEntry(session_id=session.id, swimmer_id=swimmer_id, attended=False))
            db.commit()

        established = self.client.get("/dashboard/squad-pulse", headers=self.headers).json()
        row = next(item for item in established if item["id"] == swimmer_id)
        self.assertEqual(row["attendance_state"], "established")
        self.assertEqual(row["sessions_expected"], 4)
        self.assertEqual(row["sessions_attended"], 1)

        with SessionLocal() as db:
            session_ids = [item[0] for item in db.query(models.Session.id).join(
                models.SessionEntry, models.SessionEntry.session_id == models.Session.id,
            ).filter(models.SessionEntry.swimmer_id == swimmer_id).all()]
            db.query(models.SessionEntry).filter(models.SessionEntry.swimmer_id == swimmer_id).delete()
            db.query(models.SwimmerException).filter(models.SwimmerException.swimmer_id == swimmer_id).delete()
            db.query(models.Session).filter(models.Session.id.in_(session_ids)).delete(synchronize_session=False)
            db.query(models.PlanningRecommendationEvent).filter(
                models.PlanningRecommendationEvent.recommendation_id == old_recommendation_id,
            ).delete()
            db.query(models.PlanningRecommendation).filter(
                models.PlanningRecommendation.id == old_recommendation_id,
            ).delete()
            db.query(models.SwimTime).filter(models.SwimTime.id == historical_time_id).delete()
            db.query(models.TrainingMacro).filter(
                models.TrainingMacro.id.in_([old_macro_id, current_macro_id]),
            ).delete(synchronize_session=False)
            for macro_id, prior_season_id in original_macro_seasons.items():
                macro = db.get(models.TrainingMacro, macro_id)
                if macro:
                    macro.season_id = prior_season_id
            db.flush()
            db.query(models.Season).filter(models.Season.id == season_id).delete()
            if original_current_season_ids:
                db.query(models.Season).filter(
                    models.Season.id.in_(original_current_season_ids),
                ).update({"is_current": True}, synchronize_session=False)
            db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).delete()
            db.commit()

    def test_combined_workbook_imports_roster_and_replaces_times(self):
        legacy = self.client.post(
            "/swimmers",
            headers=self.headers,
            json={"name": "Legacy Missing", "gender": "F"},
        )
        self.assertEqual(legacy.status_code, 201, legacy.text)
        legacy_id = legacy.json()["id"]

        workbook = io.BytesIO()
        pd.DataFrame([
            {
                "Time": "55.25", "WA Pts": 400, "Round": "H", "Date": "2026-06-01",
                "Meet": "Test Meet", "Venue": "Test Pool", "Club": "Test Club", "Level": 3,
                "Name": "Combined One", "ID": 900001, "Stroke": "50 Freestyle", "Course": "S",
                "Split 1": None, "Gender": "F", "Age": 15.2, "WA Points/Age": 26.3,
                "DoB": "2011-03-02",
            },
            {
                "Time": "1:02.50", "WA Pts": 380, "Round": "F", "Date": "2026-06-02",
                "Meet": "Test Meet", "Venue": "Test Pool", "Club": "Test Club", "Level": 3,
                "Name": "Combined Two", "ID": 900002, "Stroke": "100 Backstroke", "Course": "L",
                "Split 1": "30.00", "Gender": "M", "Age": 14.5, "WA Points/Age": 25.1,
                "DoB": "2011-11-12",
            },
            {
                "Time": "1:02.50", "WA Pts": 380, "Round": "F", "Date": "2026-06-02",
                "Meet": "Test Meet", "Venue": "Test Pool", "Club": "Test Club", "Level": 3,
                "Name": "Combined Two", "ID": 900002, "Stroke": "100 Backstroke", "Course": "L",
                "Split 1": "30.00", "Gender": "M", "Age": 14.5, "WA Points/Age": 25.1,
                "DoB": "2011-11-12",
            },
        ]).to_excel(workbook, index=False)
        payload = workbook.getvalue()

        tracker_payload = (
            "ID,Swimmer Name,Homeclub,CS Start Date\n"
            "900001,Combined One,Y,2024-09-01\n"
            "900002,Combined Two,,2025-01-15\n"
        ).encode()

        def upload(include_tracker=False):
            files = {
                "file": ("combined.xlsx", payload, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            }
            if include_tracker:
                files["tracker_file"] = ("tracker.csv", tracker_payload, "text/csv")
            return self.client.post(
                "/times/import/combined",
                headers=self.headers,
                data={"squad": "Silver 1", "replace_existing": "true"},
                files=files,
            )

        first = upload(include_tracker=True)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["members_in_file"], 2)
        self.assertEqual(first.json()["times_imported"], 2)
        self.assertEqual(first.json()["duplicate_rows_skipped"], 1)
        self.assertEqual(first.json()["swimmers_marked_inactive"], 1)
        self.assertEqual(first.json()["tracker_members_matched"], 2)
        legacy_after = self.client.get(f"/swimmers/{legacy_id}", headers=self.headers)
        self.assertEqual(legacy_after.status_code, 200, legacy_after.text)
        self.assertFalse(legacy_after.json()["active"])

        second = upload()
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["times_replaced"], 2)
        self.assertEqual(second.json()["times_imported"], 2)

        swimmers = self.client.get("/swimmers", headers=self.headers).json()
        combined_one = next(swimmer for swimmer in swimmers if swimmer["name"] == "Combined One")
        self.assertEqual(combined_one["squad"], "Silver 1")
        combined_one_detail = self.client.get(f"/swimmers/{combined_one['id']}", headers=self.headers).json()
        self.assertIn("Home club swimmer: Yes", combined_one_detail["profile_notes"])
        self.assertIn("Squad start: 2024-09-01", combined_one_detail["profile_notes"])
        times = self.client.get(f"/swimmers/{combined_one['id']}/times", headers=self.headers).json()
        self.assertEqual(times[0]["event"], "50 Freestyle SCM")
        self.assertEqual(times[0]["time_seconds"], 55.25)

    def test_club_results_only_adds_times_for_swimmers_already_in_app(self):
        by_id = self.client.post(
            "/swimmers", headers=self.headers,
            json={"name": "Club Known One", "gender": "F", "squad": "Club Test", "swimrankings_id": "910001"},
        )
        self.assertEqual(by_id.status_code, 201, by_id.text)
        by_name = self.client.post(
            "/swimmers", headers=self.headers,
            json={"name": "Club Known Two", "gender": "M", "squad": "Club Test"},
        )
        self.assertEqual(by_name.status_code, 201, by_name.text)
        squad_mate = self.client.post(
            "/swimmers", headers=self.headers,
            json={"name": "Club Not In File", "gender": "F", "squad": "Club Test"},
        )
        self.assertEqual(squad_mate.status_code, 201, squad_mate.text)
        before_count = len(self.client.get("/swimmers", headers=self.headers).json())

        payload = (
            "Time,Date,Name,ID,Stroke,Course,Meet,Gender,DoB\n"
            "28.10,01/06/2026,Club Known One,910001,50 Freestyle,S,Club Open,F,02/03/2011\n"
            "1:05.20,02/06/2026,club known two,910002,100 Backstroke,L,Club Open,M,12/11/2011\n"
            "30.00,01/06/2026,Other Squad Swimmer,910099,50 Freestyle,S,Club Open,F,01/01/2012\n"
            "30.50,01/06/2026,Club Knwn One,910098,50 Freestyle,S,Club Open,F,01/01/2012\n"
        ).encode()

        def upload():
            return self.client.post(
                "/times/import/combined", headers=self.headers,
                data={"mode": "club"},
                files={"file": ("club.csv", payload, "text/csv")},
            )

        first = upload()
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertEqual(body["swimmers_matched"], 2)
        self.assertEqual(body["times_imported"], 2)
        self.assertEqual(body["swimmers_not_in_app"], 2)
        self.assertEqual(body["skipped_swimmer_names"], ["Club Knwn One", "Other Squad Swimmer"])
        self.assertEqual(body["swimrankings_ids_linked"], 1)

        swimmers = self.client.get("/swimmers", headers=self.headers).json()
        self.assertEqual(len(swimmers), before_count)
        self.assertFalse(any(s["name"] == "Other Squad Swimmer" for s in swimmers))
        mate = self.client.get(f"/swimmers/{squad_mate.json()['id']}", headers=self.headers).json()
        self.assertTrue(mate["active"])
        two = self.client.get(f"/swimmers/{by_name.json()['id']}", headers=self.headers).json()
        self.assertEqual(two["name"], "Club Known Two")
        self.assertEqual(two["squad"], "Club Test")
        two_times = self.client.get(f"/swimmers/{by_name.json()['id']}/times", headers=self.headers).json()
        self.assertEqual([(t["event"], t["time_seconds"]) for t in two_times], [("100 Backstroke LCM", 65.2)])

        second = upload()
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["times_imported"], 0)
        self.assertEqual(second.json()["duplicate_rows_skipped"], 2)

        # The same swim written differently (gala name, event spelling, course
        # letters, time format) is still the same swim; a new one is added.
        respelled = self.client.post(
            "/times/import/combined", headers=self.headers,
            data={"mode": "club"},
            files={"file": ("club.csv", (
                "Time;Date;Name;Stroke;Course;Meet\n"
                "65.2;2026-06-02;Club Known Two;100m Back;LC;Summer Champs\n"
                "1:04.90;2026-07-10;Club Known Two;100m Back;LC;Summer Champs\n"
            ).encode(), "text/csv")},
        )
        self.assertEqual(respelled.status_code, 200, respelled.text)
        self.assertEqual(respelled.json()["duplicate_rows_skipped"], 1)
        self.assertEqual(respelled.json()["times_imported"], 1)

        nobody = self.client.post(
            "/times/import/combined", headers=self.headers,
            data={"mode": "club"},
            files={"file": ("club.csv", b"Time,Date,Name,Stroke,Course\n30.00,01/06/2026,Nobody Here,50 Free,S\n", "text/csv")},
        )
        self.assertEqual(nobody.status_code, 400, nobody.text)
        self.assertIn("None of the swimmers", nobody.json()["detail"])

        # A file with splits fills them in on swims already here without them,
        # even when its first heading has been cut short ("n" for "Time"), and
        # a swim listed twice in one file keeps the copy that has splits.
        with_splits = self.client.post(
            "/times/import/combined", headers=self.headers,
            data={"mode": "club"},
            files={"file": ("club.csv", (
                "n,Date,Name,Stroke,Course,Split 1,Split 2\n"
                "01:05.20,02/06/2026,Club Known Two,100 Backstroke,L,00:31.8,00:33.4\n"
                "01:03.00,20/07/2026,Club Known Two,100 Backstroke,L,,\n"
                "01:03.00,20/07/2026,Club Known Two,100 Backstroke,L,00:30.9,00:32.1\n"
            ).encode(), "text/csv")},
        )
        self.assertEqual(with_splits.status_code, 200, with_splits.text)
        self.assertEqual(with_splits.json()["times_imported"], 1)
        self.assertEqual(with_splits.json()["duplicate_rows_skipped"], 2)
        self.assertEqual(with_splits.json()["splits_added"], 1)
        two_times = self.client.get(f"/swimmers/{by_name.json()['id']}/times", headers=self.headers).json()
        splits = {t["time_seconds"]: t["splits"] for t in two_times}
        self.assertEqual(splits[65.2], [31.8, 33.4])
        self.assertEqual(splits[63.0], [30.9, 32.1])

    def test_imported_swims_are_tied_to_the_gala_they_were_swum_at(self):
        swimmer = self.client.post("/swimmers", headers=self.headers, json={
            "name": "Gala Linktest", "gender": "F", "swimrankings_id": "7400001",
        })
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        swimmer_id = swimmer.json()["id"]
        day = date.today() - timedelta(days=3)
        meet = self.client.post("/meets", headers=self.headers, json={
            "name": "Winter Open", "date": day.isoformat(), "date_to": (day + timedelta(days=1)).isoformat(),
            "course": "SCM",
        })
        meet_id = meet.json()["id"]
        target = self.client.post(f"/meets/{meet_id}/targets", headers=self.headers, json={
            "swimmer_id": swimmer_id, "events": ["100 Freestyle", "50 Backstroke"],
        })
        self.assertEqual(target.status_code, 201, target.text)
        countdowns = self.client.get("/dashboard/meet-countdowns", headers=self.headers).json()
        self.assertIn(meet_id, [item["meet_id"] for item in countdowns["awaiting_results"]])

        when = lambda d: d.strftime("%d/%m/%Y")  # noqa: E731
        payload = (
            "Time,Date,Name,ID,Stroke,Course,Meet\n"
            # The file calls the gala something else entirely.
            f"1:02.10,{when(day)},Gala Linktest,7400001,100 Freestyle,S,WO 2026 - 1ER261111\n"
            f"33.40,{when(day + timedelta(days=1))},Gala Linktest,7400001,50 Backstroke,S,WO 2026 - 1ER261111\n"
            # Not one of her events here, another course, and the week before: left alone.
            f"2:30.00,{when(day)},Gala Linktest,7400001,200 Breaststroke,S,WO 2026 - 1ER261111\n"
            f"1:05.00,{when(day)},Gala Linktest,7400001,100 Freestyle,L,Other LC Meet\n"
            f"1:03.00,{when(day - timedelta(days=7))},Gala Linktest,7400001,100 Freestyle,S,Earlier Meet\n"
        ).encode()
        imported = self.client.post(
            "/times/import/combined", headers=self.headers, data={"mode": "club"},
            files={"file": ("club.csv", payload, "text/csv")},
        )
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(imported.json()["times_imported"], 5)
        self.assertEqual(imported.json()["swims_linked_to_galas"], 2)

        results = self.client.get(f"/meets/{meet_id}/results", headers=self.headers).json()
        self.assertEqual(results["recorded_count"], 2)
        self.assertEqual(sorted(row["recorded_time"] for row in results["rows"] if row["recorded_time"]),
                         ["1:02.10", "33.40"])
        countdowns = self.client.get("/dashboard/meet-countdowns", headers=self.headers).json()
        self.assertNotIn(meet_id, [item["meet_id"] for item in countdowns["awaiting_results"]],
                         "The gala stops asking for results it already has.")

    def test_the_coach_adds_imported_swims_to_a_gala_nobody_was_entered_for(self):
        swimmer = self.client.post("/swimmers", headers=self.headers, json={
            "name": "Uni Tietest", "gender": "M", "swimrankings_id": "7500001",
        })
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        day = date.today() - timedelta(days=10)
        # A name nothing in the file's name for it gives away.
        meet_id = self.client.post("/meets", headers=self.headers, json={
            "name": "Student Nationals", "date": day.isoformat(), "course": "SCM",
        }).json()["id"]
        when = lambda d: d.strftime("%d/%m/%Y")  # noqa: E731

        def import_rows(*rows):
            response = self.client.post(
                "/times/import/combined", headers=self.headers, data={"mode": "club"},
                files={"file": ("club.csv", ("Time,Date,Name,ID,Stroke,Course,Meet\n" + "".join(rows)).encode(),
                                "text/csv")},
            )
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        bucs = "BUCS Short Course Championships 2026-27"
        first = import_rows(
            f"23.41,{when(day)},Uni Tietest,7500001,50 Freestyle,S,{bucs}\n",
            # A day after the date the gala has in the app.
            f"51.08,{when(day + timedelta(days=1))},Uni Tietest,7500001,100 Freestyle,S,{bucs}\n",
            f"52.00,{when(day + timedelta(days=2))},Uni Tietest,7500001,100 Freestyle,S,County Open\n",
        )
        self.assertEqual(first["swims_linked_to_galas"], 0, "Nobody was entered, so the app can't tell.")

        groups = self.client.get(f"/meets/{meet_id}/results/untied", headers=self.headers).json()["groups"]
        by_name = {group["results_name"]: group for group in groups}
        self.assertEqual(by_name[bucs]["swims"], 2)
        self.assertEqual(by_name[bucs]["swimmers"], ["Uni Tietest"])
        self.assertTrue(by_name[bucs]["course_matches"])
        self.assertIn("County Open", by_name)

        tied = self.client.post(f"/meets/{meet_id}/results/tie", headers=self.headers,
                                json={"results_names": [bucs]})
        self.assertEqual(tied.status_code, 200, tied.text)
        self.assertEqual(tied.json()["tied"], 2)
        self.assertEqual(tied.json()["recorded_count"], 2)
        remaining = self.client.get(f"/meets/{meet_id}/results/untied", headers=self.headers).json()["groups"]
        self.assertEqual([group["results_name"] for group in remaining], ["County Open"])

        # The gala remembers the file's name for it: a later import joins it by itself.
        later = import_rows(f"2:07.40,{when(day + timedelta(days=1))},Uni Tietest,7500001,200 Freestyle,S,{bucs}\n")
        self.assertEqual(later["swims_linked_to_galas"], 1)

    def test_swims_with_the_wrong_dates_can_still_be_added_to_their_gala(self):
        swimmer = self.client.post("/swimmers", headers=self.headers, json={
            "name": "Far Datetest", "gender": "F", "swimrankings_id": "7500201",
        })
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        day = date.today() - timedelta(days=40)
        meet_id = self.client.post("/meets", headers=self.headers, json={
            "name": "Autumn Sprint", "date": day.isoformat(), "date_to": (day + timedelta(days=1)).isoformat(),
            "course": "SCM",
        }).json()["id"]
        self.client.post(f"/meets/{meet_id}/timetable", headers=self.headers, json={
            "name": "Day 2", "date": (day + timedelta(days=1)).isoformat(),
            "events": [{"name": "Girls 50 Butterfly", "gender": "Female"}],
        })
        when = lambda d: d.strftime("%d/%m/%Y")  # noqa: E731
        wrong = day + timedelta(days=21)   # the file has them three weeks out
        payload = (
            "Time,Date,Name,ID,Stroke,Course,Meet\n"
            f"29.10,{when(wrong)},Far Datetest,7500201,50 Butterfly,S,ASM 2026\n"
            f"1:01.00,{when(wrong)},Far Datetest,7500201,100 Freestyle,S,ASM 2026\n"
        ).encode()
        imported = self.client.post("/times/import/combined", headers=self.headers, data={"mode": "club"},
                                    files={"file": ("club.csv", payload, "text/csv")})
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(imported.json()["swims_linked_to_galas"], 0)

        near = self.client.get(f"/meets/{meet_id}/results/untied", headers=self.headers).json()["groups"]
        self.assertNotIn("ASM 2026", [group["results_name"] for group in near])
        far = self.client.get(f"/meets/{meet_id}/results/untied?far=true", headers=self.headers).json()["groups"]
        group = next(group for group in far if group["results_name"] == "ASM 2026")
        self.assertEqual((group["swims"], group["off_dates"]), (2, 2))

        tied = self.client.post(f"/meets/{meet_id}/results/tie", headers=self.headers,
                                json={"results_names": ["ASM 2026"], "far": True})
        self.assertEqual(tied.status_code, 200, tied.text)
        self.assertEqual(tied.json()["tied"], 2)
        by_event = {row["canonical_event"]: row for row in tied.json()["rows"]}
        # Moved onto the gala: the timetable's day for the fly, day one otherwise.
        self.assertEqual(by_event["50 butterfly"]["date"], (day + timedelta(days=1)).isoformat())
        self.assertEqual(by_event["100 freestyle"]["date"], day.isoformat())

    def test_a_results_file_name_that_is_plainly_the_gala_joins_it(self):
        from backend.services.meet_links import names_match
        self.assertTrue(names_match("BUCS SC", "BUCS Short Course Championships 2026-27 - NE262738"))
        self.assertTrue(names_match("County Champs", "Essex County Championships 2026"))
        self.assertTrue(names_match("Winter Open", "Winter Open Meet 2026 - 1ER261111"))
        self.assertFalse(names_match("BUCS SC", "BUCS Long Course Championships 2027"))
        self.assertFalse(names_match("Open Meet", "Basildon Open Meet"), "Only kind-of-gala words in common.")
        self.assertFalse(names_match("Winter Open", "WO 2026 - 1ER261111"))
        self.assertFalse(names_match("Sprint Meet", "Distance Meet"))

        swimmer = self.client.post("/swimmers", headers=self.headers, json={
            "name": "Name Linktest", "gender": "M", "swimrankings_id": "7500101",
        })
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        day = date.today() - timedelta(days=20)
        # Nobody entered for it in the app: only the name says which gala it was.
        meet_id = self.client.post("/meets", headers=self.headers, json={
            "name": "BUCS SC", "date": day.isoformat(), "date_to": (day + timedelta(days=1)).isoformat(),
        }).json()["id"]
        when = lambda d: d.strftime("%d/%m/%Y")  # noqa: E731
        bucs = "BUCS Short Course Championships 2026-27 - NE262738"
        payload = (
            "Time,Date,Name,ID,Stroke,Course,Meet\n"
            f"23.41,{when(day)},Name Linktest,7500101,50 Freestyle,S,{bucs}\n"
            # The gala's dates in the app are a day short.
            f"51.08,{when(day + timedelta(days=2))},Name Linktest,7500101,100 Freestyle,S,{bucs}\n"
            f"52.00,{when(day)},Name Linktest,7500101,100 Freestyle,S,County Open\n"
            # The same name a month later is another year's gala.
            f"23.20,{when(day + timedelta(days=30))},Name Linktest,7500101,50 Freestyle,S,{bucs}\n"
        ).encode()
        imported = self.client.post(
            "/times/import/combined", headers=self.headers, data={"mode": "club"},
            files={"file": ("club.csv", payload, "text/csv")},
        )
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(imported.json()["swims_linked_to_galas"], 2)
        results = self.client.get(f"/meets/{meet_id}/results", headers=self.headers).json()
        self.assertEqual(sorted(row["recorded_time"] for row in results["rows"] if row["recorded_time"]),
                         ["23.41", "51.08"])

        # Two galas in the app around then that the name could both be: neither takes it.
        self.client.post("/meets", headers=self.headers, json={
            "name": "BUCS", "date": (day + timedelta(days=29)).isoformat(),
        })
        self.client.post("/meets", headers=self.headers, json={
            "name": "BUCS Short Course", "date": (day + timedelta(days=30)).isoformat(),
        })
        with SessionLocal() as db:
            from backend.services.meet_links import link_swims_to_meets
            self.assertEqual(link_swims_to_meets(db), 0)

    def test_relay_swims_are_kept_apart_and_never_count_as_individual_swims(self):
        ids = []
        for name, number in (("Relay One", "7600001"), ("Relay Two", "7600002"),
                             ("Relay Three", "7600003"), ("Relay Four", "7600004")):
            response = self.client.post("/swimmers", headers=self.headers, json={
                "name": name, "gender": "F", "swimrankings_id": number,
            })
            self.assertEqual(response.status_code, 201, response.text)
            ids.append(response.json()["id"])
        day = date.today() - timedelta(days=5)
        meet_id = self.client.post("/meets", headers=self.headers, json={
            "name": "Team Meet", "date": day.isoformat(), "course": "SCM",
        }).json()["id"]
        countdowns = self.client.get("/dashboard/meet-countdowns", headers=self.headers).json()
        self.assertIn(meet_id, [item["meet_id"] for item in countdowns["awaiting_results"]])

        when = day.strftime("%d/%m/%Y")
        imported = self.client.post(
            "/times/import/combined", headers=self.headers, data={"mode": "club"},
            files={"file": ("club.csv", (
                "Time,Date,Name,ID,Stroke,Course,Meet,Round\n"
                # Round R is a relay-approved lead-off: an official individual time.
                f"31.50,{when},Relay One,7600001,50 Backstroke,S,Nationals,R\n"
                # A swim whose event is a relay is not.
                f"28.10,{when},Relay Two,7600002,4x50 Freestyle Relay,S,Team Meet,F\n"
            ).encode(), "text/csv")},
        )
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(imported.json()["relay_swims_moved"], 1)
        one_times = self.client.get(f"/swimmers/{ids[0]}/times", headers=self.headers).json()
        self.assertEqual([(t["event"], t["round"]) for t in one_times], [("50 Backstroke SCM", "R")])
        self.assertEqual(self.client.get(f"/swimmers/{ids[1]}/times", headers=self.headers).json(), [])
        self.assertEqual(len(self.client.get(f"/swimmers/{ids[1]}/relays", headers=self.headers).json()), 1)

        team = {
            "relay_event": "4x50 Medley", "team": "A", "team_time": "2:05.40",
            "legs": [
                {"leg": 1, "swimmer_id": ids[0], "time": "31.90", "splits": "15.40"},
                {"leg": 2, "swimmer_id": ids[1], "time": "34.10"},
                {"leg": 3, "swimmer_id": ids[2], "time": "30.20"},
                {"leg": 4, "swimmer_id": ids[3], "time": "29.20"},
            ],
        }
        saved = self.client.post(f"/meets/{meet_id}/relays", headers=self.headers, json=team)
        self.assertEqual(saved.status_code, 200, saved.text)
        teams = saved.json()["teams"]
        self.assertEqual(len(teams), 1)
        legs = teams[0]["legs"]
        self.assertEqual([leg["event"] for leg in legs],
                         ["50 Backstroke", "50 Breaststroke", "50 Butterfly", "50 Freestyle"])
        self.assertEqual([leg["flying_start"] for leg in legs], [False, True, True, True])
        self.assertEqual(legs[0]["splits"], [15.4])
        self.assertEqual(teams[0]["team_time_seconds"], 125.4)

        # Never an individual swim: not in the times, not a PB.
        three_times = self.client.get(f"/swimmers/{ids[2]}/times", headers=self.headers).json()
        self.assertEqual(three_times, [])
        three_relays = self.client.get(f"/swimmers/{ids[2]}/relays", headers=self.headers).json()
        self.assertEqual((three_relays[0]["relay_event"], three_relays[0]["leg"], three_relays[0]["flying_start"]),
                         ("4x50 Medley", 3, True))
        countdowns = self.client.get("/dashboard/meet-countdowns", headers=self.headers).json()
        self.assertNotIn(meet_id, [item["meet_id"] for item in countdowns["awaiting_results"]],
                         "A relays-only gala has its results.")

        # Editing replaces the team; mistakes are refused.
        group = teams[0]["relay_group"]
        team["relay_group"] = group
        team["legs"][3]["time"] = "29.05"
        edited = self.client.post(f"/meets/{meet_id}/relays", headers=self.headers, json=team).json()
        self.assertEqual(len(edited["teams"]), 1)
        self.assertEqual(edited["teams"][0]["legs"][3]["time_seconds"], 29.05)
        bad = dict(team, legs=[{"leg": 1, "swimmer_id": ids[0], "time": "abc"}])
        self.assertEqual(self.client.post(f"/meets/{meet_id}/relays", headers=self.headers, json=bad).status_code, 400)
        removed = self.client.delete(f"/meets/{meet_id}/relays/{group}", headers=self.headers)
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["teams"], [])

        # A gala with swims tied to it can still be deleted; the swims stay.
        self.client.post(f"/meets/{meet_id}/relays", headers=self.headers, json=dict(team, relay_group=None))
        self.assertEqual(self.client.delete(f"/meets/{meet_id}", headers=self.headers).status_code, 204)
        self.assertEqual(len(self.client.get(f"/swimmers/{ids[2]}/relays", headers=self.headers).json()), 1)

    def test_pasted_swimmingresults_page_adds_gala_results_once(self):
        def make(name, swimrankings_id=None):
            response = self.client.post("/swimmers", headers=self.headers, json={
                "name": name, "gender": "M", "swimrankings_id": swimrankings_id,
            })
            self.assertEqual(response.status_code, 201, response.text)
            return response.json()["id"]

        jacob = make("Jacob Pastetest", "7356331")
        thomas = make("Thomas Pastetest")  # no number yet: matched by name, number saved
        meet = self.client.post("/meets", headers=self.headers, json={
            "name": "BUCS SC", "date": "2026-11-14", "date_to": "2026-11-16",
        })
        self.assertEqual(meet.status_code, 201, meet.text)
        meet_id = meet.json()["id"]

        # Already in the app from a results file, under a different gala name and event spelling.
        with SessionLocal() as db:
            db.add(models.SwimTime(
                swimmer_id=jacob, event="50m Free", course="SCM", time_seconds=23.41,
                date=date(2026, 11, 15), meet="BUCS 2026", source="club_results",
            ))
            db.commit()

        header = "Member\tName\tYoB\tEligibility Category\tClub Swum\tEvent\tRound\tTime\tWA Pts"
        top = "Results of Meet by Club\nClub  \nBasildon Ph\nBUCS Short Course Championships 2026-27 - NE262738\n\n"
        page_one = top + "\n".join([
            header,
            "7356331\tJacob Pastetest\t07\tOpen/Male\tBasildon Ph\t50 Freestyle\tH\t23.41\t614",
            "7356331\tJacob Pastetest\t07\tOpen/Male\tBasildon Ph\t100 Freestyle\tH\t51.08\t676",
            "7356331\tJacob Pastetest\t07\tOpen/Male\tBasildon Ph\t100 Freestyle\tF\t50.90\t683",
            "7264439\tThomas Pastetest\t06\tOpen/Male\tBasildon Ph\t200 Freestyle\tH\t2:07.40\t463",
            "7999999\tSomeone Elsewhere\t06\tOpen/Male\tBasildon Ph\t200 Freestyle\tH\t2:10.00\t440",
        ])
        page_two = top + "\n".join([
            header,
            "7264439\tThomas Pastetest\t06\tOpen/Male\tBasildon Ph\t50 Backstroke\tH\t29.69\t412",
            "7264439\tThomas Pastetest\t06\tOpen/Male\tBasildon Ph\t100 Backstroke\tH\tDQ\t",
        ])

        def paste(pages, course=None, target=meet_id):
            return self.client.post(
                f"/meets/{target}/results/paste", headers=self.headers,
                json={"pages": pages, "course": course},
            )

        first = paste([{"text": page_one}, {"text": page_two}])
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertEqual(body["course"], "SCM")  # read from "Short Course" in the meet name
        self.assertEqual(body["meet_title"], "BUCS Short Course Championships 2026-27 - NE262738")
        self.assertEqual(body["times_added"], 4)
        self.assertEqual(body["already_in_app"], 1)
        self.assertEqual(body["swimmers_matched"], 2)
        self.assertEqual(body["swimmers_not_in_app"], ["Someone Elsewhere"])
        self.assertEqual(body["swimrankings_ids_linked"], 1)
        self.assertEqual(len(body["not_timed"]), 1)
        self.assertEqual(body["recorded_count"], 5)
        rounds = sorted((row["event"], row["round"]) for row in body["rows"] if row["swimmer_id"] == jacob)
        self.assertEqual(rounds, [("100 Freestyle SCM", "F"), ("100 Freestyle SCM", "H"), ("50m Free", None)])

        with SessionLocal() as db:
            self.assertEqual(db.get(models.Swimmer, thomas).swimrankings_id, "7264439")
            self.assertEqual(db.get(models.Meet, meet_id).course, "SCM")
            jacob_times = db.query(models.SwimTime).filter(models.SwimTime.swimmer_id == jacob).all()
            self.assertEqual(len(jacob_times), 3)
            self.assertTrue(all(row.meet_id == meet_id for row in jacob_times))

        # Pasting the same pages again adds nothing.
        again = paste([{"text": page_one}, {"text": page_two}])
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual((again.json()["times_added"], again.json()["already_in_app"]), (0, 5))

        # A phone copies each cell on its own line, so the HTML table is read instead.
        long_meet = self.client.post("/meets", headers=self.headers, json={"name": "Summer LC", "date": "2026-07-01"})
        long_id = long_meet.json()["id"]
        cells = ["7356331", "Jacob Pastetest", "07", "Open/Male", "Basildon Ph", "50 Freestyle", "H", "24.10", "560"]
        html = (
            "<h2>County Champs 2026 - 1ER261234</h2><table><tr>"
            + "".join(f"<th>{h}</th>" for h in header.split("\t")) + "</tr><tr>"
            + "".join(f"<td>{c}</td>" for c in cells) + "</tr></table>"
        )
        no_course = paste([{"html": html, "text": "\n".join(cells)}], target=long_id)
        self.assertEqual(no_course.status_code, 400, no_course.text)
        self.assertIn("short course or long course", no_course.json()["detail"])
        from_html = paste([{"html": html, "text": "\n".join(cells)}], course="LCM", target=long_id)
        self.assertEqual(from_html.status_code, 200, from_html.text)
        self.assertEqual(from_html.json()["times_added"], 1)
        self.assertEqual(from_html.json()["rows"][0]["event"], "50 Freestyle LCM")

        # Text that lost its tabs (e.g. copied from a PDF) still reads.
        loose = page_one.replace("\t", " ")
        self.assertEqual(paste([{"text": loose}]).json()["already_in_app"], 4)

        mixed = paste([{"text": page_one}, {"html": html}])
        self.assertEqual(mixed.status_code, 400, mixed.text)
        self.assertIn("more than one meet", mixed.json()["detail"])

        nothing = paste([{"text": "Results of Meet by Club"}])
        self.assertEqual(nothing.status_code, 400, nothing.text)

        # Pasted into the wrong gala: the pasted swims come off, the results-file swim stays.
        self.assertEqual(self.client.get(f"/meets/{meet_id}/results", headers=self.headers).json()["pasted_count"], 4)
        removed = self.client.delete(f"/meets/{meet_id}/results/pasted", headers=self.headers)
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual((removed.json()["removed"], removed.json()["pasted_count"]), (4, 0))
        with SessionLocal() as db:
            left = db.query(models.SwimTime).filter(models.SwimTime.meet_id == meet_id).all()
            self.assertEqual([(row.swimmer_id, row.source) for row in left], [(jacob, "club_results")])
        self.assertEqual(paste([{"text": page_one}, {"text": page_two}]).json()["times_added"], 4)

    def test_gala_results_are_dated_by_the_timetable_and_the_day_can_be_changed(self):
        swimmer = self.client.post("/swimmers", headers=self.headers, json={
            "name": "Day Datetest", "gender": "F", "swimrankings_id": "7356999",
        })
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        swimmer_id = swimmer.json()["id"]
        meet_id = self.client.post("/meets", headers=self.headers, json={
            "name": "Three Day SC", "date": "2026-11-13", "date_to": "2026-11-15", "course": "SCM",
        }).json()["id"]
        for name, day, events in (
            ("Friday PM", "2026-11-13", [{"name": "Girls 100 Freestyle", "gender": "Female"},
                                         {"name": "Boys 50 Backstroke", "gender": "Male"}]),
            ("Saturday AM", "2026-11-14", [{"name": "Girls 50 Backstroke", "gender": "Female"}]),
        ):
            made = self.client.post(f"/meets/{meet_id}/timetable", headers=self.headers,
                                    json={"name": name, "date": day, "events": events})
            self.assertEqual(made.status_code, 201, made.text)

        page = "\n".join([
            "Results of Meet by Club", "Three Day Short Course Meet 2026",
            "Member\tName\tYoB\tEligibility Category\tClub Swum\tEvent\tRound\tTime\tWA Pts",
            "7356999\tDay Datetest\t10\tFemale\tTest SC\t100 Freestyle\tH\t1:02.10\t500",
            "7356999\tDay Datetest\t10\tFemale\tTest SC\t50 Backstroke\tH\t31.20\t480",
            "7356999\tDay Datetest\t10\tFemale\tTest SC\t200 Freestyle\tH\t2:15.00\t470",
        ])
        pasted = self.client.post(f"/meets/{meet_id}/results/paste", headers=self.headers,
                                  json={"pages": [{"text": page}]})
        self.assertEqual(pasted.status_code, 200, pasted.text)
        body = pasted.json()
        self.assertEqual(body["days"], ["2026-11-13", "2026-11-14", "2026-11-15"])
        by_event = {row["canonical_event"]: row for row in body["rows"]}
        # The girls' 50 back is Saturday, not the boys' on Friday; the 200 isn't on the timetable.
        self.assertEqual(by_event["100 freestyle"]["date"], "2026-11-13")
        self.assertEqual(by_event["50 backstroke"]["date"], "2026-11-14")
        self.assertEqual(by_event["200 freestyle"]["date"], "2026-11-13")
        self.assertIsNone(by_event["200 freestyle"]["timetable_date"])

        def save(rows):
            response = self.client.post(f"/meets/{meet_id}/results", headers=self.headers, json={"results": rows})
            self.assertEqual(response.status_code, 200, response.text)
            return {row["canonical_event"]: row for row in response.json()["rows"]}

        # Saving without a day keeps each result's own day.
        kept = save([{"swimmer_id": swimmer_id, "event": row["event"], "round": row["round"],
                      "time": row["recorded_time"]} for row in body["rows"]])
        self.assertEqual(kept["50 backstroke"]["date"], "2026-11-14")
        # The coach moves the 200 to Sunday.
        moved = save([{"swimmer_id": swimmer_id, "event": by_event["200 freestyle"]["event"], "round": "H",
                       "time": "2:15.00", "date": "2026-11-15"}])
        self.assertEqual(moved["200 freestyle"]["date"], "2026-11-15")
        times = self.client.get(f"/swimmers/{swimmer_id}/times", headers=self.headers).json()
        self.assertIn("2026-11-15", [str(t.get("date")) for t in times])

    def test_gala_organiser_entries_page_reads_squad_entries_and_timetable(self):
        page = """<html><body><div class='container'><h2>Test Qualifier 2026</h2>
        <ul><li>Session 1 (28/11/2026 02:15 PM) - Warm Up at 01:30 PM</li>
        <li>Session 2 (29/11/2026 09:00 AM) - Warm Up at 08:00 AM</li></ul>
        <h4>Individual Female Swims</h4><table class='table'>
        <tr><th>Club</th><th>Swimmer</th><th>Age</th><th>No. of Swims</th>
        <th class='text-center'>50<br>Free<br>2.1</th><th class='text-center'>100<br>Back<br>1.2</th></tr>
        <tr><td>Test SC</td><td>LINKTEST, Jane (5550001)</td><td>15</td><td align=center>2</td>
        <td>00:28.90 *</td><td style='background-color: green; color: white;'>01:12.00</td></tr>
        <tr><td>Test SC</td><td>LINKTEST, Kate (5550002)</td><td>14</td><td align=center>1</td>
        <td>&nbsp;</td><td>01:10.50</td></tr>
        <tr><td>Elsewhere SC</td><td>STRANGER, Person (5550099)</td><td>14</td><td align=center>1</td>
        <td>00:30.00</td><td>&nbsp;</td></tr></table>
        <h4>Individual Male Swims</h4><table class='table'>
        <tr><th>Club</th><th>Swimmer</th><th>Age</th><th>No. of Swims</th>
        <th class='text-center'>50<br>Free<br>1.3</th></tr>
        <tr><td>Test SC</td><td>LINKTEST, Tom (5550003)</td><td>16</td><td align=center>1</td>
        <td>00:25.10</td></tr></table></div></body></html>"""

        def make(name, gender, swimrankings_id=None):
            response = self.client.post("/swimmers", headers=self.headers, json={
                "name": name, "gender": gender, "swimrankings_id": swimrankings_id,
            })
            self.assertEqual(response.status_code, 201, response.text)
            return response.json()["id"]

        jane = make("Jane Linktest", "F", "5550001")
        make("Kate Linktest", "F")
        make("Tom Linktest", "M", "5550003")
        meet = self.client.post("/meets", headers=self.headers, json={"name": "Link Meet", "date": "2026-11-28"})
        self.assertEqual(meet.status_code, 201, meet.text)
        meet_id = meet.json()["id"]

        extracted = self.client.post(
            f"/meets/{meet_id}/extract-entries-paste", headers=self.headers, json={"html": page},
        )
        self.assertEqual(extracted.status_code, 200, extracted.text)
        body = extracted.json()
        self.assertEqual(body["swimmers"], {
            "Jane Linktest": ["50 Freestyle"],
            "Kate Linktest": ["100 Backstroke"],
            "Tom Linktest": ["50 Freestyle"],
        })
        self.assertEqual(body["entry_times"]["Jane Linktest"], {"50 Freestyle": "28.90"})
        self.assertEqual(body["withdrawn"], [{"name": "Jane Linktest", "event": "100 Backstroke", "status": "withdrawn"}])
        self.assertEqual(body["other_swimmers"], 1)
        sessions = body["schedule"]["sessions"]
        self.assertEqual([s["date"] for s in sessions], ["2026-11-28", "2026-11-29"])
        self.assertEqual(sessions[0]["start_time"], "14:15")
        self.assertEqual(sessions[0]["warm_up_time"], "13:30")

        # Copied from a browser, colours arrive as rgb() and headings may be lost.
        copied = (page.replace("background-color: green", "background-color: rgb(0, 128, 0)")
                  .replace("<h4>Individual Female Swims</h4>", "").replace("<h4>Individual Male Swims</h4>", ""))
        pasted = self.client.post(
            f"/meets/{meet_id}/extract-entries-paste", headers=self.headers, json={"html": copied},
        )
        self.assertEqual(pasted.status_code, 200, pasted.text)
        self.assertEqual(pasted.json()["swimmers"], body["swimmers"])
        self.assertEqual(pasted.json()["withdrawn"], body["withdrawn"])

        # Plain text (no table on the clipboard) goes to the AI reader.
        ai_reading = {"swimmers": [{"name": "Kate Linktest", "events": ["100 Backstroke"]}]}
        with patch("backend.routers.meets.openai_service.parse_entries_text", return_value=ai_reading) as ai:
            text_only = self.client.post(
                f"/meets/{meet_id}/extract-entries-paste", headers=self.headers,
                json={"text": "Kate Linktest 100 Back 1:10.50"},
            )
        self.assertEqual(text_only.status_code, 200, text_only.text)
        self.assertEqual(text_only.json()["swimmers"], {"Kate Linktest": ["100 Backstroke"]})
        ai.assert_called_once()

        nothing = self.client.post(f"/meets/{meet_id}/extract-entries-paste", headers=self.headers, json={"text": "  "})
        self.assertEqual(nothing.status_code, 422, nothing.text)

        saved_page = self.client.post(
            f"/meets/{meet_id}/extract-entries", headers=self.headers,
            files={"entries_file": ("entries.html", page.encode(), "text/html")},
        )
        self.assertEqual(saved_page.status_code, 200, saved_page.text)
        self.assertEqual(saved_page.json()["swimmers"], body["swimmers"])

        timetable = self.client.post(
            f"/meets/{meet_id}/timetable/import", headers=self.headers,
            json={**body["schedule"], "replace": True},
        )
        self.assertEqual(timetable.status_code, 200, timetable.text)
        combined = self.client.post(
            f"/meets/{meet_id}/combine-extractions", headers=self.headers,
            json={"events": body["schedule"]["events"], "swimmers": body["swimmers"],
                  "entry_times": body["entry_times"], "auto_assign": True},
        )
        self.assertEqual(combined.status_code, 200, combined.text)

        with SessionLocal() as db:
            entry = db.query(models.MeetEntry).filter(
                models.MeetEntry.meet_id == meet_id, models.MeetEntry.swimmer_id == jane,
            ).one()
            self.assertEqual(entry.entry_time, "28.90")
            # Girls' 50 Free is in session 2; the boys' one (session 1) must not be picked.
            self.assertEqual(entry.meet_event.gender, "F")
            self.assertEqual(entry.meet_event.meet_session.date.isoformat(), "2026-11-29")

    def test_excel_session_template_previews_checks_links_and_saves_once(self):
        with SessionLocal() as db:
            slot = models.PoolSlot(
                day_of_week=0, time="19:15", end_time="20:15", squad="Template Test",
                label="Monday template", active=True, course="SCM",
            )
            db.add(slot)
            db.commit()
            slot_id = slot.id

        workbook = Workbook()
        sheet = workbook.active
        sheet["A1"] = "Monday 24th August PM"
        sheet["A2"] = "BSV Lanes 6-8"
        sheet["E2"] = "19:15 - 20:15"
        sheet["A3"] = "Test Coach"
        sheet["A4"] = "Week Key:"
        sheet["D4"] = "0.1.1"
        sheet["A5"] = "Aim 1:"
        sheet["D5"] = "Basics"
        sheet["A7"] = "Warm Up:"
        sheet["H7"] = "Effort/20"
        sheet["I7"] = 400
        sheet["J7"] = datetime.strptime("00:10:00", "%H:%M:%S").time()
        sheet.append([1, "x", 200, "as", "Kick with board", None,
                      datetime.strptime("00:05:00", "%H:%M:%S").time(), "8", 200])
        sheet.append([])
        sheet.append(["2x"])
        sheet.append([2, "x", 50, "as", "Streamline", None,
                      datetime.strptime("00:01:00", "%H:%M:%S").time(), "12", 200])
        workbook_bytes = io.BytesIO()
        workbook.save(workbook_bytes)

        try:
            with patch("backend.routers.sessions.claude_service.analyse_session_energy") as analysis:
                analysis.return_value = {
                    "version": 1, "kind": "ai_estimated_prescribed_dose",
                    "energy_system_focus": "aerobic", "primary_emphasis": "Aerobic skills",
                    "density": "moderate", "total_metres": 400,
                    "group_breakdowns": {"1": {
                        "total_metres": 400,
                        "zones": {"aerobic": 200, "threshold": 0, "vo2": 0,
                                  "race_pace": 0, "lact_tol": 0,
                                  "short_race_pace": 0, "kicking": 200, "sprint": 0},
                        "work_rest_summary": "Moderate recovery", "likely_cost": "Low",
                    }},
                    "segments": [], "assumptions": [], "confidence": "moderate",
                    "model": "fast-test-model",
                    "review": {"status": "ok", "issues": [],
                               "summary": "No consistency issues found.", "model": "fast-test-model"},
                }
                preview = self.client.post(
                    "/sessions/import/excel",
                    headers=self.headers,
                    data={
                        "ai_check": "true", "expected_date": "2026-08-24",
                        "expected_pool_slot_id": str(slot_id),
                    },
                    files={"file": (
                        "260824 Monday PM.xlsx", workbook_bytes.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )},
                )
            self.assertEqual(preview.status_code, 200, preview.text)
            payload = preview.json()
            self.assertEqual(payload["draft"]["date"], "2026-08-24")
            self.assertEqual(payload["draft"]["start_time"], "19:15")
            self.assertEqual(payload["metadata"]["planned_metres"], 400)
            self.assertEqual(payload["metadata"]["calculated_metres"], 400)
            self.assertIn("2x:", payload["draft"]["groups"]["1"]["sets"])
            self.assertEqual(payload["suggested_target"]["pool_slot_id"], slot_id)
            self.assertIsNone(payload["suggested_target"]["session_id"])
            self.assertTrue(payload["context_match"])
            self.assertEqual(payload["ai_review"]["status"], "ok")
            analysis.assert_called_once()

            with SessionLocal() as db:
                self.assertIsNone(db.query(models.Session).filter(
                    models.Session.pool_slot_id == slot_id,
                    models.Session.date == date(2026, 8, 24),
                ).first())

            mismatch = self.client.post(
                "/sessions/import/excel", headers=self.headers,
                data={"ai_check": "false", "expected_date": "2026-08-25"},
                files={"file": (
                    "260824 Monday PM.xlsx", workbook_bytes.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )},
            )
            self.assertEqual(mismatch.status_code, 200, mismatch.text)
            self.assertFalse(mismatch.json()["context_match"])
            self.assertTrue(any("opened for 2026-08-25" in warning for warning in mismatch.json()["warnings"]))

            confirmed = self.client.post(
                "/sessions/import/excel/confirm", headers=self.headers,
                json={"draft": payload["draft"], "target_session_id": None},
            )
            self.assertEqual(confirmed.status_code, 201, confirmed.text)
            session = confirmed.json()
            self.assertEqual(session["pool_slot_id"], slot_id)
            self.assertEqual(session["squad"], "Template Test")
            self.assertEqual(session["source"], "excel")
            self.assertEqual(session["register_group_count"], 1)
            self.assertEqual(session["groups"][0]["sets"]["items"][0]["description"], "Kick with board")
            self.assertEqual(session["groups"][0]["volume_breakdown"]["aerobic"], 200)
            self.assertEqual(session["groups"][0]["volume_breakdown"]["kicking"], 200)

            calendar = self.client.get(
                "/sessions/calendar?week_start=2026-08-24", headers=self.headers,
            )
            calendar_item = next(
                item for day in calendar.json() for item in day["items"]
                if item.get("slot_id") == slot_id
            )
            self.assertTrue(calendar_item["has_plan"])
            self.assertEqual(calendar_item["register_group_count"], 1)
            self.assertEqual(calendar_item["groups"][0]["description"], "Basics")
            self.assertIn("Kick with board", calendar_item["groups"][0]["sets"])

            repeated = self.client.post(
                "/sessions/import/excel/confirm", headers=self.headers,
                json={"draft": payload["draft"], "target_session_id": None},
            )
            self.assertEqual(repeated.status_code, 201, repeated.text)
            self.assertEqual(repeated.json()["id"], session["id"])
        finally:
            with SessionLocal() as db:
                existing = db.query(models.Session).filter(models.Session.pool_slot_id == slot_id).all()
                for session in existing:
                    db.delete(session)
                slot = db.query(models.PoolSlot).filter(models.PoolSlot.id == slot_id).first()
                if slot:
                    db.delete(slot)
                db.commit()

    def test_excel_session_without_a_classic_section_heading_still_previews(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet["A1"] = "Monday 24th August PM"
        sheet["E2"] = "19:15 - 20:15"
        sheet["A7"] = 3
        sheet["B7"] = "x"
        sheet["C7"] = 400
        sheet["D7"] = "as"
        sheet["E7"] = "Progressive aerobic into threshold"
        sheet["G7"] = datetime.strptime("00:05:30", "%H:%M:%S").time()
        sheet["H7"] = 14
        sheet["I7"] = 1200
        workbook_bytes = io.BytesIO()
        workbook.save(workbook_bytes)

        preview = self.client.post(
            "/sessions/import/excel",
            headers=self.headers,
            data={"ai_check": "false"},
            files={"file": (
                "260824 progressive.xlsx", workbook_bytes.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )},
        )

        self.assertEqual(preview.status_code, 200, preview.text)
        payload = preview.json()
        self.assertIn("3 x 400", payload["draft"]["groups"]["1"]["sets"])
        self.assertEqual(payload["metadata"]["calculated_metres"], 1200)
        self.assertTrue(any(
            "first recognisable set row" in warning for warning in payload["warnings"]
        ))

    def test_session_planner_uses_timetable_availability_and_attaches_zone_analysis(self):
        with SessionLocal() as db:
            available = models.Swimmer(name="Planner Available", active=True, status="active")
            away = models.Swimmer(name="Planner Away", active=True, status="active")
            morning_only = models.Swimmer(name="Planner Morning Only", active=True, status="active")
            slot = models.PoolSlot(
                day_of_week=0, time="19:15", end_time="20:45",
                squad="Planner Squad", label="Monday PM", course="SCM", active=True,
            )
            morning_slot = models.PoolSlot(
                day_of_week=0, time="05:30", end_time="07:00",
                squad="Planner Squad", label="Monday AM", active=True,
            )
            db.add_all([available, away, morning_only, slot, morning_slot])
            db.flush()
            db.add_all([
                models.SwimmerSlot(swimmer_id=available.id, pool_slot_id=slot.id),
                models.SwimmerSlot(swimmer_id=away.id, pool_slot_id=slot.id),
                models.SwimmerSlot(swimmer_id=morning_only.id, pool_slot_id=morning_slot.id),
                models.SwimmerException(
                    swimmer_id=away.id, reason="holiday",
                    date_from=date(2026, 8, 24), date_to=date(2026, 8, 24),
                ),
            ])
            db.commit()
            created_ids = {
                "swimmers": [available.id, away.id, morning_only.id],
                "slots": [slot.id, morning_slot.id],
            }

        planned = {
            "parsed": {
                "title": "Progressive threshold",
                "coach_intent": "Build repeatable threshold pace.",
                "energy_focus": "threshold",
                "warm_up": None,
                "cool_down": None,
                "total_volume_m": "~1200m",
                "groups": {"1": {"label": "Whole squad", "sets": ["3x400 on 5:30 progressive"]}},
            },
            "plan_alignment": "Fits the current block.",
            "per_swimmer": [],
            "expected_effects": "Build pace control.",
        }
        analysis = {
            "energy_system_focus": "threshold",
            "primary_emphasis": "Threshold pace control",
            "density": "high",
            "total_metres": 1200,
            "group_breakdowns": {"1": {
                "total_metres": 1200,
                "zones": {"aerobic": 200, "threshold": 1000},
            }},
            "assumptions": [],
        }
        try:
            with patch(
                "backend.routers.sessions.claude_service.plan_and_analyse_session",
                return_value=planned,
            ) as planner, patch(
                "backend.routers.sessions.claude_service.analyse_session_energy",
                return_value=analysis,
            ):
                response = self.client.post(
                    "/sessions/plan",
                    headers=self.headers,
                    json={
                        "date": "2026-08-24", "squad": "Planner Squad",
                        "pool_slot_id": created_ids["slots"][0],
                        "text": "One long progressive threshold main set, about 1200m.",
                    },
                )

            self.assertEqual(response.status_code, 200, response.text)
            expected = planner.call_args.kwargs["expected_swimmers"]
            self.assertEqual([row["name"] for row in expected], ["Planner Available"])
            self.assertEqual(planner.call_args.kwargs["session_text"], "One long progressive threshold main set, about 1200m.")
            self.assertEqual(planner.call_args.kwargs["squad"], "Planner Squad")
            self.assertEqual(response.json()["pool_slot"]["label"], "Monday PM")
            self.assertEqual(response.json()["energy_analysis"]["total_metres"], 1200)
            self.assertEqual(response.json()["parsed"]["groups"]["1"]["volume_breakdown"]["threshold"], 1000)
        finally:
            with SessionLocal() as db:
                db.query(models.SwimmerException).filter(
                    models.SwimmerException.swimmer_id.in_(created_ids["swimmers"])
                ).delete(synchronize_session=False)
                db.query(models.SwimmerSlot).filter(
                    models.SwimmerSlot.swimmer_id.in_(created_ids["swimmers"])
                ).delete(synchronize_session=False)
                db.query(models.PoolSlot).filter(models.PoolSlot.id.in_(created_ids["slots"])).delete(
                    synchronize_session=False
                )
                db.query(models.Swimmer).filter(models.Swimmer.id.in_(created_ids["swimmers"])).delete(
                    synchronize_session=False
                )
                db.commit()

    def test_session_plan_revision_skips_swimmer_lookup_and_forwards_messages(self):
        prior_messages = [
            {"role": "user", "content": "Build me a threshold session."},
            {"role": "assistant", "content": "{}"},
        ]
        revised = {
            "parsed": {
                "title": "Progressive threshold",
                "coach_intent": "Build repeatable threshold pace.",
                "energy_focus": "threshold",
                "warm_up": None,
                "cool_down": None,
                "total_volume_m": "~1600m",
                "groups": {"1": {"label": "Whole squad", "sets": ["4x400 on 5:30 progressive"]}},
            },
            "plan_alignment": "Fits the current block.",
            "per_swimmer": [],
            "expected_effects": "Build pace control.",
            "messages": prior_messages + [
                {"role": "user", "content": "Make it one rep longer."},
                {"role": "assistant", "content": "{}"},
            ],
        }
        analysis = {
            "energy_system_focus": "threshold",
            "primary_emphasis": "Threshold pace control",
            "density": "high",
            "total_metres": 1600,
            "group_breakdowns": {"1": {"total_metres": 1600, "zones": {"aerobic": 200, "threshold": 1400}}},
            "assumptions": [],
        }
        with patch(
            "backend.routers.sessions.claude_service.plan_and_analyse_session",
            return_value=revised,
        ) as planner, patch(
            "backend.routers.sessions.claude_service.analyse_session_energy",
            return_value=analysis,
        ), patch(
            "backend.routers.coaching_context.get_current_coaching_context",
        ) as coaching_context:
            response = self.client.post(
                "/sessions/plan",
                headers=self.headers,
                json={
                    "date": "2026-08-24",
                    "squad": "Planner Squad",
                    # Deliberately a slot that does not exist — resolving it would 404,
                    # which is exactly how this test catches a revision that forgot to
                    # skip the timetable/swimmer lookup it doesn't need.
                    "pool_slot_id": 999999,
                    "text": "Make it one rep longer.",
                    "messages": prior_messages,
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        planner.assert_called_once()
        self.assertEqual(planner.call_args.kwargs["messages"], prior_messages)
        self.assertEqual(planner.call_args.kwargs["expected_swimmers"], [])
        self.assertEqual(planner.call_args.kwargs["session_text"], "Make it one rep longer.")
        coaching_context.assert_not_called()
        self.assertEqual(response.json()["messages"], revised["messages"])

    def test_plan_and_analyse_session_revision_continues_the_conversation(self):
        from backend.services.claude_service import plan_and_analyse_session

        prior_messages = [
            {"role": "user", "content": "Build me a threshold session, one long progressive main set."},
            {"role": "assistant", "content": json.dumps({
                "parsed": {
                    "title": "Progressive threshold",
                    "coach_intent": "Build repeatable threshold pace.",
                    "energy_focus": "threshold",
                    "warm_up": None,
                    "cool_down": None,
                    "total_volume_m": "~1200m",
                    "groups": {"1": {"label": "Whole squad", "sets": ["3x400 on 5:30 progressive"]}},
                },
                "plan_alignment": "Fits the current block.",
                "per_swimmer": [],
                "expected_effects": "Build pace control.",
            })},
        ]
        revised_response = SimpleNamespace(content=[SimpleNamespace(text=json.dumps({
            "parsed": {
                "title": "Progressive threshold",
                "coach_intent": "Build repeatable threshold pace.",
                "energy_focus": "threshold",
                "warm_up": None,
                "cool_down": None,
                "total_volume_m": "~1600m",
                "groups": {"1": {"label": "Whole squad", "sets": ["4x400 on 5:30 progressive"]}},
            },
            "plan_alignment": "Fits the current block.",
            "per_swimmer": [],
            "expected_effects": "Build pace control, slightly longer.",
        }))])

        # The mock's call_args would alias the same list object the function later
        # appends the assistant reply onto, so snapshot it at call-time instead —
        # that's the only way to see exactly what was sent, not what it became.
        sent_snapshot = []

        def _capture_and_respond(*args, **kwargs):
            sent_snapshot.extend(kwargs["messages"])
            return revised_response

        with SessionLocal() as db:
            with patch("backend.services.claude_service.get_client") as client:
                client.return_value.messages.create.side_effect = _capture_and_respond
                result = plan_and_analyse_session(
                    session_text="Make the main set one rep longer.",
                    date_str="2026-08-24",
                    squad="Planner Squad",
                    expected_swimmers=[],
                    coaching_context="",
                    db=db,
                    messages=prior_messages,
                )

        sent_messages = sent_snapshot
        # The prior turns must survive untouched, with exactly one new user turn
        # appended — never truncated, rewritten, or duplicated.
        self.assertEqual(sent_messages[:2], prior_messages)
        self.assertEqual(len(sent_messages), 3)
        self.assertEqual(sent_messages[-1], {"role": "user", "content": "Make the main set one rep longer."})
        self.assertEqual(result["parsed"]["groups"]["1"]["sets"], ["4x400 on 5:30 progressive"])
        self.assertEqual(len(result["messages"]), 4)
        self.assertEqual(result["messages"][-1]["role"], "assistant")
        self.assertEqual(result["messages"][:3], sent_messages)

    def test_session_planner_photo_returns_editable_draft_without_saving(self):
        extracted = {
            "title": "Threshold board",
            "groups": {
                "1": {
                    "description": "Main group",
                    "sets": "4x400 @ 5:30 threshold",
                },
            },
            "notes": "Hold stroke count",
            "energy_system_focus": "threshold",
        }
        with SessionLocal() as db:
            session_count = db.query(models.Session).count()

        with patch("backend.routers.sessions.parse_whiteboard_photo", return_value=extracted):
            response = self.client.post(
                "/sessions/plan/photo/extract",
                headers=self.headers,
                files={"file": ("session.jpg", b"image bytes", "image/jpeg")},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["draft"], extracted)
        with SessionLocal() as db:
            self.assertEqual(db.query(models.Session).count(), session_count)

    def test_planning_agent_persists_event_links_and_pathway_state(self):
        swimmer = self.client.post(
            "/swimmers", headers=self.headers,
            json={"name": "Pathway Swimmer", "squad": "Silver 1"},
        )
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        swimmer_id = swimmer.json()["id"]

        qualifier = self.client.post(
            "/meets", headers=self.headers,
            json={"name": "Regional Qualifier", "date": "2026-09-12"},
        )
        regional = self.client.post(
            "/meets", headers=self.headers,
            json={"name": "Winter Regionals", "date": "2026-11-07"},
        )
        self.assertEqual(qualifier.status_code, 201, qualifier.text)
        qualifier_id, regional_id = qualifier.json()["id"], regional.json()["id"]

        timetable = self.client.post(
            f"/meets/{qualifier_id}/timetable", headers=self.headers,
            json={"name": "Saturday AM", "date": "2026-09-12",
                  "events": [{"number": "3", "name": "100m Freestyle Girls"}]},
        )
        self.assertEqual(timetable.status_code, 201, timetable.text)
        target = self.client.post(
            f"/meets/{qualifier_id}/targets", headers=self.headers,
            json={"swimmer_id": swimmer_id, "events": ["100 Freestyle"], "priority": "A"},
        )
        self.assertEqual(target.status_code, 201, target.text)
        self.assertTrue(target.json()["scheduled_entries"][0]["timetable_linked"])
        self.assertEqual(target.json()["scheduled_entries"][0]["session"], "Saturday AM")

        macro = self.client.post(
            "/season/macros", headers=self.headers,
            json={"name": "Regional macro", "squad": "Silver 1",
                  "date_from": "2026-08-17", "date_to": "2026-11-15"},
        )
        self.assertEqual(macro.status_code, 201, macro.text)
        pathway = self.client.post(
            "/planning-agent/pathways", headers=self.headers,
            json={"macro_id": macro.json()["id"], "name": "Qualification chase",
                  "primary_meet_id": regional_id, "qualifier_meet_ids": [qualifier_id]},
        )
        self.assertEqual(pathway.status_code, 201, pathway.text)
        membership = self.client.put(
            f"/planning-agent/pathways/{pathway.json()['id']}/members", headers=self.headers,
            json=[{"swimmer_id": swimmer_id, "qualification_status": "chasing"}],
        )
        self.assertEqual(membership.status_code, 200, membership.text)

        refreshed = self.client.post(
            "/planning-agent/refresh", headers=self.headers,
            json={"macro_id": macro.json()["id"], "as_of_date": "2026-08-23"},
        )
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        row = refreshed.json()["context"]["rows"][0]
        self.assertEqual(row["target_meet"], "Regional Qualifier")
        self.assertEqual(row["phase"], "race_specific")
        self.assertIn("100 freestyle", row["events"])

    def test_planning_assistant_inbox_persists_decisions_discussion_and_auto_resolution(self):
        swimmer = self.client.post(
            "/swimmers", headers=self.headers,
            json={"name": "Inbox Swimmer", "squad": "Silver 1"},
        )
        macro = self.client.post(
            "/season/macros", headers=self.headers,
            json={"name": "Inbox macro", "squad": "Silver 1",
                  "date_from": "2026-08-01", "date_to": "2026-12-31"},
        )
        pathway = self.client.post(
            "/planning-agent/pathways", headers=self.headers,
            json={"macro_id": macro.json()["id"], "name": "Inbox pathway"},
        )
        membership = self.client.put(
            f"/planning-agent/pathways/{pathway.json()['id']}/members", headers=self.headers,
            json=[{"swimmer_id": swimmer.json()["id"], "qualification_status": "unknown"}],
        )
        self.assertEqual(membership.status_code, 200, membership.text)

        inbox = self.client.get(
            "/planning-agent/inbox?include_snoozed=true&include_closed=true",
            headers=self.headers,
        )
        self.assertEqual(inbox.status_code, 200, inbox.text)
        item = next(
            row for row in inbox.json()["items"]
            if row["swimmer_id"] == swimmer.json()["id"] and row["kind"] == "missing_target"
        )
        self.assertEqual(item["status"], "open")
        self.assertEqual(item["swimmer_name"], "Inbox Swimmer")

        follow_up = datetime.now(timezone.utc) + timedelta(days=7)
        snoozed = self.client.patch(
            f"/planning-agent/recommendations/{item['id']}", headers=self.headers,
            json={"status": "snoozed", "follow_up_at": follow_up.isoformat(),
                  "coach_note": "Check after the qualifying meet."},
        )
        self.assertEqual(snoozed.status_code, 200, snoozed.text)
        self.assertEqual(snoozed.json()["status"], "snoozed")
        self.assertTrue(any(event["event_type"] == "status_changed" for event in snoozed.json()["history"]))

        discussed = self.client.post(
            f"/planning-agent/recommendations/{item['id']}/discuss", headers=self.headers,
        )
        self.assertEqual(discussed.status_code, 200, discussed.text)
        self.assertIsNotNone(discussed.json()["thread_id"])
        self.assertEqual(discussed.json()["recommendation"]["status"], "in_progress")
        messages = self.client.get(
            f"/ai-chat/messages?thread_id={discussed.json()['thread_id']}", headers=self.headers,
        )
        self.assertEqual(messages.status_code, 200, messages.text)
        self.assertEqual(len(messages.json()), 2)

        meet = self.client.post(
            "/meets", headers=self.headers,
            json={"name": "Inbox target meet", "date": "2026-11-21"},
        )
        updated = self.client.patch(
            f"/planning-agent/pathways/{pathway.json()['id']}", headers=self.headers,
            json={"primary_meet_id": meet.json()["id"]},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        history = self.client.get(
            "/planning-agent/inbox?include_snoozed=true&include_closed=true&refresh=false",
            headers=self.headers,
        ).json()["items"]
        resolved = next(row for row in history if row["id"] == item["id"])
        self.assertEqual(resolved["status"], "resolved")

    def test_birth_year_either_pool_standards_are_matched_by_birth_year(self):
        def make(name, gender, dob):
            res = self.client.post("/swimmers", headers=self.headers,
                                   json={"name": name, "squad": "Silver 1", "gender": gender, "dob": dob})
            self.assertEqual(res.status_code, 201, res.text)
            return res.json()["id"]
        young = make("Born 2011 Girl", "F", "2011-05-01")   # 'born 2010 or younger' column
        older = make("Born 2008 Girl", "F", "2008-05-01")   # 'born 09/08' column
        with SessionLocal() as db:
            for swimmer_id in (young, older):
                db.add(models.SwimTime(
                    swimmer_id=swimmer_id, event="100 Freestyle LCM", distance=100, stroke="Freestyle",
                    course="LCM", time_seconds=58.0, date=__import__("datetime").date(2026, 3, 1), level="2",
                ))
            db.commit()
        extracted = {
            "metadata": {"name": "National Winter 2026"},
            "rules": {"entry_closing_date": "2026-11-25", "qualification_window_start": "2025-09-01",
                      "accepted_license_levels": [1, 2], "long_course_conversions_accepted": False},
            "tables": [
                {"gender": "female", "age_label": "Born 10 or younger", "birth_year_min": "10", "course": "25/50m",
                 "standard_type": "qualifying", "times": {"100m Freestyle": "58.30", "50m Freestyle": "27.00"}},
                {"gender": "female", "age_label": "Born 09/08", "birth_year_min": "08", "birth_year_max": "09",
                 "course": "ANY", "standard_type": "qualifying", "times": {"100m Freestyle": "57.70"}},
            ],
            "warnings": [],
        }
        with patch("backend.routers.qualification_standards.openai_service.parse_qualification_document", return_value=extracted):
            uploaded = self.client.post(
                "/qualification-standards/extract", headers=self.headers,
                files={"document": ("national.pdf", b"%PDF-national", "application/pdf")},
            )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        standards = uploaded.json()["standards"]
        self.assertEqual(len(standards), 3)
        self.assertTrue(all(s["course"] == "ANY" for s in standards))
        self.assertEqual({(s["birth_year_min"], s["birth_year_max"]) for s in standards}, {(2010, None), (2008, 2009)})
        set_id = uploaded.json()["id"]
        self.assertEqual(self.client.post(f"/qualification-standards/{set_id}/confirm", headers=self.headers).status_code, 200)
        swimmers = {row["swimmer_id"]: row for row in self.client.get(
            f"/qualification-standards/{set_id}/assessments", headers=self.headers).json()["swimmers"]}
        self.assertEqual(len(swimmers[young]["events"]), 2)   # only the 2010+ column applies
        self.assertEqual(len(swimmers[older]["events"]), 1)   # only the 09/08 column applies
        self.assertEqual(swimmers[older]["events"][0]["status"], "chasing")   # 58.00 vs 57.70
        young_100 = next(e for e in swimmers[young]["events"] if e["event"] == "100 freestyle")
        self.assertEqual(young_100["status"], "achieved")

    def test_unreadable_standards_document_returns_a_clear_error(self):
        with patch("backend.routers.qualification_standards.openai_service.parse_qualification_document",
                   side_effect=ValueError("Could not read the standards from that document.")):
            res = self.client.post("/qualification-standards/extract", headers=self.headers,
                                   files={"document": ("bad.pdf", b"%PDF-bad", "application/pdf")})
        self.assertEqual(res.status_code, 422)
        self.assertIn("Could not read", res.json()["detail"])

    def test_qualification_pdf_is_reviewed_stored_and_compared_locally(self):
        swimmer = self.client.post(
            "/swimmers", headers=self.headers,
            json={"name": "Qualification Swimmer", "squad": "Silver 1", "gender": "F", "dob": "2012-03-01"},
        )
        self.assertEqual(swimmer.status_code, 201, swimmer.text)
        swimmer_id = swimmer.json()["id"]
        with SessionLocal() as db:
            db.add(models.SwimTime(
                swimmer_id=swimmer_id, event="100 Freestyle SCM", distance=100,
                stroke="Freestyle", course="SCM", time_seconds=65.0,
                date=__import__('datetime').date(2026, 8, 1), level="3",
            ))
            db.commit()

        meet = self.client.post(
            "/meets", headers=self.headers,
            json={"name": "Standards Meet", "date": "2026-10-17"},
        )
        extracted = {
            "metadata": {"name": "2026 Standards", "organiser": "Test County", "season_label": "2026"},
            "rules": {
                "age_as_of_date": "2026-12-31", "minimum_age": 12,
                "qualification_window_start": "2025-10-21", "qualification_window_end": "2026-09-30",
                "accepted_license_levels": [1, 2, 3, 4], "long_course_conversions_accepted": True,
                "conversion_method": "Sportsystems", "entry_is_guaranteed": False,
            },
            "standards": [
                {"event_name": "100 Freestyle", "gender": "female", "age_label": "open", "course": "SCM", "standard_type": "automatic", "time": "1:04.00"},
                {"event_name": "100 Freestyle", "gender": "female", "age_label": "open", "course": "SCM", "standard_type": "consideration", "time": "1:06.00"},
            ],
            "warnings": [],
        }
        with patch("backend.routers.qualification_standards.openai_service.parse_qualification_document", return_value=extracted):
            uploaded = self.client.post(
                "/qualification-standards/extract", headers=self.headers,
                data={"meet_id": str(meet.json()["id"])},
                files={"document": ("standards.pdf", b"%PDF-test", "application/pdf")},
            )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        self.assertEqual(uploaded.json()["status"], "draft")
        self.assertEqual(uploaded.json()["standard_count"], 2)
        confirmed = self.client.post(
            f"/qualification-standards/{uploaded.json()['id']}/confirm", headers=self.headers,
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        compared = self.client.get(
            f"/qualification-standards/{uploaded.json()['id']}/assessments", headers=self.headers,
        )
        result = next(row for row in compared.json()["swimmers"] if row["swimmer_id"] == swimmer_id)
        self.assertEqual(result["qualification_status"], "consideration")
        achieved = next(event for event in result["events"] if event["standard_type"] == "consideration")
        self.assertEqual(achieved["status"], "achieved")
        self.assertEqual(achieved["gap_seconds"], -1.0)

        macro = self.client.post(
            "/season/macros", headers=self.headers,
            json={"name": "Standards-linked macro", "date_from": "2026-08-01", "date_to": "2026-10-31"},
        )
        pathway = self.client.post(
            "/planning-agent/pathways", headers=self.headers,
            json={"macro_id": macro.json()["id"], "name": "Winter pathway",
                  "primary_meet_id": meet.json()["id"],
                  "qualification_standard_set_id": uploaded.json()["id"]},
        )
        self.client.put(
            f"/planning-agent/pathways/{pathway.json()['id']}/members", headers=self.headers,
            json=[{"swimmer_id": swimmer_id, "qualification_status": "unknown"}],
        )
        planning = self.client.post(
            "/planning-agent/refresh", headers=self.headers,
            json={"macro_id": macro.json()["id"], "as_of_date": "2026-08-24"},
        )
        plan_row = next(row for row in planning.json()["context"]["rows"] if row["swimmer_id"] == swimmer_id)
        self.assertEqual(plan_row["qualification"], "consideration")
        self.assertIn("consideration_not_guaranteed", plan_row["flags"])

    def test_invalid_season_date_order_is_rejected(self):
        response = self.client.post(
            "/season/blocks",
            headers=self.headers,
            json={
                "name": "Invalid",
                "date_from": "2027-01-10",
                "date_to": "2027-01-01",
            },
        )
        self.assertEqual(response.status_code, 422, response.text)

    def test_gala_import_and_session_intelligence_lifecycle(self):
        with SessionLocal() as db:
            existing = models.Meet(
                name="BPSC Season Opener (25m)",
                date=date(2026, 9, 12),
                date_to=date(2026, 9, 13),
                location="BSV",
                course="SCM",
            )
            db.add(existing)
            db.commit()

        session_date = date(2027, 2, 3)
        prediction = {
            "swimmer_id": 0,
            "kind": "ai_prediction_not_observation",
            "predicted_response": "Threshold load should be appropriate if pace remains even.",
            "relative_load": "appropriate",
            "fatigue_cost": "moderate",
            "expected_recovery": "Likely within 24 hours, subject to the coach's observation.",
            "training_emphasis": "Sustained threshold pace control",
            "watch_question": "Does stroke length remain stable over the final two repetitions?",
            "watch_reason": "The previous coach note identified late-set shortening.",
            "priority": 2,
            "evidence": ["Previous coach observation"],
            "next_session_consideration": "Retain the progression only if quality is observed today.",
        }
        energy = {
            "version": 1,
            "kind": "ai_estimated_prescribed_dose",
            "energy_system_focus": "threshold",
            "primary_emphasis": "Sustained threshold work with controlled recovery",
            "density": "high",
            "total_metres": 800,
            "group_breakdowns": {
                "1": {
                    "total_metres": 800,
                    "zones": {
                        "aerobic": 0, "threshold": 800, "vo2": 0,
                        "race_pace": 0, "lact_tol": 0,
                        "short_race_pace": 0, "kicking": 0, "sprint": 0,
                    },
                    "work_rest_summary": "8 x 100 on a short send-off",
                    "likely_cost": "Moderate-to-high aerobic cost",
                },
            },
            "segments": [],
            "assumptions": ["Actual swim times are not available."],
            "confidence": "moderate",
            "model": "test-model",
        }
        assessment = {
            "swimmer_id": 0,
            "observed_response": "The coach observed stable stroke length throughout.",
            "prediction_comparison": "confirmed: the targeted quality remained stable.",
            "fatigue_and_recovery": "No extra fatigue concern is supported by this note.",
            "next_session_action": "Continue the planned progression.",
            "future_watchpoint": "Check whether pace and stroke length both hold when volume rises.",
            "profile_evidence": "One supporting observation; do not update the profile yet.",
            "confidence": "moderate",
        }

        with SessionLocal() as db:
            swimmer = models.Swimmer(name="Intelligence Lifecycle Swimmer", squad="AI Lifecycle")
            macro = models.TrainingMacro(
                sequence_index=1, name="Macro one", squad="AI Lifecycle",
                date_from=date(2027, 1, 1), date_to=date(2027, 4, 30),
            )
            db.add_all([swimmer, macro])
            db.flush()
            meso = models.SeasonBlock(
                macro_id=macro.id, sequence_index=2, name="Threshold build",
                squad="AI Lifecycle", phase_type="build",
                date_from=date(2027, 2, 1), date_to=date(2027, 2, 28),
            )
            db.add(meso)
            db.flush()
            micro = models.Microcycle(
                macro_id=macro.id, block_id=meso.id, sequence_index=1,
                squad="AI Lifecycle", week_start=date(2027, 2, 1),
                week_end=date(2027, 2, 7), label="Build week", status="confirmed",
            )
            db.add(micro)
            db.flush()
            session = models.Session(
                date=session_date, squad="AI Lifecycle", title="Threshold control",
                coach_intent="Hold stroke length under threshold load", source="excel",
                status="planned", microcycle_id=micro.id, session_sequence=2,
                cycle_code="1.2.1.2", register_group_count=1,
            )
            db.add(session)
            db.flush()
            db.add(models.SessionGroup(
                session_id=session.id, group_number=1, description="Threshold",
                sets={"raw": "8 x 100 on 1:30"},
            ))
            db.commit()
            swimmer_id = swimmer.id
            session_id = session.id

        prediction["swimmer_id"] = swimmer_id
        assessment["swimmer_id"] = swimmer_id

        def save_prediction(session, db, swimmer_ids=None):
            entry = db.query(models.SessionEntry).filter(
                models.SessionEntry.session_id == session.id,
                models.SessionEntry.swimmer_id == swimmer_id,
            ).first()
            if not entry:
                entry = models.SessionEntry(session_id=session.id, swimmer_id=swimmer_id)
                db.add(entry)
            entry.ai_expected_response = json.dumps(prediction)
            db.flush()
            return [prediction]

        with patch(
            "backend.routers.sessions.claude_service.analyse_session_energy",
            return_value=energy,
        ), patch(
            "backend.routers.sessions.claude_service.generate_session_predictions",
            side_effect=save_prediction,
        ):
            intelligence = self.client.post(
                f"/sessions/{session_id}/intelligence",
                headers=self.headers,
                json={"refresh_energy": True, "swimmer_ids": [swimmer_id]},
            )
        self.assertEqual(intelligence.status_code, 200, intelligence.text)
        intelligence_data = intelligence.json()
        self.assertEqual(intelligence_data["session"]["cycle_code"], "1.2.1.2")
        self.assertEqual(intelligence_data["session"]["energy_analysis"]["density"], "high")
        self.assertEqual(intelligence_data["prediction_count"], 1)

        register = self.client.get(f"/sessions/{session_id}/register", headers=self.headers)
        register_row = next(row for row in register.json() if row["swimmer_id"] == swimmer_id)
        self.assertEqual(register_row["ai_expected_response"]["watch_question"], prediction["watch_question"])
        self.assertIsNone(register_row["attended"])

        attendance = self.client.put(
            f"/sessions/{session_id}/register", headers=self.headers,
            json={
                "session_complete": False, "run_ai": False,
                "entries": [{
                    "swimmer_id": swimmer_id, "attended": True,
                    "group_planned": 1, "group_done": 1,
                }],
            },
        )
        self.assertEqual(attendance.status_code, 200, attendance.text)
        with SessionLocal() as db:
            saved_session = db.query(models.Session).filter(models.Session.id == session_id).one()
            self.assertEqual(saved_session.status, "active")
            self.assertEqual(db.query(models.SwimmerSessionLoad).filter(
                models.SwimmerSessionLoad.session_id == session_id,
                models.SwimmerSessionLoad.swimmer_id == swimmer_id,
            ).count(), 0)

        with patch(
            "backend.routers.sessions.claude_service.generate_session_predictions",
            return_value=[prediction],
        ), patch(
            "backend.routers.sessions.claude_service.characterise_session_entries_batch",
            return_value={swimmer_id: assessment},
        ):
            completed = self.client.put(
                f"/sessions/{session_id}/register", headers=self.headers,
                json={
                    "session_complete": True, "run_ai": True,
                    "entries": [{
                        "swimmer_id": swimmer_id, "attended": True,
                        "group_planned": 1, "group_done": 1,
                        "coach_observation": "Stroke length stayed stable on reps seven and eight.",
                    }],
                },
            )
            self.assertEqual(completed.status_code, 200, completed.text)
            operation = completed.json()["ai_operation"]
            self.assertEqual(operation["status"], "queued")
            self.assertEqual(operation["operation_type"], "session_assessment")
            self.assertTrue(process_operation(operation["id"]))
        with SessionLocal() as db:
            saved_session = db.query(models.Session).filter(models.Session.id == session_id).one()
            entry = db.query(models.SessionEntry).filter(
                models.SessionEntry.session_id == session_id,
                models.SessionEntry.swimmer_id == swimmer_id,
            ).one()
            observation = db.query(models.SwimmerObservation).filter(
                models.SwimmerObservation.session_id == session_id,
                models.SwimmerObservation.swimmer_id == swimmer_id,
            ).one()
            load = db.query(models.SwimmerSessionLoad).filter(
                models.SwimmerSessionLoad.session_id == session_id,
                models.SwimmerSessionLoad.swimmer_id == swimmer_id,
            ).one()
            self.assertEqual(saved_session.status, "completed")
            self.assertIn("stable", entry.coach_observation)
            self.assertEqual(json.loads(entry.ai_characterisation)["confidence"], "moderate")
            self.assertIn("stable", observation.content)
            self.assertEqual(load.volume_breakdown["threshold"], 800)

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Gala Calendar"
        sheet.append(["Date Start", "Date End", "Competition", "Venue"])
        sheet.append([date(2026, 9, 12), date(2026, 9, 13), "BPSC Season   Opener (25m)", "BSV"])
        sheet.append(["10/10/2026", "10/10/2026", "Arena League R1", None])
        sheet.append(["06/03/2027", "07/03/2027", "Arena League Finals Weekend B/A (50m)", "Birmingham"])
        sheet.append(["10/10/2026", "10/10/2026", "BPSC 800m (25m)", "BSV"])
        payload = io.BytesIO()
        workbook.save(payload)

        preview = self.client.post(
            "/meets/import/excel",
            headers=self.headers,
            files={
                "file": (
                    "galas.xlsx",
                    payload.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        data = preview.json()
        self.assertEqual(data["sheet_name"], "Gala Calendar")
        self.assertEqual(data["summary"], {"total": 4, "ready": 3, "duplicates": 1, "invalid": 0})
        self.assertEqual(data["rows"][0]["name"], "BPSC Season Opener (25m)")
        self.assertEqual(data["rows"][0]["course"], "SCM")
        self.assertFalse(data["rows"][0]["can_import"])
        self.assertIsNone(data["rows"][1]["location"])
        self.assertEqual(data["rows"][2]["course"], "LCM")

        confirmed = self.client.post(
            "/meets/import/excel/confirm",
            headers=self.headers,
            json={"rows": [{**row, "include": True} for row in data["rows"]]},
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(confirmed.json()["created_count"], 3)
        self.assertEqual(confirmed.json()["skipped_count"], 1)

        repeated = self.client.post(
            "/meets/import/excel/confirm",
            headers=self.headers,
            json={"rows": [{**row, "include": True} for row in data["rows"]]},
        )
        self.assertEqual(repeated.status_code, 200, repeated.text)
        self.assertEqual(repeated.json()["created_count"], 0)
        self.assertEqual(repeated.json()["skipped_count"], 4)

        with SessionLocal() as db:
            arena = db.query(models.Meet).filter(models.Meet.name == "Arena League R1").one()
            finals = db.query(models.Meet).filter(
                models.Meet.name == "Arena League Finals Weekend B/A (50m)",
            ).one()
            self.assertIsNone(arena.location)
            self.assertIsNone(arena.course)
            self.assertEqual(finals.course, "LCM")
            db.query(models.Meet).filter(models.Meet.name.in_([
                "BPSC Season Opener (25m)",
                "Arena League R1",
                "Arena League Finals Weekend B/A (50m)",
                "BPSC 800m (25m)",
            ])).delete(synchronize_session=False)
            db.commit()

    def test_old_chat_history_rolls_into_bounded_memory(self):
        with SessionLocal() as db:
            thread = models.AIThread(name="Long season", thread_type="season_plan")
            db.add(thread)
            db.flush()
            for index in range(MAX_HISTORY + 3):
                db.add(models.CoachAIMessage(
                    thread_id=thread.id,
                    role="user" if index % 2 == 0 else "assistant",
                    message=f"Planning decision {index}",
                ))
            db.commit()
            recent = db.query(models.CoachAIMessage).filter(
                models.CoachAIMessage.thread_id == thread.id,
            ).order_by(models.CoachAIMessage.id.desc()).limit(MAX_HISTORY).all()
            recent.reverse()

            fake_response = SimpleNamespace(
                content=[SimpleNamespace(text="- Decision: retain the agreed autumn base phase")],
            )
            fake_client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: fake_response))
            with patch("backend.routers.ai_chat.get_client", return_value=fake_client):
                memory = _thread_memory(thread, recent, db)

            self.assertIn("ROLLING THREAD MEMORY", memory)
            self.assertIn("autumn base phase", memory)
            self.assertIsNotNone(thread.summarized_through_message_id)

    def test_coaching_context_chat_reads_past_a_thinking_block(self):
        """The primary model thinks before it answers, so the first content block
        is a thinking block with no .text. Reading content[0].text crashed every
        coaching-context message with an AttributeError."""
        fake_response = SimpleNamespace(
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text="What does a typical main set look like?"),
            ],
            usage=SimpleNamespace(input_tokens=30, output_tokens=9),
        )
        fake_client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: fake_response))
        with patch("backend.services.claude_service._get_raw_client", return_value=fake_client):
            reply = self.client.post(
                "/coaching-context/chat",
                headers=self.headers,
                json={"message": "I coach a sprint squad of 24."},
            )
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()["reply"], "What does a typical main set look like?")

        conversation = self.client.get("/coaching-context/conversation", headers=self.headers)
        self.assertEqual(
            [m["role"] for m in conversation.json()], ["coach", "ai"],
            "the coach message and the reply should both be stored",
        )
        self.client.delete("/coaching-context/conversation", headers=self.headers)
        with SessionLocal() as db:
            db.query(models.AIOperation).filter(
                models.AIOperation.operation_type == "chat",
            ).delete()
            db.query(models.AIUsageLog).filter(models.AIUsageLog.operation == "chat").delete()
            db.commit()


if __name__ == "__main__":
    unittest.main()
