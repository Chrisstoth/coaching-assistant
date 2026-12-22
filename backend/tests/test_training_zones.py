"""How a Session Builder set's metres are counted: recovery up to 10, HVO, underwater,
the two kinds of drill, kick, and aerobic split into build/descend, fast/easy, pace
hold and steady. Past sessions are re-counted under the same rules."""
import os
import unittest
from datetime import date

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend import models  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.services import session_notation as N  # noqa: E402
from backend.services.session_builder import rezone_builder_sessions  # noqa: E402
from backend.tests import reset_database  # noqa: E402


def zone_of(desc: str, eff: str = "") -> str:
    line = N.new_line({"reps": 4, "dist": 100, "desc": desc, "eff": eff or None, "int": 100})
    got = [k for k, v in N.item_zones([line]).items() if v["dist"]]
    return "+".join(got)


def session_with(desc: str, eff: str, block: str = "Main") -> dict:
    return N.normalize_session({"blocks": [{"id": "b1", "name": block, "items": [
        N.new_line({"reps": 4, "dist": 100, "desc": desc, "eff": eff, "int": 100})]}]})


class SetsAreCountedByWhatTheyAre(unittest.TestCase):
    def check(self, cases):
        for desc, eff, zone in cases:
            with self.subTest(desc=desc, eff=eff):
                self.assertEqual(zone_of(desc, eff), zone)

    def test_ten_and_under_is_recovery(self):
        self.check([("Easy", "10", "recovery"), ("Steady", "11", "aerobic"), ("Choice", "8", "recovery")])

    def test_hvo(self):
        self.check([("HVO start", "13", "hvo"), ("Max STF", "", "hvo"), ("Max turn", "", "hvo"),
                    ("Kick", "21", "hvo"), ("Timed 25", "21", "hvo"),
                    # a mix shares the set: only the 21 part is HVO
                    ("HVO turn", "21/8", "recovery+hvo")])

    def test_underwater_sets_and_underwater_work_in_a_swim(self):
        self.check([("U/W kick", "14", "underwater"), ("15m u.w. build 1-4", "", "underwater"),
                    ("Underwaters", "13", "underwater"), ("No U/W - surface swim", "13", "aerobic")])
        # long underwaters off every wall: the swim stays aerobic and is counted on top
        self.assertEqual(zone_of("Long U/W off every wall", "13"), "aerobic")
        [group] = N.session_zones(session_with("Long U/W off every wall", "13"))
        self.assertEqual(group["uw_focus"], 400)
        [group] = N.session_zones(session_with("Steady", "13"))
        self.assertEqual(group["uw_focus"], 0)

    def test_drills(self):
        self.check([("Fists", "12", "drill_prop"), ("Double arm", "12", "drill_prop"),
                    ("Brst Pull", "14", "drill_prop"), ("Scull", "10", "drill_prop"),
                    ("6KR", "12", "drill_tech"),
                    ("6 kick r", "12", "drill_tech"), ("6K 3P", "12", "drill_tech"), ("Kick/Drills", "12", "drill_tech"),
                    ("Pull 25 Brst 25 Choice", "13", "aerobic")])

    def test_drill_swim_is_aerobic_in_a_main_set_and_for_feel_in_the_warm_up(self):
        self.check([("Dr/Sw", "12", "aerobic_drill"), ("50 Dr 50 Sw", "13", "aerobic_drill"),
                    ("25 Drill 25 Swim", "10-16", "recovery+aerobic_drill"),
                    ("Drill/Swim", "", "drill_tech"), ("Drill/Swim", "8", "drill_tech")])
        for block in ("Warm Up", "warm-up"):
            [group] = N.session_zones(session_with("Alt Drill / Swim Build 1-3", "12-16", block))
            self.assertEqual({k for k, v in group["zones"].items() if v["dist"]}, {"drill_prop"}, block)
        [group] = N.session_zones(session_with("Alt Drill / Swim Build 1-3", "12-16", "Main set"))
        self.assertEqual({k for k, v in group["zones"].items() if v["dist"]}, {"aerobic_drill"})

    def test_kick_still_kick(self):
        self.check([("Kick w board", "14", "kicking"), ("Kick fast", "18", "kicking")])

    def test_kinds_of_aerobic(self):
        self.check([("Build 1-4", "14", "aerobic_build"), ("Descend 1-4", "13", "aerobic_build"),
                    ("as PB + 18, 15, 12", "14", "aerobic_build"), ("PB + 20/15", "14", "aerobic_build"),
                    ("Neg split", "13", "aerobic_build"), ("", "12->16", "aerobic_build"),
                    ("50F 50E", "13", "aerobic_fe"), ("25 fast 25 easy", "13", "aerobic_fe"), ("F/E", "13", "aerobic_fe"),
                    ("HR 25 Hold", "13", "aerobic_pace"), ("PB + 12", "16", "aerobic_pace"),
                    ("PB + 8/10", "14", "aerobic_pace"),
                    ("Steady HR 22-24", "12", "aerobic")])

    def test_the_rest_follow_the_intensity(self):
        self.check([("Swim", "18", "vo2"), ("Swim", "17", "threshold"), ("Swim", "", "unspecified")])


class PastSessionsAreRecounted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        models.Base.metadata.create_all(bind=engine)

    def setUp(self):
        reset_database()

    def tearDown(self):
        reset_database()

    def test_a_saved_session_and_each_swimmers_share(self):
        with SessionLocal() as db:
            sw = models.Swimmer(name="Pat Test", squad="Test Squad", active=True)
            s = models.Session(date=date(2026, 12, 1), squad="Test Squad", builder=session_with("Easy", "10"))
            db.add_all([sw, s])
            db.flush()
            # counted under the old rules: 10 was aerobic
            db.add(models.SessionGroup(session_id=s.id, group_number=1, volume_breakdown={"aerobic": 400}))
            db.add(models.SwimmerSessionLoad(swimmer_id=sw.id, session_id=s.id, session_date=s.date,
                                             group_number=1, volume_breakdown={"aerobic": 400}))
            db.commit()
            self.assertEqual(rezone_builder_sessions(db), 2)
            self.assertEqual(rezone_builder_sessions(db), 0)        # nothing left to change
            group = db.query(models.SessionGroup).one()
            load = db.query(models.SwimmerSessionLoad).one()
            self.assertEqual((group.volume_breakdown, load.volume_breakdown), ({"recovery": 400}, {"recovery": 400}))


if __name__ == "__main__":
    unittest.main()
