"""A read-only check that this server can reach the coach's Club Organiser.

It answers one question before anything is built on top of it: when the app's
own server (not the coach's phone) logs in to Club Organiser, does the site let
it in and show it the attendance sheet?  Nothing is ticked and nothing is
stored: the username and password are used for this one run and dropped.

What it does, in order (each is a step in the result):
  1. open the login page and read its form
  2. sign in
  3. read the list of sessions for the section
  4. open one attendance sheet (all its pages) and count the swimmers

What comes back is counts and plain-English diagnosis only: never the password,
the cookies, the page's CSRF token, or any swimmer's name or details.
"""

from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from typing import Callable, Optional

import httpx

BASE_URL = "https://www.cluborganiser.co.uk"
LOGIN_PATH = "/login.php"
HOME_PATH = "/index.php"
SHEETS_PAGE_PATH = "/sections/attendancesheets.php"  # the page with the session drop-down
SESSION_LIST_PATH = "/sections/findsession.php"
SHEET_PATH = "/sections/attendanceshow.php"
TICK_PATH = "/sections/attendanceshow2.php"

# What the coach's own browser showed when the attendance page was captured.
DEFAULT_CLUB_NO = "13"
DEFAULT_SECTION_NO = "07"

REQUEST_TIMEOUT = 8.0
MAX_SHEET_PAGES = 8
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
}


class StepFailed(Exception):
    """A step could not finish; `diagnosis` says why in words the coach can use."""

    def __init__(self, detail: str, diagnosis: str, kind: Optional[str] = None):
        super().__init__(detail)
        self.detail = detail
        self.diagnosis = diagnosis
        # "credentials" (the password was not accepted), "verification" (an extra check was asked
        # for), "blocked" (the site refused this server); anything else is treated as passing trouble
        self.kind = kind


# ---------------------------------------------------------------------------
# Reading the pages
# ---------------------------------------------------------------------------

class _FormParser(HTMLParser):
    """The first form on a page that has a password box, with all its inputs."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms: list[dict] = []
        self._current: Optional[dict] = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "form":
            self._current = {"action": a.get("action", ""), "method": a.get("method", "post").lower(), "inputs": []}
            self.forms.append(self._current)
        elif tag == "input" and self._current is not None:
            self._current["inputs"].append(a)

    def handle_endtag(self, tag):
        if tag == "form":
            self._current = None


def parse_login_form(html: str) -> dict:
    """The login form: where it posts, and every field it sends.

    Returns {"action", "fields": {name: value}, "username_field", "password_field"}.
    Hidden fields (a login CSRF token, say) are carried through untouched.
    """
    parser = _FormParser()
    parser.feed(html)
    for form in parser.forms:
        inputs = form["inputs"]
        password = next((i for i in inputs if i.get("type", "").lower() == "password" and i.get("name")), None)
        if not password:
            continue
        fields: dict[str, str] = {}
        username_field = None
        for i in inputs:
            name = i.get("name")
            kind = i.get("type", "text").lower()
            if not name or kind in ("checkbox", "radio", "file", "image", "reset", "button"):
                continue
            fields[name] = i.get("value", "")
            if kind in ("text", "email") and username_field is None:
                username_field = name
        if "username" in fields:
            username_field = "username"
        if not username_field:
            continue
        return {
            "action": form["action"],
            "fields": fields,
            "username_field": username_field,
            "password_field": password["name"],
        }
    raise StepFailed(
        "no login form found",
        "Club Organiser's login page did not have a username and password form. "
        "It may have changed, or the page shown was a block page instead of the login.",
    )


def parse_sessions(html: str) -> list[dict]:
    """The session drop-down: `<option value='5805,2026-12-24'>Thu 24th Dec 2026 5:30AM at …`."""
    out = []
    for value, label in re.findall(r"<option\s+value=['\"](\d+,\d{4}-\d{2}-\d{2})['\"][^>]*>([^<]*)<", html):
        slot, day = value.split(",", 1)
        out.append({"session_no": value, "slot": slot, "date": day, "label": " ".join(label.split())})
    return out


_LABEL_TIME = re.compile(r"(\d{1,2}):(\d{2})\s*([AP]M)\s+at\s+(.+)$", re.I)


def slots_from_sessions(sessions: list[dict]) -> list[dict]:
    """Club Organiser's weekly slots, worked out from its dated session list.

    A session is `slot,date`: the slot number repeats every week. Its weekday comes from the
    date and its start time from the label ("Thu 24th Dec 2026 5:30AM at the pool").
    Returns [{"co_slot_id", "weekday" (0=Mon), "time" ("05:30"), "venue", "label"}].
    """
    seen: dict[str, dict] = {}
    for s in sessions:
        if s["slot"] in seen:
            continue
        m = _LABEL_TIME.search(s["label"])
        if not m:
            continue
        hour, minute, half, venue = int(m.group(1)) % 12, m.group(2), m.group(3).upper(), " ".join(m.group(4).split())
        if half == "PM":
            hour += 12
        weekday = date.fromisoformat(s["date"]).weekday()
        days = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        time_text = "%02d:%s" % (hour, minute)
        seen[s["slot"]] = {
            "co_slot_id": s["slot"], "weekday": weekday, "time": time_text, "venue": venue,
            "label": f"{days[weekday]} {time_text} at {venue}",
        }
    return sorted(seen.values(), key=lambda x: (x["weekday"], x["time"], x["co_slot_id"]))


def pick_session(sessions: list[dict], today: date) -> Optional[dict]:
    """Today's session if there is one, else the next one, else the latest."""
    if not sessions:
        return None
    by_date = sorted(sessions, key=lambda s: (s["date"], s["slot"]))
    todays = [s for s in by_date if s["date"] == today.isoformat()]
    if todays:
        return todays[0]
    upcoming = [s for s in by_date if s["date"] > today.isoformat()]
    return upcoming[0] if upcoming else by_date[-1]


