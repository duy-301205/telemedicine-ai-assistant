from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.auth_models import AuditLog, User
from app.db.medical_record_models import (
    MedicalCase,
    MedicalCaseMember,
    MedicalDocument,
    MedicalExtraction,
    MedicalRecordBase,
)
from tests.auth_fixtures import auth_db_engine, auth_schema

__all__ = ["auth_db_engine", "auth_schema"]

_PARENT = "0002_auth_user_management"
_HEAD = "0003_medical_record"


def apply_revision(connection, *, downgrade=False):
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    scripts = ScriptDirectory.from_config(config)
    assert _HEAD in {item.revision for item in scripts.walk_revisions()}
    revision = scripts.get_revision(_HEAD)
    assert revision.down_revision == _PARENT
    with Operations.context(MigrationContext.configure(connection)):
        if downgrade:
            scripts.get_revision("0010_multipage_pdf").module.downgrade()
            scripts.get_revision("0009_real_medical_extraction").module.downgrade()
            scripts.get_revision("0008_medical_case_number").module.downgrade()
            revision.module.downgrade()
        else:
            revision.module.upgrade()
            scripts.get_revision("0008_medical_case_number").module.upgrade()
            scripts.get_revision("0009_real_medical_extraction").module.upgrade()
            scripts.get_revision("0010_multipage_pdf").module.upgrade()


@pytest.fixture
def medical_schema(auth_schema):
    with auth_schema.begin() as connection:
        apply_revision(connection)
    return auth_schema


def insert_user(connection, *, role="DOCTOR"):
    ident = uuid4()
    now = datetime.now(UTC)
    connection.execute(
        User.__table__.insert().values(
            id=ident,
            role=role,
            status="ACTIVE",
            email=f"{ident.hex}@example.com",
            display_name="Synthetic user",
            password_hash="synthetic-placeholder",
            must_change_password=False,
            created_at=now,
            updated_at=now,
        )
    )
    return ident


def insert_case(connection, *, owner, creator=None):
    ident = uuid4()
    connection.execute(
        MedicalCase.__table__.insert().values(
            id=ident,
            created_at=datetime.now(UTC),
            created_by_user_id=creator or owner,
            responsible_doctor_id=owner,
        )
    )
    return ident


def test_migration_round_trip_preserves_auth_data(auth_schema):
    with auth_schema.begin() as connection:
        user = insert_user(connection)
        initial = set(inspect(connection).get_table_names())
        apply_revision(connection)
        inspector = inspect(connection)
        assert set(inspector.get_table_names()) - initial == set(
            MedicalRecordBase.metadata.tables
        )
        for table in MedicalRecordBase.metadata.tables.values():
            assert {i["name"] for i in inspector.get_indexes(table.name)} >= {
                i.name for i in table.indexes
            }
            assert {
                col["name"]: col["nullable"]
                for col in inspector.get_columns(table.name)
            } == {col.name: col.nullable for col in table.columns}
            assert {c["name"] for c in inspector.get_check_constraints(table.name)} == {
                c.name for c in table.constraints if hasattr(c, "sqltext")
            }
        apply_revision(connection, downgrade=True)
        assert set(inspect(connection).get_table_names()) == initial
        apply_revision(connection)
        assert connection.scalar(select(User.id)) == user


@pytest.mark.parametrize("protected_data", ["audit", "case"])
def test_downgrade_stops_before_removing_evidence(medical_schema, protected_data):
    audit = AuditLog.__table__
    with medical_schema.begin() as connection:
        user = insert_user(connection)
        if protected_data == "audit":
            for action in (
                "CASE_CREATED",
                "CASE_ACCESS_GRANTED",
                "CASE_ACCESS_REVOKED",
            ):
                connection.execute(
                    audit.insert().values(
                        id=uuid4(),
                        actor_kind="USER",
                        actor_user_id=user,
                        action=action,
                        occurred_at=datetime.now(UTC),
                        outcome="SUCCESS",
                    )
                )
        else:
            insert_case(connection, owner=user)
    with pytest.raises(DBAPIError, match=f"Feature 003 {protected_data}"):
        with medical_schema.begin() as connection:
            apply_revision(connection, downgrade=True)
    with medical_schema.connect() as connection:
        assert set(MedicalRecordBase.metadata.tables) <= set(
            inspect(connection).get_table_names()
        )
        if protected_data == "audit":
            assert len(connection.scalars(select(audit.c.id)).all()) == 3
        else:
            assert connection.scalar(select(MedicalCase.id)) is not None


