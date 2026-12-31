from sqlalchemy import (
    Column, Integer, String, Float, Boolean, Text, DateTime, Date, ForeignKey, JSON, LargeBinary,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from backend.database import Base
from datetime import date as date_type


# ---------------------------------------------------------------------------
# Swimmer age/year utility functions
# ---------------------------------------------------------------------------

def get_age_at_dec31(dob: date_type) -> int:
    """Age at 31 December of the current year — the swimming age."""
    if not dob:
        return None
    today = date_type.today()
    dec_31 = date_type(today.year, 12, 31)
    return dec_31.year - dob.year - ((dec_31.month, dec_31.day) < (dob.month, dob.day))


def get_age_group(dob: date_type) -> str:
    """
    Compute swimming age group based on age at 31 December of current year.
    Returns age group as string, e.g. "13", "14-15", "16-17", "18+".
    """
    if not dob:
        return None
    today = date_type.today()
    dec_31 = date_type(today.year, 12, 31)
    age_at_dec_31 = dec_31.year - dob.year - (
        (dec_31.month, dec_31.day) < (dob.month, dob.day)
    )

    if age_at_dec_31 < 11:
        return f"{age_at_dec_31}"
    elif age_at_dec_31 == 11 or age_at_dec_31 == 12:
        return f"{age_at_dec_31}"
    elif age_at_dec_31 in (13, 14):
        return "13-14"
    elif age_at_dec_31 in (15, 16):
        return "15-16"
    elif age_at_dec_31 in (17, 18):
        return "17-18"
    else:
        return "18+"


def get_school_year(dob: date_type) -> int:
    """
    Compute UK school year based on age at 1 September of current year.
    Returns school year as integer (e.g. 11 for Year 11, 13 for Year 13).
    Returns None for university age (> 18).
    """
    if not dob:
        return None
    today = date_type.today()
    # UK school year runs Sept 1 to Aug 31
    if today.month < 9:
        school_year_start = today.year
    else:
        school_year_start = today.year + 1

    sep_1 = date_type(school_year_start - 1, 9, 1)
    age_at_sep_1 = sep_1.year - dob.year - (
        (sep_1.month, sep_1.day) < (dob.month, dob.day)
    )

    # UK school years: Reception (age 4), Year 1-11 (ages 5-16), Year 12-13 (ages 17-18)
    # Formula: Year N starts at age (N + 4), so N = age - 4
    school_year = age_at_sep_1 - 4

    if school_year > 13:
        return None  # University age
    return school_year if school_year >= 7 else None  # Return None for primary school


class Swimmer(Base):
    __tablename__ = "swimmers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, index=True)
    dob = Column(Date, nullable=True)
    gender = Column(String(1), nullable=True)  # M / F
    squad = Column(String, nullable=True)
    active = Column(Boolean, default=True)
    status = Column(String, default="active")  # active / sabbatical / injury
    swimrankings_id = Column(String, nullable=True, index=True)
    # A private swimmer: coached here outside the club (their own coach relationship), so never sent to the
    # club hub or offered for pairing with it. Club swimmers are the ones paired with the hub.
    private_swimmer = Column(Boolean, default=False)

    # Coaching profile
    # target_events format: [{"event": "100 Freestyle", "course": "SCM|LCM|Both"}, ...]
    target_events = Column(JSON, default=list)
    course_bias = Column(String, nullable=True)      # "strong_scm" / "slight_scm" / "neutral" / "slight_lcm" / "strong_lcm"
    strengths = Column(Text, nullable=True)
    weaknesses = Column(Text, nullable=True)
    profile_notes = Column(Text, nullable=True)      # raw coach observations

    # Para swimming. The sport classes as written ("S9 / SB8 / SM9"), whether
    # they are confirmed or under review, and what the coach wants the staff to
    # keep in mind (fatigue, temperature, starts and turns). Recorded by the
    # coach, never inferred.
    para_class = Column(String, nullable=True)
    para_class_status = Column(String, nullable=True)   # confirmed / review / new
    considerations = Column(Text, nullable=True)

    # AI-synthesised profiles (structured JSON)
    physical_profile = Column(JSON, nullable=True)
    psychological_profile = Column(JSON, nullable=True)

    # Planning cohort assignment
    planning_cohort_id = Column(Integer, ForeignKey("planning_cohorts.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    times = relationship("SwimTime", back_populates="swimmer", cascade="all, delete-orphan")
    session_entries = relationship("SessionEntry", back_populates="swimmer", cascade="all, delete-orphan")
    meet_targets = relationship("MeetTarget", back_populates="swimmer", cascade="all, delete-orphan")
    meet_entries = relationship("MeetEntry", back_populates="swimmer", cascade="all, delete-orphan")
    pathway_memberships = relationship("PathwayMembership", back_populates="swimmer", cascade="all, delete-orphan")
    qualification_assessments = relationship("QualificationAssessment", back_populates="swimmer", cascade="all, delete-orphan")
    schedules = relationship("Schedule", back_populates="swimmer")
    swimmer_slots = relationship("SwimmerSlot", back_populates="swimmer", cascade="all, delete-orphan")
    exceptions = relationship("SwimmerException", back_populates="swimmer", cascade="all, delete-orphan")
    observations = relationship("SwimmerObservation", back_populates="swimmer", cascade="all, delete-orphan")
    load_events = relationship("SwimmerLoadEvent", back_populates="swimmer", cascade="all, delete-orphan")
    profile_conversations = relationship("ProfileConversation", back_populates="swimmer", cascade="all, delete-orphan")
    training_histories = relationship("TrainingHistoryNarrative", back_populates="swimmer", cascade="all, delete-orphan")
    periodization_plans = relationship("PeriodizationPlan", back_populates="swimmer", cascade="all, delete-orphan")
    analyses = relationship("AIAnalysis", back_populates="swimmer")
    profile_versions = relationship("SwimmerProfileVersion", back_populates="swimmer", cascade="all, delete-orphan")
    benchmarks = relationship("BenchmarkLog", back_populates="swimmer", cascade="all, delete-orphan")
    targets = relationship("SwimmerTarget", back_populates="swimmer", cascade="all, delete-orphan")


class SwimTime(Base):
    __tablename__ = "swim_times"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)

    event = Column(String, nullable=False, index=True)   # "100 Freestyle SCM"
    stroke = Column(String, nullable=True)
    course = Column(String(3), nullable=True)            # SCM / LCM
    distance = Column(Integer, nullable=True)            # metres

    time_seconds = Column(Float, nullable=False)
    wa_points = Column(Float, nullable=True)
    wa_points_age = Column(Float, nullable=True)

    date = Column(Date, nullable=True)
    meet = Column(String, nullable=True)
    venue = Column(String, nullable=True)
    level = Column(String, nullable=True)
    round = Column(String, nullable=True)               # Heat / Final / Semi

    splits = Column(JSON, nullable=True)                 # [split1, split2, ...] seconds
    age_at_swim = Column(Float, nullable=True)
    source = Column(String, default="csv")              # csv / manual / meet_results
    meet_id = Column(Integer, ForeignKey("meets.id"), nullable=True, index=True)
    # The LaneWatch race this swim is (its analysis is read live from there).
    # lanewatch_paired_by: 'auto', 'coach', or 'unpaired' - the coach said this
    # race is NOT this swim, so it is never suggested for it again.
    lanewatch_log_id = Column(String, nullable=True, index=True)
    lanewatch_paired_by = Column(String, nullable=True)
    # The club hub's row number for this result, when it came from (or was matched with) the hub's results.
    hub_result_id = Column(Integer, nullable=True, index=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="times")


class TrainingBlock(Base):
    __tablename__ = "training_blocks"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    squad = Column(String, nullable=True)
    date_from = Column(Date, nullable=True)
    date_to = Column(Date, nullable=True)
    block_type = Column(String, nullable=True)          # macro / meso / micro
    focus = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    sessions = relationship("Session", back_populates="training_block")


class Session(Base):
    __tablename__ = "sessions"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, nullable=False, index=True)
    squad = Column(String, nullable=True)
    title = Column(String, nullable=True)

    start_time = Column(String, nullable=True)            # "06:00"
    end_time = Column(String, nullable=True)              # "07:30"
    planned_content = Column(JSON, nullable=True)        # {group1: {...}, group2: {...}, group3: {...}}
    source = Column(String, default="manual")           # manual / excel / photo
    coach_notes = Column(Text, nullable=True)
    coach_intent = Column(Text, nullable=True)           # why this session was planned
    energy_system_focus = Column(String, nullable=True) # aerobic / threshold / speed / recovery
    # AI-estimated external training dose. Coach-authored observations remain
    # separate on SessionEntry and are never fabricated into this structure.
    energy_analysis = Column(JSON, nullable=True)
    individual_mods = Column(JSON, nullable=True)        # {"swimmer_name": "modification note"}
    # How many distinct programmes were actually run. Null means the coach has
    # not confirmed it yet; 1 means the whole squad completed the same work.
    register_group_count = Column(Integer, nullable=True)
    register_revision = Column(String, nullable=True, index=True)
    register_client_saved_at = Column(DateTime(timezone=True), nullable=True)
    register_saved_at = Column(DateTime(timezone=True), nullable=True)

    # Stable link into the season-planning hierarchy. ``cycle_code`` is the
    # human-facing coordinate (for example 1.2.1.2); database relationships
    # remain the source of truth.
    microcycle_id = Column(Integer, ForeignKey("microcycles.id"), nullable=True, index=True)
    session_sequence = Column(Integer, nullable=True)
    cycle_code = Column(String, nullable=True, index=True)

    # The session as written in the Session Builder (blocks, groups, sets in the
    # shared notation - see backend/services/session_notation.py). When present it
    # is the source of truth: the groups, zone volumes and planned content below
    # are derived from it on every save.
    builder = Column(JSON, nullable=True)
    # Who the session was for: {"kind": "squad"|"group"|"camp"|"swimmer",
    # "label", "training_group_ids", "swimmer_ids", "camp"}. Missing means the
    # whole squad of the session.
    audience = Column(JSON, nullable=True)
    # Whether the session was swum as written: {"status": "as_written"|"changed", "note"}.
    # The staff learn from what was actually swum, not from the plan.
    as_swum = Column(JSON, nullable=True)
    # Target sets used in this session: [{"target_set_id": 3, "note": "Main set 16 x 25"}].
    # The times are worked out from the PBs swimmers had on the session date.
    targets = Column(JSON, nullable=True)
    # When the coach said the plan was written and ready to run. Editing stays open;
    # this only tells Home (and the coach) that the writing is finished.
    plan_ready_at = Column(DateTime(timezone=True), nullable=True)
    # Someone else took this session (the coach was away). Home then doesn't
    # chase its register or debrief, and absences on its register (if one was
    # taken at all) aren't counted against swimmers. ``taken_by`` is who it was.
    taken_by_other = Column(Boolean, nullable=False, default=False)
    taken_by = Column(String, nullable=True)
    # An extra session for swimmers the coach picked (the pool shut and a few still
    # trained, often at another pool on their own). Those picked are marked in on its
    # register; being there counts, but missing it is never held against anyone.
    extra_session = Column(Boolean, nullable=False, default=False)
    # The coach chose not to debrief this session, so Home stops asking.
    debrief_skipped_at = Column(DateTime(timezone=True), nullable=True)

    training_block_id = Column(Integer, ForeignKey("training_blocks.id"), nullable=True)

    course = Column(String(3), nullable=True)               # SCM / LCM

    # Tags the coach put on it ("race pace", "technique"); what it works on and who it is for are added on the fly.
    tags = Column(JSON, nullable=True)

    # Calendar lifecycle
    status = Column(String, default='completed')           # active / cancelled / completed
    pool_slot_id = Column(Integer, ForeignKey("pool_slots.id"), nullable=True)
    cancel_reason = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    training_block = relationship("TrainingBlock", back_populates="sessions")
    pool_slot = relationship("PoolSlot")
    groups = relationship("SessionGroup", back_populates="session", cascade="all, delete-orphan")
    entries = relationship("SessionEntry", back_populates="session", cascade="all, delete-orphan")
    analyses = relationship("AIAnalysis", back_populates="session")
    microcycle = relationship("Microcycle", back_populates="linked_sessions")


class SessionGroup(Base):
    __tablename__ = "session_groups"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    group_number = Column(Integer, nullable=False)       # 1 / 2 / 3
    description = Column(Text, nullable=True)
    sets = Column(JSON, nullable=True)                   # structured set list
    target_swimmer_ids = Column(JSON, default=list)      # [swimmer_id, ...]
    volume_breakdown = Column(JSON, nullable=True)       # {"aerobic": 2400, ...}

    session = relationship("Session", back_populates="groups")
    sub_groups = relationship("SessionSubGroup", back_populates="group", cascade="all, delete-orphan")


class SessionSubGroup(Base):
    __tablename__ = "session_sub_groups"

    id = Column(Integer, primary_key=True, index=True)
    session_group_id = Column(Integer, ForeignKey("session_groups.id"), nullable=False)
    label = Column(String, nullable=False)               # "A", "B", "C"
    aim = Column(Text, nullable=True)                    # "Sprint focus — stroke rate off the wall"
    sets = Column(JSON, nullable=True)                   # ["8x50 @ race pace 1:00", ...]
    swimmer_ids = Column(JSON, default=list)             # [1, 2, 5]
    volume_breakdown = Column(JSON, nullable=True)       # {"aerobic": 2400, "race_pace": 800, ...}

    group = relationship("SessionGroup", back_populates="sub_groups")


class SwimmerSessionLoad(Base):
    __tablename__ = "swimmer_session_loads"
    __table_args__ = (UniqueConstraint("session_id", "swimmer_id", name="uq_session_load_session_swimmer"),)

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    session_date = Column(Date, nullable=False)
    group_number = Column(Integer, nullable=True)
    sub_group_label = Column(String, nullable=True)
    volume_breakdown = Column(JSON, nullable=True)       # {"aerobic": 2400, ...}
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SessionEntry(Base):
    __tablename__ = "session_entries"
    __table_args__ = (UniqueConstraint("session_id", "swimmer_id", name="uq_session_entry_session_swimmer"),)

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)

    attended = Column(Boolean, nullable=True)
    group_planned = Column(Integer, nullable=True)       # 1 / 2 / 3 — from session plan
    sub_group_planned = Column(String, nullable=True)    # "A" / "B" — from session plan
    group_done = Column(Integer, nullable=True)          # 1 / 2 / 3 — actual on the day
    sub_group_done = Column(String, nullable=True)       # "A" / "B" — actual on the day
    sets_completed = Column(JSON, nullable=True)
    coach_observation = Column(Text, nullable=True)
    # How the swimmer went, tapped on the register: good / flat / ill / injured.
    response = Column(String, nullable=True)

    ai_characterisation = Column(Text, nullable=True)   # Claude's read on how this swimmer did
    ai_expected_response = Column(Text, nullable=True)  # what adaptation is expected

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    session = relationship("Session", back_populates="entries")
    swimmer = relationship("Swimmer", back_populates="session_entries")


