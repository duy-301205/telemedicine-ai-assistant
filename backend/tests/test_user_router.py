from tests.auth_fixtures import credentials, expect

pytest_plugins = ("tests.auth_fixtures",)


def test_pagination_and_uuid_errors_on_production_admin_routes(auth_http, auth_user):
    _, email, password = auth_user("ADMIN")
    auth_user("DOCTOR")
    auth_user("STAFF", status="LOCKED")
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    path = "/api/admin/users"
    results = [
        expect(
            auth_http.request(
                "GET", path, access=access, params={"page": page, "page_size": 1}
            ),
            200,
        ).json()
        for page in range(1, 5)
    ]
    assert [item["total"] for item in results] == [3] * 4
    assert [item["page"] for item in results] == [1, 2, 3, 4]
    assert results[-1]["items"] == []
    users = [page["items"][0] for page in results[:3]]
    assert [user["email"] for user in users] == sorted(user["email"] for user in users)
    assert sum(user["status"] == "LOCKED" for user in users) == 1
    expect(
        auth_http.request("GET", path, access=access, params={"page_size": 101}),
        422,
        "VALIDATION_ERROR",
    )
    expect(
        auth_http.request("GET", f"{path}/invalid", access=access),
        422,
        "VALIDATION_ERROR",
    )
