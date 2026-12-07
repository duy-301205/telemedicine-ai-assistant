from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException

from app.db.auth_models import AuditLog, AuthenticationSession
from app.db.medical_record_models import MedicalCaseMember
from app.db.xray_models import XrayAnalysis, XrayImage
from app.modules.authentication.access_tokens import issue_access_token
from app.modules.authorization.dependencies import (
    Authorization,
    Principal,
    RequestAuthorization,
    Role,
)
from app.modules.xray.authorization import (
    authorized_xray_mutation,
    require_current_image,
)
from tests.auth_fixtures import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_schema,
)
from tests.test_medical_record_schema import insert_case, insert_user, medical_schema

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_schema",
    "medical_schema",
]


def apply_xray(connection, *, downgrade=False):
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0004_xray_management")
    assert revision.down_revision == "0003_medical_record"
    with Operations.context(MigrationContext.configure(connection)):
        if downgrade:
            revision.module.downgrade()
        else:
            revision.module.upgrade()


@pytest.fixture
def xray_schema(medical_schema):
    with medical_schema.begin() as connection:
        apply_xray(connection)
    return medical_schema


def image_values(case, actor):
    return dict(
        id=uuid4(),
        case_id=case,
        uploaded_by=actor,
        uploaded_at=datetime.now(UTC),
        pa_confirmed=True,
        source_media_type="image/jpeg",
        source_size_bytes=1,
        stored_size_bytes=2,
        width=3000,
        height=3000,
        source_orientation=6,
        source_sha256="a" * 64,
        stored_sha256="b" * 64,
    )


def attempt_values(image):
    return dict(
        image_id=image,
        status="in_progress",
        attempt_id=uuid4(),
        started_at=datetime.now(UTC),
        provider_id="mock",
        provider_version="1",
    )


def test_upgrade_downgrade_and_reupgrade_preserve_baseline(medical_schema):
    with medical_schema.begin() as connection:
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        audit = AuditLog.__table__
        audit_id = uuid4()
        connection.execute(
            audit.insert().values(
                id=audit_id,
                actor_kind="USER",
                actor_user_id=owner,
                action="CASE_CREATED",
                outcome="SUCCESS",
                occurred_at=datetime.now(UTC),
            )
        )
        before = set(inspect(connection).get_table_names())
        apply_xray(connection)
        for table in (XrayImage.__table__, XrayAnalysis.__table__, audit):
            actual = inspect(connection)
            assert {
                c["name"]: c["nullable"] for c in actual.get_columns(table.name)
            } == {
                c.name: c.nullable
                for c in table.columns
                if c.name != "report_version_id"
            }
            assert {c["name"] for c in actual.get_check_constraints(table.name)} == {
                c.name
                for c in table.constraints
                if hasattr(c, "sqltext")
                and c.name
                not in {
                    "ck_audit_report_version_action",
                    "ck_audit_consultation_case_action",
                }
            }
        assert (
            connection.scalar(select(audit.c.case_id).where(audit.c.id == audit_id))
            is None
        )
        apply_xray(connection, downgrade=True)
        assert set(inspect(connection).get_table_names()) == before
        assert (
            connection.scalar(select(audit.c.action).where(audit.c.id == audit_id))
            == "CASE_CREATED"
        )
        apply_xray(connection)
        connection.execute(
            XrayImage.__table__.insert().values(**image_values(case, owner))
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("pa_confirmed", False),
        ("source_media_type", "image/gif"),
        ("source_size_bytes", 10_485_761),
        ("stored_size_bytes", 83_886_081),
        ("source_sha256", "z" * 64),
        ("stored_sha256", "z" * 64),
        ("source_orientation", 9),
        ("width", 8193),
        ("height", 8193),
        ("height", 6000),
        ("case_id", uuid4()),
        ("uploaded_by", uuid4()),
    ],
)
def test_image_constraints(xray_schema, field, value):
    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        payload = image_values(case, owner)
        payload[field] = value
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(XrayImage.__table__.insert().values(**payload))


