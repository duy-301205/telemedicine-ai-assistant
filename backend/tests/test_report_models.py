from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.report_models import ReportCurrent, ReportVersion
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_xray_models import (
    auth_db_engine,
    auth_schema,
    medical_schema,
    xray_schema,
)

__all__ = ["auth_db_engine", "auth_schema", "medical_schema", "xray_schema"]


def apply_report(connection, *, downgrade=False):
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    scripts = ScriptDirectory.from_config(config)
    assert "0005_report_generation" in {
        item.revision for item in scripts.walk_revisions()
    }
    revision = scripts.get_revision("0005_report_generation")
    assert revision.down_revision == "0004_xray_management"
    with Operations.context(MigrationContext.configure(connection)):
        (revision.module.downgrade if downgrade else revision.module.upgrade)()


def report_values(case, owner):
    return dict(
        id=uuid4(),
        case_id=case,
        version=1,
        generator_id="mock",
        generator_version="1",
        source_fingerprint="a" * 64,
        schema_version=1,
        source_snapshot={},
        content={},
        created_by=owner,
        created_at=datetime.now(UTC),
    )


def test_upgrade_empty_downgrade_and_reupgrade_preserve_prior_schema(xray_schema):
    with xray_schema.begin() as connection:
        assert connection.scalar(text("SHOW server_version_num")) == "170009"
        before = set(inspect(connection).get_table_names())
        assert {
            "medical_cases",
            "medical_documents",
            "xray_images",
            "xray_analyses",
        } <= before
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        apply_report(connection)
        for table in (ReportCurrent.__table__, ReportVersion.__table__):
            assert {
                c["name"]: c["nullable"]
                for c in inspect(connection).get_columns(table.name)
            } == {c.name: c.nullable for c in table.columns}
        apply_report(connection, downgrade=True)
        assert set(inspect(connection).get_table_names()) == before
        apply_report(connection)
        connection.execute(
            ReportVersion.__table__.insert().values(**report_values(case, owner))
        )


def test_identity_snapshot_immutability_and_current_case_constraints(xray_schema):
    versions = ReportVersion.__table__
    current = ReportCurrent.__table__
    with xray_schema.begin() as connection:
        apply_report(connection)
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        other = insert_case(connection, owner=owner)
        first = report_values(case, owner)
        second = first | {"id": uuid4(), "version": 2, "source_fingerprint": "b" * 64}
        connection.execute(versions.insert(), [first, second])
        connection.execute(current.insert().values(case_id=case, report_id=first["id"]))
        for override in (
            {"source_fingerprint": "c" * 64},
            {"version": 3, "source_fingerprint": "a" * 64},
            {"version": 0},
            {"version": 3, "source_fingerprint": "X" * 64},
            {"version": 3, "generator_id": ""},
            {"version": 3, "generator_version": " "},
            {"version": 3, "schema_version": 0},
            {"version": 3, "source_snapshot": []},
            {"version": 3, "content": []},
            {"version": 3, "case_id": uuid4()},
            {"version": 3, "created_by": uuid4()},
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                candidate = first | {"id": uuid4(), "source_fingerprint": "a" * 64}
                if (
                    override.get("version") == 3
                    and "source_fingerprint" not in override
                ):
                    candidate["source_fingerprint"] = "d" * 64
                connection.execute(versions.insert().values(**(candidate | override)))
        for candidate in (
            dict(case_id=other, report_id=first["id"]),
            dict(case_id=case, report_id=second["id"]),
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(current.insert().values(**candidate))
        connection.execute(
            current.update()
            .where(current.c.case_id == case)
            .values(report_id=second["id"])
        )
        connection.execute(
            current.update()
            .where(current.c.case_id == case)
            .values(report_id=first["id"])
        )
        assert connection.scalar(select(current.c.report_id)) == first["id"]
        for statement in (
            versions.update().values(content={"changed": True}),
            versions.delete(),
        ):
            with (
                pytest.raises(IntegrityError, match="immutable"),
                connection.begin_nested(),
            ):
                connection.execute(statement.where(versions.c.id == second["id"]))
        with (
            pytest.raises(DBAPIError, match="Downgrade would discard report data"),
            connection.begin_nested(),
        ):
            apply_report(connection, downgrade=True)
        assert (
            connection.scalar(
                select(versions.c.content).where(versions.c.id == second["id"])
            )
            == {}
        )
