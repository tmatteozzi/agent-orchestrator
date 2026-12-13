"""Small client for the backend API, used by the evaluation scripts."""

import json
import sys
from collections.abc import Iterator
from typing import Any

import httpx

DEFAULT_API = "http://localhost:8000"
RUN_TIMEOUT = 900.0  # seconds without any streamed byte before giving up on a run


class ApiError(Exception):
    pass


def utf8_output() -> None:
    """Windows writes redirected output in its ANSI code page, which can't encode
    every character of the tasks and outputs: use UTF-8 instead."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _detail(r: httpx.Response) -> str:
    try:
        detail = r.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, list):  # FastAPI validation errors
        detail = "; ".join(str(d.get("msg", d)) for d in detail)
    return f"{r.request.method} {r.request.url.path} → {r.status_code}: {detail or r.text[:300]}"


class Api:
    def __init__(self, base_url: str = DEFAULT_API, *, transport: httpx.BaseTransport | None = None):
        self.http = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(60.0, read=RUN_TIMEOUT),
            transport=transport,
        )

    def close(self) -> None:
        self.http.close()

    def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self.http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise ApiError(f"{method} {path}: {e}") from e
        if r.status_code >= 400:
            raise ApiError(_detail(r))
        return r.json() if r.content else None

    def login(self, email: str, password: str) -> None:
        data = self._call("POST", "/auth/login", json={"email": email, "password": password})
        self.http.headers["Authorization"] = f"Bearer {data['access_token']}"

    def ai_config(self) -> dict:
        return self._call("GET", "/orchestrator/ai")

    def orchestrator(self) -> dict:
        return self._call("GET", "/orchestrator")

    def put_graph(self, graph: dict) -> dict:
        return self._call("PUT", "/orchestrator/graph", json=graph)

    def add_skill(self, node_id: str, name: str, content: str) -> None:
        self._call(
            "POST", f"/orchestrator/nodes/{node_id}/skills", json={"name": name, "content": content}
        )

    def delete_skill(self, node_id: str, skill_id: str) -> None:
        self._call("DELETE", f"/orchestrator/nodes/{node_id}/skills/{skill_id}")

    def context(self) -> dict[str, str]:
        return {s["key"]: s["content"] for s in self._call("GET", "/orchestrator/context")}

    def put_context(self, key: str, content: str) -> None:
        self._call("PUT", f"/orchestrator/context/{key}", json={"content": content})

    def delete_context(self, key: str) -> None:
        self._call("DELETE", f"/orchestrator/context/{key}")

    def create_chat(self, title: str, first_message: str) -> str:
        chat = self._call(
            "POST",
            "/chats",
            json={"title": title[:500], "messages": [{"role": "user", "content": first_message}]},
        )
        return chat["id"]

    def append_message(self, chat_id: str, **message: Any) -> None:
        self._call("POST", f"/chats/{chat_id}/messages", json=message)

    def runs(self, **params: Any) -> list[dict]:
        out: list[dict] = []
        page = 2000
        while True:
            batch = self._call("GET", "/runs", params={**params, "limit": page, "offset": len(out)})
            out.extend(batch)
            if len(batch) < page:
                return out

    def run(self, body: dict) -> Iterator[dict]:
        """Start a run and yield its NDJSON events as they arrive."""
        try:
            with self.http.stream("POST", "/orchestrator/run", json=body) as r:
                if r.status_code >= 400:
                    r.read()
                    raise ApiError(_detail(r))
                for line in r.iter_lines():
                    if line.strip():
                        yield json.loads(line)
        except httpx.HTTPError as e:
            raise ApiError(f"POST /orchestrator/run: {e}") from e
