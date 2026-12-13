"""Jess writes like the coach: similar past sessions as examples, and lessons from the coach's changes."""
import os
import unittest
from datetime import date, datetime, timezone

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import builder_staff as BS  # noqa: E402
from backend.services import session_builder, style_learning as SL, workbooks as W  # noqa: E402
from backend.tests import reset_database  # noqa: E402

TODAY = date(2026, 12, 13)
READY = datetime(2026, 12, 1, tzinfo=timezone.utc)


def builder(day, title, aims, warm, main, start="06:00", end="07:30"):
    return {"date": day.isoformat(), "slot": "AM", "start": start, "end": end, "effSys": "effort20", "title": title,
            "aims": aims, "groups": [],
            "blocks": [{"id": "b1", "name": "Warm up", "groups": [], "items": session_builder.N.parse_text(warm)},
                       {"id": "b2", "name": "Main", "groups": [], "items": session_builder.N.parse_text(main)}]}


class StyleLearningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def add(self, db, day, title, warm, main, start="06:00", ready=True, squad="Silver 1"):
        s = models.Session(date=day, squad=squad, status="active", start_time=start,
                           plan_ready_at=READY if ready else None)
        db.add(s)
        db.flush()
        session_builder.apply_builder(db, s, builder(day, title, [title], warm, main, start=start))
        return s

    def setUp(self):
        reset_database()
        with SessionLocal() as db:
            # Saturdays 07:00 race pace, with the coach's race-pace warm up.
            self.rp = self.add(db, date(2026, 11, 29), "Race pace", "800 Mixed [10]\n4x50 Build @1:00 [14]\n6x15 Dive [18]",
                               "3x\n  4x50 Race pace @1:30 [19]", start="07:00").id
            # More recent, but an aerobic weekday.
            self.ae = self.add(db, date(2026, 12, 10), "Aerobic", "400 Easy [10]", "10x200 Free @2:50 [13]").id
            # Written ahead and not marked ready: never an example.
            self.ahead = self.add(db, date(2026, 12, 20), "Race pace", "200 Easy [10]", "8x50 Race pace @1:00 [19]",
                                  start="07:00", ready=False).id
            # The one being written: a Saturday 07:00.
            s = models.Session(date=date(2026, 12, 13), squad="Silver 1", status="active", start_time="07:00")
            db.add(s)
            db.commit()
            self.sid = s.id

    def test_picks_sessions_like_the_one_asked_for(self):
        with SessionLocal() as db:
            s = db.get(models.Session, self.sid)
            picked = SL.similar_sessions(db, s, "Race pace for the 100s", today=TODAY)
            ids = [p[0].id for p in picked]
            self.assertEqual(ids[0], self.rp, "same kind and same slot beats the most recent")
            self.assertIn("also race pace", picked[0][1])
            self.assertIn("same slot", picked[0][1])
            self.assertNotIn(self.ahead, ids, "a session written ahead and not marked ready is never an example")
            self.assertNotIn(self.sid, ids)

    def test_jess_drafts_from_them_and_keeps_her_draft(self):
        seen = {}

        def ask(system, user, operation, max_tokens=700):
            seen["system"] = system
            return {"title": "Race pace", "aims": ["100 pace"],
                    "blocks": [{"name": "Warm up", "groups": [], "text": "800 Mixed [10]\n4x50 Build @1:00 [14]"},
                               {"name": "Main", "groups": [], "text": "4x\n  3x50 Race pace @1:20 [19]"}]}
        with SessionLocal() as db:
            s = db.get(models.Session, self.sid)
            BS.draft(db, s, session_builder.builder_for(db, s), "Race pace for the 100s", ask=ask)
            self.assertIn("MOST LIKE THIS ONE", seen["system"])
            self.assertIn("6x15 Dive", seen["system"], "the race-pace session's warm up is in front of her")
            kept = db.query(models.JessDraft).filter_by(session_id=self.sid).all()
            self.assertEqual(len(kept), 1)
            self.assertIn("3x50 Race pace", kept[0].text)

    def _draft_then_write(self, db, warm, main):
        s = db.get(models.Session, self.sid)
        draft = {"title": "Race pace", "aims": ["100 pace"],
                 "blocks": [{"name": "Warm up", "groups": [], "items": session_builder.N.parse_text("800 Mixed [10]\n4x50 Build @1:00 [14]")},
                            {"name": "Main", "groups": [], "items": session_builder.N.parse_text("4x\n  3x50 Race pace @1:20 [19]")}]}
        current = session_builder.builder_for(db, s)
        SL.remember_draft(db, s, current, draft, "Race pace for the 100s")
        session_builder.apply_builder(db, s, {**current, "title": "Race pace", "aims": ["100 pace", ""],
                                              "blocks": [{**session_builder.N.new_block("Warm up"), "items": session_builder.N.parse_text(warm)},
                                                         {**session_builder.N.new_block("Main"), "items": session_builder.N.parse_text(main)}]})
        return s

    def test_kept_as_written_needs_no_ai(self):
        with SessionLocal() as db:
            s = self._draft_then_write(db, "800 Mixed [10]\n4x50 Build @1:00 [14]", "4x\n  3x50 Race pace @1:20 [19]")
            out = SL.learn_from_changes(db, s, ask=lambda *a: self.fail("no call when nothing changed"))
            self.assertIn("kept", out)
            self.assertEqual(db.query(models.JessDraft).one().outcome, "kept")

    def test_learns_from_the_coachs_changes(self):
        calls = []

        def ask(system, user):
            calls.append(user)
            return {"what_changed": "Added dives before race pace.",
                    "new_lessons": ["Preparation: 6x15 dives before race pace"],
                    "lessons": "- Preparation: 6x15 dives before race pace (seen 1x)"}
        with SessionLocal() as db:
            s = self._draft_then_write(db, "800 Mixed [10]\n4x50 Build @1:00 [14]\n6x15 Dive [18]",
                                       "4x\n  3x50 Race pace @1:20 [19]")
            SL.learn_from_changes(db, s, ask=ask)
            self.assertIn("YOUR DRAFT", calls[0])
            self.assertIn("6x15 Dive", calls[0])
            self.assertIn("6x15 dives before race pace", SL.current_lessons(db))
            self.assertEqual(db.query(models.JessDraft).one().outcome, "changed")
            # Next time she drafts, the lesson is in front of her.
            self.assertIn("6x15 dives", SL.lessons_block(db))
            self.assertEqual(SL.learn_from_changes(db, s, ask=ask), "No draft of Jess's waiting on this session.")
            self.assertEqual(len(calls), 1, "each draft is learned from once")

    def test_the_coachs_own_session_teaches_nothing(self):
        with SessionLocal() as db:
            s = self._draft_then_write(db, "1500 Choice [9]", "20x100 Pull @1:30 [12]\n400 Kick [11]\n8x25 Scull [8]")
            SL.learn_from_changes(db, s, ask=lambda *a: self.fail("nothing to compare"))
            self.assertEqual(db.query(models.JessDraft).one().outcome, "own")
            self.assertIsNone(W.get_page(db, "sessions", SL.LESSONS_PAGE))

    def test_marking_ready_queues_the_look(self):
        with SessionLocal() as db:
            self._draft_then_write(db, "800 Mixed [10]", "4x\n  3x50 Race pace @1:20 [19]")
        http = TestClient(app)
        with http:
            h = {"Authorization": f"Bearer {http.post('/auth/login', json={'password': 'test-password'}).json()['token']}"}
            r = http.put(f"/sessions/{self.sid}/ready", headers=h, json={"ready": True})
            self.assertEqual(r.status_code, 200, r.text)
        with SessionLocal() as db:
            ops = db.query(models.AIOperation).filter_by(operation_type="style_lesson", entity_id=self.sid).all()
            self.assertEqual(len(ops), 1)


if __name__ == "__main__":
    unittest.main()
