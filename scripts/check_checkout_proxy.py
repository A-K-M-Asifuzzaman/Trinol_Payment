"""Check the running local checkout proxy without submitting a payment or sender."""

import sys
from urllib.parse import urlparse

import httpx


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(
            "Usage: uv run python scripts/check_checkout_proxy.py <local checkout URL>"
        )
    url = urlparse(sys.argv[1])
    if url.hostname not in {"localhost", "127.0.0.1", "::1"} or not url.path.startswith("/pay/"):
        raise SystemExit("Only local checkout links are accepted")
    origin = f"{url.scheme}://{url.netloc}"
    path = "/api/checkout/" + url.path.removeprefix("/pay/")
    with httpx.Client(base_url=origin, timeout=10) as client:
        summary = client.get(path)
        assert summary.status_code == 200 and summary.json()["environment"] == "test"
        assert client.post(path + "/sessions").status_code == 403
        assert (
            client.post(
                path + "/sessions", headers={"Origin": "https://untrusted.example"}
            ).status_code
            == 403
        )
        session = client.post(path + "/sessions", headers={"Origin": origin})
        assert session.status_code == 201 and session.json() == {"ok": True}
        cookie = session.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        if url.scheme == "https":
            assert "secure" in cookie
        oversized = client.post(path + "/sender", headers={"Origin": origin}, content=b"x" * 4097)
        assert oversized.status_code == 413
        invalid = client.post(
            path + "/sender",
            headers={"Origin": origin},
            json={"provider": "BKASH", "sender": "invalid-private-value"},
        )
        assert invalid.status_code == 422 and "invalid-private-value" not in invalid.text
        with client.stream("GET", path + "/events") as stream:
            assert stream.status_code == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            first = next(line for line in stream.iter_lines() if line.startswith("data:"))
            assert '"status"' in first and "phone" not in first and "token" not in first
    print(
        "Checkout proxy: origin, HttpOnly session, body limit, safe errors and SSE checks passed."
    )


if __name__ == "__main__":
    main()