class Meet(Base):
    __tablename__ = "meets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    date = Column(Date, nullable=True)               # start date
    date_to = Column(Date, nullable=True)            # end date (multi-day)
    location = Column(String, nullable=True)
    course = Column(String(3), nullable=True)        # SCM / LCM
    level = Column(String, nullable=True)            # club / county / regional / national / international
    licence_level = Column(Integer, nullable=True)   # Swim England meet licence: 1-4, null = unlicensed/unknown
    warm_up_time = Column(String, nullable=True)     # "07:30"
    notes = Column(Text, nullable=True)
    # Who can enter: null = open to everyone, "qualifying" (needs a qualifying
    # time), "para" (para swimmers only) or "selected" (the coach picks).
    # entry_note says more in the coach's words ("County QTs, 2026 list").
    entry_rule = Column(String, nullable=True)
    entry_note = Column(Text, nullable=True)
    results_prompt_dismissed_at = Column(DateTime(timezone=True), nullable=True)
    # What results files call this gala (e.g. "BUCS Short Course Championships
    # 2026-27"), learnt when the coach adds those swims to it, so later
    # imports under the same name join it by themselves.
    results_names = Column(JSON, nullable=True)
    # From the club hub's competition calendar (services/club_hub_meets.py): the hub's id, the days it races on
    # (ISO dates) and whether the coach hid it as not for their squads. The hub owns name, dates, venue, level and entry.
    hub_meet_id = Column(String, nullable=True, index=True)
    hub_days = Column(JSON, nullable=True)
    hub_hidden = Column(Boolean, default=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    targets = relationship("MeetTarget", back_populates="meet", cascade="all, delete-orphan")
    timetable_sessions = relationship(
        "MeetSession", back_populates="meet", cascade="all, delete-orphan",
        order_by="MeetSession.order_index",
    )
    timetable_events = relationship("MeetEvent", back_populates="meet", cascade="all, delete-orphan")
    entries = relationship("MeetEntry", back_populates="meet", cascade="all, delete-orphan")
    qualification_sets = relationship("QualificationStandardSet", back_populates="meet", cascade="all, delete-orphan")


class MeetTarget(Base):
    __tablename__ = "meet_targets"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id"), nullable=False)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    events = Column(JSON, default=list)              # ["100 Freestyle", ...]
    priority = Column(String(1), nullable=True)      # A / B / C
    target_times = Column(JSON, nullable=True)       # {"100 Freestyle": "52.50"}
    notes = Column(Text, nullable=True)

    meet = relationship("Meet", back_populates="targets")
    swimmer = relationship("Swimmer", back_populates="meet_targets")


class MeetSession(Base):
    """One competition session within a meet, including its ordered event programme."""
    __tablename__ = "meet_sessions"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id"), nullable=False, index=True)
    name = Column(String, nullable=False)                 # e.g. Saturday AM
    date = Column(Date, nullable=True)
    warm_up_time = Column(String, nullable=True)
    start_time = Column(String, nullable=True)
    end_time = Column(String, nullable=True)
    order_index = Column(Integer, default=0)
    events = Column(JSON, default=list)                  # [{number, name, start_time?}, ...]
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    meet = relationship("Meet", back_populates="timetable_sessions")
    normalized_events = relationship(
        "MeetEvent", back_populates="meet_session", cascade="all, delete-orphan",
        order_by="MeetEvent.order_index",
    )


class MeetEvent(Base):
    """A canonical, addressable competition event extracted from a timetable session."""
    __tablename__ = "meet_events"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id"), nullable=False, index=True)
    meet_session_id = Column(Integer, ForeignKey("meet_sessions.id"), nullable=False, index=True)
    event_number = Column(String, nullable=True)
    name = Column(String, nullable=False)
    canonical_event = Column(String, nullable=False, index=True)
    distance = Column(Integer, nullable=True)
    stroke = Column(String, nullable=True)
    gender = Column(String, nullable=True)
    round = Column(String, nullable=True)
    scheduled_time = Column(String, nullable=True)
    order_index = Column(Integer, default=0)
    raw_data = Column(JSON, nullable=True)

    meet = relationship("Meet", back_populates="timetable_events")
    meet_session = relationship("MeetSession", back_populates="normalized_events")
    entries = relationship("MeetEntry", back_populates="meet_event")


class MeetEntry(Base):
    """An explicit swimmer-to-competition-event link, independent of text matching at prompt time."""
    __tablename__ = "meet_entries"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id"), nullable=False, index=True)
    meet_event_id = Column(Integer, ForeignKey("meet_events.id"), nullable=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False, index=True)
    event_name = Column(String, nullable=False)
    canonical_event = Column(String, nullable=False, index=True)
    entry_time = Column(String, nullable=True)
    target_time = Column(String, nullable=True)
    priority = Column(String(1), nullable=True)
    status = Column(String, default="confirmed")
    source = Column(String, default="manual")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    meet = relationship("Meet", back_populates="entries")
    meet_event = relationship("MeetEvent", back_populates="entries")
    swimmer = relationship("Swimmer", back_populates="meet_entries")


class QualificationStandardSet(Base):
    """A source document and its reviewed competition-entry rules."""
    __tablename__ = "qualification_standard_sets"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id"), nullable=True, index=True)
    name = Column(String, nullable=False)
    organiser = Column(String, nullable=True)
    season_label = Column(String, nullable=True)
    # The club hub's key for this meet on its Qualifying page, when the times come from the hub
    # (services/club_hub_qualifying.py). The hub owns them then: they can be attached to a meet, not edited.
    hub_key = Column(String, nullable=True, index=True)
    status = Column(String, default="draft")       # draft / confirmed / archived
    rules = Column(JSON, default=dict)
    source_filename = Column(String, nullable=True)
    source_mime_type = Column(String, nullable=True)
    source_sha256 = Column(String, nullable=True, index=True)
    source_document = Column(LargeBinary, nullable=True)
    extraction_model = Column(String, nullable=True)
    extraction_notes = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    confirmed_at = Column(DateTime(timezone=True), nullable=True)

    meet = relationship("Meet", back_populates="qualification_sets")
    standards = relationship("QualificationStandard", back_populates="standard_set", cascade="all, delete-orphan")
    assessments = relationship("QualificationAssessment", back_populates="standard_set", cascade="all, delete-orphan")


class QualificationStandard(Base):
    """One comparable event/gender/age/course threshold from a standards document."""
    __tablename__ = "qualification_standards"

    id = Column(Integer, primary_key=True, index=True)
    standard_set_id = Column(Integer, ForeignKey("qualification_standard_sets.id"), nullable=False, index=True)
    event_name = Column(String, nullable=False)
    canonical_event = Column(String, nullable=False, index=True)
    distance = Column(Integer, nullable=True)
    stroke = Column(String, nullable=True)
    gender = Column(String, nullable=True)          # female / male_open / open
    age_label = Column(String, nullable=True)
    age_min = Column(Integer, nullable=True)
    age_max = Column(Integer, nullable=True)
    birth_year_min = Column(Integer, nullable=True)  # born in or after (e.g. "born 2010 or younger")
    birth_year_max = Column(Integer, nullable=True)  # born in or before (e.g. "born 2007 or older")
    course = Column(String(3), nullable=False)      # SCM / LCM / ANY (either pool, no conversion)
    standard_type = Column(String, nullable=False)  # qualifying / automatic / base / consideration
    time_seconds = Column(Float, nullable=False)
    time_display = Column(String, nullable=True)
    source_page = Column(Integer, nullable=True)
    raw_data = Column(JSON, nullable=True)

    standard_set = relationship("QualificationStandardSet", back_populates="standards")
    assessments = relationship("QualificationAssessment", back_populates="standard", cascade="all, delete-orphan")


class QualificationAssessment(Base):
    """Persisted result of comparing one swimmer with one qualification standard."""
    __tablename__ = "qualification_assessments"

    id = Column(Integer, primary_key=True, index=True)
    standard_set_id = Column(Integer, ForeignKey("qualification_standard_sets.id"), nullable=False, index=True)
    standard_id = Column(Integer, ForeignKey("qualification_standards.id"), nullable=False, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False, index=True)
    best_time_id = Column(Integer, ForeignKey("swim_times.id"), nullable=True)
    status = Column(String, nullable=False)          # achieved / chasing / outside / no_time / conversion_required
    best_time_seconds = Column(Float, nullable=True)
    gap_seconds = Column(Float, nullable=True)
    gap_percent = Column(Float, nullable=True)
    eligibility_reason = Column(Text, nullable=True)
    source_hash = Column(String, nullable=True, index=True)
    calculated_at = Column(DateTime(timezone=True), server_default=func.now())

    standard_set = relationship("QualificationStandardSet", back_populates="assessments")
    standard = relationship("QualificationStandard", back_populates="assessments")
    swimmer = relationship("Swimmer", back_populates="qualification_assessments")
    best_time = relationship("SwimTime")


class PoolSlot(Base):
    """A recurring session in the pool timetable — e.g. Mon 06:00 Senior."""
    __tablename__ = "pool_slots"

    id = Column(Integer, primary_key=True, index=True)
    day_of_week = Column(Integer, nullable=False)        # 0=Mon ... 6=Sun
    time = Column(String, nullable=False)                # "06:00"
    end_time = Column(String, nullable=True)             # "07:30"
    squad = Column(String, nullable=True)
    label = Column(String, nullable=True)
    active = Column(Boolean, default=True)

    # Pool conditions for this slot
    course = Column(String(3), nullable=True)            # SCM / LCM
    lanes = Column(Integer, nullable=True)               # number of lanes available
    has_blocks = Column(Boolean, default=False)          # starting blocks available
    pool_config = Column(String, nullable=True)          # full_pool / deep_end / shallow_end
    alternate_ends = Column(Boolean, default=False)      # flips deep↔shallow each ISO week
    # The club hub's id for this slot when the timetable comes from the hub (services/club_hub_timetable.py).
    # The hub owns its day, times, name, venue, lanes and squads then; blocks and alternating ends stay the coach's.
    hub_slot_id = Column(String, nullable=True, index=True)
    venue = Column(String, nullable=True)

    swimmer_slots = relationship("SwimmerSlot", back_populates="pool_slot", cascade="all, delete-orphan")


class SwimmerSlot(Base):
    """Records that a swimmer normally attends a given pool slot."""
    __tablename__ = "swimmer_slots"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    pool_slot_id = Column(Integer, ForeignKey("pool_slots.id"), nullable=False)

    swimmer = relationship("Swimmer", back_populates="swimmer_slots")
    pool_slot = relationship("PoolSlot", back_populates="swimmer_slots")


class SwimmerException(Base):
    """Temporary override — holiday, exams, work, etc. — for a date range."""
    __tablename__ = "swimmer_exceptions"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    reason = Column(String, nullable=False)              # holiday / exams / work / injury / other
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    notes = Column(Text, nullable=True)

    swimmer = relationship("Swimmer", back_populates="exceptions")


class Schedule(Base):
    __tablename__ = "schedules"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    day_of_week = Column(Integer, nullable=True)         # 0=Mon ... 6=Sun
    session_time = Column(String, nullable=True)         # "06:00", "18:00"
    status = Column(String, default="regular")           # regular / holiday / exams / work / other
    notes = Column(Text, nullable=True)
    date_from = Column(Date, nullable=True)
    date_to = Column(Date, nullable=True)

    swimmer = relationship("Swimmer", back_populates="schedules")


class PeriodizationPlan(Base):
    __tablename__ = "periodization_plans"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    plan_type = Column(String, nullable=False)           # macro / meso / micro
    date_from = Column(Date, nullable=True)
    date_to = Column(Date, nullable=True)
    focus = Column(Text, nullable=True)
    content = Column(JSON, nullable=True)
    ai_generated = Column(Boolean, default=True)
    coach_approved = Column(Boolean, default=False)
    rationale = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="periodization_plans")


