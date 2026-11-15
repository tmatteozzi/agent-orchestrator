def register(client, email="a@example.com"):
    r = client.post("/auth/register", json={"email": email, "password": "supersecret"})
    return r.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def mk(client, token, title="Chat", messages=()):
    return client.post(
        "/chats", json={"title": title, "messages": list(messages)}, headers=auth(token)
    )


def msg(role="user", content="hola", **kw):
    return {"role": role, "content": content, **kw}


def test_requires_auth(client):
    cid = "00000000-0000-0000-0000-000000000000"
    for method, path in [
        ("get", "/chats"),
        ("post", "/chats"),
        ("get", f"/chats/{cid}"),
        ("patch", f"/chats/{cid}"),
        ("delete", f"/chats/{cid}"),
        ("post", f"/chats/{cid}/messages"),
    ]:
        assert getattr(client, method)(path).status_code == 401


def test_create_with_messages_and_get(client):
    t = register(client)
    r = mk(client, t, "  Mi chat  ", [msg(), msg("orchestrator", "ok")])
    assert r.status_code == 201
    c = r.json()
    assert c["title"] == "Mi chat"
    assert [m["position"] for m in c["messages"]] == [0, 1]
    got = client.get(f"/chats/{c['id']}", headers=auth(t)).json()
    assert got["messages"] == c["messages"]
    assert got["messages"][1]["role"] == "orchestrator"
    assert got["messages"][0]["label"] is None and got["messages"][0]["status"] is None


def test_create_empty_and_invalid(client):
    t = register(client)
    r = mk(client, t)
    assert r.status_code == 201 and r.json()["messages"] == []
    assert mk(client, t, "   ").status_code == 422
    assert mk(client, t, "x" * 501).status_code == 422
    assert mk(client, t, messages=[msg("bogus")]).status_code == 422
    assert mk(client, t, messages=[msg(content="")]).status_code == 422
    assert mk(client, t, messages=[msg("discipline", status="nope")]).status_code == 422


def test_list_newest_first(client):
    t = register(client)
    ids = [mk(client, t, f"c{i}").json()["id"] for i in range(3)]
    lst = client.get("/chats", headers=auth(t)).json()
    assert [c["id"] for c in lst] == ids[::-1]
    assert set(lst[0]) == {"id", "title", "created_at", "updated_at"}


def test_append_messages(client):
    t = register(client)
    c = mk(client, t, messages=[msg()]).json()
    before = c["updated_at"]
    d = msg("discipline", "resultado", label="Ventas", area="ventas", status="done")
    r = client.post(f"/chats/{c['id']}/messages", json=d, headers=auth(t))
    assert r.status_code == 201
    m = r.json()
    assert m["position"] == 1 and m["label"] == "Ventas"
    assert m["area"] == "ventas" and m["status"] == "done" and m["id"] and m["created_at"]
    r = client.post(f"/chats/{c['id']}/messages", json=msg(), headers=auth(t))
    assert r.json()["position"] == 2
    got = client.get(f"/chats/{c['id']}", headers=auth(t)).json()
    assert [x["position"] for x in got["messages"]] == [0, 1, 2]
    assert got["messages"][1]["role"] == "discipline"
    assert got["updated_at"] > before
    bad = client.post(f"/chats/{c['id']}/messages", json=msg("bad"), headers=auth(t))
    assert bad.status_code == 422


def test_patch_and_delete(client):
    t = register(client)
    c = mk(client, t, "viejo").json()
    r = client.patch(f"/chats/{c['id']}", json={"title": " nuevo "}, headers=auth(t))
    assert r.status_code == 200 and r.json()["title"] == "nuevo"
    assert r.json()["updated_at"] > c["updated_at"]
    assert client.patch(f"/chats/{c['id']}", json={"title": " "}, headers=auth(t)).status_code == 422
    assert client.delete(f"/chats/{c['id']}", headers=auth(t)).status_code == 204
    r = client.get(f"/chats/{c['id']}", headers=auth(t))
    assert r.status_code == 404 and r.json() == {"detail": "Chat no encontrado"}
    assert client.delete(f"/chats/{c['id']}", headers=auth(t)).status_code == 404


def test_isolation(client):
    a, b = register(client, "a@example.com"), register(client, "b@example.com")
    c = mk(client, a, messages=[msg()]).json()
    p = f"/chats/{c['id']}"
    assert client.get(p, headers=auth(b)).status_code == 404
    assert client.patch(p, json={"title": "x"}, headers=auth(b)).status_code == 404
    assert client.post(f"{p}/messages", json=msg(), headers=auth(b)).status_code == 404
    assert client.delete(p, headers=auth(b)).status_code == 404
    assert client.get("/chats", headers=auth(b)).json() == []
    got = client.get(p, headers=auth(a)).json()
    assert got["title"] == "Chat" and len(got["messages"]) == 1
