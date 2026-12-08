import asyncio

import httpx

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