def test_case_membership_pdf_and_extraction_constraints(medical_schema):
    cases, members, docs, results = (
        model.__table__
        for model in (
            MedicalCase,
            MedicalCaseMember,
            MedicalDocument,
            MedicalExtraction,
        )
    )
    now = datetime.now(UTC)
    with medical_schema.begin() as connection:
        owner = insert_user(connection)
        staff = insert_user(connection, role="STAFF")
        case = insert_case(connection, owner=owner, creator=staff)

        def reject(statement):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(statement)

        reject(cases.update().values(responsible_doctor_id=uuid4()))
        reject(cases.update().values(created_by_user_id=uuid4()))
        membership = dict(
            case_id=case, user_id=staff, granted_by_user_id=owner, granted_at=now
        )
        connection.execute(members.insert().values(**membership))
        reject(members.insert().values(**membership))
        reject(members.update().values(case_id=uuid4()))
        reject(members.update().values(user_id=uuid4()))
        reject(members.update().values(granted_by_user_id=uuid4()))
        reject(cases.delete())
        reject(User.__table__.delete().where(User.id == owner))

        values = dict(
            id=uuid4(),
            case_id=case,
            original_filename="synthetic.pdf",
            size_bytes=10485760,
            page_count=3,
            content_sha256="a" * 64,
            uploaded_at=now,
        )
        connection.execute(docs.insert().values(**values))
        reject(docs.insert().values(**(values | {"id": uuid4()})))
        for invalid in (
            {"case_id": uuid4()},
            {"size_bytes": 0},
            {"size_bytes": 10485761},
            {"page_count": 0},
            {"page_count": -1},
            {"content_sha256": "z" * 64},
            {"original_filename": ""},
            {"original_filename": "x" * 256},
        ):
            reject(docs.update().values(**invalid))

        result = dict(
            document_id=values["id"], source="mock", status="no_fixture", updated_at=now
        )
        connection.execute(results.insert().values(**result))
        for invalid in (
            {"document_id": uuid4()},
            {"source": "other"},
            {"status": "unknown"},
            {"status": "succeeded"},
            {"status": "failed"},
            {"groups": {}},
            {"status": "succeeded", "groups": []},
            {"error_code": "unexpected"},
        ):
            reject(results.update().values(**invalid))
        connection.execute(results.update().values(status="succeeded", groups={}))
        connection.execute(
            results.update().values(
                status="failed", groups=None, error_code="EXTRACTION_UNAVAILABLE"
            )
        )
        reject(docs.delete())


def test_multipage_round_trip_preserves_documents_and_refuses_loss(medical_schema):
    scripts = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    migration = scripts.get_revision("0010_multipage_pdf").module
    docs = MedicalDocument.__table__
    with (
        medical_schema.begin() as conn,
        Operations.context(MigrationContext.configure(conn)),
    ):
        migration.downgrade()
        owner = insert_user(conn)
        ident = uuid4()
        conn.execute(
            docs.insert().values(
                id=ident,
                case_id=insert_case(conn, owner=owner, creator=owner),
                original_filename="existing.pdf",
                size_bytes=128,
                page_count=2,
                content_sha256="b" * 64,
                uploaded_at=datetime.now(UTC),
            )
        )

        def saved():
            return conn.execute(select(docs).where(docs.c.id == ident)).one()

        before = saved()
        migration.upgrade()
        assert saved() == before
        migration.downgrade()
        assert saved() == before
        migration.upgrade()
        conn.execute(docs.update().where(docs.c.id == ident).values(page_count=20))
        with pytest.raises(IntegrityError), conn.begin_nested():
            migration.downgrade()
        assert saved()._mapping == dict(before._mapping, page_count=20)
