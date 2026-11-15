def register(client, email="User@Example.com", password="supersecret"):
    return client.post("/auth/register", json={"email": email, "password": password})


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_register(client):
    r = register(client)
    assert r.status_code == 201
    d = r.json()
    assert d["user"]["email"] == "user@example.com"
    assert d["token_type"] == "bearer" and d["access_token"] and d["expires_in"] > 0


def test_register_duplicate(client):
    register(client)
    r = register(client, email="USER@example.COM")
    assert r.status_code == 409
    assert r.json() == {"detail": "Ya existe una cuenta con ese email"}


def test_register_short_password(client):
    r = register(client, password="short")
    assert r.status_code == 422
    assert r.json() == {"detail": "La contraseña debe tener al menos 8 caracteres"}


def test_register_bad_email(client):
    r = register(client, email="nope")
    assert r.status_code == 422
    assert r.json() == {"detail": "Ingresá un email válido"}


def test_login_ok(client):
    register(client)
    r = client.post("/auth/login", json={"email": "user@example.com", "password": "supersecret"})
    assert r.status_code == 200 and r.json()["access_token"]


def test_login_wrong_password(client):
    register(client)
    r = client.post("/auth/login", json={"email": "user@example.com", "password": "wrongpass"})
    assert r.status_code == 401
    assert r.json() == {"detail": "Credenciales inválidas"}


def test_login_unknown_email(client):
    r = client.post("/auth/login", json={"email": "x@example.com", "password": "whatever1"})
    assert r.status_code == 401
    assert r.json() == {"detail": "Credenciales inválidas"}


def test_me_ok(client):
    token = register(client).json()["access_token"]
    r = client.get("/auth/me", headers=auth(token))
    assert r.status_code == 200 and r.json()["email"] == "user@example.com"


def test_me_no_token(client):
    r = client.get("/auth/me")
    assert r.status_code == 401 and r.json() == {"detail": "No autenticado"}


def test_me_garbage_token(client):
    r = client.get("/auth/me", headers=auth("garbage"))
    assert r.status_code == 401
    assert r.json() == {"detail": "Token inválido o expirado"}
    assert r.headers["www-authenticate"] == "Bearer"


def test_logout(client):
    r = client.post("/auth/logout")
    assert r.status_code == 204 and r.content == b""


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
