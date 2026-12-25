"""Ticking on Club Organiser, and the one-swimmer proof, against a made-up site
where a tick really flips a box. The proof must confirm every step by reading the
sheet back, never toggle blind, and put the box back whatever goes wrong."""
import os
import unittest
from urllib.parse import parse_qs

import httpx

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend.services import club_organiser as co  # noqa: E402
from backend.services import club_organiser_ticks as ticks  # noqa: E402
from backend.tests.test_club_organiser import FakeClubOrganiser, PASSWORD, TOKEN, _row, _sheet  # noqa: E402

SESSION = "5805,2026-12-24"

def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()



class TickingSite(FakeClubOrganiser):
    """Page 1 holds swimmers 100-119 (100 starts ticked), page 2 holds 200-207."""

    def __init__(self, **flags):
        super().__init__(**flags)
        self.ticked = {100}
        self.toggles = []
        self.tick_headers = []

    def _rows(self, ids):
        return [_row(i, f"Test Swimmer {i}", ticked=(i in self.ticked)) for i in ids]

    def __call__(self, request):
        path = request.url.path
        signed_in = "PHPSESSID=abc" in request.headers.get("cookie", "")
        if path == "/sections/attendanceshow2.php" and request.method == "POST":
            if not signed_in:
                return httpx.Response(302, headers={"location": "/login.php"})
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.tick_headers.append(dict(request.headers))
            if form.get("csrf_token") != TOKEN or form.get("train") != "5805":
                return httpx.Response(403, json={"ok": False, "message": "bad token"})
            user = int(form["user"])
            if self.flags.get("refuse_untick") and user in self.ticked:
                return httpx.Response(200, json={"ok": False})
            self.toggles.append(user)
            if self.flags.get("lie") and user not in self.ticked:
                return httpx.Response(200, json={"ok": True, "checked": True})  # claims it, does not do it
            self.ticked ^= {user}
            return httpx.Response(200, json={"ok": True, "checked": user in self.ticked})
        if path == "/sections/attendanceshow.php" and signed_in and "referer" in request.headers:
            if request.method == "POST":
                return httpx.Response(200, text=_sheet(self._rows(range(100, 120)), pager=True))
            return httpx.Response(200, text=_sheet(self._rows(range(200, 208)), pager=False))
        return super().__call__(request)

from backend.tests import no_network  # noqa: E402


def site_for(fake):
    return ticks.Site("COACH", PASSWORD, transport=httpx.MockTransport(fake), base_url="https://example.test")


