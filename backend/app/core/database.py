from collections.abc import Generator

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import DATABASE_URL
from backend.app.models import AttendanceRecord
from backend.app.models.base import Base

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def create_schema(target_engine=engine) -> None:
    _upgrade_attendance_marker_column(target_engine)
    Base.metadata.create_all(bind=target_engine)
    _upgrade_school_branding_columns(target_engine)
    _upgrade_action_queue_phase3_columns(target_engine)


def _upgrade_school_branding_columns(target_engine: Engine) -> None:
    if "schools" not in inspect(target_engine).get_table_names():
        return
    existing_columns = {
        column["name"] for column in inspect(target_engine).get_columns("schools")
    }
    definitions = {
        "tagline": "VARCHAR(300)",
        "principal_name": "VARCHAR(160)",
        "default_whatsapp_lang": (
            "VARCHAR(20) NOT NULL DEFAULT 'ENGLISH'"
        ),
        "logo_url": "VARCHAR(500)",
    }
    missing_columns = [
        (name, definition)
        for name, definition in definitions.items()
        if name not in existing_columns
    ]
    if not missing_columns:
        return

    if target_engine.dialect.name not in {"sqlite", "postgresql"}:
        raise RuntimeError(
            "The school branding migration supports SQLite and PostgreSQL only"
        )
    with target_engine.begin() as connection:
        for name, definition in missing_columns:
            connection.exec_driver_sql(
                f"ALTER TABLE schools ADD COLUMN {name} {definition}"
            )


def _upgrade_attendance_marker_column(target_engine: Engine) -> None:
    if "attendance_records" not in inspect(target_engine).get_table_names():
        return
    columns = {
        column["name"]: column
        for column in inspect(target_engine).get_columns("attendance_records")
    }
    marker = columns.get("marked_by_teacher_id")
    if marker is None or marker["nullable"]:
        return

    if target_engine.dialect.name == "postgresql":
        with target_engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE attendance_records "
                "ALTER COLUMN marked_by_teacher_id DROP NOT NULL"
            )
        return

    if target_engine.dialect.name != "sqlite":
        raise RuntimeError(
            "The attendance marker migration supports SQLite and PostgreSQL only"
        )

    connection = target_engine.connect()
    try:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        with connection.begin():
            connection.exec_driver_sql(
                "CREATE TABLE attendance_records_phase2_backup AS "
                "SELECT id, school_id, date, student_id, status, "
                "marked_by_teacher_id, whatsapp_notified FROM attendance_records"
            )
            connection.exec_driver_sql("DROP TABLE attendance_records")
            AttendanceRecord.__table__.create(bind=connection)
            connection.exec_driver_sql(
                "INSERT INTO attendance_records "
                "(id, school_id, date, student_id, status, marked_by_teacher_id, whatsapp_notified) "
                "SELECT id, school_id, date, student_id, status, "
                "marked_by_teacher_id, whatsapp_notified FROM attendance_records_phase2_backup"
            )
            connection.exec_driver_sql("DROP TABLE attendance_records_phase2_backup")
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.commit()
    except Exception:
        connection.rollback()
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.commit()
        raise
    finally:
        connection.close()


def _upgrade_action_queue_phase3_columns(target_engine: Engine) -> None:
    if "action_queue" not in inspect(target_engine).get_table_names():
        return
    existing_columns = {
        column["name"]
        for column in inspect(target_engine).get_columns("action_queue")
    }
    if target_engine.dialect.name == "sqlite":
        column_definitions = {
            "sent_at": "DATETIME",
            "delivery_provider": "VARCHAR(30)",
            "delivery_status": "VARCHAR(40)",
            "provider_message_id": "VARCHAR(255)",
            "attendance_record_id": (
                "INTEGER REFERENCES attendance_records(id) ON DELETE SET NULL"
            ),
            "proxy_assignment_id": (
                "INTEGER REFERENCES proxy_assignments(id) ON DELETE SET NULL"
            ),
        }
        with target_engine.begin() as connection:
            for name, definition in column_definitions.items():
                if name not in existing_columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE action_queue ADD COLUMN {name} {definition}"
                    )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_action_queue_attendance_record_id "
                "ON action_queue (attendance_record_id)"
            )
        _ensure_unique_proxy_action_link(target_engine)
        return

    if target_engine.dialect.name == "postgresql":
        with target_engine.begin() as connection:
            statements = (
                "ALTER TABLE action_queue ADD COLUMN IF NOT EXISTS sent_at TIMESTAMP WITH TIME ZONE",
                "ALTER TABLE action_queue ADD COLUMN IF NOT EXISTS delivery_provider VARCHAR(30)",
                "ALTER TABLE action_queue ADD COLUMN IF NOT EXISTS delivery_status VARCHAR(40)",
                "ALTER TABLE action_queue ADD COLUMN IF NOT EXISTS provider_message_id VARCHAR(255)",
                "ALTER TABLE action_queue ADD COLUMN IF NOT EXISTS attendance_record_id INTEGER "
                "REFERENCES attendance_records(id) ON DELETE SET NULL",
                "ALTER TABLE action_queue ADD COLUMN IF NOT EXISTS proxy_assignment_id INTEGER "
                "REFERENCES proxy_assignments(id) ON DELETE SET NULL",
                "CREATE INDEX IF NOT EXISTS ix_action_queue_attendance_record_id "
                "ON action_queue (attendance_record_id)",
            )
            for statement in statements:
                connection.exec_driver_sql(statement)
        _ensure_unique_proxy_action_link(target_engine)
        return

    raise RuntimeError(
        "The action queue migration supports SQLite and PostgreSQL only"
    )


def _ensure_unique_proxy_action_link(target_engine: Engine) -> None:
    inspector = inspect(target_engine)
    has_constraint = any(
        set(constraint.get("column_names") or []) == {"proxy_assignment_id"}
        for constraint in inspector.get_unique_constraints("action_queue")
    )
    has_unique_index = any(
        index.get("unique")
        and set(index.get("column_names") or []) == {"proxy_assignment_id"}
        for index in inspector.get_indexes("action_queue")
    )
    if has_constraint or has_unique_index:
        return
    with target_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_action_queue_proxy_assignment_id "
            "ON action_queue (proxy_assignment_id)"
        )
