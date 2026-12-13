"""The job list, the week's round-up, the app guide and photos in the staff meeting."""
import json
import os
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import jobs, panels, staff_meeting  # noqa: E402
from backend.services import session_builder as B, session_notation as N  # noqa: E402
from backend.services.claude_service import execute_tool  # noqa: E402
from backend.services.staff_room import Subject  # noqa: E402
from backend.tests import reset_database  # noqa: E402


class JobListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.today = date.today()

    def tearDown(self):
        self.db.close()

    def test_a_job_goes_on_once_and_comes_off(self):
        first = jobs.add_job(self.db, title="Email the parents about the gala", owner="coach")
        again = jobs.add_job(self.db, title="email the parents about the gala", owner="coach")
        self.assertEqual(first.id, again.id)
        jobs.add_job(self.db, title="County relay entries", owner="meets", due=self.today + timedelta(days=3))
        self.assertEqual(len(jobs.open_jobs(self.db)), 2)
        self.assertIn("County relay entries", jobs.jobs_for_prompt(self.db, "meets"))
        self.assertEqual(jobs.jobs_for_prompt(self.db, "analyst"), "")
        jobs.finish_job(self.db, first.id, "done")
        self.assertEqual([j.title for j in jobs.open_jobs(self.db)], ["County relay entries"])
        with self.assertRaises(jobs.JobError):
            jobs.add_job(self.db, title="  ", owner="coach")

    def test_the_staff_put_things_on_the_list_and_tick_them_off(self):
        turn = staff_meeting.Turn(self.db, "manager", "remind me to message the parents", 7, Subject())
        said = turn.run("add_job", {"title": "Message the parents", "owner": "coach"})
        self.assertIn("On the job list", said)
        job = self.db.query(models.Job).one()
        self.assertEqual((job.added_by, job.thread_id), ("manager", 7))
        self.assertIn("is done", turn.run("finish_job", {"job_id": job.id}))

    def test_the_round_up_finds_what_needs_doing(self):
        unwritten = models.Session(date=self.today + timedelta(days=1), start_time="18:00", squad="Silver 1",
                                   status="planned")
        written = models.Session(date=self.today + timedelta(days=2), start_time="18:00", squad="Silver 1",
                                 status="planned")
        past = models.Session(date=self.today - timedelta(days=2), start_time="18:00", squad="Silver 1",
                              status="completed")
        meet = models.Meet(name="County Champs", date=self.today + timedelta(days=10))
        self.db.add_all([unwritten, written, past, meet])
        self.db.flush()
        b = B.blank_builder(self.db, written)
        b["blocks"] = [{**N.new_block("Main"), "items": N.parse_text("8x100 Free @1:30")}]
        B.apply_builder(self.db, written, b)
        jobs.add_job(self.db, title="Book the minibus", owner="coach")
        self.db.commit()
        data = jobs.round_up(self.db)
        self.assertEqual([s["id"] for s in data["sessions_to_write"]], [unwritten.id])
        self.assertEqual([s["id"] for s in data["sessions_to_mark_ready"]], [written.id])
        self.assertEqual([s["id"] for s in data["registers_not_taken"]], [past.id])
        self.assertEqual(data["galas"][0]["loose_ends"], ["nobody entered yet", "no timetable yet"])
        self.assertEqual([j["title"] for j in data["jobs"]], ["Book the minibus"])
        panel, summary = panels.build("round_up", {}, self.db)
        self.assertIn("The job list", [s["heading"] for s in panel["sections"]])
        self.assertIn("Book the minibus", summary)

    def test_home_reads_and_changes_the_list(self):
        from backend.main import app
        client = TestClient(app)
        token = client.post("/auth/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        made = client.post("/jobs", json={"title": "Order new kickboards"}, headers=headers)
        self.assertEqual(made.status_code, 201, made.text)
        self.assertEqual(client.get("/jobs/round-up", headers=headers).json()["jobs"][0]["title"], "Order new kickboards")
        done = client.patch(f"/jobs/{made.json()['id']}", json={"status": "done"}, headers=headers)
        self.assertEqual(done.json()["status"], "done")
        self.assertEqual(client.get("/jobs", headers=headers).json(), [])

    def test_the_app_guide_answers_where_things_are(self):
        guide = json.loads(execute_tool("get_app_guide", {}, self.db))
        paths = {p["page"]: p["path"] for p in guide["pages"]}
        self.assertEqual(paths["schedule"], "/schedule")
        turn = staff_meeting.Turn(self.db, staff_meeting.DESK, "where do I set the pool times", None, Subject())
        self.assertEqual(turn.open_page("schedule", None, "Pool Schedule"), "Button added.")
        self.assertEqual(turn.links, [{"label": "Pool Schedule", "to": "/schedule"}])


class PhotoInTheMeetingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def test_the_photo_goes_to_whoever_answers_with_the_coach_s_words(self):
        seen = []

        def fake_create(**kwargs):
            seen.append(kwargs)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="That's tonight's main set.")],
                                   stop_reason="end_turn")

        client = SimpleNamespace(messages=SimpleNamespace(create=fake_create))
        with patch("backend.services.claude_service.get_client", return_value=client):
            result = staff_meeting.run_turn(
                self.db, role="sessions", text="tonight's set", thread_id=None,
                messages=[{"role": "user", "content": "[Photo attached] tonight's set"}],
                system_stable="S", system_tail=[], model="m", effort=None, max_tokens=300,
                image={"media_type": "image/jpeg", "data": "AAAA"})
        content = seen[0]["messages"][-1]["content"]
        self.assertEqual(content[0]["type"], "image")
        self.assertEqual(content[1]["text"], "tonight's set")
        self.assertIn("A PHOTO IS ATTACHED", json.dumps(seen[0]["system"]))
        self.assertEqual(result["reply"], "That's tonight's main set.")

    def test_the_photo_endpoint_answers_as_the_staff_meeting(self):
        from backend.main import app
        http = TestClient(app)
        token = http.post("/auth/login", json={"password": "test-password"}).json()["token"]
        reply = SimpleNamespace(content=[SimpleNamespace(type="text", text="Two results there for the gala.")],
                                stop_reason="end_turn")
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: reply))
        with patch("backend.services.claude_service.get_client", return_value=client), \
                patch("backend.services.staff_meeting._ask", return_value={"lead": "meets"}):
            response = http.post("/ai-chat/messages-with-image",
                                 data={"message": "results from Saturday"},
                                 files={"image": ("sheet.jpg", b"\xff\xd8\xff", "image/jpeg")},
                                 headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["speaker"], "meets")
        self.assertEqual(body["reply"], "Two results there for the gala.")