# Each swimmer has one "Attended?" box. Its value is their Club Organiser number. This is read from
# the box rather than the name label, because the label is rewritten by the page's own scripts after
# it loads, so the raw page the server receives does not look like the one the browser shows.
_ATTENDED_BOX = re.compile(r'<input\b[^>]*name=["\']Check_Box\[\]["\'][^>]*>', re.I)
_BOX_VALUE = re.compile(r'\bvalue=["\']?(\d+)', re.I)
_LABEL = re.compile(r'Information for ([^"<]*?) \((\d+)\)')
_TOKEN = re.compile(r'attendanceCsrfToken\s*=\s*"([0-9a-fA-F]{16,})"')
# The page's own tick call for a swimmer: attendance_click(680, '07', 5807, '2026-12-25', '20:30:00')
_CLICK = re.compile(r"attendance_click\(\s*(\d+)\s*,\s*'(\d+)'\s*,\s*(\d+)\s*,\s*'([\d-]+)'\s*,\s*'([\d:]+)'\s*\)")
_TITLE = re.compile(r"Attendance Sheet for ([^<]+)")
_PAGER = re.compile(r"attendanceshow\.php\?page=(\d+)")


def parse_sheet(html: str) -> dict:
    """What one page of the attendance sheet holds. IDs only: no names, no contact details."""
    ids: list[str] = []
    ticked = 0
    boxes: dict[str, dict] = {}
    for box in _ATTENDED_BOX.finditer(html):
        value = _BOX_VALUE.search(box.group(0))
        if not value:
            continue
        ids.append(value.group(1))
        is_ticked = bool(re.search(r"\bchecked\b", box.group(0), re.I))
        if is_ticked:
            ticked += 1
        click = _CLICK.search(box.group(0))
        boxes[value.group(1)] = {
            "ticked": is_ticked,
            "args": {"user": click.group(1), "section": click.group(2), "train": click.group(3),
                     "date": click.group(4), "time": click.group(5)} if click else None,
        }
    # Names are only for pairing swimmers on the coach's own screen. They never go in the check's result.
    people = {uid: " ".join(name.split()) for name, uid in _LABEL.findall(html)}
    title = _TITLE.search(html)
    token = _TOKEN.search(html)
    return {
        "swimmer_ids": ids,
        "boxes": boxes,
        "token": token.group(1) if token else None,  # for sending ticks only; never put in a result
        "people": people,
        "ticked": ticked,
        "has_token": bool(_TOKEN.search(html)),
        "title": " ".join(title.group(1).split()) if title else None,
        "pages": sorted({int(p) for p in _PAGER.findall(html)}),
    }


