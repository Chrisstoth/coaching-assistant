"""The Club Organiser check, run against a made-up Club Organiser.

FakeClubOrganiser answers like the real site did when its attendance page was
captured (login form, session list, a two-page sheet with a CSRF token and
tick boxes). Every swimmer here is invented. Nothing real is called.
"""
import os
import unittest
from datetime import date

import httpx

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["AI_OPERATION_WORKER_ENABLED"] = "false"

from backend.services import club_organiser as co  # noqa: E402

PASSWORD = "correct horse"
TOKEN = "ab12" * 16

from backend.tests import no_network  # noqa: E402

def setUpModule():
    no_network.block()


def tearDownModule():
    no_network.unblock()



def _row(user_id: int, name: str, ticked: bool = False, as_browser_shows_it: bool = False) -> str:
    box = ' checked=""' if ticked else ""
    # The raw page carries the label in title=; the page's own scripts later move it to
    # data-original-title, which is what a browser-saved copy shows.
    label = (f'title="" data-original-title="Information for {name} ({user_id})"' if as_browser_shows_it
             else f'title="Information for {name} ({user_id})"')
    return (
        f'<tr><td><a href="https://example.test/sections/attendanceshow.php?page=2" '
        f'data-content="&lt;p&gt;private&lt;/p&gt;" {label}>{name}</a></td>'
        f'<td>&nbsp;</td><td align="center">0</td>'
        f'<td><input type="checkbox" name="Check_Box[]" value="{user_id}" '
        f'onclick="attendance_click({user_id}, \'07\', 5805, \'2026-12-24\', \'05:30:00\')"{box}></td>'
        f'<td><input type="checkbox" name="Check_Box2[]" value="{user_id}"></td></tr>'
    )


def _sheet(rows: list[str], pager: bool) -> str:
    link = '<a href="attendanceshow.php?page=2">2</a>' if pager else ""
    return (
        '<html><head><script>var attendanceCsrfToken = "%s";</script></head><body>'
        "<h3>Attendance Sheet for Silver 1 (Thursday 24th December 2026 at 5:30AM)</h3>"
        "<table>%s</table>%s</body></html>" % (TOKEN, "".join(rows), link)
    )


class FakeClubOrganiser:
    """Behaviours can be switched on to make the site misbehave."""

    def __init__(self, **flags):
        self.flags = flags
        self.requests = []
        self.posted_to_tick_endpoint = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        path = request.url.path
        if "tick_endpoint" in path or path.endswith("attendanceshow2.php"):
            self.posted_to_tick_endpoint = True
        if self.flags.get("blocked"):
            return httpx.Response(403, text="Access denied")
        if path == "/login.php" and request.method == "GET":
            return httpx.Response(200, text=(
                '<form action="login.php" method="post">'
                '<input type="hidden" name="login_token" value="hid-123">'
                '<input type="text" name="username"><input type="password" name="password">'
                '<input type="submit" name="login" value="Login"></form>'
            ))
        if path == "/login.php" and request.method == "POST":
            body = request.content.decode("utf-8", "ignore")
            if self.flags.get("verify"):
                return httpx.Response(200, text="Please enter the verification code we emailed you.")
            if PASSWORD not in body or 'name="login_token"' not in body or "hid-123" not in body:
                return httpx.Response(200, text='<form><input type="password" name="password"></form> Wrong password')
            if self.flags.get("script_login"):
                # Like the real site: 200 on the login address, then a script moves the browser on.
                return httpx.Response(200, headers={"set-cookie": "PHPSESSID=abc; Path=/"},
                                      text="<script>window.location.href='index.php';</script>")
            return httpx.Response(302, headers={"location": "/index.php", "set-cookie": "PHPSESSID=abc; Path=/"})
        if path == "/index.php":
            return httpx.Response(200, text="<html>Home: public, like the real one</html>")
        if "PHPSESSID=abc" not in request.headers.get("cookie", ""):
            return httpx.Response(302, headers={"location": "/login.php"})
        if path == "/sections/attendancesheets.php":
            return httpx.Response(200, text="<html>Pick a session</html>")
        if path == "/sections/findsession.php":
            if self.flags.get("no_sessions"):
                return httpx.Response(200, text="<select></select>")
            return httpx.Response(200, text=(
                "<select name='session_no'>"
                "<option value='5804,2026-12-23'>Wed 23rd Dec 2026 5:30AM at Pool</option>"
                "<option value='5805,2026-12-24'>Thu 24th Dec 2026 5:30AM at Pool</option>"
                "<option value='5807,2026-12-25'>Fri 25th Dec 2026 8:30PM at Pool</option></select>"
            ))
        if path == "/sections/attendanceshow.php":
            if request.method == "POST":
                # Like the real site: a sheet request that did not come from the sheets page goes back to login.
                if self.flags.get("needs_referer", True) and (
                    "attendancesheets.php" not in request.headers.get("referer", "")
                    or "origin" not in request.headers
                ):
                    return httpx.Response(302, headers={"location": "/login.php"})
                self.last_sheet_body = request.content.decode("utf-8", "ignore")
                rows = [_row(100 + i, f"Test Swimmer {i}", ticked=(i == 0)) for i in range(20)]
                return httpx.Response(200, text=_sheet(rows, pager=True))
            rows = [_row(200 + i, f"Other Swimmer {i}") for i in range(8)]
            return httpx.Response(200, text=_sheet(rows, pager=False))
        return httpx.Response(404)