class ProveTickTests(unittest.TestCase):
    def test_ticks_confirms_unticks_confirms_and_leaves_the_sheet_as_it_was(self):
        fake = TickingSite()
        result = ticks.prove_tick(site_for(fake), SESSION, "105")
        self.assertTrue(result["ok"], result)
        self.assertEqual([s["step"] for s in result["steps"]], [
            "Sign in", "Find the session", "Read the sheet", "Tick the swimmer",
            "Read the sheet back", "Untick the swimmer", "Read the sheet back again"])
        self.assertEqual(fake.toggles, [105, 105])        # one tick, one untick, nobody else
        self.assertEqual(fake.ticked, {100})              # exactly as it started
        self.assertTrue(result["restored"])

    def test_the_tick_is_sent_the_way_the_page_sends_it(self):
        fake = TickingSite()
        ticks.prove_tick(site_for(fake), SESSION, "105")
        headers = fake.tick_headers[0]
        self.assertEqual(headers.get("x-requested-with"), "XMLHttpRequest")
        self.assertIn("attendanceshow.php", headers.get("referer", ""))
        self.assertIn("application/x-www-form-urlencoded", headers.get("content-type", ""))

    def test_a_swimmer_on_page_two_can_be_proved_too(self):
        fake = TickingSite()
        self.assertTrue(ticks.prove_tick(site_for(fake), SESSION, "203")["ok"])
        self.assertEqual(fake.toggles, [203, 203])

    def test_an_already_ticked_swimmer_is_refused_and_nothing_is_touched(self):
        fake = TickingSite()
        result = ticks.prove_tick(site_for(fake), SESSION, "100")
        self.assertFalse(result["ok"])
        self.assertIn("already ticked", result["steps"][-1]["detail"])
        self.assertEqual(fake.toggles, [])
        self.assertEqual(fake.ticked, {100})

    def test_a_swimmer_not_on_the_sheet_is_refused(self):
        fake = TickingSite()
        result = ticks.prove_tick(site_for(fake), SESSION, "9999")
        self.assertFalse(result["ok"])
        self.assertEqual(fake.toggles, [])

    def test_an_unlisted_session_is_refused_before_anything_happens(self):
        fake = TickingSite()
        result = ticks.prove_tick(site_for(fake), "5805,2030-01-01", "105")
        self.assertFalse(result["ok"])
        self.assertEqual(fake.toggles, [])

    def test_a_site_that_says_ticked_but_did_not_is_caught_without_toggling_again(self):
        fake = TickingSite(lie=True)
        result = ticks.prove_tick(site_for(fake), SESSION, "105")
        self.assertFalse(result["ok"])
        self.assertEqual(result["steps"][-1]["step"], "Read the sheet back")
        self.assertEqual(fake.toggles, [105])             # restoring must not toggle a box that is not ticked
        self.assertEqual(fake.ticked, {100})
        self.assertTrue(result["restored"])

    def test_if_the_untick_is_refused_the_box_is_put_back(self):
        fake = TickingSite(refuse_untick=True)
        result = ticks.prove_tick(site_for(fake), SESSION, "105")
        self.assertFalse(result["ok"])
        self.assertEqual(fake.toggles, [105])             # one tick; the untick, and its retry, were refused
        # the refusal applies to the restore too, so the app must say so rather than claim success
        self.assertFalse(result["restored"])
        self.assertIn("check that swimmer on Club Organiser", result["diagnosis"])

    def test_a_wrong_password_never_gets_as_far_as_a_tick(self):
        fake = TickingSite()
        site = ticks.Site("COACH", "wrong", transport=httpx.MockTransport(fake), base_url="https://example.test")
        result = ticks.prove_tick(site, SESSION, "105")
        self.assertFalse(result["ok"])
        self.assertEqual(fake.toggles, [])

    def test_nothing_secret_is_in_the_result(self):
        result = ticks.prove_tick(site_for(TickingSite()), SESSION, "105")
        for secret in (PASSWORD, TOKEN, "Test Swimmer", "PHPSESSID"):
            self.assertNotIn(secret, repr(result))


class NoBoxesSite(TickingSite):
    """Like a session that has not happened yet might be: swimmers listed, nothing to tick."""

    def _rows(self, ids):
        return [
            f'<tr><td><a title="Information for Test Swimmer {i} ({i})">Test Swimmer {i}</a></td><td>&nbsp;</td></tr>'
            for i in ids
        ]


class SheetWithoutBoxesTests(unittest.TestCase):
    def test_a_sheet_with_names_but_no_tick_boxes_is_explained_and_nothing_is_touched(self):
        fake = NoBoxesSite()
        result = ticks.prove_tick(site_for(fake), SESSION, "105")
        self.assertFalse(result["ok"])
        detail = result["steps"][-1]["detail"]
        self.assertIn("20 swimmer name(s)", detail)  # page 1 holds 20; it fails before page 2
        self.assertIn("0 attended box(es)", detail)
        self.assertEqual(fake.toggles, [])
        self.assertNotIn("Test Swimmer", repr(result))  # counts only, never names

    def test_the_check_offers_last_weeks_sessions_as_well_as_upcoming(self):
        result = co.run_check("COACH", PASSWORD, today=__import__("datetime").date(2026, 12, 25),
                              transport=httpx.MockTransport(TickingSite()), base_url="https://example.test")
        dates = [s["date"] for s in result["sessions"]]
        self.assertIn("2026-12-24", dates)   # yesterday: a session that has already happened
        self.assertNotIn("2026-12-17", dates)


class SendingTests(unittest.TestCase):
    def test_tick_reports_what_the_site_says_the_box_is_now(self):
        fake = TickingSite()
        site = site_for(fake)
        site.sign_in()
        sheet = site.open_sheet(SESSION)
        self.assertEqual(len(sheet["boxes"]), 28)
        self.assertTrue(sheet["boxes"]["100"]["ticked"])
        self.assertIs(site.tick(sheet, "105"), True)
        self.assertIs(site.tick(sheet, "105"), False)
        site.close()


if __name__ == "__main__":
    unittest.main()
