"""Create a PayFlux order using only the Python standard library."""

import json
import os
from urllib.request import Request, urlopen
from uuid import uuid4

api_key = os.environ["PAYFLUX_API_KEY"]
base_url = os.environ.get("PAYFLUX_API_URL", "http://localhost:8000").rstrip("/")
body = json.dumps(
    {"amount_minor": 50000, "description": "Example order", "reference": "merchant-1001"}
).encode()
request = Request(
    f"{base_url}/api/v1/orders",
    data=body,
    method="POST",
    headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Idempotency-Key": str(uuid4()),
    },
)
with urlopen(request, timeout=10) as response:  # noqa: S310 -- operator-configured API URL
    order = json.load(response)

print({"order_id": order["id"], "checkout_url": order["checkout_url"]})
