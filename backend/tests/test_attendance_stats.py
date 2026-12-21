import os
import unittest
from datetime import date, timedelta

# Set before anything loads the app, as the other test modules do: this file is
# found first, and the app otherwise picks up the local settings.
os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import models
from backend.database import Base
from backend.services.claude_service import build_attendance_stats


class AttendanceChartTests(unittest.TestCase):
    def test_weeks_and_slots_show_with_no_season_or_timetable_slots(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        db = sessionmaker(bind=engine)()
        swimmer = models.Swimmer(name="Test Swimmer")
        session = models.Session(date=date.today() - timedelta(days=1), start_time="06:00", status="completed")
        db.add_all([swimmer, session])
        db.flush()
        db.add(models.SessionEntry(session_id=session.id, swimmer_id=swimmer.id, attended=True))
        db.commit()

        stats = build_attendance_stats(swimmer.id, db)

        self.assertEqual(len(stats["weekly"]), 8)
        self.assertEqual(sum(w["attended"] for w in stats["weekly"]), 1)
        day = session.date.strftime("%a")
        self.assertEqual(stats["per_slot"][f"{day} 06:00"]["pct"], 100)


if __name__ == "__main__":
    unittest.main()