class SwimmerObservation(Base):
    """
    A coach observation about a swimmer — race, training response, physical marker, general.
    These accumulate over time and are the raw material the AI uses to model the swimmer.
    """
    __tablename__ = "swimmer_observations"
    __table_args__ = (UniqueConstraint("session_id", "swimmer_id", name="uq_session_observation_session_swimmer"),)

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=True)

    obs_type = Column(String, nullable=False)
    # race / aerobic / threshold / vo2 / speed / recovery / physical / general

    date = Column(Date, nullable=True)
    event = Column(String, nullable=True)        # e.g. "100 Freestyle" — for race obs
    energy_zone = Column(String, nullable=True)  # for training obs

    content = Column(Text, nullable=False)       # free text from coach

    # Optional structured data (stored as JSON so we can add fields over time)
    structured = Column(JSON, nullable=True)
    # e.g. {"hr_range": "140-155", "rep_times": ["1:18.2","1:19.1","1:21.4"],
    #        "recovery": "good", "pacing": "positive split", "technical_notes": "..."}

    ai_summary = Column(Text, nullable=True)     # AI interpretation of this observation

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="observations")
    session = relationship("Session")


class SwimmerLoadEvent(Base):
    """
    A significant event that affects a swimmer's training load or readiness —
    competitions, illness, injury, travel, camps, double-session blocks, etc.
    Used alongside session history and exceptions to model current fatigue state.
    """
    __tablename__ = "swimmer_load_events"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)

    event_type = Column(String, nullable=False)
    # competition / illness / injury / travel / camp / extra_load / other

    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=True)          # null = single day or ongoing
    severity = Column(Integer, default=2)          # 1=mild  2=moderate  3=significant
    description = Column(Text, nullable=True)      # what happened
    resolved = Column(Boolean, default=True)       # False if still ongoing

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="load_events")


class Job(Base):
    """Something said in passing that is for later, so nothing is lost: for the
    coach ("message Ben's mum") or for one of the staff ("Rhys: county relay
    entries, due Friday"). Shown on Home; the staff see their own and pick them
    up when they are relevant."""
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    detail = Column(Text, nullable=True)
    owner = Column(String, nullable=False, default="coach", index=True)   # coach or a ROSTER key
    due = Column(Date, nullable=True)
    status = Column(String, nullable=False, default="open", index=True)   # open / done / dropped
    swimmer_ids = Column(JSON, nullable=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="SET NULL"), nullable=True)
    session_id = Column(Integer, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    thread_id = Column(Integer, ForeignKey("ai_threads.id", ondelete="SET NULL"), nullable=True)
    added_by = Column(String, nullable=True)                              # who put it on the list
    done_note = Column(Text, nullable=True)
    done_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerCurrentNote(Base):
    """
    Something about a swimmer that holds *right now* and changes how they train:
    an injury, an illness, or anything else that affects how they swim (exams,
    a growth spurt, a hard time at home).

    Usually proposed by the debrief and confirmed by the coach. Shown on the
    Session Builder while it is active, and given to the staff. It stays active
    until the coach clears it, or until its end date passes.
    """
    __tablename__ = "swimmer_current_notes"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False, index=True)
    kind = Column(String, nullable=False, default="other")   # injury / illness / other
    title = Column(String, nullable=False)                   # a few words: "Left shoulder"
    detail = Column(Text, nullable=True)                     # what is going on
    impact = Column(Text, nullable=True)                     # what it means for training
    date_from = Column(Date, nullable=False)
    until = Column(Date, nullable=True)                      # null = until the coach clears it
    cleared_at = Column(DateTime(timezone=True), nullable=True)
    cleared_note = Column(Text, nullable=True)
    source = Column(String, default="coach")                 # coach / debrief
    debrief_id = Column(Integer, nullable=True)
    session_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    swimmer = relationship("Swimmer")


class SwimmerProfileVersion(Base):
    """
    Versioned snapshot of a swimmer's race or training profile, synthesised from observations.
    A new row is created each time synthesis runs — never overwritten — so the AI can
    compare versions and identify how the swimmer's characteristics are changing over time.
    """
    __tablename__ = "swimmer_profile_versions"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    profile_type = Column(String, nullable=False)   # 'race' | 'training'
    data = Column(JSON, nullable=False)             # the profile fields
    change_summary = Column(Text, nullable=True)    # AI-generated delta from previous version
    obs_count = Column(Integer, nullable=True)      # number of observations used
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="profile_versions")


class TrainingHistoryNarrative(Base):
    __tablename__ = "training_history_narratives"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    narrative = Column(Text, nullable=False)
    source = Column(String, default="reconstructed")     # reconstructed / imported
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="training_histories")


class BenchmarkLog(Base):
    """
    A logged training benchmark for a swimmer — best effort times at specific
    distances/strokes/effort levels observed during training. Accumulates over time;
    the most recent entry per category is the current benchmark.
    """
    __tablename__ = "benchmark_logs"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=True)

    distance = Column(Integer, nullable=False)       # 25 / 50 / 100 / 200
    stroke = Column(String, nullable=False)          # free / back / breast / fly
    effort = Column(String, nullable=False)          # max / aerobic / threshold
    time_seconds = Column(Float, nullable=False)
    notes = Column(Text, nullable=True)
    date = Column(Date, nullable=False)

    logged_by = Column(String, default="coach")     # coach / ai
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="benchmarks")
    session = relationship("Session")


class SwimmerTarget(Base):
    """
    A swimmer's goal: one list, edited on the swimmer's page (Squad) and in the
    Season Planner, and printed on the athlete plan. A race goal (event, target
    time, course, by a meet), a training benchmark target (e.g. hit 1:04
    aerobic 100 free by Christmas) or just words. backend/services/goals.py
    keeps the planner's copy (sw.goals in its roster) in step with these rows.
    """
    __tablename__ = "swimmer_targets"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)

    label = Column(String, nullable=False)           # the goal in words, e.g. "Sub 28.0 in 50 Fly"
    description = Column(Text, nullable=True)        # freeform context / rationale

    # A race goal, as the Season Planner keeps it
    event = Column(String, nullable=True)            # planner form, e.g. "100 Free"
    course = Column(String(2), nullable=True)        # SC / LC (a meet with a course sets it)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="SET NULL"), nullable=True)
    plan_ref = Column(String, nullable=True, index=True)  # the goal's id in the planner

    # Optional: link to a specific benchmark category
    distance = Column(Integer, nullable=True)
    stroke = Column(String, nullable=True)
    effort = Column(String, nullable=True)
    target_time_seconds = Column(Float, nullable=True)

    deadline = Column(Date, nullable=True)
    achieved = Column(Boolean, default=False)
    achieved_date = Column(Date, nullable=True)
    # training / racing; unset = worked out (an event or a meet makes it racing)
    kind = Column(String, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="targets")
    meet = relationship("Meet")
    progress = relationship("SwimmerTargetProgress", back_populates="target", cascade="all, delete-orphan",
                            order_by="SwimmerTargetProgress.id.desc()")


