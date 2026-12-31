import asyncio
import contextlib
import logging
import os

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from backend.database import init_db
from backend.routers import swimmers, sessions, times, meets, ai, periodization, schedule, coaching_context, ai_chat, coaching_notes, session_debriefs
from backend.services.meet_links import link_swims_to_meets_on_startup
from backend.services.relays import move_relays_out_on_startup
from backend.services.event_normalizer import recanonicalise_events_on_startup
from backend.routers import auth, benchmarks, season, skills, dashboard, cohorts, planning_agent, qualification_standards, session_presentation, coach_checkins, ai_operations, session_debriefs, staff, lanewatch, swimmer_plans, groups, session_workshops, coach_guidance, session_builder, workbooks, history_import, season_planner, setup, target_sets, current_notes, goals, session_moves, jobs, me, me_notes, me_land, land_coach, land_coaches, swimmer_access, club_organiser, club_hub
from backend.services.ai_operations import recover_interrupted_operations, run_operation_worker
from backend.auth_dep import verify_token


def _migrate_season_blocks():
    """Add new columns to season_blocks and training_macros if missing."""
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine
    insp = sa_inspect(engine)
    tables = insp.get_table_names()

    if "season_blocks" in tables:
        cols = [c["name"] for c in insp.get_columns("season_blocks")]
        with engine.connect() as conn:
            if "squad" not in cols:
                conn.execute(text("ALTER TABLE season_blocks ADD COLUMN squad VARCHAR"))
            if "group_intents" not in cols:
                conn.execute(text("ALTER TABLE season_blocks ADD COLUMN group_intents JSON"))
            if "macro_id" not in cols:
                conn.execute(text("ALTER TABLE season_blocks ADD COLUMN macro_id INTEGER REFERENCES training_macros(id)"))
            conn.commit()


def _migrate_swimmer_goals():
    """A swimmer's own goals got a kind (training, racing, or a gala they're aiming at).
    Here rather than in database.py: only the swimmer side and startup name its tables."""
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine

    insp = sa_inspect(engine)
    if "swimmer_own_goals" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("swimmer_own_goals")}
    with engine.connect() as conn:
        if "kind" not in cols:
            conn.execute(text("ALTER TABLE swimmer_own_goals ADD COLUMN kind VARCHAR DEFAULT 'training'"))
        if "meet_id" not in cols:
            conn.execute(text("ALTER TABLE swimmer_own_goals ADD COLUMN meet_id INTEGER"))
        if "target" not in cols:
            conn.execute(text("ALTER TABLE swimmer_own_goals ADD COLUMN target JSON"))
        if "suggested_by" not in cols:
            conn.execute(text("ALTER TABLE swimmer_own_goals ADD COLUMN suggested_by INTEGER"))
        conn.commit()
    if "swimmer_notes" in insp.get_table_names():
        note_cols = {c["name"] for c in insp.get_columns("swimmer_notes")}
        if "ratings" not in note_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE swimmer_notes ADD COLUMN ratings JSON"))
                conn.commit()


def _migrate_sessions():
    """Add missing columns to sessions if they don't exist."""
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine

    insp = sa_inspect(engine)
    if "sessions" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("sessions")}
    additions = [
        ("start_time",        "VARCHAR"),
        ("end_time",          "VARCHAR"),
        ("individual_mods",   "JSON"),
        ("course",            "VARCHAR(3)"),
        ("status",            "VARCHAR DEFAULT 'completed'"),
        ("pool_slot_id",      "INTEGER REFERENCES pool_slots(id)"),
        ("cancel_reason",     "TEXT"),
        ("register_group_count", "INTEGER"),
        ("energy_analysis", "JSON"),
        ("microcycle_id", "INTEGER REFERENCES microcycles(id)"),
        ("session_sequence", "INTEGER"),
        ("cycle_code", "VARCHAR"),
        ("tags", "JSON"),
        ("created_at",        "TIMESTAMP WITH TIME ZONE DEFAULT NOW()"),
    ]
    with engine.connect() as conn:
        for col, col_type in additions:
            if col not in cols:
                conn.execute(text(f"ALTER TABLE sessions ADD COLUMN {col} {col_type}"))
        conn.commit()


def _migrate_session_entries():
    """Add missing columns to session_entries if they don't exist."""
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine

    insp = sa_inspect(engine)
    if "session_entries" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("session_entries")}
    additions = [
        ("group_planned",       "INTEGER"),
        ("sub_group_planned",   "VARCHAR"),
        ("group_done",          "INTEGER"),
        ("sub_group_done",      "VARCHAR"),
        ("sets_completed",      "JSON"),
        ("coach_observation",   "TEXT"),
        ("ai_characterisation", "TEXT"),
        ("ai_expected_response","TEXT"),
        ("created_at",          "TIMESTAMP WITH TIME ZONE DEFAULT NOW()"),
    ]
    with engine.connect() as conn:
        for col, col_type in additions:
            if col not in cols:
                conn.execute(text(f"ALTER TABLE session_entries ADD COLUMN {col} {col_type}"))
        conn.commit()


