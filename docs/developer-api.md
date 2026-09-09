# Developer API

Create an application API key from the organization API. The plaintext value is
returned once. Test keys start with `pf_test_`; live keys start with `pf_live_`.
Send the key as `Authorization: Bearer <key>`.

The merchant endpoints derive organization, application and environment from the
key and enforce the documented scope:

| Endpoint | Scope |
|---|---|
| `POST /api/v1/orders` | `orders.write` |
| `GET /api/v1/orders` | `orders.read` |
| `GET /api/v1/orders/{id}` | `orders.read` |
| `GET /api/v1/payments` | `payments.read` |
| `GET /api/v1/payments/{id}` | `payments.read` |
| `GET /api/v1/transactions` | `transactions.read` |
| `GET /api/v1/transactions/{id}` | `transactions.read` |
| `POST /api/v1/transactions/verify` | `transactions.read` |
| `POST /api/v1/transactions/confirm` | `orders.write` |
| `POST /api/v1/webhooks` | `webhooks.manage` |
| `GET /api/v1/webhooks` | `webhooks.manage` |

`POST /api/v1/orders` requires an `Idempotency-Key` header. Webhook secrets are
also returned once. API request logs are available to authorized organization users
at `/api/v1/organizations/{organization_id}/applications/{application_id}/api-logs`.
Logs contain the request ID, method, path, caller IP and time. They never contain
headers, query strings or request/response bodies.

## Test simulator

Call
`POST /api/v1/organizations/{organization_id}/applications/{application_id}/simulator`
with an awaiting-payment order:

```json
{"order_id":"<uuid>","scenario":"success"}
```

Supported scenarios are `success`, `wrong_sender`, `underpay`, `overpay`,
`duplicate`, `delayed` and `unmatched`. Each observation uses the same ingestion,
deduplication, risk, matching, ledger, outbox and webhook pipeline as a signed device
event. For a newly created order, also pass `receiver_id` and optionally `sender`;
the test adapter starts the payment attempt without a physical device. The endpoint
rejects live applications.
