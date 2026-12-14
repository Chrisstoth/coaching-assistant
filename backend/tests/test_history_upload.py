"""Session sheets sent to Maggie from the phone or computer (the server can't
see the coach's Dropbox): a session's sheets - one per group or lane - go in
as one session, on the day printed on the sheet, and become an example Jess
can learn from."""
import os
import unittest
from datetime import date
from unittest.mock import patch

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import history_import as H, import_queue as Q, style_learning  # noqa: E402
from backend.tests import reset_database  # noqa: E402

TODAY = date(2026, 12, 14)


def sheet(group, day="THURSDAY 29 OCTOBER", when="AM 09:00–11:00", main="4×50 Kick @1:10"):
    return (f"GROUP\n{group}\nSILVER 1 · SESSION PLAN\n{day}\n{when}  ·  Lanzarote\n"
            f"AIM 1 Mini Recovery\nWARM UP 09:00–09:36\n4×300 as 30s rest\n"
            f"MAIN {group}\n{main}\nNOTES\nBPSC Session Builder  ·  printed 28 Oct 2026").encode()


class HeaderTests(unittest.TestCase):
    def test_the_sheet_says_who_when_and_where(self):
        head = H.sheet_header(sheet("GROUP 2").decode(), "261029 Thursday AM - Group 2.pdf", TODAY)
        self.assertEqual(head, {"group": "Group 2", "squad": "Silver 1", "date": date(2026, 10, 29), "slot": "AM",
                                "start": "09:00", "end": "11:00", "venue": "Lanzarote"})

    def test_the_sheets_own_day_wins_over_its_file_name(self):
        text = sheet("BACK - SAMPLE NAMES", day="TUESDAY 27TH OCTOBER PM", when="PM 16:00–18:00").decode()
        head = H.sheet_header(text, "261026 Monday PM - Back.pdf", TODAY)
        self.assertEqual((head["date"], head["slot"], head["start"]), (date(2026, 10, 27), "PM", "16:00"))

    def test_seasons_start_in_july(self):
        self.assertEqual(H.season_of_date(date(2026, 10, 29)), "2026-2027")
        self.assertEqual(H.season_of_date(date(2027, 3, 1)), "2026-2027")


class UploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def files(self):
        return [
            ("261029 Thursday AM - Group 1.txt", sheet("GROUP 1")),
            ("261029 Thursday AM - Group 2.txt", sheet("GROUP 2", main="3×50 Pace @1:40")),
            ("261029 Thursday AM - Group 2 copy.txt", sheet("GROUP 2", main="3×50 Pace @1:40")),
            ("261026 Monday PM - Back.txt", sheet("BACK", day="TUESDAY 27TH OCTOBER PM", when="PM 16:00–18:00")),
            ("photo.jpg", b"\xff\xd8"),
        ]

    def test_each_sessions_sheets_go_in_together(self):
        out = Q.upload(self.db, self.files(), camp="Lanzarote", today=TODAY)
        self.assertEqual((out["sessions"], out["already"]), (2, 0))
        self.assertEqual(out["unread"], ["photo.jpg: not a file Maggie can read"])
        items = self.db.query(models.ImportItem).order_by(models.ImportItem.file_date).all()
        tue, thu = items
        self.assertEqual((tue.file_date, tue.slot), (date(2026, 10, 27), "PM"), "the sheet's day, not the name's")
        self.assertEqual((thu.file_date, thu.slot, thu.squad, thu.camp, thu.period),
                         (date(2026, 10, 29), "AM", "Silver 1", "Lanzarote", "2026-2027"))
        self.assertEqual(len(thu.meta["files"]), 2, "the same sheet twice counts once")
        self.assertIn("=== SHEET 2 of 2: Group 2 ===", thu.text)
        again = Q.upload(self.db, self.files(), camp="Lanzarote", today=TODAY)
        self.assertEqual((again["sessions"], again["already"]), (0, 2))

    def test_maggie_reads_the_sheets_as_one_session_with_its_groups(self):
        Q.upload(self.db, self.files()[:2], camp="Lanzarote", today=TODAY)
        item = self.db.query(models.ImportItem).one()
        reading = {"date": "2026-10-29", "slot": "AM", "title": "Mini recovery", "groups": ["Group 1", "Group 2"],
                   "blocks": [{"name": "Warm up", "groups": [], "text": "4x300 r30"},
                              {"name": "Main", "groups": ["Group 1"], "text": "4x50 Kick @1:10"},
                              {"name": "Main", "groups": ["Group 2"], "text": "3x50 Pace @1:40"}]}
        with patch.object(H, "decode_with_ai", return_value=reading) as decode:
            status = Q.process(self.db, item)
        self.assertEqual(status, "imported")
        self.assertIn("2 printed sheets", decode.call_args[0][3], "Maggie is told how the sheets fit together")
        session = self.db.get(models.Session, item.session_id)
        self.assertEqual((session.start_time, session.squad, session.status), ("09:00", "Silver 1", "completed"))
        self.assertEqual(session.audience, {"kind": "camp", "label": "Lanzarote"})
        self.assertEqual(len(session.builder["groups"]), 2)

        later = models.Session(date=date.today(), squad="Silver 1", start_time="09:00", status="active")
        self.db.add(later)
        self.db.commit()
        picked = [s.id for s, _, _ in style_learning.similar_sessions(self.db, later, "mini recovery")]
        self.assertIn(session.id, picked, "Jess can learn from it")

    def test_the_upload_route_starts_maggie_reading(self):
        from fastapi.testclient import TestClient
        from backend.main import app

        with TestClient(app) as http:
            h = {"Authorization": f"Bearer {http.post('/auth/login', json={'password': 'test-password'}).json()['token']}"}
            res = http.post("/history-import/upload", headers=h, data={"camp": "Lanzarote"},
                            files=[("files", (n, d, "text/plain")) for n, d in self.files()[:2]])
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["sessions"], 1)
        op = self.db.query(models.AIOperation).filter(models.AIOperation.operation_type == "history_import_batch").one()
        self.assertEqual(op.payload["limit"], 1)


if __name__ == "__main__":
    unittest.main()
