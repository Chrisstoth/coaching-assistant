import unittest
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import models
from backend.database import Base
from backend.routers.dashboard import debrief_history
from backend.services.swimmer_load import squad_load, weekly_load


class SwimmerLoadTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.swimmer = models.Swimmer(name="Test Swimmer")
        self.db.add(self.swimmer)
        self.db.flush()

    def add(self, day, group_done=1, **kwargs):
        session = models.Session(date=day, start_time="06:00", end_time="07:30", status="completed", **kwargs)
        session.groups = [
            models.SessionGroup(group_number=1, volume_breakdown={"recovery": 200, "aerobic": 2000, "kicking": 400, "sprint": 100, "unspecified": 300}),
            models.SessionGroup(group_number=2, volume_breakdown={"aerobic": 1000}),
        ]
        self.db.add(session)
        self.db.flush()
        self.db.add(models.SessionEntry(session_id=session.id, swimmer_id=self.swimmer.id,
                                        attended=True, group_done=group_done))
        self.db.commit()
        return session

    def test_week_adds_up_every_zone_and_rate(self):
        self.add(date(2026, 3, 3))
        self.add(date(2026, 3, 5), group_done=2)
        week = weekly_load(self.db, self.swimmer.id, weeks=1, today=date(2026, 3, 6))["weeks"][0]
        self.assertEqual(week["sessions"], 2)
        self.assertEqual(week["metres"], 4000)
        self.assertEqual(week["metres_per_hour"], 1333)
        self.assertEqual(week["zones"]["aerobic"], 3000)
        self.assertEqual(week["zones"]["recovery"], 200)          # recovery is its own, not aerobic
        self.assertEqual(week["zones"]["kick"], 400)
        self.assertEqual(week["zones"]["anaerobic"], 100)
        self.assertEqual(week["zones"]["unmarked"], 300)

    def test_squad_has_each_active_swimmer_without_session_lists(self):
        self.add(date(2026, 3, 3))
        self.db.add(models.Swimmer(name="Left Swimmer", active=False))
        self.db.commit()
        rows = squad_load(self.db, weeks=1, today=date(2026, 3, 6))["swimmers"]
        self.assertEqual([r["name"] for r in rows], ["Test Swimmer"])
        week = rows[0]["weeks"][0]
        self.assertEqual((week["metres"], week["timed_minutes"]), (3000, 90))
        self.assertNotIn("session_list", week)

    def test_each_swimmer_is_measured_against_the_groups_sessions(self):
        other = models.Swimmer(name="Zed Swimmer")
        group = models.TrainingGroup(name="Boys")
        self.db.add_all([other, group])
        self.db.flush()
        for swimmer in (self.swimmer, other):
            self.db.add(models.GroupMembership(swimmer_id=swimmer.id, group_id=group.id, date_from=date(2026, 1, 1)))
        first = self.add(date(2026, 3, 3))
        self.add(date(2026, 3, 5))
        self.db.add(models.SessionEntry(session_id=first.id, swimmer_id=other.id, attended=True, group_done=1))
        self.db.commit()
        data = squad_load(self.db, weeks=1, today=date(2026, 3, 6))
        mine, theirs = [r["weeks"][0] for r in data["swimmers"]]
        self.assertEqual((mine["metres"], mine["target"], mine["target_sessions"]), (6000, 6000, 2))
        self.assertEqual((theirs["metres"], theirs["target"], theirs["group_id"]), (3000, 6000, group.id))

    def test_session_without_a_group_is_estimated(self):
        self.add(date(2026, 3, 3), group_done=None)
        week = weekly_load(self.db, self.swimmer.id, weeks=1, today=date(2026, 3, 6))["weeks"][0]
        self.assertTrue(week["session_list"][0]["estimated"])

    def test_skipped_debrief_stays_in_history(self):
        session = self.add(date.today())
        from datetime import datetime, timezone
        session.debrief_skipped_at = datetime.now(timezone.utc)
        self.db.commit()
        items = debrief_history(days=7, db=self.db)["items"]
        self.assertEqual([(i["session_id"], i["state"]) for i in items], [(session.id, "skipped")])


if __name__ == "__main__":
    unittest.main()