class SwimmerTargetProgress(Base):
    """The coach's read on how close a swimmer is to one of the coach's goals for them:
    a 1-5 rating and a few words, dated. Coach-side only, like the goal itself."""
    __tablename__ = "swimmer_target_progress"

    id = Column(Integer, primary_key=True, index=True)
    target_id = Column(Integer, ForeignKey("swimmer_targets.id", ondelete="CASCADE"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)                     # 1 = not yet ... 5 = there
    text = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    target = relationship("SwimmerTarget", back_populates="progress")


class TargetSet(Base):
    """
    A coach's recipe for training target times worked out from race PBs, e.g.
    "100 PB ÷ 4 for each 25, then +0.5 and +1.0". The times themselves are
    never stored: they're worked out from each swimmer's current PBs whenever
    the set is opened, so they move on as the swimmer gets faster.
    """
    __tablename__ = "target_sets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    squad = Column(String, nullable=True)            # None = every active swimmer

    # Which PB to start from. None = each target event's own distance.
    base_distance = Column(Integer, nullable=True)
    rep_distance = Column(Integer, nullable=False, default=25)
    # Seconds added to PB pace for each rep, e.g. [0, 0.5, 1.0]
    offsets = Column(JSON, default=list)
    course = Column(String(3), default="SCM")         # SCM / LCM
    # e.g. ["Backstroke", "Freestyle"]. None = each swimmer's target-event strokes.
    strokes = Column(JSON, nullable=True)
    decimals = Column(Integer, default=1)              # 1 → 16.1, 2 → 16.08

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class AIAnalysis(Base):
    __tablename__ = "ai_analyses"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=True)
    analysis_type = Column(String, nullable=False)       # session_response / adaptation / profile / periodization
    content = Column(Text, nullable=False)
    model_used = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="analyses")
    session = relationship("Session", back_populates="analyses")


class AIUsageLog(Base):
    """Token-only usage telemetry. No prompts or swimmer data are stored here."""
    __tablename__ = "ai_usage_logs"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    operation = Column(String, nullable=True)
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    cache_read_tokens = Column(Integer, default=0)
    cache_write_tokens = Column(Integer, default=0)
    estimated_cost_usd = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class AIOperation(Base):
    """Persistent background AI work with visible lifecycle and safe retry metadata."""
    __tablename__ = "ai_operations"

    id = Column(Integer, primary_key=True, index=True)
    operation_type = Column(String, nullable=False, index=True)
    title = Column(String, nullable=False)
    status = Column(String, nullable=False, default="queued", index=True)
    entity_type = Column(String, nullable=True)
    entity_id = Column(Integer, nullable=True, index=True)
    payload = Column(JSON, nullable=False, default=dict)
    idempotency_key = Column(String, nullable=True, unique=True, index=True)
    result_summary = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    available_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SkillOutput(Base):
    """Saved output from a specialist AI skill run — enables history view and audit."""
    __tablename__ = "skill_outputs"

    id = Column(Integer, primary_key=True, index=True)
    skill_type = Column(String, nullable=False)   # adaptation_review / block_review / race_analysis / meso_plan / session_plan / taper_plan
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=True)
    entity_type = Column(String, nullable=True)   # swimmer / block / meet / squad / session
    entity_id = Column(Integer, nullable=True)
    entity_name = Column(String, nullable=True)
    full_output = Column(Text, nullable=False)
    brief_output = Column(Text, nullable=True)
    thread_id = Column(Integer, ForeignKey("ai_threads.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ProfileConversation(Base):
    __tablename__ = "profile_conversations"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False)
    role = Column(String, nullable=False)                # coach / ai
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer", back_populates="profile_conversations")


class ProfileWizardDraft(Base):
    """Recoverable, unconfirmed transcript for the foundation interview."""
    __tablename__ = "profile_wizard_drafts"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False, unique=True, index=True)
    messages = Column(JSON, nullable=False, default=list)
    awaiting_reply = Column(Boolean, nullable=False, default=False)
    # The specialists' questions for this interview (see interview_staff).
    staff_questions = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---------------------------------------------------------------------------
# Coaching context — coach's philosophy, squad state, targets
# ---------------------------------------------------------------------------

class CoachingProfile(Base):
    """
    A finalized snapshot of the coaching context at a point in time.
    Multiple versions are kept historically; one is marked is_current.
    """
    __tablename__ = "coaching_profiles"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)               # e.g. "Season Start 2025-26"
    summary = Column(Text, nullable=False)               # full AI-synthesised narrative
    ethos = Column(Text, nullable=True)                  # coaching philosophy
    squad_state = Column(Text, nullable=True)            # where the group is right now
    targets = Column(Text, nullable=True)                # season/meet targets
    current_focus = Column(Text, nullable=True)          # current training block focus
    is_current = Column(Boolean, default=False)          # only one can be current
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    conversations = relationship("CoachingConversation", back_populates="profile", cascade="all, delete-orphan")


class CoachingConversation(Base):
    """
    A chat message in the conversation that builds or updates a coaching profile.
    profile_id is NULL while a conversation is in progress (not yet finalised).
    """
    __tablename__ = "coaching_conversations"

    id = Column(Integer, primary_key=True, index=True)
    role = Column(String, nullable=False)                # coach / ai
    message = Column(Text, nullable=False)
    profile_id = Column(Integer, ForeignKey("coaching_profiles.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    profile = relationship("CoachingProfile", back_populates="conversations")


class CoachCheckInSettings(Base):
    """Singleton preference controlling milestone check-in reminders."""
    __tablename__ = "coach_checkin_settings"

    id = Column(Integer, primary_key=True, default=1)
    mode = Column(String, nullable=False, default="scheduled")  # scheduled / monthly_reminder / off
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CoachCheckIn(Base):
    """A timestamped coaching reflection; it never overwrites the coach profile automatically."""
    __tablename__ = "coach_checkins"

    id = Column(Integer, primary_key=True, index=True)
    milestone_key = Column(String, nullable=True, unique=True, index=True)
    checkin_type = Column(String, nullable=False, default="adhoc")
    scope_type = Column(String, nullable=True)  # season / macro / meso / meet
    scope_id = Column(Integer, nullable=True)
    title = Column(String, nullable=False)
    due_date = Column(Date, nullable=True)
    status = Column(String, nullable=False, default="in_progress")  # in_progress / completed / skipped
    messages = Column(JSON, nullable=False, default=list)
    summary = Column(Text, nullable=True)
    # Proposed edits to the coaching profile, awaiting the coach's decision.
    # A reflection is provisional until confirmed, so nothing reaches the
    # profile that shapes every prompt without the coach accepting it.
    proposals = Column(JSON, nullable=False, default=list)
    applied_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)


class SessionDebrief(Base):
    """
    A spoken post-session debrief.

    The coach talks, the assistant interviews them against what the system already
    knows, and the result is a set of *proposed* records. Nothing reaches a
    swimmer's history until the coach confirms it, because conversation is
    provisional — a coach revises mid-sentence and a naive extractor would file
    every version of the story.
    """
    __tablename__ = "session_debriefs"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=True, index=True)
    date = Column(Date, nullable=False)
    title = Column(String, nullable=True)
    # in_progress -> processing -> ready -> committed
    status = Column(String, nullable=False, default="in_progress", index=True)
    messages = Column(JSON, nullable=False, default=list)
    summary = Column(Text, nullable=True)
    proposals = Column(JSON, nullable=False, default=list)
    committed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SessionNote(Base):
    """
    A note the coach jotted down during a session, poolside.

    About the whole session, one set, one or more swimmers, or a mix. These are raw
    material for the debrief: nothing here reaches a swimmer's record until the
    coach confirms it there.
    """
    __tablename__ = "session_notes"
    __table_args__ = (UniqueConstraint("client_id", name="uq_session_note_client"),)

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    # The phone's own id for the note, so a save retried after losing signal is
    # stored once.
    client_id = Column(String, nullable=True)
    text = Column(Text, nullable=False)
    swimmer_ids = Column(JSON, default=list)
    # The set it's about, as it read when the note was made:
    # {"block_id", "line_id", "label"}. The label survives later edits to the plan.
    set_ref = Column(JSON, nullable=True)
    # When the coach wrote it (the phone's clock); it may be saved later if offline.
    noted_at = Column(DateTime(timezone=True), nullable=True)
    # What it is: technique / effort / behaviour / injury / illness / attendance / general.
    kind = Column(String, nullable=True)
    # Who worked out who and which set it's about: "auto" (from the words) or "coach".
    tagged_by = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SessionPresentationSettings(Base):
    """Singleton club branding and coach-facing intensity terminology."""
    __tablename__ = "session_presentation_settings"

    id = Column(Integer, primary_key=True, default=1)
    club_name = Column(String, nullable=True)
    logo_data_url = Column(Text, nullable=True)
    club_colour = Column(String, nullable=True)    # "#rrggbb": the app, sheets and PDFs take it in place of LaneWatch blue
    effort_scale = Column(String, nullable=True)   # the coach's usual intensity scale (session notation key)
    import_roots = Column(JSON, nullable=True)     # the folders the coach's old session files are in (Maggie's import)
    custom_scales = Column(JSON, nullable=True)    # the club's own intensity scales (session_builder.clean_scale)
    hidden_scales = Column(JSON, nullable=True)    # standard scales the club doesn't use
    # What the coach calls squads, groups and sub groups: {"squad", "group", "sub_group"} (services/level_names.py).
    # hub_level_names is the club hub's choice, kept from its last read; when linked, it is the one used.
    level_names = Column(JSON, nullable=True)
    hub_level_names = Column(JSON, nullable=True)
    terminology_name = Column(String, nullable=False, default="LaneWatch energy zones")
    terminology_levels = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---------------------------------------------------------------------------
# Coach AI chat — open-ended assistant conversation
# ---------------------------------------------------------------------------

class AIThread(Base):
    """A named conversation thread in the coach AI chat. Multiple threads allow parallel conversations."""
    __tablename__ = "ai_threads"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=True)
    thread_type = Column(String, default="general")   # general | season_plan
    macro_id = Column(Integer, ForeignKey("training_macros.id"), nullable=True)
    rolling_summary = Column(Text, nullable=True)
    summarized_through_message_id = Column(Integer, nullable=True)
    summary_updated_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    messages = relationship("CoachAIMessage", back_populates="thread", cascade="all, delete-orphan")


class CoachAIMessage(Base):
    """
    A message in the coach's general AI chat.
    Persisted so the conversation continues across sessions.
    """
    __tablename__ = "coach_ai_messages"

    id = Column(Integer, primary_key=True, index=True)
    role = Column(String, nullable=False)                # user / assistant
    message = Column(Text, nullable=False)
    thread_id = Column(Integer, ForeignKey("ai_threads.id"), nullable=True, index=True)
    speaker = Column(String, nullable=True)              # the member of staff who answered (a ROSTER key)
    links = Column(JSON, nullable=True)                  # [{label, to}] buttons to pages of the app
    note_ids = Column(JSON, nullable=True)               # staff notes (cards, a colleague's answer) from this reply
    panels = Column(JSON, nullable=True)                 # tables the app built from its data (panels.py)
    depth = Column(String, nullable=True)                # a second opinion: quiet / view / full
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    thread = relationship("AIThread", back_populates="messages")


