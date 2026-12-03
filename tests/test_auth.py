def demo_login(client, role):
    response = client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200
    return response.json()


def test_demo_login_and_current_user(client):
    login = demo_login(client, "PRINCIPAL")
    assert login["user"]["role"] == "PRINCIPAL"
    assert login["token_type"] == "bearer"

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert response.status_code == 200
    assert response.json()["email"] == "principal@campuspulse.pk"


def test_demo_login_supports_all_roles(client):
    expected_emails = {
        "PRINCIPAL": "principal@campuspulse.pk",
        "TEACHER": "senior.teacher@campuspulse.pk",
        "PARENT": "parent@campuspulse.pk",
    }
    for role, email in expected_emails.items():
        assert demo_login(client, role)["user"]["email"] == email


def test_login_checks_password_and_account_role(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "principal@campuspulse.pk", "password": "incorrect-password"},
    )
    assert response.status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "principal@campuspulse.pk", "password": "campuspulse-demo"},
    )
    assert login.status_code == 200

    teacher = demo_login(client, "TEACHER")
    denied = client.get(
        "/api/v1/principal/overview",
        headers={"Authorization": f"Bearer {teacher['access_token']}"},
    )
    assert denied.status_code == 403


def test_protected_endpoint_requires_valid_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-token"},
    ).status_code == 401
