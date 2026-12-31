from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./coaching.db")
# psycopg3 requires postgresql+psycopg:// dialect prefix
if DATABASE_URL.startswith("postgresql://") or DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1).replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def _portable_column_type(column_type: str, dialect_name: str) -> str:
    """Translate legacy SQLite migration types for the active database."""
    if dialect_name == "postgresql":
        upper = column_type.upper()
        if upper == "DATETIME":
            return "TIMESTAMP WITH TIME ZONE"
        if upper == "BOOLEAN DEFAULT 0":
            return "BOOLEAN DEFAULT FALSE"
    return column_type


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from backend import models  # noqa: F401 — ensures models register with Base
    Base.metadata.create_all(bind=engine)
    _apply_migrations()


def _apply_migrations():
    """
    Add any columns/tables that exist in the models but are missing from the DB.
    Safe to run on every startup — skips anything that already exists.
    """
    from sqlalchemy import text, inspect
    insp = inspect(engine)

    with engine.connect() as conn:
        # Helper: add a column if it doesn't exist
        def add_col(table, column, col_type):
            existing = [c["name"] for c in insp.get_columns(table)]
            if column not in existing:
                portable_type = _portable_column_type(col_type, conn.dialect.name)
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {portable_type}"))
                conn.commit()

        # Session files uploaded to Maggie rather than read from a folder
        if "import_items" in insp.get_table_names():
            add_col("import_items", "text", "TEXT")
            add_col("import_items", "meta", "JSON")

        # The home-page notice for a club hub change, once dismissed
        if "club_hub_changes" in insp.get_table_names():
            add_col("club_hub_changes", "dismissed_at", "DATETIME")

        if "swimmers" in insp.get_table_names():
            add_col("swimmers", "course_bias", "VARCHAR")
            add_col("swimmers", "updated_at", "DATETIME")
            add_col("swimmers", "status", "VARCHAR DEFAULT 'active'")
            add_col("swimmers", "para_class", "VARCHAR")
            add_col("swimmers", "para_class_status", "VARCHAR")
            add_col("swimmers", "considerations", "TEXT")

        # A swimmer's goals: one list for the swimmer's page, the planner and the athlete plan
        if "swimmer_targets" in insp.get_table_names():
            add_col("swimmer_targets", "event", "VARCHAR")
            add_col("swimmer_targets", "course", "VARCHAR(2)")
            add_col("swimmer_targets", "meet_id", "INTEGER")
            add_col("swimmer_targets", "plan_ref", "VARCHAR")
        if "swimmer_plans" in insp.get_table_names():
            add_col("swimmer_plans", "goals", "JSON")

        if "sessions" in insp.get_table_names():
            add_col("sessions", "start_time", "VARCHAR")
            add_col("sessions", "end_time", "VARCHAR")
            add_col("sessions", "status", "VARCHAR DEFAULT 'completed'")
            add_col("sessions", "builder", "JSON")
            add_col("sessions", "audience", "JSON")
            add_col("sessions", "as_swum", "JSON")
            add_col("sessions", "targets", "JSON")
            add_col("sessions", "plan_ready_at", "DATETIME")
            add_col("sessions", "taken_by_other", "BOOLEAN DEFAULT 0")
            add_col("sessions", "taken_by", "VARCHAR")
            add_col("sessions", "extra_session", "BOOLEAN DEFAULT 0")
            add_col("sessions", "debrief_skipped_at", "TIMESTAMP WITH TIME ZONE")
            add_col("session_notes", "kind", "VARCHAR")
            add_col("session_notes", "tagged_by", "VARCHAR")

        if "meets" in insp.get_table_names():
            add_col("meets", "hub_meet_id", "VARCHAR")
            add_col("meets", "hub_days", "JSON")
            add_col("meets", "hub_hidden", "BOOLEAN DEFAULT 0")
            add_col("swimmers", "private_swimmer", "BOOLEAN DEFAULT 0")
            add_col("swim_times", "hub_result_id", "INTEGER")

        if "qualification_standard_sets" in insp.get_table_names():
            add_col("qualification_standard_sets", "hub_key", "VARCHAR")

        if "session_entries" in insp.get_table_names():
            add_col("session_entries", "response", "VARCHAR")

        if "session_presentation_settings" in insp.get_table_names():
            add_col("session_presentation_settings", "effort_scale", "VARCHAR")
            add_col("session_presentation_settings", "club_colour", "VARCHAR")
            add_col("session_presentation_settings", "import_roots", "JSON")
            add_col("session_presentation_settings", "custom_scales", "JSON")
            add_col("session_presentation_settings", "hidden_scales", "JSON")
            add_col("session_presentation_settings", "level_names", "JSON")
            add_col("session_presentation_settings", "hub_level_names", "JSON")
            add_col("sessions", "pool_slot_id", "INTEGER")
            add_col("sessions", "cancel_reason", "TEXT")
            add_col("sessions", "course", "VARCHAR")
            add_col("sessions", "energy_analysis", "JSON")
            add_col("sessions", "microcycle_id", "INTEGER")
            add_col("sessions", "session_sequence", "INTEGER")
            add_col("sessions", "cycle_code", "VARCHAR")
            add_col("sessions", "register_revision", "VARCHAR")
            add_col("sessions", "register_client_saved_at", "TIMESTAMP WITH TIME ZONE")
            add_col("sessions", "register_saved_at", "TIMESTAMP WITH TIME ZONE")

        if "session_groups" in insp.get_table_names():
            add_col("session_groups", "volume_breakdown", "JSON")

        if "pool_slots" in insp.get_table_names():
            add_col("pool_slots", "end_time", "VARCHAR")
            add_col("pool_slots", "hub_slot_id", "VARCHAR")
            add_col("pool_slots", "venue", "VARCHAR")
            add_col("pool_slots", "course", "VARCHAR")
            add_col("pool_slots", "lanes", "INTEGER")
            add_col("pool_slots", "has_blocks", "BOOLEAN")
            add_col("pool_slots", "pool_config", "VARCHAR")
            add_col("pool_slots", "alternate_ends", "BOOLEAN DEFAULT 0")

        if "meets" in insp.get_table_names():
            add_col("meets", "date_to", "DATE")
            add_col("meets", "course", "VARCHAR")
            add_col("meets", "level", "VARCHAR")
            add_col("meets", "licence_level", "INTEGER")
            add_col("meets", "results_names", "JSON")
            add_col("meets", "warm_up_time", "VARCHAR")
            add_col("meets", "created_at", "DATETIME")
            add_col("meets", "results_prompt_dismissed_at", "DATETIME")
            add_col("meets", "entry_rule", "VARCHAR")
            add_col("meets", "entry_note", "TEXT")

        if "swim_times" in insp.get_table_names():
            add_col("swim_times", "meet_id", "INTEGER")
            add_col("swim_times", "lanewatch_log_id", "VARCHAR")
            add_col("swim_times", "lanewatch_paired_by", "VARCHAR")

        if "session_debriefs" in insp.get_table_names():
            add_col("session_debriefs", "proposals", "JSON")
            add_col("session_debriefs", "committed_at", "DATETIME")

        if "meet_targets" in insp.get_table_names():
            add_col("meet_targets", "target_times", "JSON")
            add_col("meet_targets", "notes", "TEXT")

        if "swimmer_observations" in insp.get_table_names():
            add_col("swimmer_observations", "energy_zone", "VARCHAR")
            add_col("swimmer_observations", "ai_summary", "TEXT")
            add_col("swimmer_observations", "session_id", "INTEGER")

        if "coaching_conversations" in insp.get_table_names():
            add_col("coaching_conversations", "profile_id", "INTEGER")

        if "ai_threads" in insp.get_table_names():
            add_col("ai_threads", "rolling_summary", "TEXT")
            add_col("ai_threads", "summarized_through_message_id", "INTEGER")
            add_col("ai_threads", "summary_updated_at", "DATETIME")

        # The main chat is a staff meeting: who answered, and the buttons they gave
        if "coach_ai_messages" in insp.get_table_names():
            add_col("coach_ai_messages", "speaker", "VARCHAR")
            add_col("coach_ai_messages", "links", "JSON")
            add_col("coach_ai_messages", "note_ids", "JSON")
            add_col("coach_ai_messages", "panels", "JSON")
            add_col("coach_ai_messages", "depth", "VARCHAR")

        if "training_macros" in insp.get_table_names():
            add_col("training_macros", "season_id", "INTEGER")
            add_col("training_macros", "primary_meet_id", "INTEGER")
            add_col("training_macros", "sequence_index", "INTEGER DEFAULT 0")

        if "season_blocks" in insp.get_table_names():
            add_col("season_blocks", "sequence_index", "INTEGER DEFAULT 0")

        if "microcycles" in insp.get_table_names():
            add_col("microcycles", "sequence_index", "INTEGER DEFAULT 0")

        if "qualification_standards" in insp.get_table_names():
            add_col("qualification_standards", "birth_year_min", "INTEGER")
            add_col("qualification_standards", "birth_year_max", "INTEGER")

        if "profile_wizard_drafts" in insp.get_table_names():
            add_col("profile_wizard_drafts", "staff_questions", "JSON")

        if "staff_notes" in insp.get_table_names():
            add_col("staff_notes", "proposed_action", "JSON")
            add_col("staff_notes", "undo", "JSON")
            add_col("staff_notes", "anchor", "JSON")
            add_col("staff_notes", "flag", "VARCHAR")
            add_col("staff_notes", "useful", "BOOLEAN")
            add_col("staff_notes", "action_status", "VARCHAR")
            add_col("staff_notes", "action_result", "TEXT")
            add_col("staff_notes", "options", "JSON")
            add_col("staff_notes", "decision", "TEXT")
            add_col("staff_notes", "decided_at", "TIMESTAMP")

        if "planning_pathways" in insp.get_table_names():
            add_col("planning_pathways", "qualification_standard_set_id", "INTEGER")

        if "planning_recommendations" in insp.get_table_names():
            add_col("planning_recommendations", "updated_at", "TIMESTAMP")
            add_col("planning_recommendations", "last_seen_at", "TIMESTAMP")
            add_col("planning_recommendations", "follow_up_at", "TIMESTAMP")
            add_col("planning_recommendations", "accepted_at", "TIMESTAMP")
            add_col("planning_recommendations", "actioned_at", "TIMESTAMP")
            add_col("planning_recommendations", "occurrence_count", "INTEGER DEFAULT 1")
            add_col("planning_recommendations", "coach_note", "TEXT")
            add_col("planning_recommendations", "discussion_thread_id", "INTEGER")