def _migrate_planning_cohorts():
    """Create planning_cohorts table and add planning_cohort_id to swimmers."""
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine
    insp = sa_inspect(engine)
    tables = insp.get_table_names()

    if "planning_cohorts" not in tables:
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE planning_cohorts (
                    id SERIAL PRIMARY KEY,
                    name VARCHAR NOT NULL,
                    colour VARCHAR,
                    goals TEXT,
                    target_meet_ids JSON,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                )
            """))
            conn.commit()

    if "swimmers" in tables:
        cols = [c["name"] for c in insp.get_columns("swimmers")]
        if "planning_cohort_id" not in cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE swimmers ADD COLUMN planning_cohort_id INTEGER REFERENCES planning_cohorts(id)"))
                conn.commit()


def _migrate_threads():
    """Add thread_id column if missing, create default thread, migrate orphan messages."""
    from sqlalchemy.orm import Session as OrmSession
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine
    from backend import models

    insp = sa_inspect(engine)
    if "coach_ai_messages" in insp.get_table_names():
        cols = [c["name"] for c in insp.get_columns("coach_ai_messages")]
        if "thread_id" not in cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE coach_ai_messages ADD COLUMN thread_id INTEGER REFERENCES ai_threads(id)"))
                conn.commit()

    if "ai_threads" in insp.get_table_names():
        thread_cols = [c["name"] for c in insp.get_columns("ai_threads")]
        with engine.connect() as conn:
            if "thread_type" not in thread_cols:
                conn.execute(text("ALTER TABLE ai_threads ADD COLUMN thread_type VARCHAR DEFAULT 'general'"))
            if "macro_id" not in thread_cols:
                conn.execute(text("ALTER TABLE ai_threads ADD COLUMN macro_id INTEGER REFERENCES training_macros(id)"))
            conn.commit()

    with OrmSession(engine) as db:
        if db.query(models.AIThread).count() == 0:
            default = models.AIThread(name="Main")
            db.add(default)
            db.flush()
            db.query(models.CoachAIMessage).filter(
                models.CoachAIMessage.thread_id.is_(None)
            ).update({"thread_id": default.id})
            db.commit()


def _migrate_coach_checkins():
    """Add the profile-proposal columns to coach_checkins if missing."""
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine, _portable_column_type
    insp = sa_inspect(engine)
    if "coach_checkins" not in insp.get_table_names():
        return
    cols = [c["name"] for c in insp.get_columns("coach_checkins")]
    with engine.connect() as conn:
        if "proposals" not in cols:
            conn.execute(text("ALTER TABLE coach_checkins ADD COLUMN proposals JSON"))
        if "applied_at" not in cols:
            column_type = _portable_column_type("DATETIME", conn.dialect.name)
            conn.execute(text(f"ALTER TABLE coach_checkins ADD COLUMN applied_at {column_type}"))
        conn.commit()


def _backfill_cycle_coordinates():
    """Populate sequence numbers and unambiguous historical session links."""
    from sqlalchemy.orm import Session as OrmSession
    from backend.database import engine
    from backend.services.cycle_codes import backfill_session_links

    with OrmSession(engine) as db:
        backfill_session_links(db)
        db.commit()


def _seed_training_groups():
    """First run: turn the groups saved on macros into the squad's own groups."""
    from sqlalchemy.orm import Session as OrmSession
    from backend.database import engine
    from backend.services.groups import seed_from_macros

    with OrmSession(engine) as db:
        seed_from_macros(db)