class CoachingNote(Base):
    """
    A temporary coaching note pinned to a date range.
    Created from an AI chat conversation to inform session planning for a specific period.
    Does not affect swimmer profiles — expires naturally when date_to passes.
    """
    __tablename__ = "coaching_notes"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    body = Column(Text, nullable=False)                    # AI-summarised plan
    swimmer_ids = Column(JSON, default=list)               # list of swimmer IDs this applies to
    swimmer_names = Column(JSON, default=list)             # denormalised for display
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    active = Column(Boolean, default=True)                 # can be manually closed early
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Season(Base):
    """A coaching season containing multiple competition-led macrocycles."""
    __tablename__ = "seasons"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    squad = Column(String, nullable=True)
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    narrative = Column(Text, nullable=True)
    is_current = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    macros = relationship("TrainingMacro", back_populates="season")


class TrainingMacro(Base):
    __tablename__ = "training_macros"
    id = Column(Integer, primary_key=True, index=True)
    season_id = Column(Integer, ForeignKey("seasons.id"), nullable=True, index=True)
    primary_meet_id = Column(Integer, ForeignKey("meets.id"), nullable=True)
    sequence_index = Column(Integer, default=0)
    name = Column(String, nullable=False)
    squad = Column(String, nullable=True)
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    narrative = Column(Text, nullable=True)       # overall season narrative / intent
    group_definitions = Column(JSON, nullable=True)  # {G1: {description: "...", swimmer_ids: [...]}, ...}
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    season = relationship("Season", back_populates="macros")
    primary_meet = relationship("Meet")
    mesos = relationship("SeasonBlock", back_populates="macro", cascade="all, delete-orphan")
    microcycles = relationship("Microcycle", back_populates="macro", cascade="all, delete-orphan")
    pathways = relationship("PlanningPathway", back_populates="macro", cascade="all, delete-orphan")
    planning_snapshots = relationship("PlanningSnapshot", back_populates="macro", cascade="all, delete-orphan")
    load_points = relationship("SeasonLoadPoint", back_populates="macro", cascade="all, delete-orphan")


class SeasonBlock(Base):
    __tablename__ = "season_blocks"
    id = Column(Integer, primary_key=True, index=True)
    macro_id = Column(Integer, ForeignKey("training_macros.id"), nullable=True)
    sequence_index = Column(Integer, default=0)
    name = Column(String, nullable=False)
    squad = Column(String, nullable=True)
    phase_type = Column(String, nullable=True)  # base / build / peak / taper / competition / recovery / transition
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    emphasis = Column(JSON, nullable=True)
    group_intents = Column(JSON, nullable=True)  # {G1: "build aerobic base...", G2: "...", G3: "..."}
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    macro = relationship("TrainingMacro", back_populates="mesos")
    microcycles = relationship("Microcycle", back_populates="block", cascade="all, delete-orphan")


class Microcycle(Base):
    """A persisted weekly plan connecting a mesocycle to its planned sessions."""
    __tablename__ = "microcycles"

    id = Column(Integer, primary_key=True, index=True)
    macro_id = Column(Integer, ForeignKey("training_macros.id"), nullable=True, index=True)
    block_id = Column(Integer, ForeignKey("season_blocks.id"), nullable=True, index=True)
    sequence_index = Column(Integer, default=0)
    squad = Column(String, nullable=True)
    week_start = Column(Date, nullable=False, index=True)
    week_end = Column(Date, nullable=False)
    label = Column(String, nullable=False)
    meso_position_note = Column(Text, nullable=True)
    progression_note = Column(Text, nullable=True)
    recovery_placement = Column(Text, nullable=True)
    next_week_direction = Column(Text, nullable=True)
    coach_flags = Column(JSON, default=list)
    sessions = Column(JSON, default=list)
    status = Column(String, default="draft")            # draft / confirmed / completed
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    macro = relationship("TrainingMacro", back_populates="microcycles")
    block = relationship("SeasonBlock", back_populates="microcycles")
    linked_sessions = relationship("Session", back_populates="microcycle")


class SeasonLoadPoint(Base):
    """One week's planned load on the 0-100 scale the coach plans in.

    These figures are agreed in the planning conversation rather than derived
    from logged sessions: ``ai_value`` keeps whatever the assistant last
    proposed so a coach override stays visible to it afterwards.
    """
    __tablename__ = "season_load_points"

    id = Column(Integer, primary_key=True, index=True)
    macro_id = Column(Integer, ForeignKey("training_macros.id"), nullable=False, index=True)
    pathway_id = Column(Integer, ForeignKey("planning_pathways.id"), nullable=True, index=True)
    week_start = Column(Date, nullable=False, index=True)
    overall = Column(Integer, nullable=True)
    components = Column(JSON, nullable=True)   # {aerobic, speed, endurance, race_pace}
    note = Column(Text, nullable=True)         # week callout, e.g. "Rest week - not taper"
    source = Column(String, default="coach")   # coach / ai
    ai_value = Column(Integer, nullable=True)  # last value the assistant proposed
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    macro = relationship("TrainingMacro", back_populates="load_points")
    pathway = relationship("PlanningPathway")


class StaffNote(Base):
    """Something a member of the coaching staff raised.

    The staff are specialists - physiologist, performance analyst, periodisation
    planner, swimmer manager - who speak up when they have something to say.
    Each note keeps what it is about (a swimmer, a week, a macrocycle, a session)
    so it can be pinned where it applies as well as shown in the conversation.

    Kept apart from chat messages on purpose: chat history is replayed to the
    model as user/assistant turns, and a staff role there would break it.
    """
    __tablename__ = "staff_notes"

    id = Column(Integer, primary_key=True, index=True)
    role = Column(String, nullable=False, index=True)    # physiologist / analyst / planner / manager
    kind = Column(String, default="observation")         # concern / question / observation
    message = Column(Text, nullable=False)
    question = Column(Text, nullable=True)               # what they want the coach to answer

    # What the note is about - any may be empty.
    swimmer_ids = Column(JSON, default=list)
    macro_id = Column(Integer, ForeignKey("training_macros.id", ondelete="SET NULL"), nullable=True, index=True)
    block_id = Column(Integer, ForeignKey("season_blocks.id", ondelete="SET NULL"), nullable=True)
    week_start = Column(Date, nullable=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="SET NULL"), nullable=True)

    # Where it came from.
    thread_id = Column(Integer, ForeignKey("ai_threads.id", ondelete="SET NULL"), nullable=True, index=True)
    parent_id = Column(Integer, ForeignKey("staff_notes.id", ondelete="SET NULL"), nullable=True)
    addressed_to = Column(String, nullable=True)         # colleague role it answers, or "coach"
    trigger = Column(String, nullable=True)              # coach_message / plan_draft / swimmer_review / reply
    topic = Column(Text, nullable=True)                  # the short subject the meeting was about

    status = Column(String, default="open", index=True)  # open / resolved / dismissed
    coach_reply = Column(Text, nullable=True)

    # Something the specialist proposes to change. Nothing happens until the
    # coach approves it; the result of doing it is kept alongside.
    proposed_action = Column(JSON, nullable=True)
    action_status = Column(String, nullable=True)         # proposed / applied / declined / failed / undone
    undo = Column(JSON, nullable=True)                    # what the card changed, to put back (undo.py)
    # Live comments in the Session Builder: the line a comment is pinned to, whether it is a
    # safety flag (can be acknowledged, never switched off) or a preference, and whether the
    # coach found it useful. Workers are judged on usefulness, not on agreement.
    anchor = Column(JSON, nullable=True)                  # {"line_id": "...", "block": "Main set"}
    flag = Column(String, nullable=True)                  # safety / preference
    useful = Column(Boolean, nullable=True)
    action_result = Column(Text, nullable=True)

    # "Your call": when specialists disagree, nobody settles it but the coach.
    # A decision note (role "chair", kind "decision") lays out each position;
    # the coach's choice becomes the plan of action the staff work to.
    options = Column(JSON, nullable=True)                 # [{role, position, because, note_id}]
    decision = Column(Text, nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class CoachGuidance(Base):
    """A rule about how this coach works, which the staff follow.

    Offered by a specialist when the coach answers one of their suggestions,
    and remembered only when the coach says so.
    """
    __tablename__ = "coach_guidance"
    id = Column(Integer, primary_key=True, index=True)
    text = Column(Text, nullable=False)
    role = Column(String, nullable=True)       # a specialist, or everyone when empty
    source = Column(String, nullable=True)     # where it came from, e.g. "Reply to the Physiologist"
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SessionWorkshop(Base):
    """A session being written with the staff, live.

    The Session Writer drafts from the coach's brief and the plan; the other
    specialists then suggest changes line by line. Nothing in the draft changes
    until the coach accepts a suggestion. When the coach is happy, the draft
    goes to the session planner to be saved like any other.
    """
    __tablename__ = "session_workshops"
    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, nullable=True)
    squad = Column(String, nullable=True)
    pool_slot_id = Column(Integer, nullable=True)
    brief = Column(Text, nullable=False)
    status = Column(String, default="drafting")   # drafting / reviewing / ready / failed
    draft = Column(JSON, nullable=True)            # {title, coach_intent, sections: [{key, label, lines: [{id, text}]}]}
    result = Column(JSON, nullable=True)           # the planner's own output: per_swimmer, messages...
    expected = Column(JSON, default=list)          # [{id, name}]
    pool_slot = Column(JSON, nullable=True)
    voices = Column(JSON, default=list)            # [{role, title, status, comment}]
    suggestions = Column(JSON, default=list)       # [{id, role, line_id, change, text, reason, status}]
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TrainingGroup(Base):
    """A training group in the squad - who trains together.

    Groups outlast any one block of the season. The season plan says what each
    group works on; this says who is in it, and memberships are dated so a
    swimmer can move up part-way through a macrocycle without rewriting the past.
    """
    __tablename__ = "training_groups"
    id = Column(Integer, primary_key=True, index=True)
    squad = Column(String, nullable=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    sort_order = Column(Integer, default=0)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    memberships = relationship("GroupMembership", back_populates="group", cascade="all, delete-orphan")


class GroupMembership(Base):
    """A swimmer in a group from one date until another (open-ended while current)."""
    __tablename__ = "group_memberships"
    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False, index=True)
    group_id = Column(Integer, ForeignKey("training_groups.id"), nullable=False, index=True)
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    group = relationship("TrainingGroup", back_populates="memberships")
    swimmer = relationship("Swimmer")


