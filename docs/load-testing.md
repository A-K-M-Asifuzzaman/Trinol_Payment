# Load testing

`load/phase17.js` creates 100 isolated test organizations and 10 orders per
organization, then exercises 1,000 hosted-checkout reads and a 1,000-event simulator
burst. When `PAYFLUX_LOAD_WEBHOOK_URL` points to an authorized public HTTPS sink, it
also checks signed delivery history while the outbox worker runs.

Run only against a disposable environment. Set
`PAYFLUX_AUTH_ATTEMPTS_PER_MINUTE=1000` for fixture creation and use dedicated
database, encryption and JWT keys:

```sh
PAYFLUX_API_URL=https://load-api.example.com \
PAYFLUX_LOAD_WEBHOOK_URL=https://authorized-sink.example.com/payflux \
k6 run load/phase17.js
```

The default thresholds require under 1% HTTP failures and p95 response time below
one second. The webhook scenario is omitted when no sink is provided, so a load run
never sends project data to an unapproved third party by default.
