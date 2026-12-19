"""A meet's level (club, county, regional, national, international) and, apart
from it, its Swim England licence level 1-4."""
import os
import unittest

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.routers.meets import licence_level  # noqa: E402
from backend.services.staff_room import _meet_detail  # noqa: E402
from backend.tests import reset_database  # noqa: E402


class MeetLevelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.client = TestClient(app)
        token = self.client.post("/auth/login", json={"password": "test-password"}).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}

    def test_licence_level_reads_the_ways_it_is_written(self):
        self.assertEqual([licence_level(v) for v in (2, "3", "Level 1", "L4")], [2, 3, 1, 4])
        self.assertEqual([licence_level(v) for v in (None, "", "Level 5", "12", "unlicensed")],
                         [None, None, None, None, None])

    def test_a_county_meet_keeps_its_licence_level_and_the_staff_see_both(self):
        meet = self.client.post("/meets", headers=self.headers, json={
            "name": "County Age Groups", "date": "2027-01-16", "level": "county", "licence_level": 2}).json()
        self.assertEqual((meet["level"], meet["licence_level"]), ("county", 2))
        updated = self.client.put(f"/meets/{meet['id']}", headers=self.headers,
                                  json={"licence_level": "Level 3"}).json()
        self.assertEqual((updated["level"], updated["licence_level"]), ("county", 3))
        with SessionLocal() as db:
            self.assertIn("(county, Level 3 licence)", _meet_detail(db, meet["id"]))
        cleared = self.client.put(f"/meets/{meet['id']}", headers=self.headers, json={"licence_level": None}).json()
        self.assertIsNone(cleared["licence_level"])


if __name__ == "__main__":
    unittest.main()