def _ensure_register_uniqueness():
    """Merge legacy duplicate register rows, then enforce one row per swimmer/session."""
    from sqlalchemy import func, text
    from sqlalchemy.orm import Session as OrmSession
    from backend.database import engine
    from backend import models

    specifications = (
        (models.SessionEntry, (
            "attended", "group_planned", "sub_group_planned", "group_done",
            "sub_group_done", "sets_completed", "coach_observation",
            "ai_characterisation", "ai_expected_response",
        )),
        (models.SwimmerSessionLoad, (
            "session_date", "group_number", "sub_group_label", "volume_breakdown",
        )),
        (models.SwimmerObservation, (
            "obs_type", "date", "content", "energy_zone", "ai_summary",
        )),
    )
    with OrmSession(engine) as db:
        for model, fields in specifications:
            duplicates = db.query(model.session_id, model.swimmer_id).filter(
                model.session_id.isnot(None),
            ).group_by(model.session_id, model.swimmer_id).having(func.count(model.id) > 1).all()
            for session_id, swimmer_id in duplicates:
                rows = db.query(model).filter(
                    model.session_id == session_id,
                    model.swimmer_id == swimmer_id,
                ).order_by(model.id.desc()).all()
                keeper = rows[0]
                for older in rows[1:]:
                    for field in fields:
                        if getattr(keeper, field, None) is None and getattr(older, field, None) is not None:
                            setattr(keeper, field, getattr(older, field))
                    db.delete(older)
        db.commit()

    indexes = (
        ("uq_session_entry_session_swimmer", "session_entries"),
        ("uq_session_load_session_swimmer", "swimmer_session_loads"),
        ("uq_session_observation_session_swimmer", "swimmer_observations"),
    )
    with engine.connect() as conn:
        for name, table in indexes:
            conn.execute(text(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON {table} (session_id, swimmer_id)"
            ))
        conn.commit()


def _load_club_scales():
    """The club's own intensity scales, so the staff's notes show sets in them."""
    from backend.database import SessionLocal
    from backend.services.session_builder import load_scales
    try:
        with SessionLocal() as db:
            load_scales(db)
    except Exception:  # noqa: BLE001 - the standard scales still work
        pass


def _rezone_builder_sessions():
    """Past Session Builder sessions counted by zone under the current rules."""
    from backend.database import SessionLocal
    from backend.services.session_builder import rezone_builder_sessions
    try:
        with SessionLocal() as db:
            rezone_builder_sessions(db)
    except Exception:  # noqa: BLE001 - the app still starts; the next save re-counts a session
        logging.getLogger(__name__).exception("Re-counting Session Builder zones failed")


def _fill_missing_courses():
    """Swims at a gala with no pool length take the gala's (or one read from its name)."""
    from backend.database import SessionLocal
    from backend.services.target_times import fill_missing_courses
    try:
        with SessionLocal() as db:
            fill_missing_courses(db)
    except Exception:  # noqa: BLE001 - the app still starts; setting the gala's course fixes them
        logging.getLogger(__name__).exception("Filling in pool lengths failed")


def _migrate_coach_goals():
    """The coach's goals got a kind (training / racing). Their progress table comes from create_all."""
    from sqlalchemy import text, inspect as sa_inspect
    from backend.database import engine

    insp = sa_inspect(engine)
    if "swimmer_targets" not in insp.get_table_names():
        return
    if "kind" not in {c["name"] for c in insp.get_columns("swimmer_targets")}:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE swimmer_targets ADD COLUMN kind VARCHAR"))
            conn.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _migrate_season_blocks()
    _migrate_sessions()
    _migrate_swimmer_goals()
    _migrate_coach_goals()
    _migrate_session_entries()
    _migrate_planning_cohorts()
    _migrate_threads()
    _migrate_coach_checkins()
    _backfill_cycle_coordinates()
    _seed_training_groups()
    _ensure_register_uniqueness()
    _load_club_scales()
    _rezone_builder_sessions()
    move_relays_out_on_startup()
    recanonicalise_events_on_startup()
    link_swims_to_meets_on_startup()
    _fill_missing_courses()
    operation_worker = None
    if os.getenv("AI_OPERATION_WORKER_ENABLED", "true").lower() not in {"0", "false", "no"}:
        recover_interrupted_operations()
        operation_worker = asyncio.create_task(run_operation_worker())
    hub_sync = register_sync = None
    if os.getenv("CLUB_HUB_SYNC_ENABLED", "true").lower() not in {"0", "false", "no"}:
        from backend.services.club_hub import run_sync_loop
        hub_sync = asyncio.create_task(run_sync_loop())
        from backend.services.club_hub_registers import run_loop as run_register_loop
        register_sync = asyncio.create_task(run_register_loop())
    try:
        yield
    finally:
        if register_sync:
            register_sync.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await register_sync
        if hub_sync:
            hub_sync.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await hub_sync
        if operation_worker:
            operation_worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await operation_worker


