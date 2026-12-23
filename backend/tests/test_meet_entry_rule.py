"""Who can enter a meet: open, qualifying times, para swimmers only, or selected."""
import os
import unittest
from datetime import date

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import meet_entry_rule  # noqa: E402
from backend.services.staff_room import _meet_detail  # noqa: E402
from backend.tests import reset_database  # noqa: E402


class MeetEntryRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.client = TestClient(app)
        token = self.client.post("/auth/login", json={"password": "test-password"}).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}
        with SessionLocal() as db:
            a = models.Swimmer(name="Alex Para", para_class="S9", active=True)
            b = models.Swimmer(name="Bea Able", active=True)
            db.add_all([a, b])
            db.commit()
            self.para_id, self.other_id = a.id, b.id

    def test_rules_read_from_the_client(self):
        self.assertIsNone(meet_entry_rule.clean_rule("open"))
        self.assertIsNone(meet_entry_rule.clean_rule(None))
        self.assertEqual(meet_entry_rule.clean_rule("Para"), "para")
        with self.assertRaises(ValueError):
            meet_entry_rule.clean_rule("members")

    def test_an_open_meet_takes_everyone(self):
        meet = self.client.post("/meets", headers=self.headers, json={"name": "Club Champs", "date": "2027-02-01"}).json()
        self.assertEqual(meet["entry_rule"], "open")
        detail = self.client.get(f"/meets/{meet['id']}", headers=self.headers).json()
        self.assertTrue(all(v["ok"] for v in detail["eligibility"].values()))

    def test_a_para_meet_takes_para_swimmers_and_the_staff_know(self):
        meet = self.client.post("/meets", headers=self.headers, json={
            "name": "Para Open", "date": "2027-03-06", "entry_rule": "para", "entry_note": "S1-S14"}).json()
        self.assertEqual((meet["entry_rule"], meet["entry_note"]), ("para", "S1-S14"))
        can = self.client.get(f"/meets/{meet['id']}", headers=self.headers).json()["eligibility"]
        self.assertEqual(can[str(self.para_id)], {"ok": True, "reason": "S9"})
        self.assertEqual(can[str(self.other_id)]["ok"], False)
        with SessionLocal() as db:
            text = _meet_detail(db, meet["id"])
        self.assertIn("Who can enter: Para swimmers only (S1-S14). On the squad: Alex Para", text)
        bad = self.client.put(f"/meets/{meet['id']}", headers=self.headers, json={"entry_rule": "members"})
        self.assertEqual(bad.status_code, 422)
        opened = self.client.put(f"/meets/{meet['id']}", headers=self.headers, json={"entry_rule": "open", "entry_note": ""}).json()
        self.assertEqual((opened["entry_rule"], opened["entry_note"]), ("open", None))

    def test_a_qualifying_meet_checks_the_loaded_times(self):
        meet = self.client.post("/meets", headers=self.headers, json={
            "name": "Regionals", "date": "2027-04-10", "entry_rule": "qualifying"}).json()
        can = self.client.get(f"/meets/{meet['id']}", headers=self.headers).json()["eligibility"]
        self.assertIsNone(can[str(self.other_id)]["ok"])   # no times loaded: the coach decides
        with SessionLocal() as db:
            qs = models.QualificationStandardSet(meet_id=meet["id"], name="Regional QTs", status="confirmed", rules={})
            db.add(qs)
            db.flush()
            std = models.QualificationStandard(standard_set_id=qs.id, event_name="100 Free", canonical_event="100 Freestyle",
                                               course="SCM", standard_type="qualifying", time_seconds=60.0)
            db.add(std)
            db.flush()
            db.add_all([
                models.QualificationAssessment(standard_set_id=qs.id, standard_id=std.id, swimmer_id=self.para_id,
                                               status="achieved", best_time_seconds=59.0),
                models.QualificationAssessment(standard_set_id=qs.id, standard_id=std.id, swimmer_id=self.other_id,
                                               status="chasing", best_time_seconds=61.0),
            ])
            db.commit()
        can = self.client.get(f"/meets/{meet['id']}", headers=self.headers).json()["eligibility"]
        self.assertEqual(can[str(self.para_id)], {"ok": True, "reason": "Qualified: 100 Freestyle"})
        self.assertEqual(can[str(self.other_id)], {"ok": False, "reason": "Close to a qualifying time"})

    def test_swimmers_without_a_para_class_do_not_see_para_meets(self):
        from backend.routers.me import _season_meets
        with SessionLocal() as db:
            db.add_all([models.Meet(name="Para Open", date=date(2027, 3, 6), entry_rule="para"),
                        models.Meet(name="Club Champs", date=date(2027, 3, 13))])
            db.commit()
            first, last, today = date(2027, 1, 1), date(2027, 12, 31), date(2027, 1, 2)
            self.assertEqual([m["name"] for m in _season_meets(db, self.other_id, first, last, today)], ["Club Champs"])
            self.assertEqual([m["name"] for m in _season_meets(db, self.para_id, first, last, today)],
                             ["Para Open", "Club Champs"])


if __name__ == "__main__":
    unittest.main()
