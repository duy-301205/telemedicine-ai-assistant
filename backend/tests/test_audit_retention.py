from datetime import timedelta
from secrets import token_bytes
from uuid import uuid4

from sqlalchemy import text

from app.modules.audit.cli import cleanup
from tests.auth_fixtures import credentials, expect
from tests.test_auth_cleanup import insert_audit

pytest_plugins = ("tests.auth_fixtures",)


def test_audit_pagination_breaks_timestamp_ties_by_uuid(
    auth_http, auth_user, auth_schema, auth_clock
):
    _, email, password = auth_user("ADMIN")
    access = credentials(expect(auth_http.login(email, password), 200))[0]
    stamp = auth_clock() - timedelta(seconds=1)
    tied = sorted(
        [insert_audit(auth_schema, stamp), insert_audit(auth_schema, stamp)],
        reverse=True,
    )
    for page, expected in enumerate(tied, 2):
        result = expect(
            auth_http.request(
                "GET",
                "/api/admin/audit-logs",
                access=access,
                params={"page": page, "page_size": 1},
            ),
            200,
        )
        assert result.json()["items"][0]["id"] == str(expected)
    end = expect(
        auth_http.request(
            "GET",
            "/api/admin/audit-logs",
            access=access,
            params={"page": 4, "page_size": 1},
        ),
        200,
    ).json()
    assert end["items"] == [] and end["total"] == 3


def test_rate_cleanup_retains_live_blocks_and_events(auth_schema, auth_clock):
    now = auth_clock()
    expired, blocked, in_window = (token_bytes(32) for _ in range(3))
    with auth_schema.begin() as conn:
        for key, until in (
            (expired, None),
            (blocked, now + timedelta(seconds=1)),
            (in_window, None),
        ):
            conn.execute(
                text(
                    "INSERT INTO login_rate_state(scope,key_digest,blocked_until,cleanup_after) "
                    "VALUES ('SOURCE',:key,:until,:now)"
                ),
                {"key": key, "until": until, "now": now},
            )
        conn.execute(
            text(
                "INSERT INTO login_rate_events(scope,key_digest,occurred_at) VALUES ('SOURCE',:key,:at)"
            ),
            {
                "key": in_window,
                "at": now - timedelta(minutes=15) + timedelta(microseconds=1),
            },
        )
    assert cleanup(auth_schema, now, batch_size=1) == (0, 0, 1)
    assert cleanup(auth_schema, now) == (0, 0, 0)
    assert cleanup(auth_schema, now + timedelta(seconds=1), batch_size=1) == (0, 0, 2)
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM login_rate_events")) == 0


def test_session_cleanup_skips_locked_owner_until_next_run(
    auth_schema, auth_user, auth_clock
):
    owner, _, _ = auth_user()
    now = auth_clock()
    with auth_schema.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO authentication_sessions(id,user_id,created_at,last_activity_at,absolute_expires_at) "
                "VALUES (:session,:owner,:start,:start,:now)"
            ),
            {
                "session": uuid4(),
                "owner": owner,
                "start": now - timedelta(hours=8),
                "now": now,
            },
        )
    with auth_schema.begin() as conn:
        conn.execute(
            text("SELECT id FROM users WHERE id=:owner FOR UPDATE"), {"owner": owner}
        )
        assert cleanup(auth_schema, now) == (0, 0, 0)
    assert cleanup(auth_schema, now) == (0, 1, 0)