class PlanningCohort(Base):
    __tablename__ = "planning_cohorts"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    colour = Column(String, nullable=True)        # e.g. "teal", "orange", "blue", "purple"
    goals = Column(Text, nullable=True)           # free-text development goals
    target_meet_ids = Column(JSON, nullable=True) # [meet_id, ...]
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PlanningPathway(Base):
    """A macrocycle-specific route through the shared squad programme."""
    __tablename__ = "planning_pathways"

    id = Column(Integer, primary_key=True, index=True)
    macro_id = Column(Integer, ForeignKey("training_macros.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    colour = Column(String, default="teal")
    objective = Column(Text, nullable=True)
    primary_meet_id = Column(Integer, ForeignKey("meets.id"), nullable=True)
    qualifier_meet_ids = Column(JSON, default=list)
    fallback_meet_id = Column(Integer, ForeignKey("meets.id"), nullable=True)
    qualification_standard_set_id = Column(Integer, ForeignKey("qualification_standard_sets.id"), nullable=True)
    phase_config = Column(JSON, nullable=True)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    macro = relationship("TrainingMacro", back_populates="pathways")
    primary_meet = relationship("Meet", foreign_keys=[primary_meet_id])
    fallback_meet = relationship("Meet", foreign_keys=[fallback_meet_id])
    qualification_standard_set = relationship("QualificationStandardSet")
    memberships = relationship("PathwayMembership", back_populates="pathway", cascade="all, delete-orphan")
    snapshots = relationship("PlanningSnapshot", back_populates="pathway", cascade="all, delete-orphan")


class PathwayMembership(Base):
    __tablename__ = "pathway_memberships"

    id = Column(Integer, primary_key=True, index=True)
    pathway_id = Column(Integer, ForeignKey("planning_pathways.id"), nullable=False, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False, index=True)
    date_from = Column(Date, nullable=True)
    date_to = Column(Date, nullable=True)
    qualification_status = Column(String, default="unknown")
    notes = Column(Text, nullable=True)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    pathway = relationship("PlanningPathway", back_populates="memberships")
    swimmer = relationship("Swimmer", back_populates="pathway_memberships")


class PlanningSnapshot(Base):
    """Cached deterministic preparation state supplied to AI instead of raw histories."""
    __tablename__ = "planning_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    macro_id = Column(Integer, ForeignKey("training_macros.id"), nullable=False, index=True)
    pathway_id = Column(Integer, ForeignKey("planning_pathways.id"), nullable=False, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=False, index=True)
    as_of_date = Column(Date, nullable=False, index=True)
    target_meet_id = Column(Integer, ForeignKey("meets.id"), nullable=True)
    target_date = Column(Date, nullable=True)
    weeks_to_target = Column(Float, nullable=True)
    current_phase = Column(String, nullable=True)
    race_specific_start = Column(Date, nullable=True)
    taper_start = Column(Date, nullable=True)
    load_multiplier = Column(Float, default=1.0)
    qualification_status = Column(String, nullable=True)
    event_summary = Column(JSON, default=list)
    flags = Column(JSON, default=list)
    source_hash = Column(String, nullable=True, index=True)
    generated_at = Column(DateTime(timezone=True), server_default=func.now())

    macro = relationship("TrainingMacro", back_populates="planning_snapshots")
    pathway = relationship("PlanningPathway", back_populates="snapshots")
    swimmer = relationship("Swimmer")
    target_meet = relationship("Meet")


class PlanningRecommendation(Base):
    """Persistent assistant-inbox item backed by deterministic planning evidence."""
    __tablename__ = "planning_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    macro_id = Column(Integer, ForeignKey("training_macros.id"), nullable=True, index=True)
    pathway_id = Column(Integer, ForeignKey("planning_pathways.id"), nullable=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id"), nullable=True, index=True)
    kind = Column(String, nullable=False)
    severity = Column(String, default="info")
    title = Column(String, nullable=False)
    detail = Column(Text, nullable=False)
    evidence = Column(JSON, nullable=True)
    proposed_action = Column(JSON, nullable=True)
    fingerprint = Column(String, nullable=False, index=True)
    status = Column(String, default="open")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=True)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    follow_up_at = Column(DateTime(timezone=True), nullable=True, index=True)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    actioned_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    occurrence_count = Column(Integer, default=1)
    coach_note = Column(Text, nullable=True)
    discussion_thread_id = Column(Integer, ForeignKey("ai_threads.id"), nullable=True)

    events = relationship(
        "PlanningRecommendationEvent",
        back_populates="recommendation",
        cascade="all, delete-orphan",
        order_by="PlanningRecommendationEvent.created_at",
    )
    discussion_thread = relationship("AIThread", foreign_keys=[discussion_thread_id])


class PlanningRecommendationEvent(Base):
    """Audit trail for inbox decisions and automatic follow-up transitions."""
    __tablename__ = "planning_recommendation_events"

    id = Column(Integer, primary_key=True, index=True)
    recommendation_id = Column(
        Integer,
        ForeignKey("planning_recommendations.id"),
        nullable=False,
        index=True,
    )
    event_type = Column(String, nullable=False)
    detail = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    recommendation = relationship("PlanningRecommendation", back_populates="events")


class LaneWatchConnection(Base):
    """The coach's link to LaneWatch, where the detailed race analysis lives.

    Holds a read-only key LaneWatch issued to this app while the coach was
    signed in there - never the coach's LaneWatch login. The key can only read
    the coach's roster and the swims each swimmer has shared with them; it is
    stored encrypted and revoked with "Disconnect".
    """
    __tablename__ = "lanewatch_connections"

    id = Column(Integer, primary_key=True, index=True)
    key_encrypted = Column(Text, nullable=False)
    key_hint = Column(String, nullable=True)          # last four characters
    connected_as = Column(String, nullable=True)      # LaneWatch display name
    lanewatch_role = Column(String, nullable=True)
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class RelaySwim(Base):
    """One swimmer's leg of a relay.

    Kept apart from SwimTime on purpose: a relay leg is never an individual
    swim, so it must not count towards PBs, qualifying times, targets or
    predictions, and everything that works those out reads SwimTime only.
    Legs 2-4 are flying starts, so not even comparable with a flat-start swim.
    """
    __tablename__ = "relay_swims"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="SET NULL"), nullable=True, index=True)
    # The four legs of one team share a relay_group; an imported lead-off leg
    # on its own has none.
    relay_group = Column(String, nullable=True, index=True)
    relay_event = Column(String, nullable=True)       # "4x50 Medley"; unknown for an imported lead-off
    team = Column(String, nullable=True)              # "A", "Mixed B"
    team_time_seconds = Column(Float, nullable=True)
    leg = Column(Integer, nullable=True)              # 1-4; 1 is the lead-off
    event = Column(String, nullable=False)            # what this leg swam: "50 Backstroke"
    course = Column(String(3), nullable=True)         # SCM / LCM
    time_seconds = Column(Float, nullable=False)
    splits = Column(JSON, nullable=True)
    flying_start = Column(Boolean, default=False)
    date = Column(Date, nullable=True)
    meet = Column(String, nullable=True)
    venue = Column(String, nullable=True)
    source = Column(String, nullable=True)            # relay_entry / club_results / csv / ...
    lanewatch_log_id = Column(String, nullable=True)
    lanewatch_paired_by = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer")


class LaneWatchConnectAttempt(Base):
    """One "Connect with LaneWatch" in progress (OAuth state + PKCE verifier).

    Kept here rather than in the browser: on a phone, a home-screen app that
    sends the coach to LaneWatch can come back in a different browser view,
    which can't see what the app's own view stored. The verifier never leaves
    this server except in the one exchange with LaneWatch. An attempt works
    once and only for a few minutes.
    """
    __tablename__ = "lanewatch_connect_attempts"

    id = Column(Integer, primary_key=True, index=True)
    state = Column(String, nullable=False, unique=True, index=True)
    code_verifier = Column(String, nullable=False)
    redirect_uri = Column(String, nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class LaneWatchSwimmerLink(Base):
    """Which LaneWatch swimmer is which swimmer here. Confirmed by the coach.

    Only the pairing is kept. Race data itself is read live from LaneWatch
    each time it is needed and never copied into this database - a swimmer
    who stops sharing stops being readable straight away.
    """
    __tablename__ = "lanewatch_swimmer_links"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, unique=True)
    lanewatch_swimmer_id = Column(String, nullable=False, index=True)
    lanewatch_name = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer")


class ClubOrganiserLink(Base):
    """Which Club Organiser swimmer number is which swimmer here. Confirmed by the coach.

    Only the number and the name it carried are kept: nothing else from Club
    Organiser (no dates of birth, no contact details) is copied here.
    """
    __tablename__ = "club_organiser_links"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, unique=True)
    co_user_id = Column(String, nullable=False, unique=True, index=True)
    co_name = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer")


class ClubHubLink(Base):
    """Which swimmer in the club hub (<club code>.lanewatch.app) is which swimmer here. Confirmed by the coach.

    The hub owns the club list: its ID is the swimmer's Tiref, or a temporary ID
    (T0001) until they have one. Only the ID and the name it carried are kept
    here; when the hub swaps a temporary ID for a Tiref the pair follows it.
    """
    __tablename__ = "club_hub_links"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, unique=True)
    hub_id = Column(String, nullable=False, unique=True, index=True)
    hub_name = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    swimmer = relationship("Swimmer")


class ClubHubChange(Base):
    """A detail the club hub changed on a paired swimmer here (squad, status, name...), so the coach can see why."""
    __tablename__ = "club_hub_changes"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    field = Column(String, nullable=False)
    old_value = Column(String, nullable=True)
    new_value = Column(String, nullable=True)
    changed_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    dismissed_at = Column(DateTime(timezone=True), nullable=True)   # the home-page notice for it, once dismissed

    swimmer = relationship("Swimmer")


class ClubHubRequest(Base):
    """A coach's ask to the club hub (move a paired swimmer to another squad, or record they left).

    The hub owns the squad, so a senior leader approves it there; this keeps the ask and
    what was decided, read back from the hub, so the coach sees where it has got to.
    """
    __tablename__ = "club_hub_requests"

    id = Column(Integer, primary_key=True, index=True)
    hub_request_id = Column(Integer, nullable=False, unique=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=True, index=True)
    kind = Column(String, nullable=False)              # move / leave
    target = Column(String, nullable=False)            # the squad, or Left
    effective = Column(String, nullable=False)
    note = Column(Text, nullable=True)
    status = Column(String, nullable=False, default="pending")   # pending / approved / declined / withdrawn
    decided_by = Column(String, nullable=True)
    answer = Column(Text, nullable=True)
    asked_at = Column(String, nullable=True)
    dismissed_at = Column(DateTime(timezone=True), nullable=True)

    swimmer = relationship("Swimmer")


class ClubOrganiserSlot(Base):
    """Which Club Organiser weekly slot (e.g. 5805) is which pool slot in our timetable.

    Club Organiser's "session" is a weekly slot; the date is sent with it. So a
    register for one of our sessions needs only its pool slot's number here.
    """
    __tablename__ = "club_organiser_slots"

    id = Column(Integer, primary_key=True, index=True)
    pool_slot_id = Column(Integer, ForeignKey("pool_slots.id", ondelete="CASCADE"), nullable=False, unique=True)
    co_slot_id = Column(String, nullable=False, unique=True, index=True)
    co_label = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    pool_slot = relationship("PoolSlot")


class ClubOrganiserConnection(Base):
    """The coach's Club Organiser sign-in, kept so a saved register can be sent across.

    One row. The password is encrypted at rest and never sent back to a screen. It is
    only stored after a sign-in with it has worked. If Club Organiser ever refuses it,
    status becomes "refused" and nothing is sent (or retried) until it is reconnected,
    so a changed password can't lock the account with repeated wrong attempts.
    """
    __tablename__ = "club_organiser_connection"

    id = Column(Integer, primary_key=True)
    username = Column(String, nullable=False)
    password_encrypted = Column(String, nullable=False)
    club_no = Column(String, nullable=False, default="13")
    section_no = Column(String, nullable=False, default="07")
    status = Column(String, nullable=False, default="ok")   # ok / refused
    status_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ClubOrganiserSend(Base):
    """What happened when a session's register was sent to Club Organiser."""
    __tablename__ = "club_organiser_sends"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, unique=True)
    # queued / sending / sent / partial / failed / needs_login / skipped
    status = Column(String, nullable=False, default="queued", index=True)
    message = Column(Text, nullable=True)
    detail = Column(JSON, nullable=True)     # counts, swimmer ids that failed or were not paired
    revision = Column(String, nullable=True)
    attempted_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    session = relationship("Session")


