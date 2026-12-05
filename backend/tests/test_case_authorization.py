from datetime import timedelta
from typing import Annotated
from uuid import UUID, uuid4

import pytest
from fastapi import Depends
from sqlalchemy import select
from starlette.exceptions import HTTPException

from app.db.auth_models import AuthenticationSession, User
from app.db.medical_record_models import MedicalCase, MedicalCaseMember
from app.modules.authentication.access_tokens import issue_access_token
from app.modules.authorization.dependencies import (
    Authorization,
    Permission,
    RequestAuthorization,
    request_authorization,
)
from app.modules.cases.authorization import (
    authorized_case_creation,
    authorized_case_mutation,
    case_visibility,
    require_assignee_lookup,
    require_case,
    require_case_access_target,
    require_case_role,
)
from tests.auth_fixtures import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_production_http,
    auth_schema,
    expect,
)
from tests.test_medical_record_schema import insert_case, insert_user, medical_schema

# Fixtures are imported explicitly for targeted execution.
__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_production_http",
    "auth_schema",
    "medical_schema",
]


@pytest.fixture
def setup(medical_schema, auth_config, auth_clock):
    engine = medical_schema
    authorizer = Authorization(engine, auth_config, clock=auth_clock)
    now = auth_clock()
    expires = now + timedelta(hours=1)

    def session_for(user_id):
        session_id = uuid4()
        with engine.begin() as connection:
            connection.execute(
                AuthenticationSession.__table__.insert().values(
                    id=session_id,
                    user_id=user_id,
                    created_at=now,
                    last_activity_at=now,
                    absolute_expires_at=expires,
                )
            )
        token = issue_access_token(
            auth_config,
            user_id=user_id,
            session_id=session_id,
            now=now,
            absolute_expires_at=expires,
        ).access_token
        return RequestAuthorization(authorizer, token, False), session_id

    return engine, now, session_for


def test_case_visibility_filters_before_listing_and_masks_denials(setup):
    engine, now, session_for = setup
    members = MedicalCaseMember.__table__
    with engine.begin() as connection:
        owner = insert_user(connection)
        member = insert_user(connection)
        staff = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        owned = insert_case(connection, owner=owner, creator=staff)
        other = insert_case(connection, owner=member)
        for user in (member, staff, admin):
            connection.execute(
                members.insert().values(
                    case_id=owned,
                    user_id=user,
                    granted_by_user_id=owner,
                    granted_at=now,
                )
            )

    for user, visible, manageable in (
        (owner, {owned}, {owned}),
        (member, {owned, other}, {other}),
        (staff, {owned}, set()),
        (admin, set(), set()),
    ):
        auth, _ = session_for(user)
        principal = auth.require(Permission.ACCOUNT)
        with engine.connect() as connection:
            assert (
                set(
                    connection.scalars(
                        select(MedicalCase.id).where(case_visibility(principal))
                    )
                )
                == visible
            )
            for case_id in visible:
                assert require_case(connection, principal, case_id)["id"] == case_id
            for case_id in {owned, other, uuid4()} - visible:
                with pytest.raises(HTTPException) as denied:
                    require_case(connection, principal, case_id)
                assert (denied.value.status_code, denied.value.detail) == (
                    404,
                    "NOT_FOUND",
                )
            for case_id in {owned, other} - manageable:
                with pytest.raises(HTTPException) as denied:
                    require_case(connection, principal, case_id, manage_members=True)
                assert denied.value.status_code == 404

    auth, _ = session_for(admin)
    with pytest.raises(HTTPException) as denied:
        require_case_role(auth.require(Permission.ACCOUNT))
    assert denied.value.status_code == 403


def test_creation_and_candidate_eligibility_uses_current_database_state(setup):
    engine, _, session_for = setup
    with engine.begin() as connection:
        owner = insert_user(connection)
        staff = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        locked = insert_user(connection)
        connection.execute(
            User.__table__.update().where(User.id == locked).values(status="LOCKED")
        )

    doctor_auth, _ = session_for(owner)
    staff_auth, _ = session_for(staff)
    admin_auth, _ = session_for(admin)
    with authorized_case_creation(doctor_auth, None) as (_, responsible, member):
        assert (responsible, member) == (owner, None)
    with authorized_case_creation(staff_auth, owner) as (mutation, responsible, member):
        assert (responsible, member) == (owner, staff)
        require_case_access_target(mutation.connection, staff)
    require_assignee_lookup(staff_auth.require(Permission.ACCOUNT))
    with pytest.raises(HTTPException) as denied:
        require_assignee_lookup(doctor_auth.require(Permission.ACCOUNT))
    assert denied.value.status_code == 403

    for auth, target, status in (
        (doctor_auth, owner, 422),
        (staff_auth, None, 422),
        (staff_auth, staff, 409),
        (staff_auth, admin, 409),
        (staff_auth, locked, 409),
        (staff_auth, uuid4(), 409),
        (admin_auth, None, 403),
    ):
        with (
            pytest.raises(HTTPException) as denied,
            authorized_case_creation(auth, target),
        ):
            pytest.fail("Ineligible case creation")
        assert denied.value.status_code == status


