import asyncio

import httpx

import main
from main import app


def request(path: str) -> httpx.Response:
    """Call the ASGI app without the lifespan, so no database is needed."""

    async def _call():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get(path)

    return asyncio.run(_call())


def test_liveness_endpoint():
    response = request("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_startup_initializes_embedding_client(monkeypatch):
    events = []

    class Pool:
        async def open(self, **kwargs):
            events.append("pool")

        async def close(self):
            events.append("close")

    class Client:
        async def setup(self):
            events.append("client")

    async def verify_connection():
        events.append("database")

    async def create_application_tables():
        events.append("schema")

    monkeypatch.setattr(main, "langgraph_pool", Pool())
    monkeypatch.setattr(main, "verify_connection", verify_connection)
    monkeypatch.setattr(main, "create_application_tables", create_application_tables)
    monkeypatch.setattr(main, "get_checkpointer", Client)
    monkeypatch.setattr(main, "get_store", Client)
    monkeypatch.setattr(main, "get_embeddings", lambda: events.append("embeddings"))
    monkeypatch.setattr(main, "get_agent", lambda: events.append("agent"))
    monkeypatch.setattr(main.settings, "run_schema_init", True)

    asyncio.run(main._startup())

    assert events.index("client") < events.index("embeddings") < events.index("agent")


def test_frontend_is_served():
    response = request("/")
    assert response.status_code == 200
    assert "Rent Assist" in response.text


def test_static_assets_are_served():
    assert request("/styles.css").status_code == 200
    assert request("/vendor/marked.min.js").status_code == 200


def test_readiness_reports_database_state_without_leaking_details():
    response = request("/health/ready")
    assert response.status_code in (200, 503)
    body = response.json()
    assert body["status"] in {"ready", "unavailable"}
    assert "password" not in response.text.lower()


def test_protected_route_requires_a_token():
    assert request("/users/me").status_code == 401


def test_docs_are_enabled_outside_production():
    assert request("/openapi.json").status_code == 200