class SwimmerPlan(Base):
    """An individual athlete plan the coach puts together and shares.

    What we are working towards, what we are working on, and how we plan to
    do it. Each section is drafted by the member of staff it belongs to from
    the swimmer's real data, then edited by the coach. A plan marked final is
    kept as it was, so earlier versions can be compared with later ones.
    """
    __tablename__ = "swimmer_plans"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String, nullable=False)
    audience = Column(String, default="performance")    # performance / swimmer
    period_from = Column(Date, nullable=True)
    period_to = Column(Date, nullable=True)
    # [{key, title, role, content, included, edited, drafted_at}]
    sections = Column(JSON, default=list)
    # The swimmer's goals as they were when the plan was marked final (a draft shows them live)
    goals = Column(JSON, nullable=True)
    status = Column(String, default="draft")             # draft / final
    finalised_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    swimmer = relationship("Swimmer")


# ---------------------------------------------------------------------------
# Workbooks: what each member of staff knows, written down
# ---------------------------------------------------------------------------

class WorkbookPage(Base):
    """One markdown page in a worker's workbook (see backend/services/workbooks.py).

    The page's text starts with a small header (title, kind, swimmers,
    confidence, summary...) that is copied into the columns below so pages can
    be listed and searched. Every save is a new PageRevision; nothing is
    overwritten. Pages belong to a club (and to a coach where they are one
    coach's own, such as session style).
    """
    __tablename__ = "workbook_pages"
    __table_args__ = (UniqueConstraint("club", "role", "path", name="uq_workbook_page_path"),)

    id = Column(Integer, primary_key=True, index=True)
    club = Column(String, nullable=False, default="default", index=True)
    coach = Column(String, nullable=True)
    role = Column(String, nullable=False, index=True)        # physiologist / analyst / ... / records
    path = Column(String, nullable=False)                    # e.g. swimmers/ruby-w.md
    title = Column(String, nullable=False)
    kind = Column(String, nullable=False, default="case")    # job / philosophy / case / journal / glossary / format / log / style ...
    summary = Column(Text, nullable=True)
    confidence = Column(String, nullable=True)               # hypothesis / seen-once / pattern
    swimmer_ids = Column(JSON, default=list)
    last_reviewed = Column(Date, nullable=True)
    locked = Column(JSON, default=list)                      # headings only the coach may change
    content = Column(Text, nullable=False, default="")
    version = Column(Integer, nullable=False, default=1)
    archived = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    revisions = relationship("PageRevision", back_populates="page", cascade="all, delete-orphan",
                             order_by="PageRevision.version")


class PageRevision(Base):
    """One saved version of a workbook page: who wrote it, why, and what prompted it."""
    __tablename__ = "page_revisions"
    __table_args__ = (UniqueConstraint("page_id", "version", name="uq_page_revision_version"),)

    id = Column(Integer, primary_key=True, index=True)
    page_id = Column(Integer, ForeignKey("workbook_pages.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    content = Column(Text, nullable=False, default="")
    author = Column(String, nullable=False)                  # a worker's role, or "coach"
    reason = Column(Text, nullable=True)                     # "after the 12 Nov debrief"
    trigger = Column(String, nullable=True, index=True)      # "thread:12", "debrief:88", "import:3" ...
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    page = relationship("WorkbookPage", back_populates="revisions")


class WorkbookSnapshot(Base):
    """A named point to come back to: every page's version at that moment."""
    __tablename__ = "workbook_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    club = Column(String, nullable=False, default="default", index=True)
    name = Column(String, nullable=False)
    versions = Column(JSON, nullable=False, default=dict)    # {page_id: version}
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ImportItem(Base):
    """One old session file in Maggie's import queue (backend/services/import_queue.py).

    Clean readings become sessions straight away; uncertain ones wait here for
    the coach with the reading, Maggie's doubts and the shorthand she wasn't
    sure of. The original file is only ever read.
    """
    __tablename__ = "import_items"
    __table_args__ = (UniqueConstraint("club", "sha1", name="uq_import_item_file"),)

    id = Column(Integer, primary_key=True, index=True)
    club = Column(String, nullable=False, default="default")
    path = Column(Text, nullable=False)
    sha1 = Column(String, nullable=False, index=True)
    period = Column(String, nullable=True, index=True)
    camp = Column(String, nullable=True)
    squad = Column(String, nullable=True)
    file_date = Column(Date, nullable=True)
    slot = Column(String, nullable=True)
    week_code = Column(String, nullable=True)
    status = Column(String, nullable=False, default="new", index=True)   # new / pending / imported / skipped / duplicate / failed
    method = Column(String, nullable=True)            # template / ai
    draft = Column(JSON, nullable=True)               # the reading, as a builder session
    totals = Column(JSON, nullable=True)
    notes = Column(JSON, default=list)
    flagged = Column(JSON, default=list)
    terms = Column(JSON, default=list)
    error = Column(Text, nullable=True)
    session_id = Column(Integer, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    # Uploaded files (the server cannot see the coach's Dropbox): their words, kept
    # so a reading can be done again, and what the sheets said about the session.
    text = Column(Text, nullable=True)
    meta = Column(JSON, nullable=True)                # {files, start, end, venue, groups}
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Prediction(Base):
    """Something a member of staff expects to happen, written so it can be checked.

    A race-time prediction ("Ruby 200 free under 2:10 at County") is checked
    in code against the results; anything else is marked by the coach. Each
    worker's track record says how far to trust them.
    """
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, index=True)
    club = Column(String, nullable=False, default="default", index=True)
    role = Column(String, nullable=False, index=True)
    statement = Column(Text, nullable=False)
    kind = Column(String, nullable=False, default="other")       # race_time / other
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=True, index=True)
    distance = Column(Integer, nullable=True)
    stroke = Column(String, nullable=True)                        # Freestyle / Backstroke / Breaststroke / Butterfly / IM
    course = Column(String(3), nullable=True)                     # SCM / LCM
    target_seconds = Column(Float, nullable=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="SET NULL"), nullable=True)
    due = Column(Date, nullable=True)
    outcome = Column(String, nullable=True, index=True)           # right / wrong / no result
    actual = Column(Text, nullable=True)
    trigger = Column(String, nullable=True)
    checked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PlanDoc(Base):
    """The Season Planner's saved documents (the coach's planner, run inside the app).

    "plan" holds the season (groups, weeks, phases, loads, meets, camps,
    personal changes); "roster" holds the swimmers as the planner sees them.
    Stored exactly as the planner writes them; backend/services/season_planner.py
    works out each week's plan from them for the staff and the load counter.
    """
    __tablename__ = "plan_docs"
    __table_args__ = (UniqueConstraint("club", "squad", "key", name="uq_plan_doc"),)

    id = Column(Integer, primary_key=True, index=True)
    club = Column(String, nullable=False, default="default")
    squad = Column(String, nullable=False, default="")
    key = Column(String, nullable=False)                 # plan / roster
    data = Column(JSON, nullable=False)
    revision = Column(Integer, nullable=False, default=1)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PlanVersion(Base):
    """A named version of the season plan the coach can go back to."""
    __tablename__ = "plan_versions"

    id = Column(Integer, primary_key=True, index=True)
    club = Column(String, nullable=False, default="default")
    squad = Column(String, nullable=False, default="")
    name = Column(String, nullable=True)
    saved_at = Column(String, nullable=True)
    plan = Column(JSON, nullable=False)
    roster = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerNameAlias(Base):
    """What the phone writes when the coach says a swimmer's name, learned from
    the coach's taps on the spoken register: "Neve" is Niamh, "Olly" is Oliver.
    No foreign key, so removing a swimmer never trips over an old alias."""
    __tablename__ = "swimmer_name_aliases"

    id = Column(Integer, primary_key=True, index=True)
    heard = Column(String, nullable=False, unique=True)      # lower case, single spaces
    swimmer_id = Column(Integer, nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class JessDraft(Base):
    """A session Jess drafted, kept so she can learn from what the coach changed.

    When the coach marks the session Ready (or it is swum), the draft is compared
    with what the coach ended up with; the differences become lessons on Jess's
    style/learned-from-your-changes.md page. ``outcome`` says what was found:
    kept (unchanged), changed (lessons taken), own (the coach wrote their own),
    superseded (a later draft replaced it).
    """
    __tablename__ = "jess_drafts"

    id = Column(Integer, primary_key=True, index=True)
    # No foreign key: a deleted session just leaves an old draft behind.
    session_id = Column(Integer, nullable=False, index=True)
    brief = Column(Text, nullable=True)
    text = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    learned_at = Column(DateTime(timezone=True), nullable=True)
    outcome = Column(String, nullable=True)
    lesson = Column(Text, nullable=True)


# ---------------------------------------------------------------------------
# The swimmer side (docs/design/swimmer-view.md). Swimmers sign in with an
# invite link and a PIN and see their own training, read-only, plus goals of
# their own. Nothing here is read by the coach's staff (the AI workers): only
# backend/routers/me.py, backend/routers/swimmer_access.py and
# backend/services/swimmer_side.py touch these tables, and a test holds that.
# ---------------------------------------------------------------------------

class SwimmerAccess(Base):
    """One sign-in for one swimmer: the invite link (kept only as a hash), their PIN
    (hashed) and whether it still works. Revoking it stops their next request."""
    __tablename__ = "swimmer_access"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False, default="swimmer")      # swimmer (parent comes after the pilot)
    invite_hash = Column(String, nullable=False, unique=True, index=True)
    pin_hash = Column(String, nullable=True)                      # set by the swimmer on first use
    failed_pins = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default="active")     # active / locked / revoked
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    last_seen = Column(DateTime(timezone=True), nullable=True)


class SwimmerRulesAcceptance(Base):
    """Who accepted which version of the rules page, and when."""
    __tablename__ = "swimmer_rules_acceptances"

    id = Column(Integer, primary_key=True, index=True)
    access_id = Column(Integer, ForeignKey("swimmer_access.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(String, nullable=False)
    accepted_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerOwnGoal(Base):
    """A goal the swimmer set for themselves. Separate from swimmer_targets (the
    coach's goals): the coach can read these but never change them, and they never
    go into the Season Planner or the athlete plan."""
    __tablename__ = "swimmer_own_goals"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    label = Column(String, nullable=False)
    detail = Column(Text, nullable=True)
    by_when = Column(String, nullable=True)                       # "Winter Open", "March", a date in words
    status = Column(String, nullable=False, default="active")     # suggested (by a land coach) / active / achieved / dropped
    held = Column(Boolean, nullable=False, default=False)         # failed the message check: the coach doesn't see it
    # training / racing / meet (a gala the swimmer is aiming at: meet_id says which) / land
    kind = Column(String, nullable=True, default="training")
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="SET NULL"), nullable=True)
    # A land goal tied to an exercise, so the log shows how close they are:
    # {"name": "Pull-ups", "measure": "reps", "value": 10} ("reps" too, for a weight)
    target = Column(JSON(none_as_null=True), nullable=True)
    suggested_by = Column(Integer, nullable=True)                 # the land coach who suggested it
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    closed_at = Column(DateTime(timezone=True), nullable=True)


