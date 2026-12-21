"""Finding sessions by what they are: written, regular slot, group, swimmer and tags (the Sessions page and the staff)."""
import json
import os
import unittest
from datetime import date, timedelta

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import session_finder, staff_tools  # noqa: E402
from backend.tests import reset_database  # noqa: E402


def monday(offset_weeks=0):
    d = date(2026, 1, 5) + timedelta(weeks=offset_weeks)   # a Monday
    return d


class SessionFinderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()
        self.girls = models.TrainingGroup(name="Girls group", active=True)
        self.ana = models.Swimmer(name="Ana Example", gender="F", squad="S1", status="active", active=True)
        self.db.add_all([self.girls, self.ana])
        self.db.flush()
        pm = models.Session(date=monday(), start_time="20:30", squad="S1", title="Mon PM aerobic", energy_system_focus="aerobic",
                            planned_content={}, audience={"kind": "group", "training_group_ids": [self.girls.id], "label": "Girls group"})
        pm.groups.append(models.SessionGroup(group_number=1, description="Main set 10x200", sets={"raw": "10x200"}))
        am = models.Session(date=monday() + timedelta(days=1), start_time="06:00", squad="S1", title="Tue AM")
        solo = models.Session(date=monday(1), start_time="20:30", squad="S1", title="Mon PM speed", tags=["Technique"],
                              audience={"kind": "swimmer", "swimmer_ids": [self.ana.id]})
        solo.groups.append(models.SessionGroup(group_number=1, description="Fast 25s", sets={"raw": "8x25"}))
        self.db.add_all([pm, am, solo])
        self.db.commit()
        self.pm_id, self.am_id, self.solo_id = pm.id, am.id, solo.id

    def tearDown(self):
        self.db.close()

    def ids(self, **kw):
        return {r["id"] for r in session_finder.find(self.db, **kw)["sessions"]}

    def test_written_and_unwritten_are_kept_apart(self):
        self.assertEqual(self.ids(written=True), {self.pm_id, self.solo_id})
        self.assertEqual(self.ids(written=False), {self.am_id})

    def test_a_regular_slot_is_a_weekday_and_a_time(self):
        self.assertEqual(self.ids(weekday=0, time="20:30"), {self.pm_id, self.solo_id})
        self.assertEqual(self.ids(weekday=1), {self.am_id})

    def test_group_and_swimmer(self):
        self.assertEqual(self.ids(group_id=self.girls.id), {self.pm_id})
        found = session_finder.find(self.db, swimmer_id=self.ana.id)["sessions"]
        self.assertEqual([r["id"] for r in found], [self.solo_id])
        self.assertEqual(found[0]["why"], "meant for them")

    def test_tags_are_the_coachs_and_the_ones_it_has_anyway(self):
        self.assertEqual(self.ids(tag="technique"), {self.solo_id})
        self.assertEqual(self.ids(tag="Aerobic"), {self.pm_id})
        self.assertIn("Group session", session_finder.all_tags(self.db.get(models.Session, self.pm_id)))

    def test_the_staff_tool_uses_the_same_filter(self):
        self.assertIn("find_sessions", staff_tools.TOOL_NAMES)
        out = json.loads(staff_tools.run("find_sessions", {"group": "girls", "written": True}, self.db))
        self.assertEqual([r["id"] for r in out["sessions"]], [self.pm_id])
        out = json.loads(staff_tools.run("find_sessions", {"group": "nobody"}, self.db))
        self.assertIn("No training group", out["note"])

    def test_options_list_slots_groups_and_tags(self):
        o = session_finder.facets(self.db)
        self.assertEqual([g["name"] for g in o["groups"]], ["Girls group"])
        self.assertIn("Technique", [t["tag"] for t in o["tags"]])


if __name__ == "__main__":
    unittest.main()