def test_analysis_latch_and_downgrade_safety(xray_schema):
    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        image = image_values(case, owner)
        images, analyses = XrayImage.__table__, XrayAnalysis.__table__
        connection.execute(images.insert().values(**image))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(images.insert().values(**image_values(case, owner)))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(analyses.insert().values(**attempt_values(uuid4())))
        attempt = attempt_values(image["id"])
        for invalid in (
            {"status": "not_started"},
            {"finished_at": datetime.now(UTC)},
            {"provider_id": " "},
            {"status": "succeeded", "finished_at": datetime.now(UTC)},
            {
                "status": "failed",
                "finished_at": datetime.now(UTC),
                "error_code": "PROCESSING_INTERRUPTED",
            },
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(analyses.insert().values(**(attempt | invalid)))
        connection.execute(analyses.insert().values(**attempt))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(analyses.insert().values(**attempt_values(image["id"])))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(images.delete().where(images.c.id == image["id"]))
        with (
            pytest.raises(DBAPIError, match="Downgrade would discard X-ray data"),
            connection.begin_nested(),
        ):
            apply_xray(connection, downgrade=True)
        assert connection.scalar(select(analyses.c.attempt_id)) == attempt["attempt_id"]


def test_xray_audit_alone_blocks_downgrade(xray_schema):
    with xray_schema.begin() as connection:
        audit = AuditLog.__table__
        ident = uuid4()
        connection.execute(
            audit.insert().values(
                id=ident,
                actor_kind="SYSTEM",
                action="XRAY_ANALYZE",
                outcome="FAILURE",
                occurred_at=datetime.now(UTC),
            )
        )
        with (
            pytest.raises(DBAPIError, match="Downgrade would discard X-ray data"),
            connection.begin_nested(),
        ):
            apply_xray(connection, downgrade=True)
        assert (
            connection.scalar(select(audit.c.action).where(audit.c.id == ident))
            == "XRAY_ANALYZE"
        )


def test_image_scope_masks_admin_cross_case_and_revoked_membership(xray_schema):
    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        staff = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        case = insert_case(connection, owner=owner)
        other = insert_case(connection, owner=owner)
        image = image_values(case, owner)
        connection.execute(XrayImage.__table__.insert().values(**image))
        members = MedicalCaseMember.__table__
        connection.execute(
            members.insert().values(
                case_id=case,
                user_id=staff,
                granted_by_user_id=owner,
                granted_at=datetime.now(UTC),
            )
        )

        def actor(user, role):
            return Principal(user, uuid4(), role, False, "example@example.com", "test")

        def reject(principal, case_id, image_id):
            with pytest.raises(HTTPException) as denied:
                require_current_image(connection, principal, case_id, image_id)
            assert (denied.value.status_code, denied.value.detail) == (404, "NOT_FOUND")

        doctor = actor(owner, Role.DOCTOR)
        member = actor(staff, Role.STAFF)
        assert (
            require_current_image(connection, doctor, case, image["id"])["id"]
            == image["id"]
        )
        assert (
            require_current_image(connection, member, case, image["id"])["id"]
            == image["id"]
        )
        reject(doctor, other, image["id"])
        reject(doctor, case, uuid4())
        reject(actor(admin, Role.ADMIN), case, image["id"])
        connection.execute(members.delete().where(members.c.case_id == case))
        reject(member, case, image["id"])


def test_xray_mutation_rechecks_identity_and_access(
    xray_schema, auth_config, auth_clock
):
    now = auth_clock()
    expiry = now + timedelta(hours=1)
    session_id = uuid4()
    members = MedicalCaseMember.__table__
    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        staff = insert_user(connection, role="STAFF")
        case = insert_case(connection, owner=owner)
        image = image_values(case, owner)
        connection.execute(XrayImage.__table__.insert().values(**image))
        connection.execute(
            members.insert().values(
                case_id=case,
                user_id=staff,
                granted_by_user_id=owner,
                granted_at=now,
            )
        )
        connection.execute(
            AuthenticationSession.__table__.insert().values(
                id=session_id,
                user_id=staff,
                created_at=now,
                last_activity_at=now,
                absolute_expires_at=expiry,
            )
        )
    token = issue_access_token(
        auth_config,
        user_id=staff,
        session_id=session_id,
        now=now,
        absolute_expires_at=expiry,
    ).access_token
    request_auth = RequestAuthorization(
        Authorization(xray_schema, auth_config, clock=auth_clock),
        token,
        False,
    )
    with authorized_xray_mutation(request_auth, case, image["id"]) as (
        mutation,
        current,
    ):
        assert mutation.actor.user_id == staff
        assert current["id"] == image["id"]
    with (
        pytest.raises(HTTPException) as stale,
        authorized_xray_mutation(request_auth, case, uuid4()),
    ):
        pytest.fail("Stale image passed the write guard")
    assert (stale.value.status_code, stale.value.detail) == (404, "NOT_FOUND")
    with xray_schema.begin() as connection:
        connection.execute(members.delete().where(members.c.case_id == case))
    with (
        pytest.raises(HTTPException) as revoked,
        authorized_xray_mutation(request_auth, case, image["id"]),
    ):
        pytest.fail("Revoked membership passed the write guard")
    assert (revoked.value.status_code, revoked.value.detail) == (404, "NOT_FOUND")
