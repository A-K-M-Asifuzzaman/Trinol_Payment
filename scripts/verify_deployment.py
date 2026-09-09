#!/usr/bin/env python3
"""Verify public health without sending credentials or payment data."""

import argparse
import json
import urllib.request


def read_json(url: str) -> dict[str, object]:
    with urllib.request.urlopen(url, timeout=15) as response:  # noqa: S310 - operator URL
        if response.status != 200:
            raise RuntimeError(f"{url} returned HTTP {response.status}")
        value = json.load(response)
    if not isinstance(value, dict):
        raise RuntimeError(f"{url} returned an invalid response")
    return value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("api")
    parser.add_argument("web")
    parser.add_argument("--allow-http", action="store_true")
    args = parser.parse_args()
    if not args.allow_http and (
        not args.api.startswith("https://") or not args.web.startswith("https://")
    ):
        raise SystemExit("Deployment verification requires HTTPS URLs")
    api = args.api.rstrip("/")
    web = args.web.rstrip("/")
    assert read_json(f"{api}/health") == {"status": "ok"}
    assert read_json(f"{api}/ready") == {"status": "ready"}
    if read_json(f"{web}/api/health").get("status") != "ok":
        raise RuntimeError("Web proxy is not healthy")
    print("API, database readiness, and web proxy checks passed")


if __name__ == "__main__":
    main()
