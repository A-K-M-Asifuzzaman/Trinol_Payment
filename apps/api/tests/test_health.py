from httpx import ASGITransport, AsyncClient
from payflux.main import app


async def test_health_and_safe_errors() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")
        assert response.json() == {"status": "ok"}
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        missing = await client.get("/missing?secret=never-echo")
        assert missing.status_code == 404
        assert missing.json()["error"]["request_id"] == missing.headers["X-Request-ID"]
        assert "never-echo" not in missing.text