app = FastAPI(
    title="LaneWatch AI",
    description="Poolside intelligence for swimming coaches and squads",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/auth", tags=["Auth"])

_auth = [Depends(verify_token)]
app.include_router(swimmers.router, prefix="/swimmers", tags=["Swimmers"], dependencies=_auth)
app.include_router(sessions.router, prefix="/sessions", tags=["Sessions"], dependencies=_auth)
app.include_router(times.router, prefix="/times", tags=["Times"], dependencies=_auth)
app.include_router(meets.router, prefix="/meets", tags=["Meets"], dependencies=_auth)
app.include_router(ai.router, prefix="/ai", tags=["AI"], dependencies=_auth)
app.include_router(periodization.router, prefix="/periodization", tags=["Periodization"], dependencies=_auth)
app.include_router(schedule.router, prefix="/schedule", tags=["Schedule"], dependencies=_auth)
app.include_router(coaching_context.router, prefix="/coaching-context", tags=["Coaching Context"], dependencies=_auth)
app.include_router(ai_chat.router, prefix="/ai-chat", tags=["AI Chat"], dependencies=_auth)
app.include_router(coaching_notes.router, prefix="/coaching-notes", tags=["Coaching Notes"], dependencies=_auth)
app.include_router(benchmarks.router, prefix="/benchmarks", tags=["Benchmarks"], dependencies=_auth)
app.include_router(season.router, prefix="/season", tags=["Season Plan"], dependencies=_auth)
app.include_router(skills.router, prefix="/skills", tags=["Skills"], dependencies=_auth)
app.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"], dependencies=_auth)
app.include_router(cohorts.router, prefix="/cohorts", tags=["Cohorts"], dependencies=_auth)
app.include_router(planning_agent.router, prefix="/planning-agent", tags=["Planning Agent"], dependencies=_auth)
app.include_router(qualification_standards.router, prefix="/qualification-standards", tags=["Qualification Standards"], dependencies=_auth)
app.include_router(session_presentation.router, prefix="/session-presentation", tags=["Session Presentation"], dependencies=_auth)
app.include_router(coach_checkins.router, prefix="/coach-checkins", tags=["Coach Check-ins"], dependencies=_auth)
app.include_router(ai_operations.router, prefix="/ai-operations", tags=["AI Operations"], dependencies=_auth)
app.include_router(session_debriefs.router, prefix="/session-debriefs", tags=["Session Debriefs"], dependencies=_auth)
app.include_router(staff.router, prefix="/staff", tags=["Staff"], dependencies=_auth)
app.include_router(lanewatch.router, prefix="/lanewatch", tags=["LaneWatch"], dependencies=_auth)
app.include_router(lanewatch.public_router, prefix="/lanewatch-connect", tags=["LaneWatch"])
app.include_router(swimmer_plans.router, prefix="/swimmer-plans", tags=["Swimmer plans"], dependencies=_auth)
app.include_router(groups.router, prefix="/groups", tags=["Training groups"], dependencies=_auth)
app.include_router(session_workshops.router, prefix="/session-workshops", tags=["Session workshops"], dependencies=_auth)
app.include_router(session_builder.router, prefix="/session-builder", tags=["Session builder"], dependencies=_auth)
app.include_router(workbooks.router, prefix="/workbooks", tags=["Workbooks"], dependencies=_auth)
app.include_router(history_import.router, prefix="/history-import", tags=["History import"], dependencies=_auth)
app.include_router(season_planner.router, prefix="/season-planner", tags=["Season planner"], dependencies=_auth)
app.include_router(setup.router, prefix="/setup", tags=["Setup"], dependencies=_auth)
app.include_router(coach_guidance.router, prefix="/coach-guidance", tags=["Coach guidance"], dependencies=_auth)
app.include_router(target_sets.router, prefix="/target-sets", tags=["Target sets"], dependencies=_auth)
app.include_router(current_notes.router, prefix="/current-notes", tags=["Current notes"], dependencies=_auth)
app.include_router(goals.router, prefix="/goals", tags=["Goals"], dependencies=_auth)
app.include_router(session_moves.router, prefix="/session-moves", tags=["Session moves"], dependencies=_auth)
app.include_router(jobs.router, prefix="/jobs", tags=["Jobs"], dependencies=_auth)
app.include_router(swimmer_access.router, prefix="/swimmer-access", tags=["Swimmer access"], dependencies=_auth)
app.include_router(club_organiser.router, prefix="/club-organiser", tags=["Club Organiser"], dependencies=_auth)
app.include_router(club_hub.router, prefix="/club-hub", tags=["Club hub"], dependencies=_auth)
# The swimmer side checks its own tokens (backend/routers/me.py); coach tokens don't get in.
app.include_router(me.router, prefix="/me", tags=["Swimmer side"])
app.include_router(me_notes.router, prefix="/me", tags=["Swimmer side"])
app.include_router(me_land.router, prefix="/me", tags=["Swimmer side"])
app.include_router(land_coaches.router, prefix="/land-coaches", tags=["Land coaches"], dependencies=_auth)
app.include_router(land_coach.router, prefix="/land-coach", tags=["Land coach side"])


@app.get("/health")
def health():
    return {"status": "ok"}
