"""The terms everyone agrees to before using the app, kept in one place so the page and
the version accepted can't drift apart (docs/design/swimmer-view.md, Terms of use).

Written in plain words, not by a lawyer: the club and its welfare officer own what it
says. Change the words and the version together, and everyone is asked again.
"""
from sqlalchemy.orm import Session as DBSession

from backend import models

VERSION = "terms-1"

_BEHAVIOUR = {
    "title": "How we behave here",
    "points": [
        "Be respectful. Nothing rude, bullying, threatening, sexual or discriminatory, about anyone.",
        "No messages. The app isn't for contacting each other, and there's no private way to do it. "
        "Anything that needs talking about is said face to face, at a session.",
        "Don't put contact details, links or arrangements to meet in anything you write here.",
        "Be honest in what you log. It only helps if it's true.",
        "Don't copy, photograph or post anyone else's training information.",
    ],
}
_SIGN_IN = {
    "title": "Your sign-in",
    "points": [
        "Your link and PIN are for you alone. Don't share them, and say so straight away if someone else may have them.",
        "Your access can be stopped at any time, by you or by the coach. Breaking these terms is a reason to stop it.",
    ],
}
_WORRIED = {
    "title": "Worried about something?",
    "points": [
        "Talk to the club's welfare officer. Their details are on the club noticeboard and website.",
        "The app doesn't watch what's written or raise an alarm, so don't rely on it to tell anyone. "
        "In an emergency call 999. Samaritans are free on 116 123, any time.",
    ],
}
_SAFE = {
    "title": "Training safely",
    "points": [
        "Nothing here is medical advice. Pain, an injury or feeling unwell is for a doctor or a physio, not an app.",
        "Stop if something hurts, whatever the plan says.",
    ],
}

TERMS = {
    "swimmer": [
        {"title": "What it's for", "points": [
            "Your own training: your sessions, load, times, season plan and goals, and your land training. "
            "Most of it is read-only. Your goals, notes, trackers, land training and usual sessions are yours to change."]},
        _BEHAVIOUR,
        {"title": "Who sees what", "points": [
            "Your own goals, your ratings of them and your updates: your coach can read them, but can't change them or reply.",
            "Your notes, trackers and land training: only you, unless you turn on sharing in Settings.",
            "A land coach sees your training only if you ask for them and your coach agrees too. You can stop it at any time.",
            "Anything you share that reads like a message (contact details, links, \"message me\") is held back.",
        ]},
        {"title": "Your information", "points": [
            "The club keeps your training records so your coach can coach you. It's stored with the companies that run "
            "the app for the club.",
            "Your coach uses AI, run by outside companies, on the club's own training records, such as attendance, "
            "sessions and times. Your notes and trackers never go to it. Your land training, land goals and the exercises set for you go only if you turn that on.",
            "What you've already shared stays with your coach, even if you stop later.",
            "You can ask your coach what's kept about you, and to have it corrected or removed.",
        ]},
        _SAFE, _SIGN_IN, _WORRIED,
    ],
    "land_coach": [
        {"title": "What it's for", "points": [
            "Planning land training for swimmers who have asked for you, so it fits around their swimming. Nothing else.",
            "You see a swimmer only once they and their coach have agreed, and a parent too if they're under 18. "
            "Any of them can stop it at any time, and you lose access straight away."]},
        {"title": "You and the swimmers", "points": [
            "You must be 18 or over, and qualified and insured for the work you set.",
            "You hold whatever checks and safeguarding training the club asks for, and you tell the club if that changes.",
            "You keep to the club's safeguarding rules. No private contact with anyone under 18, in the app or outside it.",
            "The swimmer's coach sees everything you set, and can pause it. Another land coach of the same swimmer sees it too.",
            "If you're worried about a swimmer's safety or wellbeing, tell the club's welfare officer. Don't write it here.",
        ]},
        _BEHAVIOUR,
        {"title": "Their information", "points": [
            "It's private. Use it only to plan that swimmer's land training, and don't pass it on or keep your own copy.",
            "Tell the coach straight away if you think someone else has seen it.",
            "What you set is kept as part of the swimmer's training record. If the swimmer has agreed, the exercises you "
            "set go to the coach's AI assistants, run by outside companies.",
            "The club keeps your name, when you agreed to this and when you last signed in. You can ask the coach what's "
            "kept about you, and to have it corrected or removed.",
        ]},
        {"title": "Setting work safely", "points": [
            "You're responsible for what you set. Allow for age, experience, soreness and injuries.",
            "Work set by a physio or a doctor comes first. Nothing in the app is medical advice.",
            "No maximum lifts, weigh-ins or diets through the app.",
        ]},
        _SIGN_IN, _WORRIED,
    ],
    "coach": [
        {"title": "You and the swimmers", "points": [
            "The app carries no messages between you and a swimmer, or a land coach and a swimmer. Talk at sessions.",
            "What a swimmer shares is to help you coach them. Read it, act on anything worrying, and don't pass it on.",
            "Sharing can be stopped by either of you. Never press a swimmer to turn it on.",
        ]},
        {"title": "Letting a land coach in", "points": [
            "Before you accept one, you've checked who they are, and that the club is happy with their qualifications, "
            "insurance and safeguarding checks.",
            "You keep an eye on what they set, pause anything that worries you, and stop their access when they've finished.",
        ]},
        _BEHAVIOUR,
        {"title": "Information and AI", "points": [
            "The club is responsible for the information kept here: keep it accurate, keep your password to yourself, "
            "and pass on requests to see, correct or remove it.",
            "Your AI staff are run by outside companies. They can be wrong. You make the decisions.",
        ]},
        _SAFE, _WORRIED,
    ],
}


def text(who: str) -> dict:
    return {"version": VERSION, "sections": TERMS[who]}


def accepted(db: DBSession, who: str, ref_id: int = 0):
    """The land coach's or the coach's own acceptance. A swimmer's sits with their sign-in."""
    return db.query(models.TermsAcceptance).filter_by(who=who, ref_id=ref_id, version=VERSION).first()


def accept(db: DBSession, who: str, ref_id: int = 0) -> None:
    if not accepted(db, who, ref_id):
        db.add(models.TermsAcceptance(who=who, ref_id=ref_id, version=VERSION))
        db.commit()