class SwimmerMeetPlan(Base):
    """A gala the swimmer says they're going to: how much it matters to them (A / B / C)
    and the events they mean to swim. Theirs alone: the coach's entries are separate."""
    __tablename__ = "swimmer_meet_plans"
    __table_args__ = (UniqueConstraint("swimmer_id", "meet_id", name="uq_swimmer_meet_plan"),)

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    going = Column(Boolean, nullable=False, default=True)
    priority = Column(String(1), nullable=True)                   # A / B / C
    events = Column(JSON, nullable=True)                          # ["100 Freestyle", ...]
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SwimmerGoalUpdate(Base):
    """A dated note on progress towards one of the swimmer's own goals, with a 1-5
    rating. A rating with no words is fine."""
    __tablename__ = "swimmer_goal_updates"

    id = Column(Integer, primary_key=True, index=True)
    goal_id = Column(Integer, ForeignKey("swimmer_own_goals.id", ondelete="CASCADE"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)
    text = Column(Text, nullable=True)
    held = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class BorderLog(Base):
    """Free text from the swimmer side that was held back because it read like a
    message (contact details, links, "message me"). Kept for the welfare officer."""
    __tablename__ = "border_log"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, nullable=True, index=True)
    access_id = Column(Integer, nullable=True)
    where = Column(String, nullable=False)                        # goal / goal_update
    text = Column(Text, nullable=False)
    reasons = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerGuideSeen(Base):
    """A guide on the swimmer side that this sign-in has read and put away, so it
    doesn't open again on another phone. `guide` carries a version: a rewritten
    guide is shown once more."""
    __tablename__ = "swimmer_guides_seen"

    id = Column(Integer, primary_key=True, index=True)
    access_id = Column(Integer, ForeignKey("swimmer_access.id", ondelete="CASCADE"), nullable=False, index=True)
    guide = Column(String, nullable=False)
    seen_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerSharing(Base):
    """One sharing agreement: whether a kind of the swimmer's own writing (notes,
    trackers) goes to their coach. It's on only when the swimmer, a parent (under
    18s) and the coach have all agreed. Anyone stopping it clears every agreement."""
    __tablename__ = "swimmer_sharing"
    __table_args__ = (UniqueConstraint("swimmer_id", "kind", name="uq_swimmer_sharing_kind"),)

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False)                         # notes / trackers / land / land_ai
    swimmer_at = Column(DateTime(timezone=True), nullable=True)
    parent_at = Column(DateTime(timezone=True), nullable=True)
    coach_at = Column(DateTime(timezone=True), nullable=True)


class SwimmerSharingEvent(Base):
    """Every turn on or off of a sharing agreement, for the welfare officer."""
    __tablename__ = "swimmer_sharing_events"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    who = Column(String, nullable=False)                          # swimmer / parent / coach
    action = Column(String, nullable=False)                       # on / off
    at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerNote(Base):
    """A swimmer's note on something in their view: a line of a session sheet, a
    session, a race, a meet, a plan week or a day. The swimmer's own: it reaches the
    coach only if a sharing agreement was on when it was written (shared_at)."""
    __tablename__ = "swimmer_notes"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    access_id = Column(Integer, nullable=True)
    subject_kind = Column(String, nullable=False)                 # line / session / swim / meet / week / day
    subject_key = Column(String, nullable=False, index=True)      # "swim:44", "line:12:<hash>", "week:2026-12-21"
    subject_label = Column(String, nullable=False)                # what it's on, as the swimmer saw it
    subject_context = Column(String, nullable=True)               # where that was: "Tue 15 Dec · 17:30 Aerobic"
    subject_date = Column(Date, nullable=True)
    match_key = Column(String, nullable=True, index=True)         # the same set or event elsewhere
    text = Column(Text, nullable=True)
    # How it went, each out of 5 to one decimal: {"attitude": 4, "feel": 3.5}. Which
    # ones depend on what the note is on (swimmer_notes.RATINGS).
    ratings = Column(JSON, nullable=True)
    private = Column(Boolean, nullable=False, default=False)      # "just for me", even with sharing on
    held = Column(Boolean, nullable=False, default=False)         # read like a message, so kept back
    shared_at = Column(DateTime(timezone=True), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerTracker(Base):
    """Something the swimmer chose to track: a time, a number, a 1-10 scale, yes/no or words."""
    __tablename__ = "swimmer_trackers"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False)
    kind = Column(String, nullable=False)                         # time / number / scale / yesno / words
    unit = Column(String, nullable=True)
    private = Column(Boolean, nullable=False, default=False)
    archived = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerTrackerValue(Base):
    """One value for a tracker, logged with a note (which says what it was on)."""
    __tablename__ = "swimmer_tracker_values"

    id = Column(Integer, primary_key=True, index=True)
    tracker_id = Column(Integer, ForeignKey("swimmer_trackers.id", ondelete="CASCADE"), nullable=False, index=True)
    note_id = Column(Integer, ForeignKey("swimmer_notes.id", ondelete="CASCADE"), nullable=False, index=True)
    swimmer_id = Column(Integer, nullable=False, index=True)
    value_num = Column(Float, nullable=True)
    value_text = Column(String, nullable=True)
    shared_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerLandSession(Base):
    """Something the swimmer did out of the pool: gym, circuits, mobility, a run
    (docs/design/swimmer-view.md, Land training; services/swimmer_land.py). The coach
    only ever reads `shared_copy`, what was shared when it was saved, so a later
    private change can't reach them. No member of staff reads this table."""
    __tablename__ = "swimmer_land_sessions"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    access_id = Column(Integer, nullable=True)
    date = Column(Date, nullable=False, index=True)
    part = Column(String, nullable=True)                          # am / pm / eve
    kind = Column(String, nullable=False)                         # gym / circuits / core / ...
    title = Column(String, nullable=True)
    minutes = Column(Integer, nullable=True)
    set_by = Column(String, nullable=True)                        # me / school / gym_coach / physio / other
    # [{"name": "Squat", "measure": "weight", "sets": [{"kg": 60, "reps": 5}]}]
    exercises = Column(JSON, nullable=False, default=list)
    ratings = Column(JSON, nullable=True)                         # out of 5 to one decimal: {"effort": 3.5}
    soreness = Column(JSON, nullable=True)                        # [{"area": "shoulder", "side": "left", "level": 2}]
    notes = Column(Text, nullable=True)
    private = Column(Boolean, nullable=False, default=False)      # "just for me", even with sharing on
    held = Column(Boolean, nullable=False, default=False)         # read like a message, so kept back
    shared_copy = Column(JSON(none_as_null=True), nullable=True)
    shared_at = Column(DateTime(timezone=True), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)   # only a shared one is kept, emptied
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class LandTrainingShared(Base):
    """The facts of a land session a swimmer agreed the coach's AI staff may use: no
    name, no notes. This copy is all the staff may ever read of the swimmer side. It
    goes as soon as anyone turns that agreement off."""
    __tablename__ = "land_training_shared"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id = Column(Integer, nullable=False, unique=True)      # the swimmer's own session it was copied from
    date = Column(Date, nullable=False, index=True)
    facts = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SwimmerLandRoutine(Base):
    """A land session the swimmer does often, saved to start the next one from."""
    __tablename__ = "swimmer_land_routines"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    minutes = Column(Integer, nullable=True)
    set_by = Column(String, nullable=True)
    exercises = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class LandPlanShared(Base):
    """What's coming up in a swimmer's land training, for the coach's AI staff: the
    facts of the sessions set for them and their land goals. Kept only while the
    swimmer lets the staff use their land training, like LandTrainingShared."""
    __tablename__ = "land_plan_shared"

    id = Column(Integer, primary_key=True, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False)                         # set / goal
    facts = Column(JSON, nullable=False)


class LandCoach(Base):
    """Someone who sets land training: the club's own, or one a swimmer brought. One
    sign-in (an invite link, kept as a hash, and their PIN), and it opens nothing by
    itself: they see a swimmer only through an agreed LandCoachLink."""
    __tablename__ = "land_coaches"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    kind = Column(String, nullable=False)                         # club / personal
    invite_hash = Column(String, nullable=False, unique=True, index=True)
    pin_hash = Column(String, nullable=True)
    failed_pins = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default="active")     # active / locked / revoked
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_seen = Column(DateTime(timezone=True), nullable=True)


class LandCoachLink(Base):
    """One swimmer letting one land coach see their training. On only when the swimmer,
    a parent (under 18s) and the coach have all agreed. Anyone stopping it clears it."""
    __tablename__ = "land_coach_links"
    __table_args__ = (UniqueConstraint("land_coach_id", "swimmer_id", name="uq_land_coach_swimmer"),)

    id = Column(Integer, primary_key=True, index=True)
    land_coach_id = Column(Integer, ForeignKey("land_coaches.id", ondelete="CASCADE"), nullable=False, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    swimmer_at = Column(DateTime(timezone=True), nullable=True)
    parent_at = Column(DateTime(timezone=True), nullable=True)
    coach_at = Column(DateTime(timezone=True), nullable=True)
    shown_note_ids = Column(JSON(none_as_null=True), nullable=True)   # right-now notes the coach chose to show them


class LandSetSession(Base):
    """A land session a land coach set for a swimmer, to do and log against."""
    __tablename__ = "land_set_sessions"

    id = Column(Integer, primary_key=True, index=True)
    land_coach_id = Column(Integer, ForeignKey("land_coaches.id", ondelete="CASCADE"), nullable=False, index=True)
    swimmer_id = Column(Integer, ForeignKey("swimmers.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(Date, nullable=True)                            # the day it's meant for, if any
    title = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    minutes = Column(Integer, nullable=True)
    exercises = Column(JSON, nullable=False, default=list)        # as SwimmerLandSession's
    note = Column(Text, nullable=True)                            # how to do it: training words only
    status = Column(String, nullable=False, default="open")       # open / done / skipped
    paused = Column(Boolean, nullable=False, default=False)       # by the swimmer's coach: hidden from the swimmer
    done_session_id = Column(Integer, nullable=True)              # what the swimmer logged for it
    done_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class TermsAcceptance(Base):
    """Who agreed to which version of the terms (services/terms.py), and when. A
    swimmer's own is in SwimmerRulesAcceptance, with their sign-in."""
    __tablename__ = "terms_acceptances"
    __table_args__ = (UniqueConstraint("who", "ref_id", "version", name="uq_terms_acceptance"),)

    id = Column(Integer, primary_key=True, index=True)
    who = Column(String, nullable=False)                          # land_coach / coach
    ref_id = Column(Integer, nullable=False, default=0)
    version = Column(String, nullable=False)
    accepted_at = Column(DateTime(timezone=True), server_default=func.now())


class ClubHubRegister(Base):
    """A register the club hub has (services/club_hub_registers.py), as last applied here.

    The hub keeps one register per session for the club: saved here, in the hub, or found on Club
    Organiser. Each change there has a revision; the newest applied here is where the next read starts.
    """
    __tablename__ = "club_hub_registers"

    id = Column(Integer, primary_key=True, index=True)
    hub_session = Column(String, nullable=False)
    date = Column(Date, nullable=False)
    revision = Column(Integer, nullable=False, index=True)
    origin = Column(String, nullable=True)                 # hub / coaching-assistant / club-organiser / club-organiser-correction
    session_id = Column(Integer, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    note = Column(Text, nullable=True)                      # what was changed here, or why it matched no session
    applied_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("hub_session", "date", name="uq_club_hub_register"),)