# ---------------------------------------------------------------------------
# Working out what went wrong from the response
# ---------------------------------------------------------------------------

def _looks_blocked(response: httpx.Response) -> bool:
    if response.status_code in (403, 429, 503):
        return True
    text = response.text[:6000].lower()
    return any(word in text for word in ("captcha", "access denied", "cloudflare", "request blocked", "unusual traffic"))


def _looks_like_verification(text: str) -> bool:
    text = text.lower()
    return any(word in text for word in (
        "verification code", "verify your", "two-factor", "two factor", "2fa", "security code", "confirm it's you",
    ))


def _is_login_page(response: httpx.Response) -> bool:
    return bool(re.search(r'type=["\']?password', response.text, re.I)) or response.url.path.endswith(LOGIN_PATH)


def _route(response: httpx.Response) -> str:
    """The redirects a reply went through, as paths and status codes only."""
    hops = [f"{h.status_code} {h.url.path}" for h in response.history] + [f"{response.status_code} {response.url.path}"]
    return " > ".join(hops)


def _what_the_site_said(signin: httpx.Response, home: httpx.Response, client: httpx.Client) -> str:
    """Safe facts about a failed sign-in: status codes, a page title and any alert text. Never a body or a cookie value."""
    title = re.search(r"<title>([^<]*)</title>", signin.text, re.I)
    alert = re.search(r'class="[^"]*(?:alert|error|danger)[^"]*"[^>]*>([^<]{3,160})<', signin.text, re.I)
    scripted = bool(re.search(r"location\.(?:href|replace)|http-equiv=[\"']refresh", signin.text, re.I))
    parts = [
        f"sign-in answered {signin.status_code} at {signin.url.path}",
        f"{len(client.cookies)} cookie(s) kept",
        f"home page then showed {home.url.path}",
    ]
    if scripted:
        parts.append("the reply carried a script/refresh move-on")
    if title:
        parts.append("title '%s'" % " ".join(title.group(1).split())[:60])
    if alert:
        parts.append("site said '%s'" % " ".join(alert.group(1).split()))
    return "; ".join(parts)


def describe_sheet(html: str, response: httpx.Response) -> str:
    """What a sheet page held, for a failed read: counts, the title and any message. No names, no values."""
    title = re.search(r"<title>([^<]*)</title>", html, re.I)
    heading = _TITLE.search(html)
    alert = re.search(r'class="[^"]*(?:alert|error|danger|warning|info)[^"]*"[^>]*>\s*([^<]{3,200})<', html, re.I)
    parts = [
        f"route {_route(response)}",
        f"{len(html)} characters",
        f"{len(set(n for _, n in _LABEL.findall(html)))} swimmer name(s)",
        f"{len(_ATTENDED_BOX.findall(html))} attended box(es)",
        f"{len(re.findall(r'type=.checkbox', html, re.I))} checkbox(es) of any kind",
        "token " + ("found" if _TOKEN.search(html) else "not found"),
    ]
    if heading:
        parts.append("heading '%s'" % " ".join(heading.group(1).split())[:70])
    elif title:
        parts.append("title '%s'" % " ".join(title.group(1).split())[:60])
    if alert:
        parts.append("site said '%s'" % " ".join(alert.group(1).split()))
    return ", ".join(parts)


def _blocked(where: str, response: httpx.Response) -> StepFailed:
    return StepFailed(
        f"{where}: HTTP {response.status_code}",
        "Club Organiser refused this server (blocked or rate-limited), which usually means it does not accept "
        "logins from a hosting company's address. The app can still keep the register; sending it would need "
        "another route.",
        kind="blocked",
    )


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------