def test_current_role_lock_and_revocation_do_not_restore_removed_membership(setup):
    engine, now, session_for = setup
    members = MedicalCaseMember.__table__
    users = User.__table__
    sessions = AuthenticationSession.__table__
    with engine.begin() as connection:
        owner = insert_user(connection)
        staff = insert_user(connection, role="STAFF")
        case = insert_case(connection, owner=owner, creator=staff)
        connection.execute(
            members.insert().values(
                case_id=case,
                user_id=staff,
                granted_by_user_id=owner,
                granted_at=now,
            )
        )
    owner_auth, owner_session = session_for(owner)
    staff_auth, staff_session = session_for(staff)
    with authorized_case_mutation(staff_auth, case):
        pass

    with engine.begin() as connection:
        connection.execute(
            users.update().where(users.c.id == owner).values(role="STAFF")
        )
        connection.execute(
            sessions.update()
            .where(sessions.c.id == owner_session)
            .values(
                revoked_at=now,
                revocation_reason="ROLE_CHANGED",
            )
        )
        connection.execute(
            users.update().where(users.c.id == staff).values(status="LOCKED")
        )
        connection.execute(
            sessions.update()
            .where(sessions.c.id == staff_session)
            .values(
                revoked_at=now,
                revocation_reason="USER_LOCKED",
            )
        )
    for old in (staff_auth, owner_auth):
        with pytest.raises(HTTPException) as denied:
            old.require(Permission.ACCOUNT)
        assert denied.value.status_code == 401
    reassigned_role, _ = session_for(owner)
    with (
        pytest.raises(HTTPException) as denied,
        authorized_case_mutation(
            reassigned_role,
            case,
            manage_members=True,
        ),
    ):
        pytest.fail("Management granted to a former doctor")
    assert denied.value.status_code == 404

    with engine.begin() as connection:
        connection.execute(
            users.update().where(users.c.id == owner).values(role="DOCTOR")
        )
        connection.execute(
            users.update().where(users.c.id == staff).values(status="ACTIVE")
        )
    restored_owner, _ = session_for(owner)
    restored_member, _ = session_for(staff)
    with authorized_case_mutation(restored_member, case):
        pass
    with authorized_case_mutation(
        restored_owner, case, manage_members=True, target_user_id=staff
    ) as (mutation, _):
        mutation.connection.execute(
            members.delete().where(
                members.c.case_id == case, members.c.user_id == staff
            )
        )
    with (
        pytest.raises(HTTPException) as denied,
        authorized_case_mutation(restored_member, case),
    ):
        pytest.fail("Revoked membership was accepted")
    assert denied.value.status_code == 404
    with engine.begin() as connection:
        connection.execute(
            users.update().where(users.c.id == staff).values(status="LOCKED")
        )
        connection.execute(
            users.update().where(users.c.id == staff).values(status="ACTIVE")
        )
    fresh_member, _ = session_for(staff)
    with (
        pytest.raises(HTTPException) as denied,
        authorized_case_mutation(fresh_member, case),
    ):
        pytest.fail("Unlock restored deleted membership")
    assert denied.value.status_code == 404


def test_medical_prefix_reuses_002_http_guards(setup, auth_production_http):
    engine, _, session_for = setup
    http = auth_production_http
    http.app.state.database_engine = engine

    @http.app.post("/api/medical-record/test/{case_id}")
    def guarded(
        case_id: UUID,
        auth: Annotated[RequestAuthorization, Depends(request_authorization)],
    ):
        with authorized_case_mutation(auth, case_id):
            return {"ok": True}

    with engine.begin() as connection:
        owner = insert_user(connection)
        other = insert_user(connection)
        case = insert_case(connection, owner=owner)
    owner_auth, _ = session_for(owner)
    other_auth, _ = session_for(other)
    path = f"/api/medical-record/test/{case}"
    expect(http.request("POST", path, headers={"Origin": "null"}), 403, "CSRF_REJECTED")
    response = expect(http.request("POST", path), 401, "AUTHENTICATION_REQUIRED")
    assert response.headers["WWW-Authenticate"] == "Bearer"
    expect(http.request("POST", path, access=owner_auth.token), 200)
    missing = expect(
        http.request("POST", path, access=other_auth.token), 404, "NOT_FOUND"
    )
    unknown = expect(
        http.request(
            "POST", f"/api/medical-record/test/{uuid4()}", access=other_auth.token
        ),
        404,
        "NOT_FOUND",
    )
    assert missing.json() == unknown.json()
    expect(
        http.request(
            "POST", "/api/medical-record/test/invalid", access=owner_auth.token
        ),
        422,
        "VALIDATION_ERROR",
    )