def run(fake, **kw):
    return co.run_check(
        kw.pop("username", "COACH"), kw.pop("password", PASSWORD),
        today=date(2026, 12, 24), transport=httpx.MockTransport(fake), base_url="https://example.test", **kw,
    )


class ClubOrganiserCheckTests(unittest.TestCase):
    def test_happy_path_reads_both_pages_and_ticks_nothing(self):
        fake = FakeClubOrganiser()
        result = run(fake)
        self.assertTrue(result["ok"], result)
        self.assertEqual([s["ok"] for s in result["steps"]], [True] * 4)
        sheet = result["sheet"]
        self.assertEqual(sheet["session_no"], "5805,2026-12-24")  # today's session
        self.assertEqual((sheet["swimmers"], sheet["pages"], sheet["ticked"]), (28, 2, 1))
        self.assertTrue(sheet["has_token"])
        self.assertFalse(fake.posted_to_tick_endpoint)
        self.assertNotIn(("POST", "/sections/attendanceshow2.php"), fake.requests)

    def test_the_sheet_reads_the_same_raw_or_as_the_browser_saved_it(self):
        for as_saved in (False, True):
            rows = [_row(10 + i, f"Test Swimmer {i}", ticked=(i < 2), as_browser_shows_it=as_saved) for i in range(5)]
            page = co.parse_sheet(_sheet(rows, pager=True))
            self.assertEqual(page["swimmer_ids"], ["10", "11", "12", "13", "14"])
            self.assertEqual((page["ticked"], page["pages"], page["has_token"]), (2, [2], True))

    def test_hidden_login_fields_and_the_chosen_session_are_sent(self):
        fake = FakeClubOrganiser()
        result = run(fake, session_no="5807,2026-12-25")
        self.assertTrue(result["ok"], result)
        self.assertIn("5807,2026-12-25", fake.last_sheet_body)
        self.assertIn("Show Attendance Sheet", fake.last_sheet_body)

    def test_result_never_holds_the_password_a_name_or_the_token(self):
        result = run(FakeClubOrganiser())
        text = repr(result)
        for secret in (PASSWORD, TOKEN, "Test Swimmer", "Other Swimmer", "PHPSESSID"):
            self.assertNotIn(secret, text)

    def test_a_script_style_login_reply_still_counts_as_signed_in(self):
        result = run(FakeClubOrganiser(script_login=True))
        self.assertTrue(result["ok"], result)

    def test_a_failed_sign_in_says_what_the_site_answered_without_leaking(self):
        result = run(FakeClubOrganiser(), password="nope")
        detail = result["steps"][-1]["detail"]
        self.assertIn("sign-in answered 200", detail)
        self.assertIn("home page then showed /login.php", detail)
        self.assertNotIn("nope", repr(result))

    def test_the_sheet_request_comes_from_the_sheets_page_like_a_browser(self):
        fake = FakeClubOrganiser()
        self.assertTrue(run(fake)["ok"])
        paths = [p for _, p in fake.requests]
        self.assertLess(paths.index("/sections/attendancesheets.php"), paths.index("/sections/findsession.php"))

    def test_a_bounce_to_login_on_the_sheet_shows_the_route(self):
        # a fake that always bounces the sheet request
        class Bouncer(FakeClubOrganiser):
            def __call__(self, request):
                if request.url.path == "/sections/attendanceshow.php" and request.method == "POST":
                    return httpx.Response(302, headers={"location": "/login.php"})
                return super().__call__(request)
        result = run(Bouncer())
        self.assertFalse(result["ok"])
        self.assertIn("302 /sections/attendanceshow.php", result["steps"][-1]["detail"])
        self.assertIn("login.php", result["steps"][-1]["detail"])

    def test_wrong_password_says_so(self):
        result = run(FakeClubOrganiser(), password="nope")
        self.assertFalse(result["ok"])
        self.assertEqual(result["steps"][-1]["step"], "Sign in")
        self.assertIn("did not accept", result["diagnosis"])

    def test_extra_verification_is_named(self):
        result = run(FakeClubOrganiser(verify=True))
        self.assertFalse(result["ok"])
        self.assertIn("extra check", result["diagnosis"])

    def test_a_blocked_server_is_named(self):
        result = run(FakeClubOrganiser(blocked=True))
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["steps"]), 1)
        self.assertIn("refused this server", result["diagnosis"])

    def test_wrong_section_numbers_are_explained(self):
        result = run(FakeClubOrganiser(no_sessions=True))
        self.assertFalse(result["ok"])
        self.assertIn("section", result["diagnosis"])

    def test_the_site_being_unreachable_is_reported_not_raised(self):
        def down(request):
            raise httpx.ConnectError("no route")
        result = co.run_check("COACH", PASSWORD, transport=httpx.MockTransport(down), base_url="https://example.test")
        self.assertFalse(result["ok"])
        self.assertIn("could not reach", result["diagnosis"])

    def test_session_choice_prefers_today_then_next_then_latest(self):
        sessions = co.parse_sessions(
            "<option value='1,2026-12-23'>a</option><option value='2,2026-12-25'>b</option><option value='3,2026-12-24'>c</option>"
        )
        self.assertEqual(co.pick_session(sessions, date(2026, 12, 24))["slot"], "3")
        self.assertEqual(co.pick_session(sessions, date(2026, 12, 24 - 1))["slot"], "1")
        self.assertEqual(co.pick_session(sessions, date(2027, 1, 1))["slot"], "2")
        self.assertIsNone(co.pick_session([], date(2026, 12, 24)))


if __name__ == "__main__":
    unittest.main()