def _timed(steps: list, name: str, fn: Callable):
    started = time.monotonic()
    try:
        detail = fn()
    except StepFailed as exc:
        steps.append({"step": name, "ok": False, "detail": exc.detail, "ms": int((time.monotonic() - started) * 1000)})
        raise
    steps.append({"step": name, "ok": True, "detail": detail, "ms": int((time.monotonic() - started) * 1000)})


def run_check(
    username: str,
    password: str,
    club_no: str = DEFAULT_CLUB_NO,
    section_no: str = DEFAULT_SECTION_NO,
    session_no: Optional[str] = None,
    *,
    roster_out: Optional[list] = None,
    sessions_out: Optional[list] = None,
    today: Optional[date] = None,
    transport: Optional[httpx.BaseTransport] = None,
    base_url: str = BASE_URL,
) -> dict:
    """Run the read-only check. Never raises for a site problem: the answer is in the result."""
    steps: list[dict] = []
    result: dict = {"ok": False, "steps": steps, "diagnosis": None, "sessions": [], "sheet": None}
    today = today or _today()
    state: dict = {}

    client = httpx.Client(
        base_url=base_url, headers=BROWSER_HEADERS, follow_redirects=True,
        timeout=REQUEST_TIMEOUT, transport=transport,
    )

    def get(path: str, **kw) -> httpx.Response:
        try:
            return client.get(path, **kw)
        except httpx.TimeoutException:
            raise StepFailed("timed out", "Club Organiser did not answer in time. Try again in a minute.")
        except httpx.HTTPError as exc:
            raise StepFailed(type(exc).__name__, "This server could not reach Club Organiser at all.")

    def post(path: str, fields: dict, **kw) -> httpx.Response:
        files = {k: (None, v) for k, v in fields.items()}  # multipart, like the browser sends
        try:
            return client.post(path, files=files, **kw)
        except httpx.TimeoutException:
            raise StepFailed("timed out", "Club Organiser did not answer in time. Try again in a minute.")
        except httpx.HTTPError as exc:
            raise StepFailed(type(exc).__name__, "This server could not reach Club Organiser at all.")

    def open_login():
        r = get(LOGIN_PATH)
        if _looks_blocked(r):
            raise _blocked("login page", r)
        state["form"] = parse_login_form(r.text)
        return "login page read"

    def sign_in():
        form = state["form"]
        fields = dict(form["fields"])
        fields[form["username_field"]] = username
        fields[form["password_field"]] = password
        r = post(form["action"] or LOGIN_PATH, fields)
        if _looks_blocked(r):
            raise _blocked("sign-in", r)
        if _looks_like_verification(r.text):
            raise StepFailed(
                "asked for more verification",
                "Club Organiser wants an extra check (a code or an email confirmation) for this login. "
                "A script can't answer that, so sending from the server would not work as it stands.",
            )
        # The sign-in reply itself can't be trusted either way: the real site answers 200 on the
        # login address and moves the browser on with a script. And its home page is public, so
        # that proves nothing. Ask for a page that needs a login instead.
        home = get(SHEETS_PAGE_PATH)
        if _looks_blocked(home):
            raise _blocked("attendance sheets page", home)
        if _is_login_page(home):
            raise StepFailed(
                "not signed in: " + _what_the_site_said(r, home, client),
                "Club Organiser did not accept the username and password, or did not sign this server in. "
                "Check them and try again; if they are right, the line under 'Sign in' shows what the site answered.",
                kind="credentials",
            )
        return "signed in"

    def read_sessions():
        # Go the way the browser does: open the attendance sheets page, then ask it for the list.
        page = get(SHEETS_PAGE_PATH)
        if _looks_blocked(page):
            raise _blocked("attendance sheets page", page)
        if _is_login_page(page):
            raise StepFailed(
                "attendance sheets page sent us back to the login (%s)" % _route(page),
                "Signed in, but Club Organiser sent the server back to the login when it opened the attendance "
                "sheets page. The session may not carry across, so sending from the server would not work as it stands.",
            )
        r = get(SESSION_LIST_PATH, params={"club_no": club_no, "section_no": section_no},
                headers={"X-Requested-With": "XMLHttpRequest", "Referer": base_url + SHEETS_PAGE_PATH})
        if _looks_blocked(r):
            raise _blocked("session list", r)
        sessions = parse_sessions(r.text)
        if not sessions:
            raise StepFailed(
                "no sessions listed",
                f"Signed in, but no sessions came back for club {club_no}, section {section_no}. "
                "Those two numbers may be different for your squad.",
            )
        state["sessions"] = sessions
        if sessions_out is not None:
            sessions_out.extend(sessions)
        # the last week as well as what is coming: a session that has happened can be tested on
        earliest = (today - timedelta(days=7)).isoformat()
        result["sessions"] = [s for s in sessions if s["date"] >= earliest][:40] or sessions[-10:]
        return f"{len(sessions)} sessions listed"

    def read_sheet():
        sessions = state["sessions"]
        chosen = next((s for s in sessions if s["session_no"] == session_no), None) if session_no else None
        chosen = chosen or pick_session(sessions, today)
        r = post(SHEET_PATH, {"section_no": section_no, "session_no": chosen["session_no"], "submit": "Show Attendance Sheet"},
                 headers={"Referer": base_url + SHEETS_PAGE_PATH, "Origin": base_url})
        if _looks_blocked(r):
            raise _blocked("attendance sheet", r)
        page = parse_sheet(r.text)
        if not page["swimmer_ids"] and _is_login_page(r):
            raise StepFailed(
                "the sheet request was sent back to the login (%s)" % _route(r),
                "Signed in, but Club Organiser sent the sheet request back to the login. The line under 'Open an "
                "attendance sheet' shows the route it took.",
            )
        if not page["swimmer_ids"]:
            raise StepFailed(
                "sheet had no swimmers: " + describe_sheet(r.text, r),
                "The attendance sheet opened but no swimmers were found on it. The line under 'Open an attendance "
                "sheet' says what came back.",
            )
        ids = list(page["swimmer_ids"])
        ticked = page["ticked"]
        people = dict(page["people"])
        pages_read = 1
        for n in [p for p in page["pages"] if p != 1][:MAX_SHEET_PAGES]:
            extra = parse_sheet(get(SHEET_PATH, params={"page": str(n)}, headers={"Referer": base_url + SHEET_PATH}).text)
            ids += extra["swimmer_ids"]
            people.update(extra["people"])
            ticked += extra["ticked"]
            pages_read += 1
        if roster_out is not None:
            roster_out.extend({"id": uid, "name": people.get(uid, "")} for uid in dict.fromkeys(ids))
        result["sheet"] = {
            "session_no": chosen["session_no"],
            "session_label": chosen["label"],
            "title": page["title"],
            "pages": pages_read,
            "swimmers": len(ids),
            "unique_swimmers": len(set(ids)),
            "ticked": ticked,
            "has_token": page["has_token"],
        }
        return f"{len(ids)} swimmers on {pages_read} page(s), {ticked} ticked"

    try:
        _timed(steps, "Open login page", open_login)
        _timed(steps, "Sign in", sign_in)
        _timed(steps, "Read the session list", read_sessions)
        _timed(steps, "Open an attendance sheet", read_sheet)
        result["ok"] = True
        result["diagnosis"] = (
            "This server can sign in to Club Organiser and read the attendance sheet. Nothing was ticked."
        )
        if not result["sheet"]["has_token"]:
            result["diagnosis"] += " One thing to look at: the sheet did not show its security token, so ticking may need a change."
    except StepFailed as exc:
        result["diagnosis"] = exc.diagnosis
    finally:
        client.close()
    return result


def _today() -> date:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/London")).date()
    except Exception:  # no timezone data on this machine
        return date.today()
