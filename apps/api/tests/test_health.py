from httpx import ASGITransport, AsyncClient
from payflux.main import app


async def test_health_and_safe_errors() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")
        assert response.json() == {"status": "ok"}
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"
        missing = await client.get("/missing?secret=never-echo")
        assert missing.status_code == 404
        assert missing.json()["error"]["request_id"] == missing.headers["X-Request-ID"]
        assert "never-echo" not in missing.text
        large = await client.post("/api/v1/auth/login", content=b"x" * 65537)
        assert large.status_code == 413
        assert large.json()["error"]["code"] == "BODY_TOO_LARGE"
        assert large.json()["error"]["request_id"] == large.headers["X-Request-ID"]
