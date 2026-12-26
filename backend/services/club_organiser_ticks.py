"""Ticking swimmers on Club Organiser's attendance sheet, and proving it works.

Club Organiser's tick is a TOGGLE: the same call ticks an unticked box and unticks
a ticked one, and the reply says which happened. So nothing here ever sends a tick
blind. It reads the sheet, ticks only boxes that need to change, takes the site's
word from the reply, then reads the sheet again to be sure.

`prove_tick` is the one-swimmer test: tick, confirm, untick, confirm, and put it
back as it was even if something fails halfway. It never touches anyone else.

Like the check, nothing is stored and results carry no names, cookies or tokens.
"""

from __future__ import annotations

import json
import re
import time
from typing import Optional

import httpx

from backend.services import club_organiser as co
from backend.services.club_organiser import StepFailed


class Site:
    """One signed-in conversation with Club Organiser."""

    def __init__(self, username: str, password: str, club_no: str = co.DEFAULT_CLUB_NO,
                 section_no: str = co.DEFAULT_SECTION_NO, *,
                 transport: Optional[httpx.BaseTransport] = None, base_url: str = co.BASE_URL):
        self.username, self.password = username, password
        self.club_no, self.section_no = club_no, section_no
        self.base_url = base_url
        self.client = httpx.Client(
            base_url=base_url, headers=co.BROWSER_HEADERS, follow_redirects=True,
            timeout=co.REQUEST_TIMEOUT, transport=transport,
        )

    def close(self):
        self.client.close()

    # -- plumbing -----------------------------------------------------------
    def _send(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            return self.client.request(method, path, **kw)
        except httpx.TimeoutException:
            raise StepFailed("timed out", "Club Organiser did not answer in time. Try again in a minute.")
        except httpx.HTTPError as exc:
            raise StepFailed(type(exc).__name__, "This server could not reach Club Organiser at all.")

    def _guard(self, where: str, response: httpx.Response) -> httpx.Response:
        if co._looks_blocked(response):
            raise co._blocked(where, response)
        return response

    # -- the conversation ---------------------------------------------------
    def sign_in(self) -> None:
        page = self._guard("login page", self._send("GET", co.LOGIN_PATH))
        form = co.parse_login_form(page.text)
        fields = dict(form["fields"])
        fields[form["username_field"]] = self.username
        fields[form["password_field"]] = self.password
        reply = self._guard("sign-in", self._send(
            "POST", form["action"] or co.LOGIN_PATH, files={k: (None, v) for k, v in fields.items()}))
        if co._looks_like_verification(reply.text):
            raise StepFailed(
                "asked for more verification",
                "Club Organiser wants an extra check (a code or an email confirmation) for this login.",
                kind="verification",
            )
        # the home page is public, so it proves nothing: use a page that needs a login
        home = self._guard("attendance sheets page", self._send("GET", co.SHEETS_PAGE_PATH))
        if co._is_login_page(home):
            raise StepFailed(
                "not signed in: " + co._what_the_site_said(reply, home, self.client),
                "Club Organiser did not accept the username and password, or did not sign this server in.",
                kind="credentials",
            )

    def sessions(self) -> list[dict]:
        page = self._guard("attendance sheets page", self._send("GET", co.SHEETS_PAGE_PATH))
        if co._is_login_page(page):
            raise StepFailed("attendance sheets page sent us back to the login (%s)" % co._route(page),
                             "Signed in, but Club Organiser sent the server back to the login.")
        reply = self._guard("session list", self._send(
            "GET", co.SESSION_LIST_PATH, params={"club_no": self.club_no, "section_no": self.section_no},
            headers={"X-Requested-With": "XMLHttpRequest", "Referer": self.base_url + co.SHEETS_PAGE_PATH}))
        found = co.parse_sessions(reply.text)
        if not found:
            raise StepFailed("no sessions listed", "No sessions came back for that club and section.")
        return found

    def open_sheet(self, session_no: str) -> dict:
        """One session's sheet, every page: {token, boxes: {id: {ticked, args}}, people: {id: name}, title, pages}."""
        reply = self._guard("attendance sheet", self._send(
            "POST", co.SHEET_PATH,
            files={k: (None, v) for k, v in {"section_no": self.section_no, "session_no": session_no,
                                              "submit": "Show Attendance Sheet"}.items()},
            headers={"Referer": self.base_url + co.SHEETS_PAGE_PATH, "Origin": self.base_url}))
        page = co.parse_sheet(reply.text)
        if not page["boxes"]:
            raise StepFailed("the sheet had no swimmers: " + co.describe_sheet(reply.text, reply),
                             "The attendance sheet opened but no tick boxes were found on it. The line under "
                             "'Read the sheet' says what the page held.")
        boxes, people = dict(page["boxes"]), dict(page["people"])
        pages = 1
        for n in [p for p in page["pages"] if p != 1][:co.MAX_SHEET_PAGES]:
            extra = co.parse_sheet(self._guard("attendance sheet", self._send(
                "GET", co.SHEET_PATH, params={"page": str(n)},
                headers={"Referer": self.base_url + co.SHEET_PATH})).text)
            boxes.update(extra["boxes"])
            people.update(extra["people"])
            pages += 1
        if not page["token"]:
            raise StepFailed("the sheet had no security token", "The sheet did not show the token a tick needs.")
        return {"token": page["token"], "boxes": boxes, "people": people, "title": page["title"], "pages": pages,
                "session_no": session_no}

    def tick(self, sheet: dict, user_id: str) -> bool:
        """Send one tick, exactly as the page does. Returns what the site says the box is NOW."""
        box = sheet["boxes"].get(user_id)
        if not box or not box["args"]:
            raise StepFailed("no tick details for that swimmer", "That swimmer is not on this sheet.")
        data = dict(box["args"])
        data["csrf_token"] = sheet["token"]
        reply = self._guard("tick", self._send(
            "POST", co.TICK_PATH, data=data,
            headers={"X-Requested-With": "XMLHttpRequest", "Referer": self.base_url + co.SHEET_PATH,
                     "Origin": self.base_url}))
        try:
            body = reply.json()
        except (json.JSONDecodeError, ValueError):
            raise StepFailed("the tick reply was not understood (HTTP %d, %s)" % (reply.status_code, co._route(reply)),
                             "Club Organiser answered the tick in a way this app does not recognise.")
        if reply.status_code != 200 or not body.get("ok") or "checked" not in body:
            raise StepFailed("tick refused (HTTP %d)" % reply.status_code,
                             "Club Organiser did not accept the tick.")
        return bool(body["checked"])


def _timed(steps: list, name: str, fn):
    started = time.monotonic()
    try:
        detail = fn()
    except StepFailed as exc:
        steps.append({"step": name, "ok": False, "detail": exc.detail, "ms": int((time.monotonic() - started) * 1000)})
        raise
    steps.append({"step": name, "ok": True, "detail": detail, "ms": int((time.monotonic() - started) * 1000)})


def prove_tick(site: Site, session_no: str, user_id: str) -> dict:
    """Tick one swimmer, confirm it, untick, confirm it, and leave the sheet as it was."""
    steps: list[dict] = []
    result: dict = {"ok": False, "steps": steps, "diagnosis": None, "restored": None}
    state: dict = {"changed": False}

    def sign_in():
        site.sign_in()
        return "signed in"

    def find_session():
        if session_no not in {s["session_no"] for s in site.sessions()}:
            raise StepFailed("that session is not listed", "That session is not on Club Organiser's list.")
        return "session found"

    def first_read():
        sheet = site.open_sheet(session_no)
        box = sheet["boxes"].get(user_id)
        if not box:
            raise StepFailed("swimmer not on the sheet", "That swimmer is not on that session's sheet.")
        if box["ticked"]:
            raise StepFailed(
                "already ticked", "That swimmer is already ticked for that session, so nothing was changed. "
                "Choose a session where they are not ticked.")
        state["sheet"] = sheet
        return "swimmer found, not ticked"

    def tick_on():
        state["changed"] = True  # from here on, put it back if anything fails
        if site.tick(state["sheet"], user_id) is not True:
            raise StepFailed("site said the box is not ticked", "Club Organiser did not tick the box.")
        return "site says ticked"

    def check_on():
        state["sheet"] = site.open_sheet(session_no)
        if not state["sheet"]["boxes"][user_id]["ticked"]:
            raise StepFailed("read back: not ticked", "Club Organiser said it ticked, but the sheet shows it unticked.")
        return "sheet shows ticked"

    def tick_off():
        if site.tick(state["sheet"], user_id) is not False:
            raise StepFailed("site said the box is still ticked", "Club Organiser did not untick the box.")
        state["changed"] = False
        return "site says unticked"

    def check_off():
        sheet = site.open_sheet(session_no)
        if sheet["boxes"][user_id]["ticked"]:
            state["changed"] = True
            raise StepFailed("read back: still ticked", "The sheet still shows the box ticked.")
        return "sheet shows unticked: back as it was"

    def restore():
        """Best effort, run only when something failed after the box was changed."""
        try:
            sheet = site.open_sheet(session_no)
            if sheet["boxes"][user_id]["ticked"]:
                site.tick(sheet, user_id)
                sheet = site.open_sheet(session_no)
            return not sheet["boxes"][user_id]["ticked"]
        except StepFailed:
            return False

    try:
        _timed(steps, "Sign in", sign_in)
        _timed(steps, "Find the session", find_session)
        _timed(steps, "Read the sheet", first_read)
        _timed(steps, "Tick the swimmer", tick_on)
        _timed(steps, "Read the sheet back", check_on)
        _timed(steps, "Untick the swimmer", tick_off)
        _timed(steps, "Read the sheet back again", check_off)
        result["ok"] = True
        result["restored"] = True
        result["diagnosis"] = ("Ticking works from this server. The swimmer was ticked, confirmed, unticked and "
                               "confirmed, and the sheet is back as it was.")
    except StepFailed as exc:
        result["diagnosis"] = exc.diagnosis
        if state["changed"]:
            result["restored"] = restore()
            result["diagnosis"] += (" The box was put back as it was." if result["restored"] else
                                    " The box may have been left ticked: please check that swimmer on Club Organiser.")
        else:
            result["restored"] = True
    finally:
        site.close()
    return result
