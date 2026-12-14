"""Registers for sessions already swum, asked for by voice in the chat: "last
night", "yesterday's register", "the 10th", "last Monday", "the 5:30 on
Friday" - and a "which one?" answered with just the time."""
import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.routers.ai_chat import _matches_clock, _register_when  # noqa: E402
from backend.services.claude_service import detect_topics  # noqa: E402
from backend.tests import reset_database  # noqa: E402

MONDAY = date(2026, 12, 14)


class WhenTests(unittest.TestCase):
    def when(self, text):
        w = _register_when(text, MONDAY)
        return w["date"], w["period"], w["clock"]

    def test_the_words_for_a_session_already_swum(self):
        self.assertEqual(self.when("register for last night"), (date(2026, 12, 13), "PM", None))
        self.assertEqual(self.when("do yesterday's register"), (date(2026, 12, 13), None, None))
        self.assertEqual(self.when("register for this morning"), (MONDAY, "AM", None))
        self.assertEqual(self.when("register for the 8:30 tonight"), (MONDAY, "PM", (8, 30)))
        self.assertEqual(self.when("register for the 5:30 on Friday"), (date(2026, 12, 11), None, (5, 30)))
        self.assertEqual(self.when("register for the 10th")[0], date(2026, 12, 10))
        self.assertEqual(self.when("register for the 28th")[0], date(2026, 11, 28), "a later day is last month's")
        self.assertEqual(self.when("register for 12 December")[0], date(2026, 12, 12))

    def test_last_and_before_last(self):
        self.assertEqual(self.when("register for Monday")[0], MONDAY)
        self.assertEqual(self.when("register for last Monday")[0], date(2026, 12, 7), "said on a Monday")
        self.assertEqual(self.when("register for Monday before last")[0], date(2026, 11, 30))
        self.assertEqual(self.when("register for last Thursday")[0], date(2026, 12, 10))

    def test_am_means_the_morning_only_beside_a_day_or_a_time(self):
        self.assertIsNone(self.when("I am doing the register for Friday")[1])
        self.assertEqual(self.when("friday am register")[1], "AM")
        self.assertEqual(self.when("register for Friday AM")[1], "AM")

    def test_a_clock_time_picks_the_session(self):
        self.assertTrue(_matches_clock("05:30", (5, 30), None))
        self.assertTrue(_matches_clock("17:30", (5, 30), None))
        self.assertFalse(_matches_clock("17:30", (5, 30), "AM"))
        self.assertTrue(_matches_clock("20:30", (8, 30), "PM"))
        self.assertTrue(_matches_clock("20:30", (20, 30), None))

    def test_taking_a_register_however_it_is_put(self):
        for said in ("do yesterday's register", "the register from Thursday evening", "fill in the register",
                     "register for last night"):
            self.assertIn("register", detect_topics(said, []), said)
        self.assertNotIn("register", detect_topics("the register shows she missed three", []))


class ChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.yesterday = date.today() - timedelta(days=1)
        with SessionLocal() as db:
            db.add(models.Swimmer(name="Vera Example", squad="Silver 1"))
            for time, end in (("05:30", "07:00"), ("20:30", "21:30")):
                db.add(models.PoolSlot(day_of_week=self.yesterday.weekday(), time=time, end_time=end,
                                       squad="Silver 1", label="Silver 1", active=True))
            thread = models.AIThread(name="Registers")
            db.add(thread)
            db.commit()
            self.thread_id = thread.id

    def test_which_one_answered_with_the_time_opens_that_register(self):
        from fastapi.testclient import TestClient
        from backend.main import app

        with TestClient(app) as http, patch("backend.routers.ai_chat.get_client") as ai:
            h = {"Authorization": f"Bearer {http.post('/auth/login', json={'password': 'test-password'}).json()['token']}"}
            first = http.post("/ai-chat/messages", headers=h, json={
                "message": "Do yesterday's register, all in except Vera", "thread_id": self.thread_id}).json()
            second = http.post("/ai-chat/messages", headers=h, json={
                "message": "The 8:30", "thread_id": self.thread_id}).json()
        ai.assert_not_called()
        self.assertIn("More than one", first["reply"])
        self.assertEqual(second["topics_detected"], ["register"])
        data = second["register_data"]
        self.assertEqual((data["session_date"], data["session_time"]), (self.yesterday.isoformat(), "20:30"))
        self.assertEqual(data["say"], "Do yesterday's register, all in except Vera The 8:30",
                         "the names said first are still applied on the register")


if __name__ == "__main__":
    unittest.main()
